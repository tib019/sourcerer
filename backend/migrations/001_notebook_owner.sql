-- ADR-011 · OAuth: Notebooks gehören einem Supabase-Auth-Nutzer.
-- Idempotent — kann gefahrlos mehrfach ausgeführt werden (Supabase SQL-Editor).

alter table public.notebooks
  add column if not exists owner_id uuid
    references auth.users (id) on delete cascade;
-- NULL = besitzerlos (Altbestand / SOURCERER_AUTH=off). Mit Auth an sind diese
-- Notebooks für niemanden sichtbar — kein Datenleck durch die Migration.
-- ON DELETE CASCADE: Account löschen räumt Notebooks → Dokumente → Chunks (DSGVO Art. 17).
-- Pinecone-Namespaces räumt das Backend beim Notebook-Löschen; für Account-Löschung
-- siehe docs/operations.md.

create index if not exists notebooks_owner_created_idx
  on public.notebooks (owner_id, created_at);

-- RLS bleibt aktiv OHNE Policies: Frontend spricht nie direkt mit der DB,
-- das Backend (Service-Role) erzwingt die Owner-Prüfung (owned_notebook-Dependency).
alter table public.notebooks enable row level security;
