"""SupabaseNotebookRepository — dieselbe Schnittstelle, Postgres statt RAM.

Schema siehe docs/er-diagram.md (Tabellen: notebooks, documents, chunks;
FKs mit ON DELETE CASCADE — delete_notebook räumt die Metadaten-Seite komplett).
Die Vektor-Seite (Pinecone-Namespace) räumt der API-Layer über VectorStore.

Der Client wird injiziert (DI wie überall) — Unit-Tests mocken ihn, ohne Netz.
"""

from __future__ import annotations

from typing import Any, Protocol

from app.domain import Chunk, DocumentMeta, Notebook, new_id
from app.errors import DocumentNotFoundError, NotebookNotFoundError
from app.repository import NotebookRepository


def _to_notebook(row: dict[str, Any]) -> Notebook:
    return Notebook(id=row["id"], name=row["name"], owner_id=row.get("owner_id"))


class SupabaseLike(Protocol):
    """Der schmale Ausschnitt des supabase-py-Clients, den wir benutzen."""

    def table(self, name: str) -> Any: ...


def create_supabase_client(url: str, key: str) -> SupabaseLike:
    from supabase import create_client

    return create_client(url, key)


class SupabaseNotebookRepository(NotebookRepository):
    def __init__(self, client: SupabaseLike) -> None:
        self._client = client

    def create_notebook(self, name: str, owner_id: str | None = None) -> Notebook:
        notebook = Notebook(id=new_id(), name=name, owner_id=owner_id)
        self._client.table("notebooks").insert(
            {"id": notebook.id, "name": notebook.name, "owner_id": owner_id}
        ).execute()
        return notebook

    def get_notebook(self, notebook_id: str) -> Notebook:
        response = (
            self._client.table("notebooks")
            .select("id, name, owner_id")
            .eq("id", notebook_id)
            .execute()
        )
        if not response.data:
            raise NotebookNotFoundError(f"Notebook '{notebook_id}' existiert nicht.")
        return _to_notebook(response.data[0])

    def list_notebooks(self, owner_id: str | None = None) -> list[Notebook]:
        query = self._client.table("notebooks").select("id, name, owner_id")
        # Owner-Filter IN der Query (nicht in Python): fremde Zeilen verlassen die DB nie.
        query = query.eq("owner_id", owner_id) if owner_id else query.is_("owner_id", "null")
        response = query.order("created_at").execute()
        return [_to_notebook(row) for row in response.data]

    def delete_notebook(self, notebook_id: str) -> None:
        self.get_notebook(notebook_id)
        # FKs mit ON DELETE CASCADE entfernen documents + chunks mit.
        self._client.table("notebooks").delete().eq("id", notebook_id).execute()

    def add_document(self, document: DocumentMeta) -> None:
        self.get_notebook(document.notebook_id)
        self._client.table("documents").insert(
            {
                "id": document.id,
                "notebook_id": document.notebook_id,
                "name": document.name,
                "media_type": document.media_type,
                "page_count": document.page_count,
                "chunk_count": document.chunk_count,
                # storage_path traegt die Herkunfts-URL (ER-Diagramm D5) — keine Migration noetig
                "storage_path": document.source_url,
            }
        ).execute()

    def add_chunks(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        self._client.table("chunks").insert(
            [
                {
                    "id": chunk.id,
                    "document_id": chunk.document_id,
                    "chunk_index": chunk.chunk_index,
                    "page": chunk.page,
                    "text": chunk.text,
                }
                for chunk in chunks
            ]
        ).execute()

    def delete_document(self, notebook_id: str, document_id: str) -> None:
        response = (
            self._client.table("documents")
            .select("id")
            .eq("id", document_id)
            .eq("notebook_id", notebook_id)
            .execute()
        )
        if not response.data:
            raise DocumentNotFoundError(
                f"Dokument '{document_id}' existiert nicht in diesem Notebook."
            )
        # FK ON DELETE CASCADE räumt die chunks-Zeilen mit.
        self._client.table("documents").delete().eq("id", document_id).execute()

    def reset_notebook(self, notebook_id: str) -> None:
        self.get_notebook(notebook_id)
        self._client.table("documents").delete().eq("notebook_id", notebook_id).execute()

    def list_chunks(self, notebook_id: str) -> list[Chunk]:
        # Join über documents: nur Chunks dieses Notebooks, inkl. Dokumentname.
        response = (
            self._client.table("chunks")
            .select("id, document_id, chunk_index, page, text, documents!inner(notebook_id, name)")
            .eq("documents.notebook_id", notebook_id)
            .order("document_id")
            .order("chunk_index")
            .execute()
        )
        return [
            Chunk(
                id=row["id"],
                document_id=row["document_id"],
                document_name=row["documents"]["name"],
                chunk_index=row["chunk_index"],
                page=row["page"],
                text=row["text"],
            )
            for row in response.data
        ]

    def list_documents(self, notebook_id: str) -> list[DocumentMeta]:
        self.get_notebook(notebook_id)
        response = (
            self._client.table("documents")
            .select("id, notebook_id, name, media_type, page_count, chunk_count, storage_path")
            .eq("notebook_id", notebook_id)
            .order("created_at")
            .execute()
        )
        return [
            DocumentMeta(
                id=row["id"],
                notebook_id=row["notebook_id"],
                name=row["name"],
                media_type=row["media_type"],
                page_count=row["page_count"],
                chunk_count=row["chunk_count"],
                source_url=row.get("storage_path"),
            )
            for row in response.data
        ]
