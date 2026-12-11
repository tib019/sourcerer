# ADR-013: Selbst gehostete Modelle über Ollama

**Status:** akzeptiert (Provider umgesetzt; persistenter lokaler Vektor-Store offen)

## Kontext
Bisher laufen Embeddings und Antworten über OpenAI. Für viele Einsätze ist das
der falsche Default: Vertrauliche Dokumente sollen die eigene Infrastruktur nicht
verlassen, und ein einzelner Anbieter soll nicht über Verfügbarkeit, Preis und
Modellwahl entscheiden. ADR-006 hat dafür die Interfaces geschaffen — bisher gab
es aber keine zweite echte Implementierung, die das beweist.

## Entscheidung
Ein dritter Provider-Modus `SOURCERER_PROVIDERS=ollama`:

- `OllamaEmbeddings` (`POST /api/embed`, Batch) und `OllamaChat`
  (`POST /api/chat`, `stream: false`, Temperatur 0.1) in
  [`app/providers/ollama.py`](../../backend/app/providers/ollama.py).
- Native Ollama-REST-API über `httpx` (schon Abhängigkeit) statt eines
  weiteren SDKs. Der HTTP-Client ist injizierbar; die Tests laufen gegen
  `httpx.MockTransport`, ohne laufendes Ollama.
- Defaults: `qwen2.5:7b` (Chat, gut mehrsprachig) und `bge-m3` (mehrsprachige
  Embeddings), überschreibbar per `OLLAMA_CHAT_MODEL` / `OLLAMA_EMBED_MODEL`,
  Server per `OLLAMA_URL`.
- Die Embedding-Dimension wird vom Modell gelernt, nicht konfiguriert. Ein
  Dimensionswechsel im Betrieb ist ein lauter Fehler (Index wäre inkonsistent).
- Nicht erreichbares Ollama, unbekanntes Modell oder kaputte Antwort →
  `ProviderUnavailableError` → **HTTP 503** mit Ollamas Fehlermeldung, nie ein
  stiller 500. Der App-Start fragt kein Modell an (Healthcheck bleibt grün).
- Prompt, Zitat-Prüfung und Injection-Schutz sind unverändert — derselbe
  `PromptBuilder` für jedes Modell.
- **Modellvergleich:** [`scripts/compare_models.py`](../../backend/scripts/compare_models.py)
  misst beliebige Kandidaten (`fake`, `openai`, `ollama:<chat>[@<embed>]`) auf
  dem Groundedness-Golden-Set: belegt, ehrlich, Latenz Ø/p95, Tokens, Kosten pro
  1000 Antworten. Zusätzlich Pass/Fail-Eval per `SOURCERER_EVAL_OLLAMA=1`.

## Alternativen
- **OpenAI-kompatibler Endpunkt (`/v1`) mit dem OpenAI-SDK:** null neuer Code,
  aber die Konfiguration verschleiert, dass ein anderes System antwortet, und
  Ollama-Fehler (z. B. „model not found") kämen als generische SDK-Fehler an.
- **LiteLLM als Abstraktion:** widerspricht ADR-003; unsere Interfaces leisten
  das schon.
- **vLLM statt Ollama:** besser für hohen Durchsatz auf GPUs. Ollama ist für
  Einstieg, Entwicklerrechner und kleine Server einfacher. vLLM spricht die
  OpenAI-API — dafür wäre ein `OpenAIChat` mit konfigurierbarer `base_url` der
  nächste Schritt, keine neue Architektur.

## Konsequenzen
- Komplett selbst gehosteter Betrieb möglich: kein Request verlässt die eigene
  Infrastruktur, keine Cloud-Keys nötig.
- Vektoren und Metadaten liegen im ollama-Modus bewusst **in-memory** — Neustart
  = Daten weg. Für Produktion fehlt ein `PgVectorStore` (pgvector in der
  eigenen Postgres, ADR-002 nennt ihn als Alternative). Das ist eine neue Klasse
  hinter `VectorStore`, kein Umbau.
- Audio-Überblick nutzt im ollama-Modus den Platzhalter-TTS (Sinuston); ein
  lokales TTS-Modell wäre ein weiterer `TTSProvider`.
- Latenz hängt an der Hardware: erster Aufruf lädt das Modell (Timeout 120 s).
  Die Modellwahl wird mit `compare_models.py` belegt, nicht geraten.
