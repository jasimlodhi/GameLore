// A fake /api/codex for component tests (shared by Codex.test and App.test).

export const CATEGORIES = [
  {
    key: "weapons",
    label: "Weapons",
    count: 2,
    groups: [
      { key: "melee", label: "Melee", count: 2 },
      { key: "ranged", label: "Bows & Crossbows", count: 0 },
    ],
  },
  { key: "lore", label: "Lore", count: 1, groups: [] },
];

export const MOONVEIL = {
  id: 9267,
  title: "Moonveil",
  kind: "Katana",
  category: "weapons",
  image_url: null,
  url: "https://eldenring.wiki.gg/wiki/Moonveil",
  license: "CC BY-SA 4.0",
  is_stub: false,
  facts: Array.from({ length: 10 }, (_, i) => ({ label: `Fact ${i + 1}`, value: `v${i + 1}` })),
  sections: [
    { heading: "", level: 1, text: "Moonveil is a katana." },
    { heading: "Acquisition", level: 2, text: "- Dropped by the Magma Wyrm." },
  ],
};

export function fakeCodexApi(requests: string[]) {
  return async (url: string) => {
    requests.push(url);
    const json = (body: unknown) => new Response(JSON.stringify(body));
    if (url.endsWith("/api/codex/categories")) return json(CATEGORIES);
    if (url.includes("/api/codex/pages?")) {
      const page = (id: number, title: string) => ({
        id,
        title,
        kind: "Katana",
        category: "weapons",
        image_url: null,
      });
      return json({ items: [page(9267, "Moonveil"), page(2, "Uchigatana")], next_offset: null });
    }
    if (url.endsWith("/api/codex/pages/9267")) return json(MOONVEIL);
    return new Response(JSON.stringify({ detail: "Page not found." }), { status: 404 });
  };
}
