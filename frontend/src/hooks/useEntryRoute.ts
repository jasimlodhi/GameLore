// Which codex entry is open, read from and written to the URL hash (#/codex/123).
//
// History stays one level deep, so the browser's Back button always means "back to chat":
// opening an entry from the chat adds one history step, switching to another entry replaces
// it, and closing an entry we opened steps back. An entry that arrived with the page (a
// shared link) is closed by replacing the URL instead, so Back doesn't leave the site.

import { useCallback, useEffect, useRef, useState } from "react";

import { entryHash, entryIdFromHash } from "../lib/codex";

export function useEntryRoute() {
  const [entryId, setEntryId] = useState(() => entryIdFromHash(window.location.hash));
  const openedHere = useRef(false); // did we add the history step for the open entry?

  useEffect(() => {
    const sync = () => {
      const id = entryIdFromHash(window.location.hash);
      if (id === null) openedHere.current = false;
      setEntryId(id);
    };
    window.addEventListener("hashchange", sync);
    window.addEventListener("popstate", sync);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("popstate", sync);
    };
  }, []);

  const openEntry = useCallback((id: number) => {
    const current = entryIdFromHash(window.location.hash);
    if (current === id) return;
    if (current === null) {
      window.history.pushState(null, "", entryHash(id));
      openedHere.current = true;
    } else {
      window.history.replaceState(null, "", entryHash(id));
    }
    setEntryId(id);
  }, []);

  const closeEntry = useCallback(() => {
    if (entryIdFromHash(window.location.hash) === null) return setEntryId(null);
    if (openedHere.current) {
      openedHere.current = false;
      window.history.back(); // popstate then clears the entry
    } else {
      const { pathname, search } = window.location;
      window.history.replaceState(null, "", pathname + search);
    }
    setEntryId(null);
  }, []);

  return { entryId, openEntry, closeEntry };
}
