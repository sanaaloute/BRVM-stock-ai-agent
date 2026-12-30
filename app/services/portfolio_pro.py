"""Advanced portfolio analytics & ledger ("Portefeuille Pro").

Pure-Python deterministic engines (never any LLM call, never any network call)
over user ledger rows and locally cached market data:
- named & virtual portfolios ("accounts") with per-account positions/lots;
- unified transaction ledger: buy, sell (FIFO, exact realized P&L), dividend,
  cash deposit and withdrawal, merged cleanly with legacy lots & dividends
  without double counting;
- performance decomposition: plus-value latente, plus-value réalisée, dividendes
  perçus, gain total, Brut vs Net (frais de courtage SGI indicatifs, IRVM optional
  only when user dividends are declared gross), XIRR annualized money-weighted
  return;
- deterministic portfolio health score out of 100 (4 categories of 25:
  Diversification, Solidité financière, Dividendes, Risque) with methodology
  disclosure and concrete strengths/improvements in French;
- investment goal tracking (capital target or annual dividend income target);
- monthly statements ("Bilans mensuels") valued from local closing prices.

Default `account=None` means all accounts (backward-compatible with legacy
queries which treat all lots together); new endpoints scope by account name.
"""
from __future__ import annotations

import json
import logging
import math
import statistics
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update

from app.db import engine as db_engine
from app.db import migrate as db_migrate
from app.db import models

logger = logging.getLogger(__name__)

DEFAULT_ACCOUNT = "Principal"
DEFAULT_BROKER_FEE_PCT = 0.75  # indicative one-side SGI commission in UEMOA (~0,75 %)
DEFAULT_IRVM_PCT = 10.0        # indicative IRVM rate on gross dividends (UEMOA listed stocks)
MAX_ACCOUNTS_PER_USER = 20
MAX_TX_AMOUNT = 1_000_000_000_000.0

MONTH_NAMES_FR = [
    "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
    "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre",
]

AI_SCORE_METHODOLOGY = (
    "Score mécanique de 0 à 100 réparti en 4 dimensions de 25 points : "
    "Diversification (répartition sectorielle, concentration des positions, mix actions/obligations), "
    "Solidité financière (ROE, marges, endettement ou ratios bancaires des sociétés détenues, pondérés par la valeur), "
    "Dividendes (rendement distribué attendu par rapport au marché et régularité historique), "
    "Risque (volatilité annualisée et drawdown maximal estimés aux pondérations actuelles sur les clôtures locales, bêta moyen). "
    "Limites : le score mesure la structure et la qualité historique du portefeuille, pas une promesse de performance future ; "
    "les pondérations des sous-indicateurs sont fixes et documentées, les obligations reçues un traitement prudent et neutre. "
    "Ceci n'est pas un conseil financier personnalisé."
)


# ---------------------------------------------------------------------------
# Pure math helpers
# ---------------------------------------------------------------------------
def _clean_name(name: str | None) -> str:
    s = (name or "").strip()
    s = " ".join(s.split())
    return s[:60] or DEFAULT_ACCOUNT


def _iso_date(value: str | None) -> str | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10]).isoformat()
    except ValueError:
        return None


def _num(v: Any, default: float = 0.0) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _round2(x: float | None) -> float | None:
    return round(x, 2) if x is not None else None


def xirr(cashflows: list[tuple[date, float]]) -> float | None:
    """Money-weighted annualized return (XIRR) via bisection on NPV.

    Returns annual rate as a decimal (0.12 = 12 %), or None when not solvable
    (fewer than 2 dated flows, span < 14 days, missing sign change, or no NPV root).
    """
    flows = [(d, float(a)) for d, a in cashflows if abs(float(a)) > 1e-9]
    if len(flows) < 2:
        return None
    flows.sort(key=lambda t: t[0])
    d0 = flows[0][0]
    span_days = (flows[-1][0] - d0).days
    if span_days < 14:
        return None
    t_years = [max(0.0, (d - d0).days / 365.0) for d, _ in flows]
    amounts = [a for _, a in flows]

    def npv(r: float) -> float:
        if r <= -0.99999:
            return float("inf")
        return sum(a / ((1.0 + r) ** t) for a, t in zip(amounts, t_years))

    lo, hi = -0.95, 2.0
    f_lo, f_hi = npv(lo), npv(hi)
    # Expand upper bound if very high returns need it
    while f_lo * f_hi > 0 and hi < 100.0:
        hi *= 4.0
        f_hi = npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-6:
            return mid
        if f_lo * f_mid <= 0:
            hi = mid
            f_hi = f_mid
        else:
            lo = mid
            f_lo = f_mid
    return (lo + hi) / 2.0


def compute_goal(
    goal_type: str,
    target_amount: float | None,
    target_date: str | None,
    current_value: float,
    est_annual_dividends: float,
    est_yield_pct: float | None,
    expected_return_pct: float = 8.0,
    today: date | None = None,
) -> dict[str, Any]:
    """Compute progress & required effort for a capital or dividend goal."""
    today = today or date.today()
    target = float(target_amount or 0.0)
    if target <= 0:
        return {
            "has_goal": False,
            "goal_type": goal_type if goal_type in ("capital", "dividend") else "capital",
            "target_amount": target_amount,
            "target_date": target_date or "",
            "progress_pct": None,
        }
    is_div = goal_type == "dividend"
    current = max(0.0, est_annual_dividends if is_div else current_value)
    progress_pct = round(min(999.0, current / target * 100.0), 1) if target > 0 else None
    remaining = max(0.0, target - current)
    months_remaining = None
    required_monthly = None
    additional_capital_needed = None
    eta_years = None

    iso_target_date = None
    if target_date:
        try:
            iso_target_date = date.fromisoformat(str(target_date)[:10]).isoformat()
        except ValueError:
            iso_target_date = None

    if not is_div:
        if iso_target_date:
            try:
                months_remaining = max(1, math.ceil((date.fromisoformat(iso_target_date) - today).days / 30.44))
            except ValueError:
                months_remaining = None
        if months_remaining and current < target:
            rm = (1.0 + max(0.0, expected_return_pct) / 100.0) ** (1.0 / 12.0) - 1.0
            n = months_remaining
            fv_pv = current * ((1.0 + rm) ** n)
            denom = ((1.0 + rm) ** n - 1.0) / rm if rm > 0 else float(n)
            required_monthly = max(0.0, (target - fv_pv) / denom) if denom > 0 else max(0.0, target - current) / n
        # Simple non-compounded ETA when monthly contribution is known from target / months or current growth
        if months_remaining and required_monthly is not None:
            eta_years = round(months_remaining / 12.0, 2)
    else:
        y_pct = est_yield_pct if (est_yield_pct and est_yield_pct > 0) else 5.0
        additional_capital_needed = max(0.0, (remaining / (y_pct / 100.0))) if y_pct > 0 else None

    return {
        "has_goal": True,
        "goal_type": "dividend" if is_div else "capital",
        "target_amount": round(target, 2),
        "target_date": iso_target_date or "",
        "expected_return_pct": round(float(expected_return_pct), 2),
        "current_value_fcfa": round(current, 2),
        "target_display_unit": "FCFA / an de dividendes" if is_div else "FCFA de capital",
        "progress_pct": progress_pct,
        "remaining_fcfa": round(remaining, 2),
        "months_remaining": months_remaining,
        "required_monthly_contribution_fcfa": round(required_monthly, 0) if required_monthly is not None else None,
        "additional_capital_needed_fcfa": round(additional_capital_needed, 0) if additional_capital_needed is not None else None,
        "reference_yield_pct": round(y_pct, 2) if is_div else None,
    }


