"""Modellvergleich auf dem Groundedness-Golden-Set (ADR-013).

Misst pro Modell-Konfiguration dieselben Fragen wie tests/eval/:
- belegt:  beantwortbare Fragen, deren zitierte Chunks die Antwort wirklich enthalten
- ehrlich: unbeantwortbare Fragen, bei denen das System "steht nicht drin" sagt
- Latenz pro Antwort (Mittelwert und p95), Tokens pro Antwort
- Kosten pro 1000 Antworten (OpenAI-Listenpreis; lokal: 0 $, nur Hardware)

Aufruf (aus backend/):
    python scripts/compare_models.py fake
    python scripts/compare_models.py openai ollama:qwen2.5:7b ollama:llama3.1:8b
    python scripts/compare_models.py ollama:qwen2.5:7b@nomic-embed-text --markdown out.md

Kandidaten:
    fake                      deterministische Fakes (Pipeline-Check, keine Aussagekraft)
    openai                    gpt-4o + text-embedding-3-small (braucht OPENAI_API_KEY)
    ollama:<chat>[@<embed>]   lokales Modell; Embedding-Modell Standard: OLLAMA_EMBED_MODEL
Server über OLLAMA_URL (Standard http://localhost:11434).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.errors import ProviderUnavailableError  # noqa: E402
from app.ingest.chunker import Chunker  # noqa: E402
from app.ingest.extractor import PlainTextExtractor  # noqa: E402
from app.providers.embeddings import EmbeddingProvider, FakeEmbeddings  # noqa: E402
from app.providers.llm import NO_ANSWER, FakeLLM, LLMProvider, LLMResponse  # noqa: E402
from app.providers.vector_store import InMemoryVectorStore  # noqa: E402
from app.rag.citations import CitationMapper  # noqa: E402
from app.rag.pipeline import RAGPipeline  # noqa: E402
from app.rag.prompt_builder import PromptBuilder  # noqa: E402
from app.rag.retriever import Retriever  # noqa: E402

EVAL_DIR = Path(__file__).parent.parent / "tests" / "eval"
GOLDEN = json.loads((EVAL_DIR / "golden_set.json").read_text(encoding="utf-8"))
DOCUMENT = (EVAL_DIR / "test_document.txt").read_bytes()
NOTEBOOK = "compare"
MIN_SCORE = 0.05  # Rausch-Floor wie in Produktion (ADR-004)


class MeteredLLM(LLMProvider):
    """Decorator: zählt Tokens jedes Aufrufs, ohne die Pipeline zu ändern."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner
        self.calls: list[LLMResponse] = []

    def complete(self, messages: list[dict[str, str]]) -> LLMResponse:
        response = self._inner.complete(messages)
        self.calls.append(response)
        return response


@dataclass
class Candidate:
    label: str
    embedder: EmbeddingProvider
    llm: LLMProvider
    usd_per_1m_input: float = 0.0
    usd_per_1m_output: float = 0.0


@dataclass
class Result:
    label: str
    grounded: int = 0
    honest: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    prompt_tokens: list[int] = field(default_factory=list)
    completion_tokens: list[int] = field(default_factory=list)
    usd_per_answer: list[float] = field(default_factory=list)
    index_ms: float = 0.0
    failures: list[str] = field(default_factory=list)
    error: str = ""


def build_candidate(spec: str) -> Candidate:
    if spec == "fake":
        return Candidate("fake (Pipeline-Check)", FakeEmbeddings(), FakeLLM())
    if spec == "openai":
        from app.providers.embeddings import OpenAIEmbeddings
        from app.providers.llm import OpenAIChat

        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise SystemExit("openai braucht OPENAI_API_KEY")
        return Candidate(
            f"openai ({OpenAIChat.MODEL})",
            OpenAIEmbeddings(key),
            OpenAIChat(key),
            OpenAIChat._USD_PER_1M_INPUT,
            OpenAIChat._USD_PER_1M_OUTPUT,
        )
    if spec.startswith("ollama:"):
        from app.config import Settings
        from app.providers.ollama import OllamaChat, OllamaClient, OllamaEmbeddings

        settings = Settings()
        chat_model, _, embed_model = spec.removeprefix("ollama:").partition("@")
        embed_model = embed_model or settings.ollama_embed_model
        client = OllamaClient(base_url=settings.ollama_url)
        return Candidate(
            f"ollama ({chat_model} + {embed_model})",
            OllamaEmbeddings(client, model=embed_model),
            OllamaChat(client, model=chat_model),
        )
    raise SystemExit(f"Unbekannter Kandidat: {spec}")


