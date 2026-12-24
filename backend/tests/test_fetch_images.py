import json

import httpx

from ingest.fetch_images import infobox_image, page_images, resolve_thumbnails
from ingest.wiki_client import WikiClient


def test_infobox_image_reads_the_first_image_param() -> None:
    text = (
        "{{Infobox Weapon\n  | title = \n  | image = ER Icon weapon Moonveil.png\n}}\n"
        "| image = x.png"
    )

    assert infobox_image(text) == "ER Icon weapon Moonveil.png"


def test_infobox_image_normalises_and_rejects_non_files() -> None:
    assert infobox_image("| image = File:Queen_Rennala.webp") == "Queen Rennala.webp"
    assert infobox_image("| image = \n") is None
    assert infobox_image("| image = <gallery>\n") is None
    assert infobox_image("no infobox here") is None


def test_page_images_maps_page_ids_to_files() -> None:
    pages = [
        {"pageid": 1, "wikitext": "| image = A.png"},
        {"pageid": 2, "wikitext": "| image = "},
        {"pageid": 3, "wikitext": "| image = B.jpg"},
    ]

    assert page_images(pages) == {1: "A.png", 3: "B.jpg"}


def test_resolve_thumbnails_batches_and_maps_normalised_titles() -> None:
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        requests.append(params)
        titles = params["titles"].split("|")
        pages = []
        for title in titles:
            if "missing" in title:
                pages.append({"title": title, "missing": True})
            else:
                # The API capitalises the first letter of the name.
                fixed = "File:" + title[5:6].upper() + title[6:]
                pages.append({"title": fixed, "imageinfo": [{"thumburl": f"https://img/{fixed}"}]})
        normalized = [
            {"from": t, "to": "File:" + t[5:6].upper() + t[6:]} for t in titles if t[5:6].islower()
        ]
        body = {"query": {"normalized": normalized, "pages": pages}}
        return httpx.Response(200, content=json.dumps(body))

    client = WikiClient(
        "https://wiki.test/api.php",
        "test-agent",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    files = [f"icon {i}.png" for i in range(60)] + ["missing one.png", "icon 0.png"]

    found = dict(resolve_thumbnails(client, files))

    assert len(requests) == 2  # 61 unique files -> batches of 50 + 11
    assert requests[0]["iiurlwidth"] == "320"
    assert found["icon 7.png"] == "https://img/File:Icon 7.png"
    assert "missing one.png" not in found
    assert len(found) == 60
