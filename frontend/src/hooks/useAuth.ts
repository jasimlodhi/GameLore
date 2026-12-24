// Who is signed in, plus sign-up / sign-in / sign-out with email and password.
//
// Supabase Auth does the work; this hook only mirrors its session into React state and turns
// its error messages into friendly ones.

import type { AuthError, Session } from "@supabase/supabase-js";
import { useCallback, useEffect, useState } from "react";

import { supabase } from "../lib/supabase";

export interface AuthUser {
  id: string;
  email: string | null;
}

export function useAuth() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(!supabase); // nothing to restore without Supabase

  useEffect(() => {
    if (!supabase) return;
    const toUser = (session: Session | null): AuthUser | null =>
      session ? { id: session.user.id, email: session.user.email ?? null } : null;

    // Restore a saved session, then follow sign-in, sign-out and token refreshes.
    void supabase.auth.getSession().then(({ data }) => {
      setUser(toUser(data.session));
      setReady(true);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      setUser((current) => {
        const next = toUser(session);
        // Keep the same object on token refreshes so dependent effects don't re-run.
        return current?.id === next?.id ? current : next;
      });
    });
    return () => data.subscription.unsubscribe();
  }, []);

  /** Returns an error message, or null on success. */
  const signIn = useCallback(async (email: string, password: string) => {
    if (!supabase) return NOT_CONFIGURED;
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    return error ? friendly(error) : null;
  }, []);

  const signUp = useCallback(async (email: string, password: string) => {
    if (!supabase) return NOT_CONFIGURED;
    const { data, error } = await supabase.auth.signUp({ email, password });
    if (error) return friendly(error);
    // With email confirmation on, Supabase returns no session until the link is clicked.
    if (!data.session) return "Check your inbox to confirm your email, then sign in.";
    return null;
  }, []);

  const signOut = useCallback(async () => {
    await supabase?.auth.signOut();
  }, []);

  return { user, ready, available: supabase !== null, signIn, signUp, signOut };
}

const NOT_CONFIGURED = "Sign-in is not set up on this site.";

export function friendly(error: Pick<AuthError, "message" | "code" | "status">): string {
  switch (error.code) {
    case "invalid_credentials":
      return "Wrong email or password.";
    case "user_already_exists":
    case "email_exists":
      return "An account with this email already exists. Sign in instead.";
    case "weak_password":
      return "Choose a stronger password (at least 8 characters).";
    case "email_address_invalid":
      return "That email address doesn't look right.";
    case "over_request_rate_limit":
    case "over_email_send_rate_limit":
      return "Too many attempts. Wait a minute and try again.";
  }
  if (error.status === 0 || /fetch/i.test(error.message)) {
    return "Could not reach the sign-in service. Check your connection.";
  }
  return error.message || "Sign-in failed.";
}
