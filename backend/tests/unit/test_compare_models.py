"""Smoke-Test für scripts/compare_models.py — mit Fakes, damit das Skript nicht verrottet."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "scripts"))

import compare_models  # noqa: E402


def test_fake_candidate_passes_the_golden_set():
    result = compare_models.evaluate(compare_models.build_candidate("fake"))
    assert result.grounded == len(compare_models.GOLDEN["answerable"])
    assert result.honest == len(compare_models.GOLDEN["unanswerable"])
    assert len(result.latencies_ms) == result.grounded + result.honest


def test_markdown_table_reports_errors_per_candidate():
    ok = compare_models.evaluate(compare_models.build_candidate("fake"))
    broken = compare_models.Result("ollama (x + y)", error="nicht erreichbar")
    table = compare_models.to_markdown([ok, broken])
    assert "| fake (Pipeline-Check) | 8/8 | 2/2 |" in table
    assert "Fehler: nicht erreichbar" in table
