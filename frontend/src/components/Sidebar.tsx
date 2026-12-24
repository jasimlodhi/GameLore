// Collapsible sidebar that slides in over the left side (nothing else moves).
// Tabs: Chats (saved conversations) and Codex (browse the wiki). Both stay mounted, so
// switching tabs keeps the codex list and search where they were.

import { useEffect, useRef, useState, type ReactNode } from "react";

import type { AuthUser } from "../hooks/useAuth";
import { CodexBrowser } from "./CodexBrowser";
import { relativeDay, type ConversationSummary } from "../lib/conversations";

type Tab = "chats" | "codex";

export function Sidebar({
  open,
  onClose,
  user,
  authAvailable,
  onSignIn,
  chats,
  chatsError,
  activeId,
  onNewChat,
  onOpenChat,
  onRename,
  onDelete,
  activeEntryId,
  onOpenEntry,
}: {
  open: boolean;
  onClose: () => void;
  user: AuthUser | null;
  authAvailable: boolean;
  onSignIn: () => void;
  chats: ConversationSummary[] | null; // null = loading
  chatsError: string | null;
  activeId: string | null;
  onNewChat: () => void;
  onOpenChat: (id: string) => void;
  onRename: (id: string, title: string) => Promise<string | null>;
  onDelete: (id: string) => Promise<string | null>;
  activeEntryId: number | null;
  onOpenEntry: (id: number) => void;
}) {
  const [tab, setTab] = useState<Tab>("chats");
  const panel = useRef<HTMLElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  // Escape closes; focus moves into the panel and back to the toggle on close.
  useEffect(() => {
    if (!open) return;
    returnFocus.current = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      returnFocus.current?.focus();
    };
  }, [open, onClose]);

  return (
    <>
      {/* Backdrop: catches outside clicks; dims the page on small screens only. */}
      <div
        aria-hidden="true"
        onClick={onClose}
        className={`fixed inset-0 z-30 bg-black/50 transition-opacity duration-300 lg:bg-transparent ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
      />
      <aside
        ref={panel}
        tabIndex={-1}
        aria-label="Sidebar"
        aria-hidden={!open}
        inert={!open}
        className={`sidebar parchment fixed inset-y-0 left-0 z-40 flex w-[min(20rem,88vw)] flex-col border-r border-rule shadow-2xl shadow-black/70 outline-none ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* pl-16: the fixed toggle button (in App) sits over the top-left corner. */}
        <div className="flex items-center pt-4 pr-4 pb-2 pl-16 sm:pt-[1.9rem]">
          <div role="tablist" aria-label="Sidebar sections" className="flex gap-1">
            <TabButton active={tab === "chats"} onClick={() => setTab("chats")}>
              Chats
            </TabButton>
            <TabButton active={tab === "codex"} onClick={() => setTab("codex")}>
              Codex
            </TabButton>
          </div>
        </div>
        <div className="gold-rule mx-4" />

        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
          <div role="tabpanel" aria-label="Codex" hidden={tab !== "codex"}>
            <CodexBrowser activeId={activeEntryId} onOpenEntry={onOpenEntry} />
          </div>
          {tab !== "chats" ? null : !user ? (
            <div className="px-2 py-6 text-center">
              <p className="font-serif text-ink-soft italic">
                Sign in to keep your chats and return to them later.
              </p>
              {authAvailable && (
                <button
                  type="button"
                  onClick={onSignIn}
                  className="mt-4 rounded-md border border-gold-deep bg-gold-deep/20 px-4 py-1.5 font-sans text-sm text-ink hover:bg-gold-deep/35"
                >
                  Sign in
                </button>
              )}
            </div>
          ) : (
            <>
              <button
                type="button"
                onClick={onNewChat}
                className="mb-3 flex w-full items-center gap-2 rounded-md border border-rule px-3 py-2 font-sans text-sm text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
              >
                <span aria-hidden="true" className="text-gold">
                  +
                </span>
                New chat
              </button>
              {chatsError && (
                <p role="alert" className="px-2 py-2 font-sans text-sm text-ember">
                  {chatsError}
                </p>
              )}
              {chats === null ? (
                <p className="px-2 py-2 font-sans text-sm text-ink-faint">Loading…</p>
              ) : chats.length === 0 ? (
                <p className="px-2 py-2 font-serif text-ink-soft italic">
                  No saved chats yet. Ask a question and it appears here.
                </p>
              ) : (
                <ul className="space-y-0.5">
                  {chats.map((chat) => (
                    <ChatRow
                      key={chat.id}
                      chat={chat}
                      active={chat.id === activeId}
                      onOpen={() => onOpenChat(chat.id)}
                      onRename={(title) => onRename(chat.id, title)}
                      onDelete={() => onDelete(chat.id)}
                    />
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </aside>
    </>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`rounded-md px-3 py-1 font-display text-sm tracking-wider transition-colors ${
        active ? "bg-gold-deep/20 text-gold" : "text-ink-soft hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

function ChatRow({
  chat,
  active,
  onOpen,
  onRename,
  onDelete,
}: {
  chat: ConversationSummary;
  active: boolean;
  onOpen: () => void;
  onRename: (title: string) => Promise<string | null>;
  onDelete: () => Promise<string | null>;
}) {
  const [mode, setMode] = useState<"view" | "rename" | "confirm">("view");
  const [title, setTitle] = useState(chat.title);
  const [error, setError] = useState<string | null>(null);
  const saving = useRef(false); // Enter submits, then the input's blur would submit again

  async function saveTitle(event: { preventDefault(): void }) {
    event.preventDefault();
    if (saving.current) return;
    const next = title.trim();
    if (!next || next === chat.title) return setMode("view");
    saving.current = true;
    const failed = await onRename(next);
    saving.current = false;
    setError(failed);
    if (!failed) setMode("view");
  }

  async function confirmDelete() {
    const failed = await onDelete();
    setError(failed);
    if (failed) setMode("view");
  }

  return (
    <li>
      {mode === "rename" ? (
        <form onSubmit={saveTitle} className="px-1 py-1">
          <input
            autoFocus
            value={title}
            maxLength={120}
            aria-label="Chat title"
            onChange={(e) => setTitle(e.target.value)}
            onBlur={saveTitle}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.stopPropagation(); // don't close the sidebar
                setTitle(chat.title);
                setMode("view");
              }
            }}
            className="w-full rounded border border-gold-deep bg-night/60 px-2 py-1.5 font-sans text-sm text-ink outline-none"
          />
        </form>
      ) : mode === "confirm" ? (
        <div className="flex items-center justify-between gap-2 rounded-md bg-blood/15 px-3 py-2 font-sans text-sm">
          <span className="text-ink-soft">Delete this chat?</span>
          <span className="flex gap-1">
            <button
              type="button"
              autoFocus
              onClick={confirmDelete}
              className="rounded px-2 py-0.5 text-ember hover:bg-blood/30"
            >
              Delete
            </button>
            <button
              type="button"
              onClick={() => setMode("view")}
              className="rounded px-2 py-0.5 text-ink-soft hover:text-ink"
            >
              Keep
            </button>
          </span>
        </div>
      ) : (
        <div
          className={`group flex items-center rounded-md transition-colors ${
            active ? "bg-gold-deep/15" : "hover:bg-white/5"
          }`}
        >
          <button
            type="button"
            onClick={onOpen}
            aria-current={active ? "true" : undefined}
            className="min-w-0 flex-1 px-3 py-2 text-left"
          >
            <span className={`block truncate font-sans text-sm ${active ? "text-ink" : "text-ink-soft"}`}>
              {chat.title}
            </span>
            <span className="block font-sans text-[0.68rem] text-ink-faint">
              {relativeDay(chat.updated_at)}
            </span>
          </button>
          <span className="flex pr-1 opacity-45 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
            <IconButton label={`Rename "${chat.title}"`} onClick={() => setMode("rename")}>
              <path d="M4 14.5V16h1.5l8-8L12 6.5l-8 8zM13.5 5l1.5 1.5" strokeLinecap="round" strokeLinejoin="round" />
            </IconButton>
            <IconButton label={`Delete "${chat.title}"`} onClick={() => setMode("confirm")}>
              <path d="M5 6h10M8 6V4.5h4V6M6.5 6l.7 9.5h5.6l.7-9.5" strokeLinecap="round" strokeLinejoin="round" />
            </IconButton>
          </span>
        </div>
      )}
      {error && <p className="px-3 pb-1 font-sans text-xs text-ember">{error}</p>}
    </li>
  );
}

function IconButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="rounded p-1.5 text-ink-faint hover:bg-white/5 hover:text-ink"
    >
      <svg viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.5">
        {children}
      </svg>
    </button>
  );
}