def compute_portfolio_ai_score(
    positions: list[dict[str, Any]],
    raw_by_symbol: dict[str, dict[str, Any]],
    market_medians: dict[str, Any],
    daily_returns_by_symbol: dict[str, list[float]],
) -> dict[str, Any]:
    """Deterministic portfolio score 0–100 with four 25-point categories.

    `daily_returns_by_symbol`: aligned daily return lists (same trading calendar
    window) for held symbols — computed from local CSVs by caller.
    """
    total_value = sum(max(0.0, _num(p.get("current_value_fcfa"), _num(p.get("total_cost")))) for p in positions)
    if not positions or total_value <= 0:
        return {
            "score": None, "label": "Portefeuille vide", "tone": "na",
            "categories": [], "strengths": [], "improvements": ["Ajoutez des positions pour obtenir un score de structure."],
            "positions_count": len(positions), "methodology_note": AI_SCORE_METHODOLOGY,
        }

    def w_of(p: dict[str, Any]) -> float:
        v = max(0.0, _num(p.get("current_value_fcfa"), _num(p.get("total_cost"))))
        return v / total_value if total_value > 0 else 0.0

    weights = {i: w_of(p) for i, p in enumerate(positions)}
    stock_positions = [p for p in positions if p.get("asset_type") != "bond"]
    bond_weight = sum(w for i, w in weights.items() if positions[i].get("asset_type") == "bond")

    # --- 1. Diversification (0–25) ---
    sector_weights: dict[str, float] = {}
    for i, p in enumerate(positions):
        sec = (p.get("sector") or "").strip() or ("Obligations" if p.get("asset_type") == "bond" else "Autres")
        sector_weights[sec] = sector_weights.get(sec, 0.0) + weights[i]
    hhi = sum(w * w for w in sector_weights.values())  # 1/n (perfectly spread) .. 1 (single sector)
    eff_sectors = 1.0 / hhi if hhi > 0 else 0.0
    pos_hhi = sum(weights[i] ** 2 for i in weights)
    top1 = max(weights.values()) if weights else 0.0
    sector_score = min(10.0, max(0.0, (eff_sectors - 1.0) / 3.0 * 10.0))  # 4+ effective sectors -> 10
    conc_score = max(0.0, min(8.0, (0.85 - pos_hhi) / 0.75 * 8.0)) if pos_hhi <= 0.85 else 0.0  # HHI 0.10 -> 8, 0.85 -> 0
    mix_bonus = 4.0 if 0.05 <= bond_weight <= 0.45 else (2.5 if bond_weight > 0 or len(sector_weights) >= 2 else 1.0)
    sector_count_pts = min(3.0, max(0.0, (len(sector_weights) - 1) * 1.0))
    div_pts = round(min(25.0, sector_score + conc_score + mix_bonus + sector_count_pts), 1)

    # --- 2. Solidité financière (0–25) ---
    quality_num = 0.0
    quality_w = 0.0
    for i, p in enumerate(positions):
        if p.get("asset_type") == "bond":
            quality_num += 62.5 * weights[i]  # neutral-fixed-income baseline
            quality_w += weights[i]
            continue
        raw = raw_by_symbol.get(p["symbol"]) or {}
        sub: list[float] = []
        roe = raw.get("roe_pct")
        if roe is not None:
            sub.append(max(0.0, min(100.0, float(roe) / 20.0 * 100.0)))
        nm = raw.get("net_margin_pct") if not raw.get("is_bank") else raw.get("roa_pct")
        if nm is not None:
            target = 20.0 if not raw.get("is_bank") else 2.0
            sub.append(max(0.0, min(100.0, float(nm) / target * 100.0)))
        nd = raw.get("net_debt_to_equity_pct")
        if raw.get("is_bank"):
            solv = raw.get("solvency_pct")
            if solv is not None:
                sub.append(max(0.0, min(100.0, float(solv) / 15.0 * 100.0)))
        elif nd is not None:
            # net cash (<=0%) -> 100; <=30% -> ~80; 70% -> 40; >=120% -> 0
            sub.append(max(0.0, min(100.0, 100.0 - max(0.0, float(nd)) * (100.0 / 120.0))))
        g = raw.get("ni_cagr3")
        if g is not None:
            sub.append(max(0.0, min(100.0, (float(g) + 0.1) / 0.35 * 100.0)))
        q = sum(sub) / len(sub) if sub else 50.0
        quality_num += q * weights[i]
        quality_w += weights[i]
    quality_100 = (quality_num / quality_w) if quality_w > 0 else 50.0
    quality_pts = round(25.0 * quality_100 / 100.0, 1)

    # --- 3. Dividendes (0–25) ---
    div_inc_num = 0.0
    div_w_known = 0.0
    reg_num = 0.0
    reg_w = 0.0
    for i, p in enumerate(positions):
        if p.get("asset_type") == "bond":
            # Bonds pay coupons (not modeled in equity yield): give modest 60 baseline
            div_inc_num += 60.0 * weights[i]
            div_w_known += weights[i]
            continue
        raw = raw_by_symbol.get(p["symbol"]) or {}
        y = raw.get("dividend_yield_pct")
        if y is not None:
            mkt_y = market_medians.get("dividend_yield_pct") or 4.5
            ratio = float(y) / mkt_y if mkt_y > 0 else (1.0 if y > 0 else 0.0)
            div_inc_num += min(1.0, ratio) * 100.0 * weights[i]
            div_w_known += weights[i]
        dseq = raw.get("dividend_series") or {}
        yrs = sorted(dseq.keys())
        cuts = sum(1 for k in range(1, len(yrs)) if _num(dseq[yrs[k]]) < _num(dseq[yrs[k - 1]]) * 0.95)
        reg_score = (90.0 if len(yrs) >= 4 and cuts == 0 else (65.0 if len(yrs) >= 2 and cuts <= 1 else (25.0 if len(yrs) >= 1 else 0.0)))
        reg_num += reg_score * weights[i]
        reg_w += weights[i]
    div_inc_100 = (div_inc_num / div_w_known) if div_w_known > 0 else 40.0
    reg_100 = (reg_num / reg_w) if reg_w > 0 else 0.0
    div_pts_score = round(25.0 * (0.6 * div_inc_100 + 0.4 * reg_100) / 100.0, 1)

    # --- 4. Risque (0–25) ---
    # Portfolio daily returns across symbols with aligned return arrays
    common_len = min((len(v) for v in daily_returns_by_symbol.values() if len(v) >= 30), default=0)
    port_rets: list[float] = []
    if common_len >= 30:
        symbols_with_ret = [s for s, v in daily_returns_by_symbol.items() if len(v) >= common_len]
        total_sym_w = sum(weights[i] for i, p in enumerate(positions) if p["symbol"] in symbols_with_ret)
        for offset in range(1, common_len + 1):
            day_r = 0.0
            for i, p in enumerate(positions):
                arr = daily_returns_by_symbol.get(p["symbol"])
                if arr and len(arr) >= common_len:
                    r = arr[-common_len + offset - 1]
                    day_r += weights[i] * r
            port_rets.append(day_r)
    if len(port_rets) >= 30:
        vol_ann = statistics.stdev(port_rets) * math.sqrt(252.0) * 100.0
        cum = 1.0
        peak = 1.0
        max_dd = 0.0
        for r in port_rets:
            cum *= (1.0 + r)
            peak = max(peak, cum)
            max_dd = max(max_dd, (peak - cum) / peak)
        dd_pct = max_dd * 100.0
    else:
        vol_ann, dd_pct = None, None

    betas = []
    for i, p in enumerate(positions):
        b = (raw_by_symbol.get(p["symbol"]) or {}).get("beta")
        if b is not None:
            betas.append((float(b), weights[i]))
    w_beta = (sum(b * w for b, w in betas) / sum(w for _, w in betas)) if betas else 1.0

    vol_score = 18.0 if vol_ann is None else max(0.0, min(10.0, (55.0 - vol_ann) / 45.0 * 10.0))
    dd_score = 5.0 if dd_pct is None else max(0.0, min(8.0, (40.0 - dd_pct) / 32.0 * 8.0))
    beta_score = max(0.0, min(7.0, (1.5 - w_beta) / 1.1 * 7.0))
    risk_pts = round(vol_score + dd_score + beta_score, 1)

    score = round(min(100.0, div_pts + quality_pts + div_pts_score + risk_pts), 1)
    if score >= 75:
        label, tone = "Bon", "good"
    elif score >= 55:
        label, tone = "Moyen à bon", "ok"
    elif score >= 40:
        label, tone = "Moyen", "neutral"
    else:
        label, tone = "À améliorer", "bad"

    categories = [
        {"key": "diversification", "label": "Diversification", "score": div_pts, "max": 25.0,
         "comment": f"{len(sector_weights)} secteur(s), première ligne à {_fmt_pct(top1 * 100)} du portefeuille."},
        {"key": "quality", "label": "Solidité financière", "score": quality_pts, "max": 25.0,
         "comment": f"Qualité pondérée des émetteurs estimée à {_fmt_pct(quality_100)} (ROE, marges, bilan)."},
        {"key": "dividend", "label": "Dividendes", "score": div_pts_score, "max": 25.0,
         "comment": f"Rendement et régularité des distributions comparés au marché ({_fmt_pct(div_inc_100)} / 100 de rendement relatif)."},
        {"key": "risk", "label": "Risque", "score": risk_pts, "max": 25.0,
         "comment": (f"Volatilité annualisée ~{_fmt_pct(vol_ann, 1)} · bêta pondéré {w_beta:.2f}".replace(".", ",")
                     if vol_ann is not None else f"Volatilité non calculable (historique court) · bêta pondéré {w_beta:.2f}").replace(".", ",")},
    ]

    strengths: list[str] = []
    improvements: list[str] = []
    if top1 < 0.25 and len(positions) >= 4:
        strengths.append(f"Position principale limitée à {_fmt_pct(top1 * 100)} : pas de dépendance excessive à un seul titre.")
    if eff_sectors >= 3.0:
        strengths.append(f"Bonne dispersion sectorielle ({eff_sectors:.1f} secteurs effectifs).".replace(".", ","))
    if quality_100 >= 65:
        strengths.append("Qualité financière des sociétés détenues au-dessus de la moyenne (ROE/marges/bilan).")
    if div_inc_100 >= 100 and reg_100 >= 65:
        strengths.append("Profil de rendement attractif avec des dividendes relativement réguliers.")
    if vol_ann is not None and vol_ann < 25.0:
        strengths.append(f"Volatilité contenue (~{vol_ann:.0f} % annualisée).")

    if top1 >= 0.30:
        heavy = max(positions, key=w_of)
        improvements.append(f"Alléger ou équilibrer {heavy['symbol']} qui pèse {_fmt_pct(top1 * 100)} du portefeuille.")
    if len(sector_weights) <= 2:
        improvements.append("Diversifier dans d'autres secteurs BRVM pour réduire la sensibilité à un seul cycle économique.")
    if quality_100 < 50.0:
        improvements.append("Vérifier la rentabilité (ROE, marges) et l'endettement des lignes les plus faibles.")
    if div_inc_100 < 60.0:
        improvements.append("Si l'objectif est le revenu, étudier des titres à rendement et régularité de dividende supérieurs.")
    if w_beta > 1.2 or (vol_ann is not None and vol_ann > 35.0):
        improvements.append("Sensibilité de marché élevée : envisager une poche plus défensive (obligations ou titres à faible bêta).")
    if not strengths:
        strengths.append("Portefeuille diversifié sur plusieurs positions à suivre dans le temps.")

    return {
        "score": score,
        "label": label,
        "tone": tone,
        "categories": categories,
        "strengths": strengths[:3],
        "improvements": improvements[:3],
        "positions_count": len(positions),
        "weighted_beta": round(w_beta, 2),
        "volatility_annual_pct": round(vol_ann, 1) if vol_ann is not None else None,
        "max_drawdown_pct": round(dd_pct, 1) if dd_pct is not None else None,
        "methodology_note": AI_SCORE_METHODOLOGY,
    }


