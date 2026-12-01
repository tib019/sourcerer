"""Notebook-/Dokument-Metadaten — Repository-Interface + In-Memory-Implementierung.

Schema siehe docs/er-diagram.md. Die Supabase-Implementierung ist dieselbe
Schnittstelle (NOTES.md §6) — für den Demo-Scope reicht In-Memory.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain import Chunk, DocumentMeta, Notebook, new_id
from app.errors import DocumentNotFoundError, NotebookNotFoundError


class NotebookRepository(ABC):
    @abstractmethod
    def create_notebook(self, name: str, owner_id: str | None = None) -> Notebook: ...

    @abstractmethod
    def get_notebook(self, notebook_id: str) -> Notebook: ...

    @abstractmethod
    def list_notebooks(self, owner_id: str | None = None) -> list[Notebook]:
        """Notebooks GENAU dieses Owners (None = nur besitzerlose, Auth-aus-Modus)."""

    @abstractmethod
    def delete_notebook(self, notebook_id: str) -> None:
        """Entfernt Notebook inkl. Dokumenten und Chunks (Metadaten-Seite)."""

    @abstractmethod
    def add_document(self, document: DocumentMeta) -> None: ...

    @abstractmethod
    def add_chunks(self, chunks: list[Chunk]) -> None:
        """Persistiert Chunk-Texte (ER-Diagramm D5) — Zitat-Quelle überlebt Neustarts."""

    @abstractmethod
    def delete_document(self, notebook_id: str, document_id: str) -> None:
        """Entfernt EIN Dokument (+ Chunks) — wirft DocumentNotFoundError, wenn es
        nicht existiert oder zu einem anderen Notebook gehört."""

    @abstractmethod
    def reset_notebook(self, notebook_id: str) -> None:
        """Entfernt alle Dokumente + Chunks des Notebooks, behält das Notebook."""

    @abstractmethod
    def list_documents(self, notebook_id: str) -> list[DocumentMeta]: ...

    @abstractmethod
    def list_chunks(self, notebook_id: str) -> list[Chunk]:
        """Alle Chunks eines Notebooks (Dokument-Reihenfolge, dann chunk_index)."""


class InMemoryNotebookRepository(NotebookRepository):
    def __init__(self) -> None:
        self._notebooks: dict[str, Notebook] = {}
        self._documents: dict[str, list[DocumentMeta]] = {}
        self._chunks: dict[str, list[Chunk]] = {}

    def create_notebook(self, name: str, owner_id: str | None = None) -> Notebook:
        notebook = Notebook(id=new_id(), name=name, owner_id=owner_id)
        self._notebooks[notebook.id] = notebook
        self._documents[notebook.id] = []
        return notebook

    def get_notebook(self, notebook_id: str) -> Notebook:
        notebook = self._notebooks.get(notebook_id)
        if notebook is None:
            raise NotebookNotFoundError(f"Notebook '{notebook_id}' existiert nicht.")
        return notebook

    def list_notebooks(self, owner_id: str | None = None) -> list[Notebook]:
        return [n for n in self._notebooks.values() if n.owner_id == owner_id]

    def delete_notebook(self, notebook_id: str) -> None:
        self.get_notebook(notebook_id)
        document_ids = {d.id for d in self._documents.get(notebook_id, [])}
        self._notebooks.pop(notebook_id)
        self._documents.pop(notebook_id, None)
        for doc_id in document_ids:
            self._chunks.pop(doc_id, None)

    def add_document(self, document: DocumentMeta) -> None:
        self.get_notebook(document.notebook_id)
        self._documents[document.notebook_id].append(document)

    def add_chunks(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            self._chunks.setdefault(chunk.document_id, []).append(chunk)

    def delete_document(self, notebook_id: str, document_id: str) -> None:
        documents = self._documents.get(notebook_id)
        if documents is None:
            raise NotebookNotFoundError(f"Notebook '{notebook_id}' existiert nicht.")
        if not any(d.id == document_id for d in documents):
            raise DocumentNotFoundError(
                f"Dokument '{document_id}' existiert nicht in diesem Notebook."
            )
        documents[:] = [d for d in documents if d.id != document_id]
        self._chunks.pop(document_id, None)

    def reset_notebook(self, notebook_id: str) -> None:
        self.get_notebook(notebook_id)
        for document in self._documents.get(notebook_id, []):
            self._chunks.pop(document.id, None)
        self._documents[notebook_id] = []

    def list_documents(self, notebook_id: str) -> list[DocumentMeta]:
        self.get_notebook(notebook_id)
        return list(self._documents[notebook_id])

    def list_chunks(self, notebook_id: str) -> list[Chunk]:
        return [
            chunk
            for document in self.list_documents(notebook_id)
            for chunk in sorted(
                self._chunks.get(document.id, []), key=lambda c: c.chunk_index
            )
        ]
