import { useCallback, useEffect, useRef, useState } from "react";

import { ExchangeView } from "./components/Answer";
import { AuthDialog } from "./components/AuthDialog";
import { CodexCard, featuredSource } from "./components/CodexCard";
import { CodexEntry } from "./components/CodexEntry";
import { Composer } from "./components/Composer";
import { EmptyState } from "./components/EmptyState";
import { SceneryBack, Tarnished } from "./components/Scenery";
import { Sidebar } from "./components/Sidebar";
import { useAuth } from "./hooks/useAuth";
import { useChat } from "./hooks/useChat";
import { useEntryRoute } from "./hooks/useEntryRoute";
import { askAbout } from "./lib/codex";
import {
  deleteConversation,
  listConversations,
  renameConversation,
  type ConversationSummary,
} from "./lib/conversations";

export default function App() {
  const auth = useAuth();
  const [chats, setChats] = useState<ConversationSummary[] | null>(null);
  const [chatsError, setChatsError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [authOpen, setAuthOpen] = useState(false);

  const refreshChats = useCallback(async () => {
    try {
      setChats(await listConversations());
      setChatsError(null);
    } catch (err) {
      setChatsError(err instanceof Error ? err.message : "Could not load your chats.");
      setChats((current) => current ?? []);
    }
  }, []);

  const { exchanges, busy, loading, conversationId, ask, stop, retry, clear, open } =
    useChat(refreshChats); // a saved answer moves its chat to the top of the list
  const scroller = useRef<HTMLDivElement>(null);
  const chatting = exchanges.length > 0;

  // An open codex entry replaces the chat in the panel; the chat itself is kept.
  const { entryId, openEntry, closeEntry } = useEntryRoute();
  const reading = entryId !== null;
  const [draft, setDraft] = useState<{ text: string; nonce: number } | null>(null);
  const busyScene = chatting || reading; // the Tarnished steps aside, the scenery dims

  // A new entry starts at its top; closing one returns to the latest answer.
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = entryId === null ? el.scrollHeight : 0;
  }, [entryId]);

  // Signing in loads the chat list; signing out forgets it and the open chat.
  const userId = auth.user?.id ?? null;
  useEffect(() => {
    if (userId) {
      setChats(null);
      void refreshChats();
    } else {
      setChats(null);
      clear();
    }
  }, [userId, refreshChats, clear]);

  // A new question always jumps to the bottom. While an answer streams, follow it only
  // if the reader is near the bottom (so scrolling up to reread isn't interrupted).
  const count = exchanges.length;
  const lastCount = useRef(count);
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const newQuestion = count > lastCount.current;
    lastCount.current = count;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
    if (newQuestion || nearBottom) el.scrollTop = el.scrollHeight;
  }, [exchanges, count]);

  // The codex card follows the latest answer that has sources.
  const latest = [...exchanges].reverse().find((e) => e.sources.length > 0);
  const featured = latest && featuredSource(latest.sources, latest.cited);

  const closeSidebar = useCallback(() => setSidebarOpen(false), []);
  const isSmallScreen = () => window.matchMedia("(max-width: 1023px)").matches;
  // Below ~1400 px the open sidebar overlaps the panel's text, so reading closes it.
  const sidebarCoversPanel = () => window.matchMedia("(max-width: 1407px)").matches;

  function openCodexEntry(id: number) {
    if (sidebarCoversPanel()) setSidebarOpen(false);
    openEntry(id);
  }

  function askAboutEntry(title: string) {
    closeEntry();
    setDraft({ text: askAbout(title), nonce: Date.now() });
  }

  function send(question: string) {
    if (reading) closeEntry();
    ask(question);
  }

  async function openChat(id: string) {
    if (isSmallScreen()) setSidebarOpen(false); // the drawer covers the chat on phones
    closeEntry();
    const error = await open(id);
    if (error) setChatsError(error);
  }

  function newChat() {
    clear();
    closeEntry();
    if (isSmallScreen()) setSidebarOpen(false);
  }

  async function rename(id: string, title: string) {
    try {
      const renamed = await renameConversation(id, title);
      setChats((all) => all?.map((c) => (c.id === id ? renamed : c)) ?? all);
      return null;
    } catch (err) {
      return err instanceof Error ? err.message : "Could not rename the chat.";
    }
  }

  async function remove(id: string) {
    try {
      await deleteConversation(id);
      setChats((all) => all?.filter((c) => c.id !== id) ?? all);
      if (id === conversationId) clear();
      return null;
    } catch (err) {
      return err instanceof Error ? err.message : "Could not delete the chat.";
    }
  }

  return (
    <div className="relative h-dvh overflow-hidden">
      <SceneryBack dim={busyScene} />

      <div className="relative z-10 mx-auto flex h-full max-w-3xl flex-col px-2 py-2 sm:px-4 sm:py-5">
        <main className="parchment flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-rule shadow-2xl shadow-black/70">
          {/* pl-12 leaves room for the fixed sidebar toggle on narrow screens. */}
          <header className="pt-3 pr-3 pl-14 sm:pr-5 lg:pl-5">
            <div className="flex items-center justify-between gap-3 pb-3">
              <div className="flex min-w-0 items-center gap-2 sm:gap-3">
                <h1 className="font-display text-2xl tracking-[0.14em] text-gold">EldenLore</h1>
                <span className="hidden truncate font-serif text-sm text-ink-soft italic md:inline">
                  a companion for the lore of the Lands Between
                </span>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {chatting && (
                  <button
                    type="button"
                    onClick={newChat}
                    className="rounded-md border border-rule px-3 py-1 font-sans text-xs text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
                  >
                    New chat
                  </button>
                )}
                {auth.available && auth.ready && (
                  <AccountMenu
                    email={auth.user?.email ?? null}
                    signedIn={auth.user !== null}
                    onSignIn={() => setAuthOpen(true)}
                    onSignOut={() => void auth.signOut()}
                  />
                )}
              </div>
            </div>
            <div className="gold-rule" />
          </header>

          <div
            ref={scroller}
            data-chat-scroll
            className="min-h-0 flex-1 overflow-y-auto px-5 py-6 sm:px-7"
          >
            {reading ? (
              <CodexEntry
                key={entryId}
                id={entryId}
                backLabel={chatting ? "Back to chat" : "Back"}
                onBack={closeEntry}
                onAsk={askAboutEntry}
              />
            ) : loading ? (
              <p className="py-12 text-center font-serif text-ink-soft italic">Opening the chat…</p>
            ) : chatting ? (
              <div className="space-y-10">
                {exchanges.map((exchange) => (
                  <ExchangeView
                    key={exchange.id}
                    exchange={exchange}
                    onRetry={retry}
                    canRetry={!busy}
                  />
                ))}
              </div>
            ) : (
              <EmptyState onPick={send} />
            )}
          </div>

          <div className="border-t border-rule px-4 pt-3 pb-2 sm:px-6">
            <Composer busy={busy} onSend={send} onStop={stop} draft={draft} />
            <p className="pb-1 text-center font-sans text-[0.7rem] leading-snug text-ink-faint">
              Answers come from{" "}
              <a
                href="https://eldenring.wiki.gg"
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2 hover:text-ink-soft"
              >
                Eldenpedia
              </a>{" "}
              (CC BY-SA 4.0) and can be wrong; each question is answered on its own. Fan project,
              not affiliated with FromSoftware or Bandai Namco.{" "}
              <a
                href="/art/CREDITS.md"
                target="_blank"
                className="underline underline-offset-2 hover:text-ink-soft"
              >
                Art credits
              </a>
            </p>
          </div>
        </main>
      </div>

      {/* Codex card: wide screens only, right of the panel, once an answer has a subject. */}
      {chatting && !reading && featured && (
        <div
          className="fixed top-[14vh] z-10 hidden w-[17rem] xl:block"
          style={{ left: "calc(50% + 404px)" }}
        >
          <CodexCard source={featured} />
        </div>
      )}

      {/* On the welcome screen the figure stands on the right, clear of the sidebar. */}
      <Tarnished chatting={busyScene} faded={sidebarOpen && busyScene} />

      {/* One toggle for the sidebar, fixed top-left above it, so it works at any width. */}
      <button
        type="button"
        onClick={() => setSidebarOpen((o) => !o)}
        aria-label={sidebarOpen ? "Close sidebar" : "Open sidebar: saved chats and codex"}
        aria-expanded={sidebarOpen}
        className="parchment fixed top-3.5 left-3.5 z-50 rounded-lg border border-rule p-2 text-ink-soft shadow-lg shadow-black/50 transition-colors hover:border-gold-deep hover:text-gold sm:top-[1.9rem] sm:left-5"
      >
        <svg viewBox="0 0 20 20" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.6">
          {sidebarOpen ? (
            <path d="M5.5 5.5l9 9M14.5 5.5l-9 9" strokeLinecap="round" />
          ) : (
            <path d="M3.5 5.5h13M3.5 10h13M3.5 14.5h13" strokeLinecap="round" />
          )}
        </svg>
      </button>

      <Sidebar
        open={sidebarOpen}
        onClose={closeSidebar}
        user={auth.user}
        authAvailable={auth.available}
        onSignIn={() => setAuthOpen(true)}
        chats={chats}
        chatsError={chatsError}
        activeId={conversationId}
        onNewChat={newChat}
        onOpenChat={(id) => void openChat(id)}
        onRename={rename}
        onDelete={remove}
        activeEntryId={entryId}
        onOpenEntry={openCodexEntry}
      />

      <AuthDialog
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        signIn={auth.signIn}
        signUp={auth.signUp}
      />
    </div>
  );
}