def _fmt_pct(x: float | None, dec: int = 1) -> str:
    if x is None:
        return "—"
    return f"{x:.{dec}f}".replace(".", ",") + " %"


# ---------------------------------------------------------------------------
# Database-backed services (all user-scoped, all local / non-scraping)
# ---------------------------------------------------------------------------
def _valid_symbols() -> set[str]:
    from app.utils.user_db import get_valid_symbols_all

    return set(get_valid_symbols_all())


def _ensure_user(principal_id: int) -> None:
    from app.utils import user_db

    user_db.get_or_create_user(int(principal_id))


def _account_row_to_dict(r: models.PortfolioAccount) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "is_virtual": bool(r.is_virtual),
        "goal_type": r.goal_type or "capital",
        "target_amount": r.target_amount,
        "target_date": r.target_date or "",
        "expected_return_pct": r.expected_return_pct if r.expected_return_pct is not None else 8.0,
    }


def _ensure_account_row(s, principal_id: int, account_name: str) -> models.PortfolioAccount:
    acc = s.execute(
        select(models.PortfolioAccount).where(
            models.PortfolioAccount.telegram_id == principal_id,
            models.PortfolioAccount.name == account_name,
        )
    ).scalars().first()
    if acc is not None:
        return acc
    acc = models.PortfolioAccount(
        telegram_id=principal_id, name=account_name, is_virtual=0,
        goal_type="capital", target_date="", expected_return_pct=8.0,
    )
    try:
        with s.begin_nested():
            s.add(acc)
            s.flush()
    except Exception:
        acc = s.execute(
            select(models.PortfolioAccount).where(
                models.PortfolioAccount.telegram_id == principal_id,
                models.PortfolioAccount.name == account_name,
            )
        ).scalars().first()
        if acc is None:
            raise
    return acc


def list_accounts(principal_id: int) -> list[dict[str, Any]]:
    db_migrate.ensure_schema()
    _ensure_user(principal_id)
    with db_engine.session_scope() as s:
        _ensure_account_row(s, principal_id, DEFAULT_ACCOUNT)
        rows = s.execute(
            select(models.PortfolioAccount)
            .where(models.PortfolioAccount.telegram_id == principal_id)
            .order_by(models.PortfolioAccount.id)
        ).scalars().all()
        out = []
        for r in rows:
            d = _account_row_to_dict(r)
            # Position counts & values computed by caller helper (local prices)
            out.append(d)
    positions_all = _positions_for_account(principal_id, None)
    for d in out:
        pos_sub = [p for p in positions_all if p["portfolio_name"] == d["name"]]
        d["positions_count"] = len(pos_sub)
        d["current_value_fcfa"] = round(sum(_pos_value(p) for p in pos_sub), 2)
    return out


def create_account(principal_id: int, name: str, is_virtual: bool = False) -> dict[str, Any]:
    account_name = _clean_name(name)
    if not account_name or len(account_name) < 1:
        return {"ok": False, "error": "Nom du portefeuille invalide."}
    db_migrate.ensure_schema()
    _ensure_user(principal_id)
    with db_engine.session_scope() as s:
        count = s.execute(
            select(func.count()).select_from(models.PortfolioAccount).where(
                models.PortfolioAccount.telegram_id == principal_id
            )
        ).scalar_one()
        if int(count) >= MAX_ACCOUNTS_PER_USER:
            return {"ok": False, "error": f"Maximum {MAX_ACCOUNTS_PER_USER} portefeuilles par utilisateur."}
        clash = s.execute(
            select(models.PortfolioAccount.id).where(
                models.PortfolioAccount.telegram_id == principal_id,
                models.PortfolioAccount.name == account_name,
            )
        ).first()
        if clash is not None:
            return {"ok": False, "error": "Un portefeuille porte déjà ce nom."}
        acc = models.PortfolioAccount(
            telegram_id=principal_id, name=account_name,
            is_virtual=1 if is_virtual else 0, goal_type="capital", target_date="", expected_return_pct=8.0,
        )
        s.add(acc)
        s.flush()
        return {"ok": True, "account": _account_row_to_dict(acc), "message": f"Portefeuille « {account_name} » créé."}


def set_goal(
    principal_id: int, account_name: str, goal_type: str,
    target_amount: float | None, target_date: str | None = None,
    expected_return_pct: float = 8.0,
) -> dict[str, Any]:
    account_name = _clean_name(account_name)
    if target_amount is None:
        # Clear goal
        db_migrate.ensure_schema()
        _ensure_user(principal_id)
        with db_engine.session_scope() as s:
            acc = _ensure_account_row(s, principal_id, account_name)
            acc.target_amount = None
            acc.target_date = ""
        return {"ok": True, "message": "Objectif supprimé."}
    if goal_type not in ("capital", "dividend"):
        return {"ok": False, "error": "Type d'objectif invalide (capital ou dividend)."}
    if not (0 < float(target_amount) <= MAX_TX_AMOUNT):
        return {"ok": False, "error": "Montant de l'objectif invalide."}
    if target_date and not _iso_date(target_date):
        return {"ok": False, "error": "Date cible invalide (format AAAA-MM-JJ)."}
    erp = max(-20.0, min(40.0, _num(expected_return_pct, 8.0)))
    db_migrate.ensure_schema()
    _ensure_user(principal_id)
    with db_engine.session_scope() as s:
        acc = _ensure_account_row(s, principal_id, account_name)
        acc.goal_type = goal_type
        acc.target_amount = float(target_amount)
        acc.target_date = _iso_date(target_date) or "" if target_date else ""
        acc.expected_return_pct = erp
    return {"ok": True, "message": "Objectif enregistré."}


