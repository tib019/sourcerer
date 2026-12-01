# ADR-011: OAuth-Login über Supabase Auth, Mandantentrennung im Backend

**Status:** akzeptiert (löst „Kein Multi-User/Auth" aus CONTEXT.md §2 ab)

## Kontext
Bis jetzt war Sourcerer eine Single-User-Demo: Jeder Besucher sah alle Notebooks,
und jeder konnte auf Kosten des Betreibers OpenAI-Calls auslösen. Für ein echtes
Tool braucht es (1) Login ohne eigenes Passwort-Handling, (2) strikt private
Notebooks pro Nutzer, (3) keine Brüche im Offline-/CI-Modus.

## Entscheidung
1. **OAuth über Supabase Auth** (GitHub + Google, Authorization-Code-Flow mit
   **PKCE**). Supabase ist schon im Stack (Postgres, EU-Region); kein neuer Anbieter,
   kein eigenes Passwort- oder Session-Management.
2. **Das Frontend macht nur den Login.** `@supabase/supabase-js` führt den OAuth-Flow
   aus, hält die Session und refresht das Access-Token. Alle Daten laufen weiterhin
   **ausschließlich über die FastAPI** (ADR-001) mit `Authorization: Bearer <JWT>`.
3. **Das Backend prüft das JWT selbst**, statt dem Frontend zu vertrauen
   (`SupabaseJwtVerifier` hinter dem `TokenVerifier`-ABC, Komposition in `main.py`):
   Signatur, `exp`, `aud = authenticated`, `iss = <SUPABASE_URL>/auth/v1`, `sub`
   Pflicht, `role` darf nicht `service_role`/`anon` sein.
   - Standard: **asymmetrische Keys (ES256/RS256) über JWKS** des Projekts (gecacht),
     **kein Secret im Backend**.
   - Fallback für Legacy-Projekte: HS256 mit `SUPABASE_JWT_SECRET`.
   - Algorithmen sind pro Modus fest gepinnt → keine `alg=none`- oder
     HS/RS-Confusion-Angriffe (je Fall ein Test).
4. **Ownership:** `notebooks.owner_id` (FK auf `auth.users`, `ON DELETE CASCADE`).
   Die FastAPI-Dependency `owned_notebook` hängt an **jedem** Notebook-Endpoint.
   Fremde Notebooks ergeben **404, nicht 403**, damit niemand per Statuscode
   herausfinden kann, ob eine ID existiert. `list_notebooks` filtert **in der Query**.
5. **`SOURCERER_AUTH=off` bleibt der Default.** Quickstart, Fake-Provider-Modus und
   E2E laufen unverändert ohne Konto. Im Frontend schaltet sich Auth nur ein, wenn
   `NEXT_PUBLIC_SUPABASE_URL` und `NEXT_PUBLIC_SUPABASE_ANON_KEY` gesetzt sind.

## Alternativen
- **NextAuth/Auth.js im Frontend:** Das Backend müsste trotzdem Tokens prüfen, und es
  käme eine zweite Session-Welt neben Supabase hinzu. Mehr Teile, kein Gewinn.
- **Eigenes OAuth im FastAPI-Backend** (Authlib, eigene Sessions/Cookies):
  Token-Speicherung, Refresh, CSRF und Provider-Pflege lägen alle bei uns. Viel
  Sicherheitsfläche für ein gelöstes Problem.
- **Auth0/Clerk:** Das wäre ein weiterer Anbieter mit eigener Datenhaltung, obwohl
  Supabase Auth schon in der EU-Region läuft. Siehe CONTEXT.md, „kein Plattform-Zoo“.
- **RLS-Policies + direkter DB-Zugriff aus dem Frontend:** Das würde ADR-001
  aufbrechen, und Vektor-Store sowie LLM-Calls brauchen das Backend ohnehin.

## Konsequenzen
- **Plus:** Private Notebooks, keine anonymen OpenAI-Kosten mehr, Account-Löschung
  räumt die Metadaten per CASCADE (DSGVO Art. 17). Das Backend bleibt zustandslos
  (keine Sessions), und der Auth-Kern ist offline testbar: Die Tests signieren eigene
  Tokens (HS256 und ES256 über einen Fake-JWKS).
- **Minus:** Vor der Live-Demo müssen GitHub/Google-OAuth-Apps und Redirect-URLs in
  Supabase gepflegt werden ([operations.md](../operations.md#oauth-supabase-auth)).
  Besitzerlose Alt-Notebooks sind mit Auth an unsichtbar (gewollt: kein Leak).
- **Offen:** Bei Account-Löschung bleiben die Pinecone-Namespaces zurück, nur die
  Metadaten werden gelöscht. Produktions-Fix: Supabase-Auth-Hook/Webhook →
  `DELETE /notebooks/{id}` je Notebook.
