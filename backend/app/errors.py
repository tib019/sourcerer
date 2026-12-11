"""Domain-Fehler — main.py mappt sie auf HTTP-Statuscodes."""


class SourcererError(Exception):
    """Basisklasse aller Domain-Fehler."""


class UnsupportedFileTypeError(SourcererError):
    """Dateityp nicht in der Whitelist (PDF, Plaintext)."""


class FileTooLargeError(SourcererError):
    """Upload überschreitet das Größenlimit."""


class EmptyDocumentError(SourcererError):
    """Dokument enthält keinen extrahierbaren Text (z. B. Scan-PDF)."""


class NotebookNotFoundError(SourcererError):
    """Unbekannte Notebook-ID."""


class GenerationError(SourcererError):
    """LLM lieferte kein verwertbares strukturiertes Ergebnis (Studio-Generatoren)."""


class UrlNotAllowedError(SourcererError):
    """URL abgelehnt: Schema nicht http/https oder Ziel im privaten/internen Netz (SSRF)."""


class UrlFetchFailedError(SourcererError):
    """URL-Abruf gescheitert: HTTP-Fehler, falscher Content-Type oder zu groß."""


class DocumentNotFoundError(SourcererError):
    """Unbekannte Dokument-ID (oder Dokument gehört zu einem anderen Notebook)."""


class ProviderUnavailableError(SourcererError):
    """Modell-Server (z. B. selbst gehostetes Ollama) nicht erreichbar oder Antwort unbrauchbar."""


class AuthenticationError(SourcererError):
    """Kein, abgelaufenes oder ungültiges Zugangstoken (→ 401)."""
