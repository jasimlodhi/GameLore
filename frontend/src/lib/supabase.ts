// The Supabase browser client, used only for signing in (the chats themselves go through our
// own API). It keeps the session in localStorage and refreshes the access token before it
// expires (tokens last an hour).
//
// VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY are public by design: the key only lets a
// browser talk to Supabase Auth, and Row Level Security protects the data. When they are not
// set, sign-in is simply unavailable and everyone is a guest.

import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const key = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

export const supabase: SupabaseClient | null =
  url && key ? createClient(url.replace(/\/rest\/v1\/?$/, ""), key) : null;

/** The current access token (refreshed if needed), or null for a guest. */
export async function accessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

/** Authorization header for our API, empty for guests. */
export async function authHeaders(): Promise<Record<string, string>> {
  const token = await accessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}
