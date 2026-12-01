import { createClient, type SupabaseClient } from "@supabase/supabase-js";

/**
 * Supabase-Client NUR für Auth (OAuth-Flow + Session) — Daten laufen weiterhin
 * ausschließlich über die FastAPI (ADR-011). Ohne Env-Werte ist Auth aus und die
 * App verhält sich wie die Single-User-Demo (offline, E2E, Quickstart).
 */
const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const publishableKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

export const supabase: SupabaseClient | null =
  url && publishableKey
    ? createClient(url, publishableKey, {
        auth: {
          flowType: "pkce", // Code-Flow mit PKCE: kein Token im URL-Fragment
          detectSessionInUrl: true,
          persistSession: true,
          autoRefreshToken: true,
        },
      })
    : null;

export const authEnabled = supabase !== null;

export type OAuthProvider = "github" | "google";

const KNOWN: OAuthProvider[] = ["github", "google"];

/** Welche Login-Buttons erscheinen — muss zu den in Supabase aktivierten Providern passen. */
export function configuredProviders(
  raw: string | undefined = process.env.NEXT_PUBLIC_AUTH_PROVIDERS,
): OAuthProvider[] {
  if (!raw?.trim()) return KNOWN;
  const wanted = raw
    .split(",")
    .map((p) => p.trim().toLowerCase())
    .filter((p): p is OAuthProvider => (KNOWN as string[]).includes(p));
  return wanted.length ? Array.from(new Set(wanted)) : KNOWN;
}
