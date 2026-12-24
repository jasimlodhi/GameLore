// The sidebar's Codex tab: categories with counts, then a list with filter chips and
// search. Searching from the category screen searches every page.

import { useEffect, useRef, useState } from "react";

import {
  getCategories,
  listPages,
  type CodexCategory,
  type PageSummary,
} from "../lib/codex";

const SEARCH_DELAY = 250; // ms after the last keystroke

export function CodexBrowser({
  activeId,
  onOpenEntry,
}: {
  activeId: number | null;
  onOpenEntry: (id: number) => void;
}) {
  const [categories, setCategories] = useState<CodexCategory[] | null>(null);
  const [categoriesError, setCategoriesError] = useState<string | null>(null);
  const [category, setCategory] = useState<CodexCategory | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [q, setQ] = useState(""); // `text`, debounced

  const [items, setItems] = useState<PageSummary[] | null>(null);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);

  const listing = category !== null || q !== "";

  useEffect(() => {
    const controller = new AbortController();
    getCategories(controller.signal)
      .then(setCategories)
      .catch((err) => {
        if (!controller.signal.aborted) setCategoriesError(errorText(err));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), SEARCH_DELAY);
    return () => clearTimeout(timer);
  }, [text]);

  // (Re)load the first page whenever the category, group or search changes.
  useEffect(() => {
    if (!listing) {
      setItems(null);
      return;
    }
    void load(0);
    return () => request.current?.abort();
  }, [category, group, q]);

  async function load(offset: number) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError(null);
    if (offset === 0) setItems(null);
    try {
      const page = await listPages(
        { category: category?.key, group, q, offset },
        controller.signal,
      );
      setItems((current) => (offset === 0 ? page.items : [...(current ?? []), ...page.items]));
      setNextOffset(page.next_offset);
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(errorText(err));
        setItems((current) => current ?? []);
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  function pickCategory(next: CodexCategory | null) {
    setCategory(next);
    setGroup(null);
    setText("");
    setQ("");
  }

  const placeholder = category ? `Search ${category.label.toLowerCase()}…` : "Search the codex…";

  return (
    <div className="flex flex-col gap-3">
      <div className="relative">
        <label htmlFor="codex-search" className="sr-only">
          {placeholder}
        </label>
        <input
          id="codex-search"
          type="search"
          value={text}
          maxLength={80}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape" && text) {
              e.stopPropagation(); // clear the search instead of closing the sidebar
              setText("");
            }
          }}
          placeholder={placeholder}
          className="w-full rounded-md border border-rule bg-night/50 px-3 py-2 font-sans text-sm text-ink placeholder:text-ink-faint focus:border-gold-deep focus:outline-none"
        />
      </div>

      {category && (
        <div>
          <button
            type="button"
            onClick={() => pickCategory(null)}
            className="font-sans text-xs text-ink-faint hover:text-gold"
          >
            ‹ All categories
          </button>
          <h2 className="mt-1 font-display text-base tracking-wider text-gold">
            {category.label}
          </h2>
          {category.groups.length > 0 && (
            <div role="group" aria-label={`${category.label} filters`} className="mt-2 flex flex-wrap gap-1.5">
              <Chip active={group === null} onClick={() => setGroup(null)}>
                All
              </Chip>
              {category.groups
                .filter((g) => g.count > 0)
                .map((g) => (
                  <Chip key={g.key} active={group === g.key} onClick={() => setGroup(g.key)}>
                    {g.label}
                  </Chip>
                ))}
            </div>
          )}
        </div>
      )}

      {!listing ? (
        categoriesError ? (
          <p role="alert" className="px-1 font-sans text-sm text-ember">
            {categoriesError}
          </p>
        ) : categories === null ? (
          <p className="px-1 font-sans text-sm text-ink-faint">Loading…</p>
        ) : (
          <ul aria-label="Codex categories" className="space-y-0.5">
            {categories.map((c) => (
              <li key={c.key}>
                <button
                  type="button"
                  onClick={() => pickCategory(c)}
                  className="flex w-full items-center justify-between rounded-md px-3 py-2.5 text-left transition-colors hover:bg-white/5"
                >
                  <span className="font-display text-[0.95rem] tracking-wide text-ink">
                    {c.label}
                  </span>
                  <span className="font-sans text-xs text-ink-faint">{c.count}</span>
                </button>
              </li>
            ))}
          </ul>
        )
      ) : (
        <div>
          {error && (
            <p role="alert" className="px-1 pb-2 font-sans text-sm text-ember">
              {error}
            </p>
          )}
          {items === null ? (
            <p className="px-1 font-sans text-sm text-ink-faint">Loading…</p>
          ) : items.length === 0 && !error ? (
            <p className="px-1 font-serif text-ink-soft italic">
              Nothing found{q ? ` for “${q}”` : ""}.
            </p>
          ) : (
            <ul aria-label="Codex entries" className="space-y-0.5">
              {items.map((page) => (
                <EntryRow
                  key={page.id}
                  page={page}
                  active={page.id === activeId}
                  onOpen={() => onOpenEntry(page.id)}
                />
              ))}
            </ul>
          )}
          {nextOffset !== null && items !== null && (
            <button
              type="button"
              disabled={loading}
              onClick={() => void load(nextOffset)}
              className="mt-2 w-full rounded-md border border-rule py-1.5 font-sans text-xs text-ink-soft hover:border-gold-deep hover:text-ink disabled:opacity-50"
            >
              {loading ? "Loading…" : "Load more"}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function EntryRow({
  page,
  active,
  onOpen,
}: {
  page: PageSummary;
  active: boolean;
  onOpen: () => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        aria-current={active ? "true" : undefined}
        className={`flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left transition-colors ${
          active ? "bg-gold-deep/15" : "hover:bg-white/5"
        }`}
      >
        <span className="flex size-10 shrink-0 items-center justify-center rounded bg-night/50">
          {page.image_url && !imageFailed ? (
            <img
              src={page.image_url}
              alt=""
              loading="lazy"
              onError={() => setImageFailed(true)}
              className="max-h-9 max-w-9 object-contain"
            />
          ) : (
            <span aria-hidden="true" className="font-display text-sm text-gold-deep">
              {page.title.charAt(0)}
            </span>
          )}
        </span>
        <span className="min-w-0">
          <span className={`block truncate font-sans text-sm ${active ? "text-ink" : "text-ink-soft"}`}>
            {page.title}
          </span>
          {page.kind && (
            <span className="block truncate font-sans text-[0.68rem] text-ink-faint">
              {page.kind}
            </span>
          )}
        </span>
      </button>
    </li>
  );
}

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`rounded-full border px-2.5 py-0.5 font-sans text-xs transition-colors ${
        active
          ? "border-gold-deep bg-gold-deep/25 text-gold"
          : "border-rule text-ink-soft hover:border-gold-deep hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

function errorText(err: unknown) {
  return err instanceof Error ? err.message : "Something went wrong.";
}