def delete_account(principal_id: int, account_name: str) -> dict[str, Any]:
    account_name = _clean_name(account_name)
    if account_name == DEFAULT_ACCOUNT:
        return {"ok": False, "error": "Le portefeuille Principal ne peut pas être supprimé."}
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        acc = s.execute(
            select(models.PortfolioAccount).where(
                models.PortfolioAccount.telegram_id == principal_id,
                models.PortfolioAccount.name == account_name,
            )
        ).scalars().first()
        if acc is None:
            return {"ok": False, "error": "Portefeuille introuvable."}
        s.execute(delete(models.Portfolio).where(
            models.Portfolio.telegram_id == principal_id, models.Portfolio.portfolio_name == account_name
        ))
        s.execute(delete(models.PortfolioDividend).where(
            models.PortfolioDividend.telegram_id == principal_id, models.PortfolioDividend.portfolio_name == account_name
        ))
        s.execute(delete(models.PortfolioTransaction).where(
            models.PortfolioTransaction.telegram_id == principal_id, models.PortfolioTransaction.portfolio_name == account_name
        ))
        s.delete(acc)
    return {"ok": True, "message": f"Portefeuille « {account_name} » et ses données supprimés."}


def _pos_value(p: dict[str, Any]) -> float:
    v = p.get("current_value_fcfa")
    return float(v) if v is not None else float(p.get("total_cost") or 0.0)


def _positions_for_account(principal_id: int, account: str | None = None) -> list[dict[str, Any]]:
    from app.utils.brvm_bonds import asset_type_for, get_bond_metadata
    from app.utils.brvm_companies import get_symbol_to_name, get_symbol_to_sector
    from app.utils import user_db

    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        q = select(models.Portfolio).where(models.Portfolio.telegram_id == principal_id)
        if account is not None:
            q = q.where(models.Portfolio.portfolio_name == account)
        lots = s.execute(q.order_by(models.Portfolio.buy_date, models.Portfolio.id)).scalars().all()
        lot_rows = [
            {
                "id": l.id, "symbol": l.symbol, "sgi": l.sgi or "Non affecté",
                "buy_price": float(l.buy_price), "buy_date": l.buy_date, "quantity": float(l.quantity),
                "portfolio_name": getattr(l, "portfolio_name", None) or DEFAULT_ACCOUNT,
            }
            for l in lots
        ]

    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for l in lot_rows:
        key = (l["symbol"], l["sgi"], l["portfolio_name"])
        pos = grouped.setdefault(key, {
            "symbol": l["symbol"], "sgi": l["sgi"], "portfolio_name": l["portfolio_name"],
            "quantity": 0.0, "total_cost": 0.0, "lots": [],
        })
        pos["quantity"] += l["quantity"]
        pos["total_cost"] += l["buy_price"] * l["quantity"]
        pos["lots"].append(l)

    sectors = get_symbol_to_sector()
    names = get_symbol_to_name()
    bond_meta = get_bond_metadata()
    price_cache: dict[str, float | None] = {}
    rows = []
    for pos in grouped.values():
        sym = pos["symbol"]
        if sym not in price_cache:
            try:
                price_cache[sym] = user_db.current_price(sym)
            except Exception:
                price_cache[sym] = None
        cur = price_cache[sym]
        qty = pos["quantity"]
        avg = pos["total_cost"] / qty if qty > 0 else 0.0
        cur_val = round(cur * qty, 2) if cur is not None else None
        gl = round(cur_val - pos["total_cost"], 2) if cur_val is not None else None
        gl_pct = round((cur - avg) / avg * 100.0, 2) if (cur is not None and avg > 0) else None
        kind = asset_type_for(sym)
        cname = (bond_meta.get(sym) or {}).get("name") if kind == "bond" else names.get(sym)
        rows.append({
            "symbol": sym, "sgi": pos["sgi"], "portfolio_name": pos["portfolio_name"],
            "asset_type": kind, "company_name": cname or "", "sector": sectors.get(sym, ""),
            "quantity": round(qty, 6), "avg_buy_price": round(avg, 4), "buy_price": round(avg, 4),
            "total_cost": round(pos["total_cost"], 2), "current_price": cur,
            "current_value_fcfa": cur_val, "gain_loss_fcfa": gl, "gain_loss_pct": gl_pct,
            "lots": pos["lots"],
        })
    total_val = sum(_pos_value(r) for r in rows)
    for r in rows:
        r["weight_pct"] = round(_pos_value(r) / total_val * 100.0, 2) if total_val > 0 else 0.0
    rows.sort(key=lambda r: -_pos_value(r))
    return rows


