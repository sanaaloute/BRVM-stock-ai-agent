"""Pure evaluation rules for multi-type investor alerts.

Supports:
- price       : cours atteint un prix cible (above/below target_price FCFA)
- change_pct  : variation du jour dépasse un seuil (en %, signé)
- volume      : volume quotidien dépasse un seuil (en titres)
- rsi         : RSI(14) au-dessus / en dessous d'un seuil (0–100)
- sma         : cours au-dessus / en dessous d'une moyenne mobile (indicator = période)
- sma_cross   : croisement MM50 / MM200 (above = golden cross, below = death cross)
- per         : PER inférieur / supérieur à un seuil (x)
- undervalued : potentiel vers la juste valeur supérieur à un seuil (%)

Never raises. Returns (triggered, message_fr, observed_value).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

ALERT_TYPES = ("price", "change_pct", "volume", "rsi", "sma", "sma_cross", "per", "undervalued")
FREQUENCIES = ("once", "daily")
SMA_PERIODS = (10, 20, 30, 50, 100, 200)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _fmt(x: float | None, dec: int = 1) -> str:
    if x is None:
        return "—"
    s = f"{x:.{dec}f}"
    s = s.replace(".", ",")
    return s


def _money(x: float | None) -> str:
    if x is None:
        return "—"
    if abs(x - round(x)) < 1e-6:
        return f"{int(round(x)):,}".replace(",", " ")
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def _signed_pct(x: float | None) -> str:
    if x is None:
        return "—"
    sign = "+" if x > 0 else ""
    return f"{sign}{_fmt(x, 1)} %"


def describe_alert(alert: dict[str, Any]) -> str:
    """Short French human description of the alert condition (for lists & UI)."""
    t = (alert.get("alert_type") or "price").strip().lower()
    d = (alert.get("direction") or "above").strip().lower()
    target = _num(alert.get("target_price")) or 0.0
    above = d == "above"
    if t == "price":
        return f"Cours {'≥' if above else '≤'} {_money(target)} FCFA"
    if t == "change_pct":
        return f"Variation du jour {'≥' if above else '≤'} {_signed_pct(target)}"
    if t == "volume":
        return f"Volume du jour {'≥' if above else '≤'} {_money(target)} titres"
    if t == "rsi":
        return f"RSI (14) {'≥' if above else '≤'} {_fmt(target, 0)}"
    if t == "sma":
        per = (alert.get("indicator") or "50").strip()
        return f"Cours {'au-dessus' if above else 'en dessous'} de la MM{per}"
    if t == "sma_cross":
        return "Golden cross MM50 > MM200" if above else "Death cross MM50 < MM200"
    if t == "per":
        return f"PER {'≥' if above else '≤'} {_fmt(target, 1)}x"
    if t == "undervalued":
        return f"Potentiel juste valeur ≥ {_fmt(target, 0)} %"
    return f"{t} ({d} {target:g})"


def alert_type_label_fr(alert_type: str) -> str:
    return {
        "price": "Cours cible",
        "change_pct": "Variation du jour",
        "volume": "Volume",
        "rsi": "RSI",
        "sma": "Moyenne mobile",
        "sma_cross": "Croisement MM50/MM200",
        "per": "PER",
        "undervalued": "Sous-évaluation",
    }.get((alert_type or "price").lower(), "Cours cible")


def _sma_for_period(symbol: str, period: int, deps: dict) -> float | None:
    cache = deps.setdefault("_sma_cache", {})
    key = (symbol, period)
    if key in cache:
        return cache[key]
    val = None
    try:
        from app.utils._data import load_series

        rows = load_series(symbol, fetch_if_missing=False)
        closes = [float(r["price"]) for r in (rows or []) if r.get("price") and r["price"] > 0]
        if len(closes) >= period:
            val = sum(closes[-period:]) / period
    except Exception as e:
        logger.debug("SMA compute failed for %s/%s: %s", symbol, period, e)
    cache[key] = val
    return val


def _deps_price(symbol: str, deps: dict[str, Any]) -> tuple[float | None, dict[str, Any]]:
    q = (deps.get("quotes") or {}).get(symbol)
    if isinstance(q, dict):
        p = _num(q.get("price")) or _num(q.get("cours_actuel")) or _num(q.get("cours_veille"))
        return p, q
    prices = deps.get("prices")
    if isinstance(prices, dict) and symbol in prices:
        p = _num(prices[symbol])
        return p, {"price": p}
    try:
        from app.utils import user_db

        p = _num(user_db.current_price(symbol))
        return p, {"price": p}
    except Exception:
        return None, {}


def _technical(symbol: str, deps: dict[str, Any]) -> dict[str, Any]:
    tc = deps.setdefault("_tech_cache", {})
    if symbol not in tc:
        try:
            from app.services.technicals import technical_indicators

            tc[symbol] = technical_indicators(symbol) or {}
        except Exception as e:
            logger.debug("technical_indicators failed for %s: %s", symbol, e)
            tc[symbol] = {}
    return tc[symbol]


def _valuation(symbol: str, deps: dict[str, Any]) -> dict[str, Any]:
    vc = deps.setdefault("_val_cache", {})
    if symbol not in vc:
        try:
            from app.services import valuation

            vc[symbol] = valuation.valuation_for_symbol(symbol) or {}
        except Exception as e:
            logger.debug("valuation_for_symbol failed for %s: %s", symbol, e)
            vc[symbol] = {}
    return vc[symbol]


def evaluate_alert(alert: dict[str, Any], deps: dict[str, Any] | None = None) -> tuple[bool, str, float | None]:
    """Evaluate one alert dict -> (triggered, French message, observed value)."""
    deps = deps if deps is not None else {}
    sym = (alert.get("symbol") or "").strip().upper()
    atype = (alert.get("alert_type") or "price").strip().lower()
    direction = (alert.get("direction") or "above").strip().lower()
    above = direction != "below"
    target = _num(alert.get("target_price")) or 0.0
    note = (alert.get("note") or "").strip()[:100]
    names = deps.get("names") or {}
    label = f"{sym} ({names[sym]})" if names.get(sym) and names[sym] != sym else sym

    triggered = False
    observed: float | None = None
    core_msg = ""

    try:
        if atype in ("price", "change_pct", "volume"):
            price, q = _deps_price(sym, deps)
            if atype == "price":
                observed = price
                if price is not None:
                    triggered = (price >= target) if above else (price <= target)
                cond = f"{'au-dessus de' if above else 'sous le'} seuil de {_money(target)} F CFA"
                core_msg = f"{label} est à {_money(price)} F CFA ({cond})."
            elif atype == "change_pct":
                var = _num(q.get("variation_pct"))
                if var is None and price is not None:
                    prev = _num(q.get("prev_price")) or _num(q.get("cours_veille"))
                    if prev and prev > 0:
                        var = (price - prev) / prev * 100.0
                observed = var
                if var is not None:
                    triggered = (var >= target) if above else (var <= target)
                core_msg = f"Variation du jour de {label} : {_signed_pct(var)} (seuil {_signed_pct(target)})."
            elif atype == "volume":
                vol = _num(q.get("volume"))
                observed = vol
                if vol is not None:
                    triggered = (vol >= target) if above else (vol <= target)
                core_msg = f"Volume échangé sur {label} : {_money(vol)} titres (seuil {_money(target)} titres)."

        elif atype == "rsi":
            t = _technical(sym, deps)
            rsi_v = _num((t.get("stats") or {}).get("rsi_14"))
            observed = rsi_v
            if rsi_v is not None:
                triggered = (rsi_v >= target) if above else (rsi_v <= target)
            core_msg = f"RSI (14) de {label} à {_fmt(rsi_v, 1)} (seuil {'≥' if above else '≤'} {_fmt(target, 0)})."

        elif atype == "sma":
            ind_raw = (alert.get("indicator") or "50").strip()
            try:
                period = int(float(ind_raw))
            except ValueError:
                period = 50
            sma_v = _sma_for_period(sym, period, deps)
            price, _ = _deps_price(sym, deps)
            observed = price
            if sma_v is not None and price is not None and price > 0:
                triggered = (price >= sma_v) if above else (price <= sma_v)
            core_msg = (
                f"{label} cote à {_money(price)} F CFA, "
                f"{'au-dessus' if above else 'en dessous'} de sa MM{period} ({_money(sma_v)} F CFA)."
            )

        elif atype == "sma_cross":
            t = _technical(sym, deps)
            st = t.get("stats") or {}
            sma50, sma200 = _num(st.get("sma50")), _num(st.get("sma200"))
            observed = sma50
            if sma50 is not None and sma200 is not None:
                triggered = (sma50 >= sma200) if above else (sma50 <= sma200)
            kind = "Golden cross (MM50 au-dessus de MM200)" if above else "Death cross (MM50 sous MM200)"
            core_msg = (
                f"{kind} sur {label} : MM50 = {_money(sma50)} F CFA, MM200 = {_money(sma200)} F CFA "
                " (croisement confirmé)."
            )

        elif atype == "per":
            v = _valuation(sym, deps)
            per = _num((v.get("multiples") or {}).get("per"))
            observed = per
            if per is not None and per > 0:
                triggered = (per >= target) if above else (per <= target)
            core_msg = f"PER de {label} à {_fmt(per, 2)}x (seuil {'≥' if above else '≤'} {_fmt(target, 1)}x)."

        elif atype == "undervalued":
            v = _valuation(sym, deps)
            up = _num(v.get("upside_pct"))
            observed = up
            if up is not None:
                triggered = (up >= target) if above else (up <= target)
            fv = _num(v.get("fair_value"))
            core_msg = (
                f"{label} présente un potentiel vers sa juste valeur de {_signed_pct(up)} "
                f"(juste valeur estimée {_money(fv)} F CFA, seuil {_signed_pct(target)})."
            )
        else:
            return False, "", None
    except Exception as e:  # noqa: BLE001 - never let a broken metric crash the job
        logger.debug("evaluate_alert failed (%s): %s", sym, e)
        return False, "", None

    msg = f"Alerte {label} : {core_msg}"
    if note:
        msg += f" — Note : {note}"
    return triggered, msg, observed
