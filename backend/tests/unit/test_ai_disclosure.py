"""Kennzeichnung KI-erzeugter Ausgaben nach Art. 50 KI-VO.

Geprüft wird, dass jede erzeugende Route ihre Ausgabe als KI-erzeugt ausweist —
maschinenlesbar, wie Art. 50 Abs. 2 es verlangt, und mit dem fertigen
Offenlegungssatz für die Anzeige (Abs. 1).
"""

import pytest
from fastapi.testclient import TestClient

from app.compliance import DISCLOSURE_DE, LEGAL_BASIS, disclosure
from app.config import Settings
from app.main import create_app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app(Settings(providers="fake")))


@pytest.fixture()
def notebook_id(client: TestClient) -> str:
    response = client.post("/notebooks", json={"name": "Kennzeichnungs-Notebook"})
    assert response.status_code == 201
    return response.json()["id"]


@pytest.fixture()
def befuelltes_notebook(client: TestClient, notebook_id: str) -> str:
    text = (
        "Der Sourcerer belegt jede Antwort mit einer Quelle. "
        "Die Hauptstadt von Frankreich ist Paris. "
        "Der Chunker arbeitet mit einem Overlap von fünfzehn Prozent. "
        "Die Retrieval-Schwelle liegt am Rausch-Floor."
    )
    upload = client.post(
        f"/notebooks/{notebook_id}/documents/text",
        json={"name": "fakten.txt", "text": text},
    )
    assert upload.status_code == 201
    return notebook_id


class TestKennzeichnungsModell:
    def test_weist_die_ausgabe_als_ki_erzeugt_aus(self):
        block = disclosure("chat_answer")
        assert block.ai_generated is True
        assert block.purpose == "chat_answer"

    def test_nennt_die_rechtsgrundlage(self):
        assert "2024/1689" in disclosure("report").legal_basis
        assert disclosure("report").legal_basis == LEGAL_BASIS

    def test_zeitstempel_traegt_eine_zeitzone(self):
        from datetime import datetime

        zeit = datetime.fromisoformat(disclosure("quiz").generated_at)
        assert zeit.tzinfo is not None

    def test_enthaelt_den_offenlegungssatz(self):
        assert disclosure("report").disclosure_de == DISCLOSURE_DE

    def test_nennt_die_einschlaegigen_absaetze(self):
        assert disclosure("report").applicable_paragraphs == ["50(1)", "50(2)"]


class TestChatAntwort:
    def test_chat_antwort_ist_gekennzeichnet(self, client: TestClient, befuelltes_notebook: str):
        antwort = client.post(
            f"/notebooks/{befuelltes_notebook}/chat",
            json={"question": "Was ist die Hauptstadt von Frankreich?"},
        )

        assert antwort.status_code == 200
        block = antwort.json()["ai_disclosure"]
        assert block["ai_generated"] is True
        assert block["purpose"] == "chat_answer"
        assert block["disclosure_de"]


class TestStudioAusgaben:
    @pytest.mark.parametrize(
        ("pfad", "zweck"),
        [
            ("report", "report"),
            ("flashcards", "flashcards"),
            ("quiz", "quiz"),
            ("mindmap", "mindmap"),
        ],
    )
    def test_erzeugte_studio_inhalte_sind_gekennzeichnet(
        self, client: TestClient, befuelltes_notebook: str, pfad: str, zweck: str
    ):
        antwort = client.post(f"/notebooks/{befuelltes_notebook}/{pfad}")

        assert antwort.status_code == 200, antwort.text
        block = antwort.json()["ai_disclosure"]
        assert block["ai_generated"] is True
        assert block["purpose"] == zweck

    def test_audio_overview_ist_gekennzeichnet(
        self, client: TestClient, befuelltes_notebook: str
    ):
        # Synthetische Sprache ist der von Art. 50 Abs. 2 ausdruecklich
        # genannte Fall der Kennzeichnungspflicht.
        antwort = client.post(f"/notebooks/{befuelltes_notebook}/audio-overview")

        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["ai_disclosure"]["purpose"] == "audio_overview"
