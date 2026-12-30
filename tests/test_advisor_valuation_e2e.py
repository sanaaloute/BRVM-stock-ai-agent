"""End-to-end graph tests (offline LLM script) for valuation routing, real
valuation tool invocation inside the advisor ReAct worker, multi-worker reply
combining, and mobile markdown sanitization. Tool data is 100% real local cache."""
from __future__ import annotations

import json

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

import config
config.DATABASE_URL = ""

from app.services import valuation as valuation_svc


class _ValuationGraphFake(GenericFakeChatModel):
    def __init__(self, **kwargs):
        kwargs.setdefault("messages", iter([AIMessage(content="unused")]))
        super().__init__(**kwargs)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        blob = " ".join(str(m.content) for m in messages)
        if "BRVM stock assistant NLU" in blob:
            last_user = [m.content for m in messages if isinstance(m, HumanMessage)][-1]
            if "plusieurs" in str(last_user).lower() or "MULTI" in str(last_user):
                content = '{"intent": "compare", "entities": {"symbol": "BOAC"}, "suggested_worker": "analytics,news"}'
            else:
                content = '{"intent": "valuation", "entities": {"symbol": "SNTS"}, "suggested_worker": "advisor"}'
            msg = AIMessage(content=content)
        elif "BRVM investment advisor" in blob:
            tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
            if not tool_msgs:
                msg = AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "get_stock_valuation",
                        "args": {"symbol": "SNTS"},
                        "id": "val-call-1",
                        "type": "tool_call",
                    }],
                )
            else:
                payload = json.loads(str(tool_msgs[-1].content))
                fv = payload.get("fair_value")
                up = payload.get("upside_pct")
                per = (payload.get("key_multiples") or {}).get("per")
                msg = AIMessage(
                    content=(
                        f"**Verdict valorisation SNTS : {payload.get('valuation_label')}**\n\n"
                        f"La juste valeur estimée ressort à **{fv} F CFA** (potentiel {up} %).\n\n"
                        "| Indicateur | Valeur |\n|---|---|\n"
                        f"| PER | {per}x |"
                    )
                )
        elif "BRVM analytics" in blob:
            msg = AIMessage(content="Le cours de BOAC est de 10 950 FCFA selon les données.")
        elif "actualités" in blob or "news" in blob.lower():
            msg = AIMessage(content="Aucune actualité majeure détectée aujourd'hui dans les données fournies.")
        else:
            msg = AIMessage(content="Réponse du worker.")
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def _fake_graph_llm(monkeypatch):
    fake = _ValuationGraphFake()
    import app.agents.graph as graph_mod
    import app.agents.nlu_agent as nlu_mod
    import app.agents.analytics_agent as analytics_mod
    import app.agents.scraper_agent as scraper_mod
    import app.agents.timeseries_agent as timeseries_mod
    import app.agents.charts_agent as charts_mod
    import app.agents.news_agent as news_mod
    import app.agents.portfolio_agent as portfolio_mod
    import app.agents.prediction_agent as prediction_mod
    import app.agents.sgi_agent as sgi_mod
    import app.agents.company_details_agent as company_details_mod
    import app.agents.advisor_agent as advisor_mod

    monkeypatch.setattr(config, "ROUTER_MODEL", "fake")
    for mod in (graph_mod, nlu_mod, analytics_mod, scraper_mod, timeseries_mod,
                charts_mod, news_mod, portfolio_mod, prediction_mod, sgi_mod,
                company_details_mod, advisor_mod):
        monkeypatch.setattr(mod, "get_agent_llm", lambda *a, **k: fake)


def test_valuation_intent_routes_to_advisor_and_calls_real_tool(_fake_graph_llm):
    from app.agents.graph import run_agent

    pack = valuation_svc.valuation_for_symbol("SNTS")
    expected_fv = pack.get("fair_value")
    assert expected_fv is not None

    result = run_agent(
        query="SNTS est-elle sous-évaluée ou surévaluée ?",
        model="fake",
        thread_id="val-e2e-1",
        checkpointer=MemorySaver(),
    )
    assert result.get("structured_data", {}).get("intent") == "valuation"
    assert result.get("structured_data", {}).get("suggested_worker") == "advisor"
    fresh = result.get("_fresh_reply") or ""
    assert str(expected_fv) in fresh, f"expected real tool fair value {expected_fv} in grounded reply: {fresh}"
    assert "juste valeur" in fresh.lower()

    # Mobile chat response keeps markdown formatting while appending disclaimer
    import app.api.chat as chat_mod

    resp = chat_mod._build_response_from_result(result, keep_markdown=True)
    assert hasattr(resp, "reply") and "| PER |" in resp.reply and "**" in resp.reply
    assert chat_mod.SOURCE_FOOTER.strip() in resp.reply


def test_parallel_multi_intent_combines_both_worker_answers(_fake_graph_llm, monkeypatch):
    def fake_a(state, config=None):
        return {"messages": list(state["messages"]) + [AIMessage(content="Analyse du cours BOAC : tendance stable à 10 950 FCFA.")], "last_worker": "analytics"}

    def fake_b(state, config=None):
        return {"messages": list(state["messages"]) + [AIMessage(content="Actualités BOAC : aucune annonce exceptionnelle aujourd'hui.")], "last_worker": "news"}

    # Force NLU structured_data multi_workers ["analytics", "news"]
    # Verify the multi-worker node's parallel merge logic directly on realistic worker outputs.
    from app.agents.graph import _build_multi_worker_node

    mw = _build_multi_worker_node({"analytics": fake_a, "news": fake_b}, "fake")
    out = mw({
        "messages": [HumanMessage(content="BOAC cours et news")],
        "multi_workers": ["analytics", "news"],
        "multi_parallel": True,
    }, None)
    from app.agents.graph import _extract_fresh_reply

    merged = _extract_fresh_reply(out["messages"], 1)
    assert merged and "BOAC" in merged and "tendance stable" in merged and "Actualités BOAC" in merged
