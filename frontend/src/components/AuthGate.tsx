"use client";

import type { Session, User } from "@supabase/supabase-js";
import { createContext, useContext, useEffect, useState } from "react";
import * as api from "@/lib/api";
import { authEnabled, configuredProviders, supabase, type OAuthProvider } from "@/lib/supabase";

interface AuthContextValue {
  user: User | null;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  signOut: async () => {},
});

export const useAuth = () => useContext(AuthContext);

/**
 * Login-Schranke (ADR-011). Ohne Supabase-Konfiguration rendert sie die App
 * unverändert (Single-User-Demo). Mit Konfiguration: OAuth-Login → Session →
 * API-Client bekommt das Access-Token, Backend prüft es und trennt die Nutzer.
 */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(!authEnabled);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!supabase) return;
    const client = supabase;

    // OAuth-Fehler kommen als Query-/Hash-Parameter zurück (z. B. Abbruch beim Provider).
    const params = new URLSearchParams(
      window.location.search || window.location.hash.replace(/^#/, "?"),
    );
    const oauthError = params.get("error_description") ?? params.get("error");
    if (oauthError) setNotice(`Anmeldung fehlgeschlagen: ${oauthError}`);

    api.setTokenProvider(async () => {
      // getSession() refresht abgelaufene Tokens automatisch.
      const { data } = await client.auth.getSession();
      return data.session?.access_token ?? null;
    });
    api.setUnauthorizedHandler(() => {
      setNotice("Sitzung abgelaufen — bitte neu anmelden.");
      void client.auth.signOut({ scope: "local" });
    });

    client.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setReady(true);
      cleanAuthParamsFromUrl();
    });
    const { data: subscription } = client.auth.onAuthStateChange((_event, next) => {
      setSession(next);
      if (next) setNotice(null);
    });
    return () => subscription.subscription.unsubscribe();
  }, []);

  if (!authEnabled) {
    return (
      <AuthContext.Provider value={{ user: null, signOut: async () => {} }}>
        {children}
      </AuthContext.Provider>
    );
  }
  if (!ready) {
    return (
      <div className="flex h-screen items-center justify-center text-sm text-slate-500">
        Anmeldung wird geprüft …
      </div>
    );
  }
  if (!session) return <LoginScreen notice={notice} />;

  return (
    <AuthContext.Provider
      value={{
        user: session.user,
        signOut: async () => {
          if (!supabase) return;
          // Global = Refresh-Tokens serverseitig widerrufen. Scheitert das (Netz),
          // behält supabase-js die Session — dann wenigstens lokal abmelden.
          const { error } = await supabase.auth.signOut();
          if (error) await supabase.auth.signOut({ scope: "local" });
        },
      }}
    >
      {/* key: Nutzerwechsel = frischer App-Zustand, keine fremden Notebooks im State */}
      <div key={session.user.id} className="contents">
        {children}
      </div>
    </AuthContext.Provider>
  );
}

function cleanAuthParamsFromUrl() {
  const url = new URL(window.location.href);
  const keys = ["code", "error", "error_code", "error_description", "state"];
  if (!keys.some((k) => url.searchParams.has(k)) && !url.hash) return;
  keys.forEach((k) => url.searchParams.delete(k));
  url.hash = "";
  window.history.replaceState(null, "", url.pathname + url.search);
}

const PROVIDER_LABEL: Record<OAuthProvider, string> = {
  github: "Mit GitHub anmelden",
  google: "Mit Google anmelden",
};

function LoginScreen({ notice }: { notice: string | null }) {
  const [pending, setPending] = useState<OAuthProvider | null>(null);
  const [error, setError] = useState<string | null>(null);

  const signIn = async (provider: OAuthProvider) => {
    if (!supabase) return;
    setPending(provider);
    setError(null);
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider,
      options: { redirectTo: window.location.origin + window.location.pathname },
    });
    // Bei Erfolg navigiert der Browser zum Provider — hier landen nur Fehler.
    if (oauthError) {
      setError(oauthError.message);
      setPending(null);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 text-center">
          <div className="text-4xl">🧙‍♂️</div>
          <h1 className="mt-2 text-2xl font-bold tracking-tight">Sourcerer</h1>
          <p className="mt-1 text-sm text-slate-500">
            Der Sourcerer zaubert nicht — er belegt.
          </p>
        </div>

        {(notice || error) && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800"
          >
            {error ?? notice}
          </div>
        )}

        <div className="flex flex-col gap-3">
          {configuredProviders().map((provider) => (
            <button
              key={provider}
              onClick={() => signIn(provider)}
              disabled={pending !== null}
              data-testid={`login-${provider}`}
              className={
                provider === "github"
                  ? "flex items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  : "flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-60"
              }
            >
              {provider === "github" ? <GitHubIcon /> : <GoogleIcon />}
              {pending === provider ? "Weiterleitung …" : PROVIDER_LABEL[provider]}
            </button>
          ))}
        </div>

        <p className="mt-6 text-center text-xs leading-relaxed text-slate-400">
          Deine Notebooks und Quellen sind privat — nur du siehst sie.
          <br />
          Wir speichern nur deine Nutzer-ID, E-Mail und deinen Anzeigenamen.
        </p>
      </div>
    </main>
  );
}

/** Avatar + Name + Abmelden — rendert nichts, wenn Auth aus ist. */
export function UserMenu() {
  const { user, signOut } = useAuth();
  if (!user) return null;
  const meta = user.user_metadata ?? {};
  const name: string = meta.full_name ?? meta.name ?? meta.user_name ?? user.email ?? "Konto";
  const avatar: string | undefined = meta.avatar_url;

  return (
    <div className="flex items-center gap-2 border-l border-slate-200 pl-3" data-testid="user-menu">
      {avatar ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={avatar}
          alt=""
          referrerPolicy="no-referrer"
          className="h-7 w-7 rounded-full border border-slate-200"
        />
      ) : (
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-indigo-100 text-xs font-semibold text-indigo-700">
          {name.slice(0, 1).toUpperCase()}
        </span>
      )}
      <span className="hidden max-w-32 truncate text-sm text-slate-700 md:inline" title={user.email}>
        {name}
      </span>
      <button
        onClick={() => void signOut()}
        data-testid="logout"
        className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm hover:bg-slate-50"
      >
        Abmelden
      </button>
    </div>
  );
}

function GitHubIcon() {
  return (
    <svg viewBox="0 0 16 16" width="18" height="18" fill="currentColor" aria-hidden>
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 48 48" width="18" height="18" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}
