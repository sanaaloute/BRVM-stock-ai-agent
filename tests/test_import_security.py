"""Import security tests: zip-bomb guards, PDF page cap, credit budget gate,
metering, and the per-user daily import cap on /portfolio/import/parse.

The mobile auth runs in mock OTP mode; the extraction LLM is faked.
Run:
    .venv/bin/python -m pytest tests/test_import_security.py
"""
import io
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402
config.DATABASE_URL = ""  # force SQLite regardless of local .env
config.API_SECRET_KEY = "k"

import app.api.chat as chat_mod  # noqa: E402
import app.api.mobile as mobile_mod  # noqa: E402
from app.services import pricing, sgi_import  # noqa: E402
from app.utils import user_db  # noqa: E402

_tmp = Path(tempfile.mkdtemp()) / "import_security.db"
user_db.DB_PATH = _tmp
user_db.reset_engine()
user_db.init_db()

client = TestClient(chat_mod.app)

import pytest  # noqa: E402

JWT_SECRET = "test-jwt-secret-import"


class _FakeLLM:
    """invoke() returns an empty JSON array and reports provider token usage
    to any metering callback passed via config["callbacks"]."""

    @staticmethod
    def _fake_result():
        return type(
            "R",
            (),
            {
                "llm_output": {
                    "token_usage": {"prompt_tokens": 1_000, "completion_tokens": 50},
                    "model_name": "deepseek/deepseek-chat-v3.1",
                },
                "generations": [],
            },
        )()

    def invoke(self, messages, config=None):
        callbacks = (config or {}).get("callbacks") or []
        for cb in callbacks:
            cb.on_llm_end(self._fake_result())
        return type("M", (), {"content": "[]"})()


@pytest.fixture(autouse=True)
def _pin_env(monkeypatch):
    old_db_path = user_db.DB_PATH
    config.JWT_SECRET = JWT_SECRET
    config.AUTH_PROVIDER = "mock"
    config.API_SECRET_KEY = "k"
    config.CREDITS_ENABLED = True
    config.QUOTA_EXEMPT_IDS = set()
    config.SGI_IMPORT_DAILY_LIMIT = 0  # unlimited unless a test overrides
    user_db.DB_PATH = _tmp
    monkeypatch.setattr(sgi_import, "get_llm", lambda **kwargs: _FakeLLM())
    mobile_mod._import_hits.clear()
    try:
        yield
    finally:
        user_db.DB_PATH = old_db_path
        mobile_mod._import_hits.clear()


def _auth(identifier: str) -> dict:
    r = client.post("/mobile/v1/auth/request-code", json={"identifier": identifier})
    assert r.status_code == 200, r.text
    r = client.post("/mobile/v1/auth/verify-code", json={"identifier": identifier, "code": r.json()["dev_code"]})
    assert r.status_code == 200, r.text
    return r.json()


def _headers(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _principal_of(tokens: dict) -> int:
    import uuid as _uuid
    from app.services import auth_service

    user = auth_service.get_app_user_by_id(_uuid.UUID(tokens["user"]["id"]))
    return int(user["principal_id"])


def _csv_upload(tokens: dict):
    content = b"Symbole;Type;Date;Quantite;Prix\nNTLC;achat;15/01/2026;5;1000\n"
    return client.post(
        "/mobile/v1/portfolio/import/parse",
        files={"file": ("releve.csv", io.BytesIO(content), "text/csv")},
        headers=_headers(tokens),
    )


def _zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


# --- Anti zip-bomb guards -------------------------------------------------------

def test_inflated_zip_rejected(monkeypatch):
    monkeypatch.setattr(sgi_import, "MAX_INFLATED_BYTES", 1_024)
    content = _zip_bytes([("document.xml", b"x" * 4_096)])
    with pytest.raises(sgi_import.DocumentError, match="volumineux"):
        sgi_import.extract_document_text("releve.docx", content)


def test_too_many_zip_entries_rejected(monkeypatch):
    monkeypatch.setattr(sgi_import, "MAX_ZIP_ENTRIES", 2)
    content = _zip_bytes([("a.xml", b"a"), ("b.xml", b"b"), ("c.xml", b"c")])
    with pytest.raises(sgi_import.DocumentError, match="complexe"):
        sgi_import.extract_document_text("releve.xlsx", content)


def test_zip_guard_runs_before_format_errors():
    # Not a zip at all: the bad-zip check must fire (not a confusing parse error).
    with pytest.raises(sgi_import.DocumentError, match="valide"):
        sgi_import.extract_document_text("releve.docx", b"not a zip file")


def test_pdf_page_cap(monkeypatch):
    """More pages than MAX_PDF_PAGES → parse stops at the cap and reports
    truncation (instead of looping through thousands of pages)."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
    )

    def _make_pdf(pages: int) -> bytes:
        writer = PdfWriter()
        font = DictionaryObject()
        font[NameObject("/Type")] = NameObject("/Font")
        font[NameObject("/Subtype")] = NameObject("/Type1")
        font[NameObject("/BaseFont")] = NameObject("/Helvetica")
        resources = DictionaryObject()
        resources[NameObject("/Font")] = DictionaryObject()
        resources["/Font"][NameObject("/F1")] = font
        for i in range(pages):
            page = writer.add_blank_page(width=200, height=200)
            page[NameObject("/Resources")] = resources
            stream = DecodedStreamObject()
            stream.set_data(
                f"BT /F1 12 Tf 10 100 Td (page {i} some transaction text) Tj ET".encode()
            )
            page[NameObject("/Contents")] = stream
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()

    monkeypatch.setattr(sgi_import, "MAX_PDF_PAGES", 2)
    text, truncated = sgi_import.extract_document_text("releve.pdf", _make_pdf(5))
    assert truncated is True
    assert "page 0" in text and "page 4" not in text


# --- API: budget gate, metering, daily cap ---------------------------------------

def test_import_blocked_when_credits_empty():
    tokens = _auth("import-empty@example.com")
    principal = _principal_of(tokens)
    user_db.get_credit_state(principal)
    from app.db import engine as db_engine
    from app.db import models
    from sqlalchemy import update

    with db_engine.session_scope() as s:
        s.execute(
            update(models.User)
            .where(models.User.telegram_id == principal)
            .values(credits_balance=0.0)
        )
    r = _csv_upload(tokens)
    assert r.status_code == 402, r.text
    assert "crédits IA" in r.json()["detail"]


def test_import_parse_is_metered():
    tokens = _auth("import-metered@example.com")
    principal = _principal_of(tokens)
    before = user_db.get_credit_state(principal)["balance"]
    r = _csv_upload(tokens)
    assert r.status_code == 200, r.text
    after = user_db.get_credit_state(principal)["balance"]
    # The fake LLM reports 1000 in / 50 out on deepseek per chunk call.
    expected = pricing.credits_for_usage("deepseek/deepseek-chat-v3.1", 1_000, 50)
    assert abs((before - after) - expected) < 1e-4


def test_import_daily_cap():
    config.SGI_IMPORT_DAILY_LIMIT = 1
    tokens = _auth("import-cap@example.com")
    assert _csv_upload(tokens).status_code == 200
    r = _csv_upload(tokens)
    assert r.status_code == 429, r.text


def test_import_parse_rejects_oversized_document():
    tokens = _auth("import-big@example.com")
    big = io.BytesIO(b"x" * (sgi_import.MAX_DOCUMENT_BYTES + 2))
    r = client.post(
        "/mobile/v1/portfolio/import/parse",
        files={"file": ("releve.csv", big, "text/csv")},
        headers=_headers(tokens),
    )
    assert r.status_code == 413, r.text


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {t.__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