function AccountMenu({
  signedIn,
  email,
  onSignIn,
  onSignOut,
}: {
  signedIn: boolean;
  email: string | null;
  onSignIn: () => void;
  onSignOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node))
        setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (!signedIn) {
    return (
      <button
        type="button"
        onClick={onSignIn}
        className="rounded-md border border-gold-deep/70 px-3 py-1 font-sans text-xs text-gold transition-colors hover:bg-gold-deep/20"
      >
        Sign in
      </button>
    );
  }
  const initial = (email ?? "?").charAt(0).toUpperCase();
  return (
    <div ref={root} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account: ${email ?? "signed in"}`}
        className="flex size-8 items-center justify-center rounded-full border border-gold-deep bg-gold-deep/20 font-display text-sm text-gold hover:bg-gold-deep/35"
      >
        {initial}
      </button>
      {open && (
        <div
          role="menu"
          className="parchment absolute top-10 right-0 z-50 w-56 rounded-lg border border-rule p-1 shadow-2xl shadow-black/70"
        >
          <p className="truncate px-3 py-2 font-sans text-xs text-ink-faint">{email}</p>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onSignOut();
            }}
            className="w-full rounded-md px-3 py-2 text-left font-sans text-sm text-ink-soft hover:bg-white/5 hover:text-ink"
          >
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