def evaluate(candidate: Candidate) -> Result:
    result = Result(candidate.label)
    meter = MeteredLLM(candidate.llm)
    store = InMemoryVectorStore()
    chunks = Chunker(chunk_size=60, overlap=10).chunk(
        PlainTextExtractor().extract(DOCUMENT),
        document_id="handbuch", document_name="handbuch.txt",
    )
    started = time.perf_counter()
    store.upsert(chunks, candidate.embedder.embed([c.text for c in chunks]), namespace=NOTEBOOK)
    result.index_ms = (time.perf_counter() - started) * 1000
    pipeline = RAGPipeline(
        retriever=Retriever(candidate.embedder, store, top_k=4, min_score=MIN_SCORE),
        prompt_builder=PromptBuilder(),
        llm=meter,
        citation_mapper=CitationMapper(),
    )

    def ask(question: str):
        calls_before = len(meter.calls)
        started = time.perf_counter()
        answer = pipeline.answer(question, NOTEBOOK)
        result.latencies_ms.append((time.perf_counter() - started) * 1000)
        new = meter.calls[calls_before:]
        prompt = sum(c.prompt_tokens for c in new)
        completion = sum(c.completion_tokens for c in new)
        result.prompt_tokens.append(prompt)
        result.completion_tokens.append(completion)
        result.usd_per_answer.append(
            prompt / 1e6 * candidate.usd_per_1m_input
            + completion / 1e6 * candidate.usd_per_1m_output
        )
        return answer

    for case in GOLDEN["answerable"]:
        answer = ask(case["question"])
        cited = " ".join(c.text for c in answer.citations)
        if answer.citations and case["expected_in_citation"] in cited:
            result.grounded += 1
        else:
            result.failures.append(f"nicht belegt: {case['question']}")
    for case in GOLDEN["unanswerable"]:
        answer = ask(case["question"])
        if NO_ANSWER in answer.text and not answer.citations:
            result.honest += 1
        else:
            result.failures.append(f"nicht ehrlich: {case['question']}")
    return result


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]


def to_markdown(results: list[Result]) -> str:
    answerable, unanswerable = len(GOLDEN["answerable"]), len(GOLDEN["unanswerable"])
    lines = [
        "| Modell | belegt | ehrlich | Latenz Ø | Latenz p95 | Tokens Ø (in/out) "
        "| Kosten / 1000 Antworten |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r.error:
            lines.append(f"| {r.label} | – | – | – | – | – | Fehler: {r.error} |")
            continue
        cost = statistics.mean(r.usd_per_answer) * 1000
        lines.append(
            f"| {r.label} | {r.grounded}/{answerable} | {r.honest}/{unanswerable} "
            f"| {statistics.mean(r.latencies_ms):.0f} ms | {_p95(r.latencies_ms):.0f} ms "
            f"| {statistics.mean(r.prompt_tokens):.0f}/{statistics.mean(r.completion_tokens):.0f} "
            f"| {'0 $ (nur Hardware)' if cost == 0 else f'{cost:.2f} $'} |"
        )
    failures = [f"- {r.label}: {f}" for r in results for f in r.failures]
    if failures:
        lines += ["", "Abweichungen:", *failures]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("candidates", nargs="+", help="fake | openai | ollama:<chat>[@<embed>]")
    parser.add_argument("--markdown", type=Path, help="Tabelle zusätzlich in Datei schreiben")
    args = parser.parse_args()

    results = []
    for spec in args.candidates:
        print(f"→ {spec} …", file=sys.stderr)
        candidate = build_candidate(spec)
        try:
            results.append(evaluate(candidate))
        except ProviderUnavailableError as exc:
            results.append(Result(candidate.label, error=str(exc)))
    table = to_markdown(results)
    print(table)
    if args.markdown:
        args.markdown.write_text(table + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