def record_transaction(
    principal_id: int,
    side: str,
    symbol: str | None = None,
    quantity: float = 0.0,
    price: float = 0.0,
    amount: float = 0.0,
    fees: float = 0.0,
    tx_date: str | None = None,
    sgi: str | None = None,
    account: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    side = (side or "").strip().lower()
    if side not in ("buy", "sell", "dividend", "deposit", "withdrawal"):
        return {"ok": False, "error": "Type d'opération invalide (buy, sell, dividend, deposit ou withdrawal)."}
    account_name = _clean_name(account or DEFAULT_ACCOUNT)
    sgi_name = (sgi or "Non affecté").strip()[:80] or "Non affecté"
    day = _iso_date(tx_date) if tx_date else date.today().isoformat()
    if not day:
        return {"ok": False, "error": "Date invalide. Utilisez AAAA-MM-JJ."}
    fees = _num(fees, 0.0)
    if fees < 0:
        return {"ok": False, "error": "Les frais ne peuvent pas être négatifs."}
    note_clean = " ".join(str(note or "").split())[:200]
    qty = _num(quantity, 0.0)
    pr = _num(price, 0.0)
    amt = _num(amount, 0.0)
    sym = (symbol or "").strip().upper() or None

    db_migrate.ensure_schema()
    _ensure_user(principal_id)

    try:
        with db_engine.session_scope() as s:
            _ensure_account_row(s, principal_id, account_name)
            lot_id = None
            ref_id = None
            realized = None
            tx_amount = 0.0

            if side in ("buy", "sell", "dividend"):
                if not sym or sym not in _valid_symbols():
                    return {"ok": False, "error": f"{sym or ''} n'est pas un symbole BRVM coté (action ou obligation).".strip()}

            if side == "buy":
                if qty <= 0 or qty > 1e9 or pr <= 0 or pr > 1e9:
                    return {"ok": False, "error": "La quantité et le prix d'achat doivent être positifs."}
                tx_amount = round(qty * pr, 2)
                lot = models.Portfolio(
                    telegram_id=principal_id, symbol=sym, sgi=sgi_name,
                    portfolio_name=account_name, buy_price=pr, buy_date=day, quantity=qty,
                )
                s.add(lot)
                s.flush()
                lot_id = lot.id

            elif side == "sell":
                if qty <= 0 or qty > 1e9 or pr <= 0 or pr > 1e9:
                    return {"ok": False, "error": "La quantité et le prix de vente doivent être positifs."}
                lots = s.execute(
                    select(models.Portfolio).where(
                        models.Portfolio.telegram_id == principal_id,
                        models.Portfolio.symbol == sym,
                        func.coalesce(models.Portfolio.sgi, "Non affecté") == sgi_name,
                        models.Portfolio.portfolio_name == account_name,
                    ).order_by(models.Portfolio.buy_date, models.Portfolio.id)
                ).scalars().all()
                total_held = sum(float(l.quantity) for l in lots)
                if qty > total_held + 1e-6:
                    return {"ok": False, "error": f"Quantité vendue ({qty:g}) supérieure aux titres détenus ({total_held:g}) pour {sym} chez {sgi_name}."}
                remaining = qty
                cost_basis = 0.0
                for lot in lots:
                    if remaining <= 1e-12:
                        break
                    take = min(float(lot.quantity), remaining)
                    cost_basis += take * float(lot.buy_price)
                    remaining -= take
                    if lot.quantity > take + 1e-9:
                        lot.quantity = float(lot.quantity) - take
                    else:
                        s.delete(lot)
                tx_amount = round(qty * pr, 2)
                realized = round(tx_amount - cost_basis - fees, 2)

            elif side == "dividend":
                if amt <= 0 or amt > MAX_TX_AMOUNT:
                    return {"ok": False, "error": "Le montant du dividende doit être positif."}
                tx_amount = round(amt, 2)
                div = models.PortfolioDividend(
                    telegram_id=principal_id, import_id=None, sgi=sgi_name,
                    symbol=sym, amount=tx_amount, portfolio_name=account_name, payment_date=day,
                )
                s.add(div)
                s.flush()
                ref_id = div.id

            else:  # deposit | withdrawal
                if amt <= 0 or amt > MAX_TX_AMOUNT:
                    return {"ok": False, "error": "Le montant doit être positif."}
                tx_amount = round(amt, 2)
                sym = None

            tx = models.PortfolioTransaction(
                telegram_id=principal_id, portfolio_name=account_name, side=side,
                symbol=sym, quantity=qty if side in ("buy", "sell") else 0.0,
                price=pr if side in ("buy", "sell") else 0.0,
                amount=tx_amount, fees=fees, realized_pl=realized,
                lot_id=lot_id, ref_id=ref_id, import_id=None,
                tx_date=day, sgi=sgi_name, note=note_clean,
            )
            s.add(tx)
            s.flush()
            out_row = _tx_model_to_dict(tx)
            labels = {"buy": "Achat", "sell": "Vente", "dividend": "Dividende", "deposit": "Dépôt", "withdrawal": "Retrait"}
            msg = f"{labels[side]} enregistré"
            if sym:
                msg += f" sur {sym}"
            msg += f" ({day})."
            if side == "sell" and realized is not None:
                msg += f" Plus-value réalisée : {realized:+,.0f} F CFA.".replace(",", " ")
            return {"ok": True, "transaction": out_row, "message": msg}
    except Exception as e:
        logger.exception("record_transaction failed: %s", e)
        return {"ok": False, "error": "Impossible d'enregistrer l'opération pour le moment."}


def _tx_model_to_dict(t: models.PortfolioTransaction) -> dict[str, Any]:
    return {
        "id": t.id, "key": f"tx-{t.id}", "source": "ledger",
        "side": t.side, "symbol": t.symbol, "quantity": t.quantity, "price": t.price,
        "amount": t.amount, "fees": t.fees, "realized_pl": t.realized_pl,
        "lot_id": t.lot_id, "dividend_id": t.ref_id, "import_id": t.import_id,
        "tx_date": t.tx_date, "sgi": t.sgi, "portfolio_name": t.portfolio_name, "note": t.note or "",
    }


def _legacy_import_sell_items(principal_id: int, logged_import_ids: set[int], account_filter: str | None) -> list[dict[str, Any]]:
    """Compute realized P&L of pre-0014 imported sells (those not already logged
    in portfolio_transactions) by FIFO replay over all import buy transactions,
    with clear `estimated` flag when cost basis was partially reconstructed."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        imports = s.execute(
            select(models.PortfolioImport.id, models.PortfolioImport.transactions_json)
            .where(models.PortfolioImport.telegram_id == principal_id)
            .order_by(models.PortfolioImport.id)
        ).all()
    all_buys_by_sym: dict[str, list[tuple[str, float, float]]] = {}
    per_import: list[tuple[int, list[dict[str, Any]]]] = []
    for imp_id, raw_json in imports:
        try:
            txs = json.loads(raw_json) if isinstance(raw_json, str) else (raw_json or [])
        except Exception:
            continue
        if not isinstance(txs, list):
            continue
        valid = [t for t in txs if isinstance(t, dict)]
        per_import.append((imp_id, valid))
        for t in valid:
            if t.get("side") == "buy":
                q, p = _num(t.get("quantity")), _num(t.get("price"))
                if q > 0 and p > 0:
                    sym = str(t.get("symbol") or "").upper()
                    all_buys_by_sym.setdefault(sym, []).append((str(t.get("date") or ""), q, p))

    for arr in all_buys_by_sym.values():
        arr.sort(key=lambda x: x[0])

    out: list[dict[str, Any]] = []
    if account_filter is not None and account_filter != DEFAULT_ACCOUNT:
        # Legacy imports map to the Principal account only.
        return out

    for imp_id, txs in per_import:
        if imp_id in logged_import_ids:
            continue
        fifo: dict[str, list[list[float]]] = {}  # symbol -> [[qty, price], ...]
        for t in sorted(txs, key=lambda x: str(x.get("date") or "")):
            side = t.get("side")
            sym = str(t.get("symbol") or "").upper()
            if not sym:
                continue
            if side == "buy":
                q, p = _num(t.get("quantity")), _num(t.get("price"))
                if q > 0 and p > 0:
                    fifo.setdefault(sym, []).append([q, p])
            elif side == "sell":
                q, pr = _num(t.get("quantity")), _num(t.get("price"))
                if q <= 0 or pr <= 0:
                    continue
                rem = q
                cost = 0.0
                cost_known = 0.0
                q_list = fifo.get(sym) or []
                for lot in q_list:
                    if rem <= 1e-12:
                        break
                    take = min(lot[0], rem)
                    cost += take * lot[1]
                    cost_known += take
                    lot[0] -= take
                    rem -= take
                fifo[sym] = [l for l in q_list if l[0] > 1e-9]
                estimated = False
                if rem > 1e-9:
                    known_buys = all_buys_by_sym.get(sym) or []
                    fallback_price = known_buys[-1][2] if known_buys else (q_list[0][1] if q_list else 0.0)
                    # Also look at earliest known buy if all buys were later than this sell
                    earlier = [p for d, _, p in known_buys if d <= str(t.get("date") or "")]
                    if earlier:
                        fallback_price = earlier[-1]
                    cost += rem * fallback_price
                    estimated = True
                realized = round(q * pr - cost, 2)
                out.append({
                    "id": None, "key": f"impsell-{imp_id}-{len(out)}", "source": "import_sell",
                    "side": "sell", "symbol": sym, "quantity": q, "price": pr,
                    "amount": round(q * pr, 2), "fees": 0.0, "realized_pl": realized,
                    "lot_id": None, "dividend_id": None, "import_id": imp_id,
                    "tx_date": str(t.get("date") or "")[:10], "sgi": str(t.get("sgi") or "Non affecté"),
                    "portfolio_name": DEFAULT_ACCOUNT,
                    "note": ("Import SGI (estimation coût FIFO)" if estimated else "Import SGI"),
                    "realized_estimated": estimated,
                })
    return out


def _merged_ledger(principal_id: int, account: str | None = None) -> list[dict[str, Any]]:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        tx_rows = s.execute(
            select(models.PortfolioTransaction).where(models.PortfolioTransaction.telegram_id == principal_id)
        ).scalars().all()
        lots = s.execute(
            select(models.Portfolio).where(models.Portfolio.telegram_id == principal_id)
        ).scalars().all()
        divs = s.execute(
            select(models.PortfolioDividend).where(models.PortfolioDividend.telegram_id == principal_id)
        ).scalars().all()

    linked_lot_ids = {t.lot_id for t in tx_rows if t.side == "buy" and t.lot_id is not None}
    linked_div_ids = {t.ref_id for t in tx_rows if t.side == "dividend" and t.ref_id is not None}
    logged_import_ids = {t.import_id for t in tx_rows if t.side == "sell" and t.import_id is not None}

    items: list[dict[str, Any]] = [_tx_model_to_dict(t) for t in tx_rows]
    for l in lots:
        if l.id in linked_lot_ids:
            continue
        items.append({
            "id": None, "key": f"lot-{l.id}", "source": "lot",
            "side": "buy", "symbol": l.symbol, "quantity": float(l.quantity), "price": float(l.buy_price),
            "amount": round(float(l.quantity) * float(l.buy_price), 2), "fees": 0.0, "realized_pl": None,
            "lot_id": l.id, "dividend_id": None, "import_id": None,
            "tx_date": l.buy_date, "sgi": l.sgi or "Non affecté",
            "portfolio_name": getattr(l, "portfolio_name", None) or DEFAULT_ACCOUNT,
            "note": "Ligne d'achat (positions)",
        })
    for d in divs:
        if d.id in linked_div_ids:
            continue
        items.append({
            "id": None, "key": f"div-{d.id}", "source": "dividend",
            "side": "dividend", "symbol": d.symbol, "quantity": 0.0, "price": 0.0,
            "amount": float(d.amount), "fees": 0.0, "realized_pl": None,
            "lot_id": None, "dividend_id": d.id, "import_id": d.import_id,
            "tx_date": d.payment_date, "sgi": d.sgi or "Non affecté",
            "portfolio_name": getattr(d, "portfolio_name", None) or DEFAULT_ACCOUNT,
            "note": "Dividende perçu",
        })
    items.extend(_legacy_import_sell_items(principal_id, logged_import_ids, None))

    if account is not None:
        items = [it for it in items if (it.get("portfolio_name") or DEFAULT_ACCOUNT) == account]
    items.sort(key=lambda it: (str(it.get("tx_date") or ""), str(it.get("key"))), reverse=True)
    return items


def list_transactions(principal_id: int, account: str | None = None, side: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    items = _merged_ledger(principal_id, account)
    if side and side != "all":
        if side == "cash":
            items = [it for it in items if it["side"] in ("deposit", "withdrawal")]
        else:
            items = [it for it in items if it["side"] == side]
    limit = max(1, min(500, int(limit)))
    return items[:limit]


def delete_transaction(principal_id: int, tx_id: int) -> dict[str, Any]:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        tx = s.execute(
            select(models.PortfolioTransaction).where(
                models.PortfolioTransaction.id == int(tx_id),
                models.PortfolioTransaction.telegram_id == principal_id,
            )
        ).scalars().first()
        if tx is None:
            return {"ok": False, "status": 404, "error": "Transaction introuvable."}
        if tx.side in ("deposit", "withdrawal"):
            s.delete(tx)
            return {"ok": True, "message": "Opération de trésorerie supprimée."}
        if tx.side == "dividend":
            if tx.ref_id is not None:
                s.execute(delete(models.PortfolioDividend).where(
                    models.PortfolioDividend.id == tx.ref_id,
                    models.PortfolioDividend.telegram_id == principal_id,
                ))
            s.delete(tx)
            return {"ok": True, "message": "Dividende supprimé."}
        if tx.side == "buy" and tx.lot_id is not None:
            lot = s.execute(
                select(models.Portfolio).where(
                    models.Portfolio.id == tx.lot_id, models.Portfolio.telegram_id == principal_id
                )
            ).scalars().first()
            if lot is not None:
                if abs(float(lot.quantity) - float(tx.quantity)) > 1e-6:
                    return {"ok": False, "status": 400, "error": "Cette ligne a été modifiée ou partiellement vendue. Modifiez la ligne dans Positions pour garder le coût cohérent."}
                s.delete(lot)
            s.delete(tx)
            return {"ok": True, "message": "Ligne d'achat et opération associées supprimées."}
        return {"ok": False, "status": 400, "error": "Une vente passée ne se supprime pas isolément pour préserver la plus-value réalisée. Modifiez plutôt les lots de position si nécessaire."}


def _daily_returns_for_symbols(symbols: list[str], max_points: int = 252) -> dict[str, list[float]]:
    from app.utils._data import load_series

    out: dict[str, list[float]] = {}
    for sym in symbols:
        try:
            rows = load_series(sym, fetch_if_missing=False) or []
        except Exception:
            rows = []
        closes = [float(r["price"]) for r in rows if r.get("price")][-(max_points + 1):]
        rets = [(closes[i] / closes[i - 1] - 1.0) for i in range(1, len(closes)) if closes[i - 1] > 0]
        if rets:
            out[sym] = rets
    return out


def _context_and_dividends(principal_id: int, positions: list[dict[str, Any]], account: str | None) -> tuple[dict[str, Any], float, float]:
    """Returns (valuation_context_or_empty, est_annual_dividends_fcfa, est_yield_pct)."""
    raw_by_sym: dict[str, dict[str, Any]] = {}
    medians: dict[str, Any] = {}
    ctx: dict[str, Any] = {}
    try:
        from app.services import valuation

        ctx = valuation.get_context() or {}
        raw_by_sym = ctx.get("raw") or {}
        medians = ctx.get("market_medians") or {}
    except Exception as e:
        logger.debug("valuation context unavailable in portfolio pro: %s", e)
    est_div = 0.0
    known_w_val = 0.0
    div_on_known_val = 0.0
    for p in positions:
        if p.get("asset_type") == "bond":
            continue
        raw = raw_by_sym.get(p["symbol"]) or {}
        dps = raw.get("dividend")
        val = _pos_value(p)
        if dps is not None and float(dps) > 0:
            est_div += float(dps) * float(p.get("quantity") or 0.0)
            div_on_known_val += val
        if raw:
            known_w_val += val
    total_val = sum(_pos_value(p) for p in positions)
    y_pct = (est_div / total_val * 100.0) if total_val > 0 and est_div > 0 else None
    return {"raw": raw_by_sym, "medians": medians}, est_div, y_pct


def build_portfolio_overview(
    principal_id: int,
    account: str | None = None,
    *,
    broker_fee_pct: float = DEFAULT_BROKER_FEE_PCT,
    irvm_pct: float = DEFAULT_IRVM_PCT,
    dividends_are_gross: bool = False,
) -> dict[str, Any]:
    db_migrate.ensure_schema()
    accounts = list_accounts(principal_id)
    selected = _clean_name(account) if account else None
    account_names = {a["name"] for a in accounts}
    if selected and selected not in account_names:
        selected = DEFAULT_ACCOUNT

    positions = _positions_for_account(principal_id, selected)
    positions_value = sum(_pos_value(p) for p in positions)
    total_cost = sum(float(p.get("total_cost") or 0.0) for p in positions)
    unrealized_pl = round(sum((p["gain_loss_fcfa"] if p.get("gain_loss_fcfa") is not None else 0.0) for p in positions), 2)

    all_tx = list_transactions(principal_id, account=selected, side=None, limit=500)
    sell_items = [it for it in all_tx if it["side"] == "sell"]
    realized_pl = round(sum(float(it.get("realized_pl") or 0.0) for it in sell_items), 2)
    realized_estimated = any(bool(it.get("realized_estimated")) for it in sell_items)

    # Authoritative dividend sum from portfolio_dividends (single source of truth)
    with db_engine.session_scope() as s:
        dq = select(func.coalesce(func.sum(models.PortfolioDividend.amount), 0.0)).where(
            models.PortfolioDividend.telegram_id == principal_id
        )
        if selected is not None:
            dq = dq.where(models.PortfolioDividend.portfolio_name == selected)
        dividends_received = float(s.execute(dq).scalar_one() or 0.0)

        # Cash flows from ledger deposit/withdrawal rows only (never from merged legacy lots)
        cq = select(models.PortfolioTransaction.side, func.coalesce(func.sum(models.PortfolioTransaction.amount), 0.0)).where(
            models.PortfolioTransaction.telegram_id == principal_id,
            models.PortfolioTransaction.side.in_(("deposit", "withdrawal")),
        )
        if selected is not None:
            cq = cq.where(models.PortfolioTransaction.portfolio_name == selected)
        cq = cq.group_by(models.PortfolioTransaction.side)
        cash_rows = dict(s.execute(cq).all())
    deposits = float(cash_rows.get("deposit") or 0.0)
    withdrawals = float(cash_rows.get("withdrawal") or 0.0)
    has_cash_flows = deposits > 0 or withdrawals > 0

    # Securities net cash flows for cash balance estimation
    buy_cash = sum(it["amount"] + (it.get("fees") or 0.0) for it in all_tx if it["side"] == "buy")
    sell_cash = sum(it["amount"] - (it.get("fees") or 0.0) for it in sell_items)
    cash_balance = (deposits - withdrawals - buy_cash + sell_cash + dividends_received) if has_cash_flows else None
    total_wealth = positions_value + (cash_balance or 0.0)

    total_gain = round(unrealized_pl + realized_pl + dividends_received, 2)
    invested_capital = total_cost + sum(max(0.0, it["amount"] - float(it.get("realized_pl") or 0.0)) for it in sell_items)
    total_gain_pct = round(total_gain / invested_capital * 100.0, 2) if invested_capital > 0 else None

    # Fees actually entered on ledger transactions
    fees_recorded = round(sum(float(it.get("fees") or 0.0) for it in all_tx), 2)

    # Brut / Net estimate (Net deducts estimated SGI exit commission on positions
    # and optional IRVM on dividends when dividends are declared gross)
    fee_rate = max(0.0, min(5.0, _num(broker_fee_pct, DEFAULT_BROKER_FEE_PCT))) / 100.0
    est_exit_fees = positions_value * fee_rate
    irvm_deduction = (dividends_received * _num(irvm_pct, DEFAULT_IRVM_PCT) / 100.0) if dividends_are_gross else 0.0
    net_unrealized = unrealized_pl - est_exit_fees
    net_dividends = dividends_received - irvm_deduction
    net_total_gain = round(net_unrealized + realized_pl + net_dividends, 2)

    # XIRR annualized return
    today = date.today()
    flows: list[tuple[date, float]] = []
    if has_cash_flows:
        with db_engine.session_scope() as s:
            flow_q = select(models.PortfolioTransaction.side, models.PortfolioTransaction.amount, models.PortfolioTransaction.tx_date).where(
                models.PortfolioTransaction.telegram_id == principal_id,
                models.PortfolioTransaction.side.in_(("deposit", "withdrawal")),
            )
            if selected is not None:
                flow_q = flow_q.where(models.PortfolioTransaction.portfolio_name == selected)
            for side_v, amt_v, date_v in s.execute(flow_q).all():
                try:
                    d = date.fromisoformat(str(date_v)[:10])
                except ValueError:
                    continue
                flows.append((d, -float(amt_v) if side_v == "deposit" else float(amt_v)))
        flows.append((today, total_wealth))
    else:
        for it in all_tx:
            try:
                d = date.fromisoformat(str(it["tx_date"])[:10])
            except (KeyError, ValueError):
                continue
            if it["side"] == "buy":
                flows.append((d, -(it["amount"] + (it.get("fees") or 0.0))))
            elif it["side"] == "sell":
                flows.append((d, max(0.0, it["amount"] - (it.get("fees") or 0.0))))
        with db_engine.session_scope() as s:
            dv_q = select(models.PortfolioDividend.amount, models.PortfolioDividend.payment_date).where(
                models.PortfolioDividend.telegram_id == principal_id
            )
            if selected is not None:
                dv_q = dv_q.where(models.PortfolioDividend.portfolio_name == selected)
            for amt_v, date_v in s.execute(dv_q).all():
                try:
                    flows.append((date.fromisoformat(str(date_v)[:10]), float(amt_v)))
                except ValueError:
                    continue
        flows.append((today, positions_value))
    xirr_rate = xirr(flows)
    annualized_pct = round(xirr_rate * 100.0, 2) if xirr_rate is not None else None

    # Concentration, sector weights, expected dividends & valuation context
    ctx, est_annual_div, est_div_yield = _context_and_dividends(principal_id, positions, selected)
    raw_by_sym = ctx.get("raw") or {}
    market_medians = ctx.get("medians") or {}
    sector_weights: dict[str, float] = {}
    for p in positions:
        sec = (p.get("sector") or "").strip() or ("Obligations" if p.get("asset_type") == "bond" else "Autres")
        sector_weights[sec] = sector_weights.get(sec, 0.0) + _pos_value(p)
    sector_breakdown = [
        {"sector": sec, "value_fcfa": round(val, 2), "weight_pct": round(val / positions_value * 100.0, 2) if positions_value > 0 else 0.0}
        for sec, val in sorted(sector_weights.items(), key=lambda kv: -kv[1])
    ]
    w_per_num = w_per_w = 0.0
    for p in positions:
        per = (raw_by_sym.get(p["symbol"]) or {}).get("per")
        w = _pos_value(p) / positions_value if positions_value > 0 else 0.0
        if per and 1.0 <= float(per) <= 60.0:
            w_per_num += float(per) * w
            w_per_w += w
    analytics = {
        "sector_breakdown": sector_breakdown,
        "top1_weight_pct": round(max((p["weight_pct"] for p in positions), default=0.0), 2) if positions else None,
        "sectors_count": len(sector_breakdown),
        "est_annual_dividends_fcfa": round(est_annual_div, 2),
        "est_dividend_yield_pct": round(est_div_yield, 2) if est_div_yield is not None else None,
        "weighted_per": round(w_per_num / w_per_w, 2) if w_per_w > 0.2 else None,
    }

    # Portfolio AI score (4 x 25)
    daily_rets = _daily_returns_for_symbols([p["symbol"] for p in positions])
    ai_score = compute_portfolio_ai_score(positions, raw_by_sym, market_medians, daily_rets)

    # Goal
    goal_row: dict[str, Any] | None = None
    goal_name = selected or DEFAULT_ACCOUNT
    with db_engine.session_scope() as s:
        acc = s.execute(
            select(models.PortfolioAccount).where(
                models.PortfolioAccount.telegram_id == principal_id,
                models.PortfolioAccount.name == goal_name,
            )
        ).scalars().first()
        if acc is not None:
            goal_row = {
                "goal_type": acc.goal_type or "capital",
                "target_amount": acc.target_amount,
                "target_date": acc.target_date or "",
                "expected_return_pct": acc.expected_return_pct if acc.expected_return_pct is not None else 8.0,
            }
    goal_row = goal_row or {"goal_type": "capital", "target_amount": None, "target_date": "", "expected_return_pct": 8.0}
    goal = compute_goal(
        goal_row["goal_type"], goal_row.get("target_amount"), goal_row.get("target_date"),
        positions_value, est_annual_div, est_div_yield, goal_row.get("expected_return_pct", 8.0),
    )

    bilans_list = compute_monthly_bilans(principal_id, selected, months=12)

    net_note = (
        f"Estimation nette : déduction de {broker_fee_pct:g} % de frais SGI indicatifs de liquidation sur les positions"
        + (f" et de {irvm_pct:g} % d'IRVM sur les dividendes bruts saisis" if dividends_are_gross else " (dividendes supposés déjà nets d'IRVM — activez 'dividendes bruts' sinon)")
        + ". Estimation indicative : chaque SGI applique sa grille tarifaire."
    )

    return {
        "account": selected or "Tous les portefeuilles",
        "accounts": accounts,
        "positions": positions,
        "summary": {
            "total_value_fcfa": round(positions_value, 2),
            "cash_balance_fcfa": round(cash_balance, 2) if cash_balance is not None else None,
            "total_wealth_fcfa": round(total_wealth, 2),
            "total_cost_fcfa": round(total_cost, 2),
            "gain_loss_fcfa": unrealized_pl,
            "positions_count": len(positions),
            "deposits_fcfa": round(deposits, 2),
            "withdrawals_fcfa": round(withdrawals, 2),
        },
        "performance": {
            "gross": {
                "unrealized_pl_fcfa": unrealized_pl,
                "realized_pl_fcfa": realized_pl,
                "dividends_received_fcfa": round(dividends_received, 2),
                "total_gain_fcfa": total_gain,
                "total_gain_pct": total_gain_pct,
                "annualized_return_pct": annualized_pct,
                "invested_capital_fcfa": round(invested_capital, 2),
            },
            "net": {
                "unrealized_pl_fcfa": round(net_unrealized, 2),
                "realized_pl_fcfa": realized_pl,
                "dividends_received_fcfa": round(net_dividends, 2),
                "total_gain_fcfa": net_total_gain,
                "total_gain_pct": round(net_total_gain / invested_capital * 100.0, 2) if invested_capital > 0 else None,
                "estimated_exit_fees_fcfa": round(est_exit_fees, 2),
                "estimated_irvm_fcfa": round(irvm_deduction, 2),
            },
            "fees_recorded_fcfa": fees_recorded,
            "broker_fee_pct": _num(broker_fee_pct, DEFAULT_BROKER_FEE_PCT),
            "irvm_pct": _num(irvm_pct, DEFAULT_IRVM_PCT),
            "dividends_are_gross": bool(dividends_are_gross),
            "realized_estimated": realized_estimated,
            "net_note": net_note,
            "annualized_note": (
                "Rendement annualisé pondéré par les flux de trésorerie (XIRR) calculé sur dépôts/retraits et valeur totale du portefeuille."
                if has_cash_flows else
                "Rendement annualisé pondéré par les flux (XIRR) calculé sur les achats, ventes, dividendes perçus et la valeur actuelle des positions. Indisponible sous ~14 jours d'historique ou flux non signés."
            ),
        },
        "ai_score": ai_score,
        "analytics": analytics,
        "goal": goal,
        "bilans": bilans_list,
        "transactions": all_tx[:100],
    }


def compute_monthly_bilans(principal_id: int, account: str | None = None, months: int = 12) -> list[dict[str, Any]]:
    """Monthly statements at local closing prices, adjusted for external flows (Modified Dietz).

    Reconstructs historical holdings from ledger buys/sells (so lots later sold still count in prior
    months, and buys never count as gains) plus open manual/legacy lots lacking a buy ledger row.
    When cash deposits/withdrawals exist, tracks total wealth (positions + cash balance) with
    deposits/withdrawals as external flows; otherwise tracks securities value with net purchases as
    external flows and dividends received included in income.
    """
    from app.utils._data import load_price_on_or_before

    db_migrate.ensure_schema()
    selected = _clean_name(account) if account else None
    with db_engine.session_scope() as s:
        lot_q = select(models.Portfolio).where(models.Portfolio.telegram_id == principal_id)
        tx_q = select(models.PortfolioTransaction).where(models.PortfolioTransaction.telegram_id == principal_id)
        div_q = select(models.PortfolioDividend.payment_date, models.PortfolioDividend.amount).where(
            models.PortfolioDividend.telegram_id == principal_id
        )
        if selected is not None:
            lot_q = lot_q.where(models.Portfolio.portfolio_name == selected)
            tx_q = tx_q.where(models.PortfolioTransaction.portfolio_name == selected)
            div_q = div_q.where(models.PortfolioDividend.portfolio_name == selected)
        lots = list(s.execute(lot_q).scalars().all())
        txs = list(s.execute(tx_q).scalars().all())
        div_rows = list(s.execute(div_q).all())

    buy_lot_ids = {t.lot_id for t in txs if t.side == "buy" and t.lot_id is not None}

    # (date_iso, symbol, qty_delta, cash_delta_on_broker_cash, unit_buy_price_for_fallback)
    pos_events: list[tuple[str, str, float, float, float | None]] = []
    cash_ext: list[tuple[str, float]] = []
    for t in txs:
        d = str(t.tx_date or "")[:10]
        if not d:
            continue
        if t.side in ("buy", "sell") and t.symbol and float(t.quantity or 0.0) > 0:
            sym = str(t.symbol).upper()
            q = float(t.quantity)
            amt = float(t.amount or 0.0) or (q * float(t.price or 0.0))
            fees = float(t.fees or 0.0)
            if t.side == "buy":
                unit = float(t.price or 0.0) or (amt / q)
                pos_events.append((d, sym, q, -(amt + fees), unit))
            else:
                pos_events.append((d, sym, -q, amt - fees, None))
        elif t.side == "deposit":
            cash_ext.append((d, float(t.amount or 0.0)))
        elif t.side == "withdrawal":
            cash_ext.append((d, -float(t.amount or 0.0)))

    open_now_by_sym: dict[str, float] = {}
    for l in lots:
        sym = str(l.symbol).upper()
        open_now_by_sym[sym] = open_now_by_sym.get(sym, 0.0) + float(l.quantity)
    ledger_net_by_sym: dict[str, float] = {}
    for _, sym, qd, _, _ in pos_events:
        ledger_net_by_sym[sym] = ledger_net_by_sym.get(sym, 0.0) + qd

    untracked_by_sym: dict[str, list[Any]] = {}
    for l in lots:
        if l.id not in buy_lot_ids:
            untracked_by_sym.setdefault(str(l.symbol).upper(), []).append(l)
    for sym, sym_lots in untracked_by_sym.items():
        residual = max(0.0, open_now_by_sym.get(sym, 0.0) - ledger_net_by_sym.get(sym, 0.0))
        for l in sorted(sym_lots, key=lambda x: str(x.buy_date), reverse=True):
            if residual <= 1e-9:
                break
            take = min(float(l.quantity), residual)
            if take <= 1e-9:
                continue
            residual -= take
            bprice = float(l.buy_price or 0.0)
            pos_events.append((str(l.buy_date)[:10], sym, take, -(take * bprice), bprice))

    div_by_date = [(str(pd or "")[:10], float(amt or 0.0)) for pd, amt in div_rows if str(pd or "")[:10]]
    if not pos_events and not cash_ext:
        return []

    today = date.today()
    has_cash_flows = any(abs(a) > 1e-9 for _, a in cash_ext)
    pos_events.sort(key=lambda e: e[0])

    month_ends: list[date] = []
    y, m = today.year, today.month
    for _ in range(max(1, min(36, months))):
        nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        month_ends.append(nxt - timedelta(days=1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    month_ends.reverse()

    price_cache: dict[tuple[str, str], float | None] = {}

    def price_at(sym: str, d: date, fallback: float) -> float:
        key = (sym, d.isoformat())
        if key not in price_cache:
            try:
                row = load_price_on_or_before(sym, d, lookback_days=10, fetch_if_missing=False)
            except Exception:
                row = None
            price_cache[key] = float(row["price"]) if row and row.get("price") else None
        return price_cache[key] if price_cache[key] is not None else fallback

    def pos_value_at(d: date) -> tuple[float, int]:
        d_iso = min(d, today).isoformat()
        qty: dict[str, float] = {}
        buy_cost: dict[str, float] = {}
        buy_qty: dict[str, float] = {}
        for ed, sym, qd, _, bprice in pos_events:
            if ed > d_iso:
                break
            qty[sym] = qty.get(sym, 0.0) + qd
            if qd > 0 and bprice is not None:
                buy_cost[sym] = buy_cost.get(sym, 0.0) + qd * bprice
                buy_qty[sym] = buy_qty.get(sym, 0.0) + qd
        total = 0.0
        count = 0
        for sym, q in qty.items():
            if q <= 1e-9:
                continue
            fallback = (buy_cost[sym] / buy_qty[sym]) if buy_qty.get(sym, 0.0) > 0 else 0.0
            total += price_at(sym, min(d, today), fallback) * q
            count += 1
        return total, count

    def cash_at(d: date) -> float:
        d_iso = min(d, today).isoformat()
        c = sum(a for dt, a in cash_ext if dt <= d_iso)
        c += sum(a for dt, a in div_by_date if dt <= d_iso)
        c += sum(cd for ed, _, _, cd, _ in pos_events if ed <= d_iso)
        return c

    out: list[dict[str, Any]] = []
    for me in month_ends:
        month_start = me.replace(day=1)
        end_d = min(me, today)
        if end_d < month_start:
            continue
        end_iso = end_d.isoformat()
        if not any(ed <= end_iso for ed, *_ in pos_events):
            continue
        start_d = month_start - timedelta(days=1)
        start_pos, _ = pos_value_at(start_d)
        end_pos, n_pos = pos_value_at(end_d)
        m_start_iso = month_start.isoformat()
        div_sum = sum(a for dt, a in div_by_date if m_start_iso <= dt <= end_iso)
        net_dep = sum(a for dt, a in cash_ext if m_start_iso <= dt <= end_iso)

        if has_cash_flows:
            start_val = start_pos + cash_at(start_d)
            end_val = end_pos + cash_at(end_d)
            flows = [(date.fromisoformat(dt), a) for dt, a in cash_ext if m_start_iso <= dt <= end_iso]
            net_flow = net_dep
            change = end_val - start_val - net_flow
        else:
            start_val = start_pos
            end_val = end_pos
            flows = [
                (date.fromisoformat(ed), -cd)
                for ed, _, _, cd, _ in pos_events
                if m_start_iso <= ed <= end_iso
            ]
            net_flow = sum(a for _, a in flows)
            change = end_val - start_val - net_flow + div_sum

        period_days = max(1, (end_d - month_start).days + 1)
        denom = start_val + sum(a * ((period_days - (fd - month_start).days) / period_days) for fd, a in flows)
        change_pct = round(change / denom * 100.0, 2) if denom > 1e-6 else None
        label = f"{MONTH_NAMES_FR[me.month - 1]} {me.year}"
        out.append({
            "month": me.strftime("%Y-%m"),
            "label": label,
            "period_type": "month",
            "basis": "wealth" if has_cash_flows else "securities",
            "start_value_fcfa": round(start_val, 2),
            "end_value_fcfa": round(end_val, 2),
            "change_fcfa": round(change, 2),
            "change_pct": change_pct,
            "dividends_fcfa": round(div_sum, 2),
            "net_deposits_fcfa": round(net_dep, 2),
            "net_flows_fcfa": round(net_flow, 2),
            "positions_count": n_pos,
        })
    return out
