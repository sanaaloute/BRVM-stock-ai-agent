"""Side-by-side investor stock comparison (2 to 3 BRVM symbols), local data only."""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# (key, label, unit, higher_is_better, section)
_COMPARISON_SPECS = [
    ("price", "Cours actuel", "FCFA", None, "Cotation"),
    ("variation_pct", "Variation du jour", "%", True, "Cotation"),
    ("fair_value", "Juste valeur estimée", "FCFA", None, "Valorisation"),
    ("upside_pct", "Potentiel vers la juste valeur", "%", True, "Valorisation"),
    ("per", "PER", "x", False, "Valorisation"),
    ("pbr", "PBR", "x", False, "Valorisation"),
    ("peg", "PEG", "", False, "Valorisation"),
    ("dividend_yield_pct", "Rendement du dividende", "%", True, "Dividendes"),
    ("payout_ratio_pct", "Payout (taux de distribution)", "%", None, "Dividendes"),
    ("roe_pct", "ROE (rentabilité des fonds propres)", "%", True, "Rentabilité & solidité"),
    ("net_margin_pct", "Marge nette", "%", True, "Rentabilité & solidité"),
    ("net_debt_to_equity_pct", "Dette nette / capitaux propres", "%", False, "Rentabilité & solidité"),
    ("eps_cagr_pct", "Croissance du BPA (3 ans)", "%", True, "Croissance"),
    ("ca_cagr_pct", "Croissance du CA (3 ans)", "%", True, "Croissance"),
    ("health_score_pct", "Score santé fondamentale", "/100", True, "Synthèse"),
    ("score", "Score global (technique + fondamental)", "/100", True, "Synthèse"),
]


_SIGNED_KEYS = {"variation_pct", "upside_pct", "eps_cagr_pct", "ca_cagr_pct"}


def _fmt_val(val: float | None, unit: str, key: str = "") -> str:
    if val is None:
        return "—"
    if unit == "FCFA":
        return f"{val:,.0f}".replace(",", " ") + " F"
    if unit == "%":
        s = f"{val:.1f}".replace(".", ",") + " %"
        return ("+" + s) if (val > 0 and key in _SIGNED_KEYS) else s
    if unit == "x":
        return f"{val:.2f}".replace(".", ",") + "x"
    if unit == "/100":
        return f"{val:.0f}/100".replace(".", ",")
    return f"{val:.2f}".replace(".", ",")


def build_comparison(rows_input: list[dict[str, Any]]) -> dict[str, Any]:
    """Build comparison rows + winner per criterion from pre-fetched per-symbol packs.

    Each item of `rows_input` is a dict containing:
    symbol, name, sector, and the flattened metric keys above.
    Pure function — unit-tested without network or DB.
    """
    syms = [r["symbol"] for r in rows_input]
    comparison_rows: list[dict[str, Any]] = []
    for key, label, unit, higher_better, section in _COMPARISON_SPECS:
        vals = {r["symbol"]: r.get(key) for r in rows_input}
        best: str | None = None
        if higher_better is not None:
            present = [(s, vals[s]) for s in syms if isinstance(vals[s], (int, float))]
            if len(present) >= 2:
                best_val = max(v for _, v in present) if higher_better else min(v for _, v in present)
                winners = [s for s, v in present if abs(v - best_val) < 1e-9]
                best = winners[0] if len(winners) == 1 else None  # tie -> None
        comparison_rows.append({
            "key": key,
            "label": label,
            "unit": unit,
            "section": section,
            "higher_is_better": higher_better,
            "values": vals,
            "display": {s: _fmt_val(vals[s], unit, key) for s in syms},
            "best_symbol": best,
        })

    wins = {s: 0 for s in syms}
    for row in comparison_rows:
        b = row["best_symbol"]
        if b is not None and row["key"] not in ("price", "fair_value"):
            wins[b] += 1

    ranked = sorted(syms, key=lambda s: -wins[s])
    leader = ranked[0] if ranked and wins[ranked[0]] > wins[ranked[-1]] else None
    names = {r["symbol"]: (r.get("name") or r["symbol"]) for r in rows_input}
    if leader:
        conclusion = (
            f"{leader} ({names.get(leader, leader)}) mène sur {wins[leader]} des critères chiffrés comparés, "
            "principalement en valorisation/rentabilité. Vérifiez les raisons des écarts (croissance, endettement, secteur) "
            "avant toute décision."
        )
    else:
        conclusion = "Comparaison très équilibrée : aucun titre ne domine nettement l'ensemble des critères. Choisissez selon votre objectif (revenu, croissance ou décote)."

    return {
        "symbols": syms,
        "items": rows_input,
        "rows": comparison_rows,
        "wins": wins,
        "leader": leader,
        "conclusion": conclusion,
        "disclaimer": "Comparaison fondée sur les derniers comptes et cours disponibles localement — estimation informatique, pas un conseil en investissement personnalisé.",
    }
