"""Tests for the AI workflow hardening and new valuation/financials/technical tools."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

import config
from app.utils import user_db


@pytest.fixture
def temp_usage_db(tmp_path, monkeypatch):
    monkeypatch.setattr(user_db, "DB_PATH", tmp_path / "ai_workflow.db")
    monkeypatch.setattr(config, "DATABASE_URL", "")
    user_db.reset_engine()
    user_db.init_db()
    yield
    user_db.reset_engine()


# --- New deterministic tools over local caches -------------------------------
def test_valuation_and_financial_tools_payloads_are_compact_and_valid():
    from app.tools.valuation_tools import (
        get_financial_statements_tool,
        get_stock_valuation_tool,
        get_technical_indicators_tool,
        get_valuation_screen_tool,
    )

    v = json.loads(get_stock_valuation_tool.invoke({"symbol": "SNTS"}))
    assert "error" not in v or v.get("fair_value") is not None
    if v.get("fair_value") is not None:
        assert v["company_name"] and v["valuation_label"] and v["methods"]
        assert len(json.dumps(v, ensure_ascii=False)) < 4000

    bad = json.loads(get_stock_valuation_tool.invoke({"symbol": "XXXXNOT"}))
    assert "error" in bad

    scr = json.loads(get_valuation_screen_tool.invoke({"sort": "upside", "filter": "undervalued", "limit": 5}))
    assert "items" in scr and len(scr["items"]) <= 5
    ups = [r["upside_pct"] for r in scr["items"]]
    assert ups == sorted(ups, reverse=True)

    fs = json.loads(get_financial_statements_tool.invoke({"symbol": "BOAC"}))
    assert "unit" in fs and "MFCFA" in fs["unit"]
    assert "income_statement_key_lines" in fs and fs["income_statement_key_lines"]
    assert len(json.dumps(fs, ensure_ascii=False)) < 3900

    ti = json.loads(get_technical_indicators_tool.invoke({"symbol": "SNTS"}))
    assert "gauges" in ti and len(ti.get("oscillators") or []) == 12
    assert len(json.dumps(ti, ensure_ascii=False)) < 4000


# --- Markdown redaction for mobile chat ---------------------------------------
def test_redact_keep_markdown_preserves_tables_and_bold():
    from app.utils.redact import redact_for_chat

    raw = (
        "**Analyse SNTS**\n"
        "Données via get_stock_valuation disponibles.\n"
        "| Indicateur | Valeur |\n| --- | --- |\n| PER | 9,65x |\n"
        "Graphique sauvegardé dans /tmp/chart_123.png\n"
        "I used the get_stock_advice tool."
    )
    md = redact_for_chat(raw, keep_markdown=True)
    assert "**Analyse SNTS**" in md
    assert "| PER | 9,65x |" in md
    assert "get_stock_valuation" not in md and "get_stock_advice" not in md
    assert "/tmp/" not in md and "plot_company_chart" not in md

    plain = redact_for_chat("**Titre**\n| A | B |\n|---|---|\n| 1 | 2 |")
    assert "**" not in plain and "|" not in plain and "A · B" in plain


# --- Multi-worker merging & sequential state preservation ---------------------
def test_parallel_multi_worker_combines_both_replies_in_single_message():
    from app.agents.graph import _build_multi_worker_node, _condense_to_user_final_pairs

    def fake_a(state, config=None):
        return {"messages": list(state["messages"]) + [AIMessage(content="**Cours** : NTLC à 53 000 F CFA.")], "last_worker": "analytics"}

    def fake_b(state, config=None):
        return {"messages": list(state["messages"]) + [AIMessage(content="**Actualités** : dividende confirmé.")], "last_worker": "news"}

    node = _build_multi_worker_node({"analytics": fake_a, "news": fake_b}, model="m")
    state = {
        "messages": [HumanMessage(content="cours NTLC et dividendes")],
        "multi_workers": ["analytics", "news"],
        "multi_parallel": True,
    }
    out = node(state, None)
    assert out["last_worker"] == "multi"
    # Exactly ONE new AIMessage holding both answers
    new_ai = [m for m in out["messages"][1:] if isinstance(m, AIMessage)]
    assert len(new_ai) == 1
    assert "Cours" in new_ai[0].content and "Actualités" in new_ai[0].content
    pairs = _condense_to_user_final_pairs(out["messages"])
    assert len(pairs) == 2 and "Actualités" in pairs[-1].content


def test_sequential_multi_worker_preserves_identity_and_entities():
    from app.agents.graph import _build_multi_worker_node

    seen_by_second = {}

    def first(state, config=None):
        # Mimics real worker nodes returning only messages/next/last_worker
        return {"messages": list(state["messages"]) + [AIMessage(content="raw ok")], "next": "FINISH", "last_worker": "scraper"}

    def second(state, config=None):
        seen_by_second["structured_data"] = state.get("structured_data")
        seen_by_second["telegram_user_id"] = state.get("telegram_user_id")
        return {"messages": list(state["messages"]) + [AIMessage(content="chart ready")], "next": "FINISH", "last_worker": "charts"}

    node = _build_multi_worker_node({"scraper": first, "charts": second}, model="m")
    state = {
        "messages": [HumanMessage(content="trace NTLC")],
        "multi_workers": ["scraper", "charts"],
        "multi_parallel": False,
        "structured_data": {"entities": {"symbol": "NTLC"}},
        "telegram_user_id": 777,
    }
    node(state, None)
    assert seen_by_second["structured_data"] == {"entities": {"symbol": "NTLC"}}
    assert seen_by_second["telegram_user_id"] == 777


def test_general_node_passes_run_config_for_metering():
    from app.agents import general_agent as ga

    captured = {}

    class _Llm:
        def invoke(self, msgs, config=None):
            captured["config"] = config
            return AIMessage(content="Bonjour, que souhaitez-vous savoir sur la BRVM ?")

    orig = ga.get_agent_llm
    ga.get_agent_llm = lambda *a, **k: _Llm()
    try:
        node = ga.create_general_node("m")
        node({"messages": [HumanMessage(content="bonjour")]}, config={"configurable": {"thread_id": "t1"}})
    finally:
        ga.get_agent_llm = orig
    assert captured["config"] == {"configurable": {"thread_id": "t1"}}


# --- Streaming cancel / refund / metering -------------------------------------
def test_stream_refunds_quota_and_skips_metering_on_empty_reply(temp_usage_db, monkeypatch):
    import app.api.chat as chat_mod

    monkeypatch.setattr(config, "DAILY_FREE_QUOTA", 10)
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MINUTE", 0)
    monkeypatch.setattr(config, "CREDITS_ENABLED", False)

    def fake_stream(*a, **k):
        yield {"type": "status", "node": "nlu", "label": "..."}
        yield {"type": "final", "result": {"messages": [], "_fresh_reply": None, "_usage": None}}

    monkeypatch.setattr(chat_mod, "run_agent_stream", fake_stream)
    metered = []
    monkeypatch.setattr(chat_mod, "_meter_run", lambda *a, **k: metered.append(1))

    emitted = []
    chat_mod._chat_stream_impl(chat_mod.ChatRequest(query="q", thread_id="thr-q1", user_id="stream-refund-user"), emitted.append)
    assert any(e.get("type") == "error" for e in emitted), emitted
    assert not any(e.get("type") == "final" for e in emitted)
    assert user_db.get_daily_usage("stream-refund-user") == 0
    assert metered == []


def test_stream_cancel_event_stops_early_and_releases_semaphore(temp_usage_db, monkeypatch):
    import app.api.chat as chat_mod

    monkeypatch.setattr(config, "DAILY_FREE_QUOTA", 10)
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MINUTE", 0)
    monkeypatch.setattr(config, "CREDITS_ENABLED", False)

    cancel = threading.Event()
    produced = {"n": 0}

    def fake_stream(*a, **k):
        for i in range(50):
            produced["n"] += 1
            if i == 2:
                cancel.set()
            yield {"type": "token", "delta": "x", "node": "analytics"}

    monkeypatch.setattr(chat_mod, "run_agent_stream", fake_stream)
    sem_before = chat_mod._agent_semaphore._value
    emitted = []
    chat_mod._chat_stream_impl(
        chat_mod.ChatRequest(query="q", thread_id="thr-c", user_id="stream-cancel-user"),
        emitted.append,
        cancel_event=cancel,
    )
    assert produced["n"] <= 4
    assert chat_mod._agent_semaphore._value == sem_before
    assert user_db.get_daily_usage("stream-cancel-user") == 0  # refunded unfinished run


def test_mobile_chat_uses_markdown_redaction():
    import app.api.chat as chat_mod

    resp = chat_mod._build_response_from_result(
        {"_fresh_reply": "**Cours** de SNTS :\n| Période | Cours |\n|---|---|\n| 1M | 3 995 |", "structured_data": {"intent": "price_query"}},
        keep_markdown=True,
    )
    assert "**Cours**" in resp.reply and "| 1M | 3 995 |" in resp.reply
    assert chat_mod.SOURCE_FOOTER.strip() in resp.reply
