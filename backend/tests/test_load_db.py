import hashlib

from ingest.load_db import FINGERPRINT_SQL, SEPARATOR, fingerprint, pages_to_upload


def test_fingerprint_matches_the_sql_definition() -> None:
    # Postgres: md5(string_agg(content, E'\x1f' order by chunk_index))
    assert "E'\\x1f'" in FINGERPRINT_SQL
    expected = hashlib.md5(b"a\x1fb").hexdigest()
    assert SEPARATOR == "\x1f"
    assert fingerprint(["a", "b"]) == expected
    assert fingerprint(["a", "b"]) != fingerprint(["ab"])


def test_only_new_and_changed_pages_are_uploaded() -> None:
    local = {1: "same", 2: "new-version", 3: "brand-new"}
    remote = {1: "same", 2: "old-version", 4: "removed-from-wiki"}

    upload, delete = pages_to_upload(local, remote)

    assert upload == [2, 3]
    assert delete == [4]


def test_full_reload_uploads_everything() -> None:
    upload, delete = pages_to_upload({1: "a", 2: "b"}, {1: "a"}, full=True)

    assert upload == [1, 2]
    assert delete == []
