// Sign in / create account, in a native <dialog> (it traps focus and closes on Escape).

import { useEffect, useId, useRef, useState, type FormEvent } from "react";

type Mode = "signin" | "signup";

export function AuthDialog({
  open,
  onClose,
  signIn,
  signUp,
}: {
  open: boolean;
  onClose: () => void;
  signIn: (email: string, password: string) => Promise<string | null>;
  signUp: (email: string, password: string) => Promise<string | null>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const ids = useId();

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) {
      setMessage(null);
      setPassword("");
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setMessage(null);
    const error = await (mode === "signin" ? signIn : signUp)(email.trim(), password);
    setPending(false);
    if (error) setMessage(error);
    else onClose();
  }

  const signup = mode === "signup";
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(e) => e.target === dialog.current && onClose()} // click on the backdrop
      aria-labelledby={`${ids}-title`}
      className="parchment m-auto w-[min(26rem,calc(100vw-2rem))] rounded-xl border border-rule p-0 text-ink shadow-2xl shadow-black/80 backdrop:bg-black/60 backdrop:backdrop-blur-sm"
    >
      <form onSubmit={submit} className="p-6">
        <h2 id={`${ids}-title`} className="font-display text-xl tracking-wider text-gold">
          {signup ? "Create an account" : "Sign in"}
        </h2>
        <p className="mt-1 font-serif text-ink-soft italic">
          {signup
            ? "Your chats are saved to your account."
            : "Pick up your saved chats where you left them."}
        </p>
        <div className="gold-rule my-4" />

        <label htmlFor={`${ids}-email`} className="block font-sans text-xs text-ink-soft">
          Email
        </label>
        <input
          id={`${ids}-email`}
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="mt-1 w-full rounded-md border border-rule bg-night/60 px-3 py-2 font-sans text-sm text-ink outline-none focus:border-gold-deep"
        />
        <label htmlFor={`${ids}-password`} className="mt-3 block font-sans text-xs text-ink-soft">
          Password{signup && " (at least 8 characters)"}
        </label>
        <input
          id={`${ids}-password`}
          type="password"
          required
          minLength={signup ? 8 : undefined}
          autoComplete={signup ? "new-password" : "current-password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="mt-1 w-full rounded-md border border-rule bg-night/60 px-3 py-2 font-sans text-sm text-ink outline-none focus:border-gold-deep"
        />

        {message && (
          <p role="alert" className="mt-3 font-sans text-sm text-ember">
            {message}
          </p>
        )}

        <div className="mt-5 flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => {
              setMode(signup ? "signin" : "signup");
              setMessage(null);
            }}
            className="font-sans text-xs text-ink-soft underline-offset-2 hover:text-ink hover:underline"
          >
            {signup ? "I already have an account" : "Create an account"}
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md px-3 py-1.5 font-sans text-sm text-ink-soft hover:text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={pending}
              className="rounded-md border border-gold-deep bg-gold-deep/20 px-4 py-1.5 font-sans text-sm text-ink transition-colors hover:bg-gold-deep/35 disabled:opacity-50"
            >
              {pending ? "…" : signup ? "Create account" : "Sign in"}
            </button>
          </div>
        </div>
      </form>
    </dialog>
  );
}
