"""Deterministic investor-style scorecards (educational filters).

Four mechanical grids inspired by well-known investment philosophies:
- Value (inspiré de Benjamin Graham)
- GARP (inspiré de Peter Lynch)
- Qualité & avantage compétitif (inspiré de Warren Buffett)
- Discipline de rendement (inspirée de Robert G. Higgins)

These are rule-based educational filters over local cached fundamentals — never
the actual opinions of those investors, nor personalized financial advice.
Pure Python, zero LLM / zero network calls of their own. Missing inputs yield
status "na" (excluded from the denominator, never silently counted as passes).
"""
from __future__ import annotations

import statistics
from typing import Any


DISCLAIMER = (
    "Grilles mécaniques éducatives inspirées de philosophies d'investissement "
    "célèbres, appliquées aux comptes disponibles localement. Il ne s'agit ni de "
    "l'opinion réelle de ces investisseurs, ni d'une recommandation personnalisée."
)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    s = str(v).strip().replace("\xa0", " ").replace("\u202f", " ").replace(" ", "").replace(",", ".")
    try:
        f = float(s)
        return f if f == f else None
    except ValueError:
        return None


def _fmt(x: float | None, dec: int = 1, suffix: str = "") -> str:
    if x is None:
        return "—"
    s = f"{x:.{dec}f}".replace(".", ",")
    return f"{s}{suffix}" if suffix else s


def _crit(key: str, label: str, value_disp: str, rule: str, status: str, detail: str) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "value": value_disp,
        "rule": rule,
        "status": status,  # pass | neutral | fail | na
        "detail": detail,
    }


def _band_status(value: float | None, good: float, warn: float, *, higher_better: bool = True, na_on_missing: bool = True) -> str:
    if value is None:
        return "na" if na_on_missing else "fail"
    if higher_better:
        if value >= good:
            return "pass"
        if value >= warn:
            return "neutral"
        return "fail"
    if value <= good:
        return "pass"
    if value <= warn:
        return "neutral"
    return "fail"


def _earnings_streak(fin: dict | None, raw: dict[str, Any]) -> tuple[int, int]:
    """(positive_years, total_years) over up to 5 latest annual net income values."""
    vals: list[float] = []
    if isinstance(fin, dict):
        inc = ((fin.get("income_statement") or {}).get("metrics") or {})
        series = (inc.get("net_income") or {}).get("values") or {}
        for yr in sorted(series.keys(), reverse=True)[:5]:
            v = _num(series[yr])
            if v is not None:
                vals.append(v)
    if not vals:
        per_series = raw.get("per_series") or {}
        for yr in sorted(per_series.keys(), reverse=True)[:5]:
            v = _num(per_series[yr])
            if v is not None:
                vals.append(v)
    if not vals and raw.get("eps") is not None:
        vals = [float(raw["eps"])]
    pos = sum(1 for v in vals if v > 0)
    return pos, len(vals)


def _dividend_stats(raw: dict[str, Any]) -> tuple[int, int]:
    dseq = raw.get("dividend_series") or {}
    years = sorted(dseq.keys())
    if not years:
        div = _num(raw.get("dividend"))
        if div and div > 0:
            return 1, 0
        return 0, 0
    cuts = 0
    prev = None
    for y in years:
        v = _num(dseq[y])
        if v is None:
            continue
        if prev is not None and v < prev * 0.95:
            cuts += 1
        prev = v
    return len(years), cuts


def score_graham(raw: dict[str, Any], fin: dict | None, upside_pct: float | None) -> dict[str, Any]:
    bank = bool(raw.get("is_bank"))
    per = _num(raw.get("per"))
    pbr = _num(raw.get("pbr"))
    eps = _num(raw.get("eps"))
    pos_y, tot_y = _earnings_streak(fin, raw)
    g_eps = (_num(raw.get("eps_cagr3")) * 100.0) if _num(raw.get("eps_cagr3")) is not None else None
    div_yrs, _ = _dividend_stats(raw)

    if per is None or eps is None:
        st_per, per_txt = "na", "—"
    elif eps <= 0 or per <= 0:
        st_per, per_txt = "fail", f"{_fmt(per, 1, 'x')}" if per else "BPA ≤ 0"
    else:
        st_per = _band_status(per, 15.0, 20.0, higher_better=False)
        per_txt = _fmt(per, 1, "x")

    peg_pe_pbr = (per * pbr) if (per and pbr and per > 0 and pbr > 0) else None
    st_combo = _band_status(peg_pe_pbr, 22.5, 28.0, higher_better=False)

    st_pbr = _band_status(pbr, 1.5, 2.5, higher_better=False) if (pbr and pbr > 0) else ("fail" if pbr is not None else "na")

    if tot_y == 0:
        st_hist = "na"
    elif tot_y >= 4 and pos_y == tot_y:
        st_hist = "pass"
    elif tot_y >= 3 and pos_y >= tot_y - 1:
        st_hist = "neutral"
    else:
        st_hist = "fail"

    st_g = _band_status(g_eps, 3.0, 0.0, higher_better=True)

    if div_yrs == 0:
        st_div = "fail" if (raw.get("dividend") == 0 or raw.get("dividend_series") is not None) else "na"
        if raw.get("dividend") and raw["dividend"] > 0:
            st_div, div_disp = "neutral", "1 an (BPA courant)"
        else:
            div_disp = "Aucun" if st_div == "fail" else "—"
    else:
        div_disp = f"{div_yrs} ans"
        st_div = "pass" if div_yrs >= 3 else "neutral"

    ndte = _num(raw.get("net_debt_to_equity_pct"))
    solv = _num(raw.get("solvency_pct"))
    if bank:
        ref_solv = solv if solv is not None else _num(raw.get("roa_pct"))
        if solv is not None:
            st_fin = _band_status(solv, 12.5, 11.5, higher_better=True)
            fin_txt, fin_rule = _fmt(solv, 1, " %"), "Solvabilité ≥ 12,5 % (banque)"
            fin_det = "Ratio prudentiel bancaire (levier industriel non applicable)."
        else:
            st_fin = "na"
            fin_txt, fin_rule = "—", "Solvabilité (banque)"
            fin_det = "Ratio de solvabilité non disponible."
    else:
        st_fin = _band_status(ndte, 50.0, 80.0, higher_better=False) if ndte is not None else "na"
        fin_txt, fin_rule = _fmt(ndte, 1, " %"), "Dette nette / capitaux propres ≤ 50 %"
        fin_det = "Graham privilégie des bilans peu endettés qui survivent aux cycles." + (" Négatif = trésorerie nette." if (ndte is not None and ndte < 0) else "")

    st_up = _band_status(upside_pct, 15.0, 0.0, higher_better=True)
    up_disp = f"{upside_pct:+.1f} %".replace(".", ",") if upside_pct is not None else "—"

    crits = [
        _crit("per", "PER modéré", per_txt, "PER entre 1x et 15x", st_per,
              "Un multiple élevé exige une croissance exceptionnelle qui peut ne pas se réaliser."),
        _crit("pe_pb_combo", "Produit PER × PBR", _fmt(peg_pe_pbr, 1), "PER × PBR ≤ 22,5", st_combo,
              "Double filtre de Graham : on paie à la fois un prix raisonnable sur le bénéfice et l'actif comptable."),
        _crit("pbr", "PBR (prix / valeur comptable)", _fmt(pbr, 2, "x"), "PBR ≤ 1,5x (toléré ≤ 2,5x)", st_pbr,
              "Payer proche de l'actif net limites les pertes en cas de déception."),
        _crit("earnings_stability", "Stabilité des bénéfices", f"{pos_y}/{tot_y} exercices positifs" if tot_y else "—",
              "Bénéfices nets positifs ≥ 4 ans", st_hist,
              "Capacité à rester rentable au fil des exercices récents."),
        _crit("earnings_growth", "Croissance du BPA (3 ans)", _fmt(g_eps, 1, " %"), "BPA en croissance (≥ 0 %, idéal ≥ 3 %/an)", st_g,
              "Une décote n'a de sens que si le bénéfice par action ne s'érode pas."),
        _crit("dividend_record", "Régularité du dividende", div_disp, "Dividende versé ≥ 3 ans consécutifs", st_div,
              "Historique de distribution effectif aux actionnaires."),
        _crit("financial_strength", "Solidité du bilan", fin_txt, fin_rule, st_fin, fin_det),
        _crit("margin_of_safety", "Marge de sécurité (juste valeur)", up_disp, "Potentiel vers juste valeur ≥ 15 %", st_up,
              "Écart à notre estimation de juste valeur (modèle interne)."),
    ]
    summary = "Recherche de décotes prudentes sur des sociétés solides et régulièrement bénéficiaires."
    return _pack_strategy("graham", "Value (style Graham)", "Décotes prudentes & bilans solides", crits, summary)


def score_lynch(raw: dict[str, Any], fin: dict | None, sector_per_median: float | None) -> dict[str, Any]:
    bank = bool(raw.get("is_bank"))
    per = _num(raw.get("per"))
    eps_cagr = (_num(raw.get("eps_cagr3")) * 100.0) if _num(raw.get("eps_cagr3")) is not None else None
    ca_cagr = (_num(raw.get("ca_cagr3")) * 100.0) if _num(raw.get("ca_cagr3")) is not None else None
    roe = _num(raw.get("roe_pct"))
    ndte = _num(raw.get("net_debt_to_equity_pct"))
    ldr = _num(raw.get("loan_to_deposit_pct"))
    payout = _num(raw.get("payout_ratio_pct"))
    om = _num(raw.get("operating_margin_pct"))

    peg = (per / eps_cagr) if (per and per > 0 and eps_cagr and eps_cagr > 0) else None
    if per is not None and (raw.get("eps") or 0) <= 0:
        st_peg = "fail"
    elif peg is not None:
        st_peg = _band_status(peg, 1.0, 2.0, higher_better=False)
    else:
        st_peg = "na" if eps_cagr is None or per is None else "fail"

    # Sustainable growth band: 5–25 % is ideal; 0–5 or 25–35 neutral.
    if eps_cagr is None:
        st_g = "na"
    elif 5.0 <= eps_cagr <= 25.0:
        st_g = "pass"
    elif 0.0 <= eps_cagr < 5.0 or 25.0 < eps_cagr <= 35.0:
        st_g = "neutral"
    else:
        st_g = "fail"

    st_ca = _band_status(ca_cagr, 5.0, 0.0, higher_better=True)

    if bank and ldr is not None:
        st_debt = _band_status(ldr, 85.0, 100.0, higher_better=False)
        debt_txt, debt_rule = _fmt(ldr, 1, " %"), "Crédits / dépôts ≤ 85 % (banque)"
        debt_det = "Levier adapté au modèle bancaire : maîtrise de la transformation."
    else:
        st_debt = _band_status(ndte, 40.0, 80.0, higher_better=False) if ndte is not None else "na"
        debt_txt, debt_rule = _fmt(ndte, 1, " %"), "Dette nette / capitaux propres ≤ 40 %"
        debt_det = "Lynch évite les entreprises de croissance dépendantes de la dette."

    st_roe = _band_status(roe, 12.0, 7.0, higher_better=True)

    rel_per = (per / sector_per_median) if (per and sector_per_median and per > 0 and sector_per_median > 0) else None
    if rel_per is None:
        st_rel = "na" if (per is None or sector_per_median is None) else "fail"
    else:
        st_rel = _band_status(rel_per, 1.0, 1.3, higher_better=False)

    if payout is None:
        st_pay = "na"
    elif (raw.get("eps") or 0) <= 0 and raw.get("dividend"):
        st_pay = "fail"
    elif payout <= 65.0:
        st_pay = "pass"  # includes 0% = reinvesting all earnings
    elif payout <= 85.0:
        st_pay = "neutral"
    else:
        st_pay = "fail"

    st_om = _band_status(om, 10.0, 3.0, higher_better=True) if not bank else (
        _band_status(_num(raw.get("cost_to_income_pct")), 60.0, 70.0, higher_better=False)
        if _num(raw.get("cost_to_income_pct")) is not None else "na"
    )

    crits = [
        _crit("peg", "Ratio PEG (PER / croissance BPA)", _fmt(peg, 2), "PEG ≤ 1 (toléré ≤ 2)", st_peg,
              "Le ratio PEG ajuste le PER à la croissance : sous 1, la croissance est payée à un prix raisonnable."),
        _crit("earnings_growth", "Croissance des bénéfices (3 ans)", _fmt(eps_cagr, 1, " %"), "Croissance saine entre 5 % et 25 %/an", st_g,
              "Ni stagnation ni hypercroissance fragile : les rythmes > 35 % attirent la concurrence et ralentissent."),
        _crit("revenue_growth", "Croissance du CA (3 ans)", _fmt(ca_cagr, 1, " %"), "TCAM du chiffre d'affaires ≥ 5 %", st_ca,
              "Vérifie que la hausse des bénéfices s'appuie sur une activité réelle."),
        _crit("debt", "Endettement maîtrisé", debt_txt, debt_rule, st_debt, debt_det),
        _crit("roe", "ROE (rentabilité du capital)", _fmt(roe, 1, " %"), "ROE ≥ 12 % (neutre ≥ 7 %)", st_roe,
              "Capacité à générer du bénéfice sur les fonds propres mobilisés."),
        _crit("per_vs_sector", "PER face au secteur", _fmt(per, 1, "x"), "PER ≤ médiane du secteur (toléré ≤ 1,3x)", st_rel,
              f"Médiane de référence : {_fmt(sector_per_median, 1, 'x')}."),
        _crit("payout", "Distribution du bénéfice (payout)", _fmt(payout, 1, " %"), "Payout ≤ 65 % (0 % = réinvesti)", st_pay,
              "Une part raisonnable redistribuée laisse de l'autonomie pour financer la croissance."),
        _crit("operating_margin", "Rentabilité opérationnelle" if not bank else "Coefficient d'exploitation (banque)",
              _fmt(om, 1, " %") if not bank else _fmt(_num(raw.get("cost_to_income_pct")), 1, " %"),
              "Marge opérationnelle ≥ 10 %" if not bank else "Coefficient d'exploitation ≤ 60 %",
              st_om,
              "Maîtrise durable des coûts par rapport à l'activité." if not bank else "Part des charges dans les produits bancaires : plus bas = plus efficace."),
    ]
    return _pack_strategy("lynch", "GARP (style Lynch)", "Croissance à un prix raisonnable", crits,
                          "Combine croissance réelle, PEG raisonnable et bilan peu endetté.")


def score_buffett(raw: dict[str, Any], fin: dict | None, upside_pct: float | None) -> dict[str, Any]:
    bank = bool(raw.get("is_bank"))
    roe = _num(raw.get("roe_pct"))
    roa = _num(raw.get("roa_pct"))
    nm = _num(raw.get("net_margin_pct"))
    om = _num(raw.get("operating_margin_pct"))
    ndte = _num(raw.get("net_debt_to_equity_pct"))
    payout = _num(raw.get("payout_ratio_pct"))
    cti = _num(raw.get("cost_to_income_pct"))
    solv = _num(raw.get("solvency_pct"))

    st_roe = _band_status(roe, 15.0, 10.0, higher_better=True)

    if bank:
        st_m = _band_status(roa, 1.5, 1.0, higher_better=True)
        m_txt, m_lbl, m_rule = _fmt(roa, 2, " %"), "ROA (rentabilité des actifs)", "ROA ≥ 1,5 % (seuil bancaire)"
    else:
        st_m = _band_status(nm, 12.0, 5.0, higher_better=True)
        m_txt, m_lbl, m_rule = _fmt(nm, 1, " %"), "Marge nette", "Marge nette ≥ 12 %"

    if bank:
        st_debt = _band_status(cti, 60.0, 70.0, higher_better=False) if cti is not None else "na"
        d_txt, d_rule = _fmt(cti, 1, " %"), "Coefficient d'exploitation ≤ 60 %"
    else:
        st_debt = _band_status(ndte, 35.0, 70.0, higher_better=False) if ndte is not None else "na"
        d_txt, d_rule = _fmt(ndte, 1, " %"), "Dette nette / capitaux propres ≤ 35 %"

    # Sustainable organic growth g = ROE * (1 - payout). Absent payout -> assume 40% retention (0.6) only if unknown? Keep na on missing.
    retention_g = None
    if roe is not None and payout is not None and 0 <= payout <= 100:
        retention_g = roe * (1.0 - payout / 100.0)
    st_g = _band_status(retention_g, 10.0, 6.0, higher_better=True)

    eps_cagr = (_num(raw.get("eps_cagr3")) * 100.0) if _num(raw.get("eps_cagr3")) is not None else None
    pos_y, tot_y = _earnings_streak(fin, raw)
    if tot_y == 0 and eps_cagr is None:
        st_cons = "na"
    elif pos_y >= 4 and (eps_cagr is not None and eps_cagr >= 5.0):
        st_cons = "pass"
    elif pos_y >= max(1, tot_y - 1) and (eps_cagr is None or eps_cagr >= 0):
        st_cons = "neutral"
    else:
        st_cons = "fail"

    if bank:
        st_moat = _band_status(solv, 14.0, 12.0, higher_better=True)
        moat_lbl, moat_txt, moat_rule = "Marge de solvabilité", _fmt(solv, 1, " %"), "Solvabilité ≥ 14 %"
    else:
        st_moat = _band_status(om, 18.0, 10.0, higher_better=True)
        moat_lbl, moat_txt, moat_rule = "Marge opérationnelle", _fmt(om, 1, " %"), "Marge opérationnelle ≥ 18 %"

    st_up = _band_status(upside_pct, 10.0, -10.0, higher_better=True)
    up_disp = f"{upside_pct:+.1f} %".replace(".", ",") if upside_pct is not None else "—"

    # Capital allocation: fair reinvestment (ROE high) or sensible payout
    if roe is None:
        st_cap = "na"
    elif payout is None:
        st_cap = "pass" if roe >= 15.0 else ("neutral" if roe >= 10.0 else "fail")
    elif 20.0 <= payout <= 70.0 or (payout < 20.0 and roe >= 15.0):
        st_cap = "pass"
    elif payout <= 85.0 or payout == 0:
        st_cap = "neutral" if payout > 0 else "pass"
    else:
        st_cap = "fail"

    crits = [
        _crit("roe", "ROE élevé et durable", _fmt(roe, 1, " %"), "ROE ≥ 15 % (neutre ≥ 10 %)", st_roe,
              "Pour Buffett, le ROE est le test décisif : une entreprise doit bien faire fructifier chaque franc laissé en fonds propres."),
        _crit("profitability", m_lbl, m_txt, m_rule, st_m,
              "Rentabilité par unité de capital : un actif est performant s'il transforme peu de fonds propres en beaucoup de bénéfice."),
        _crit("debt_or_efficiency", "Levier / efficacité bancaire" if bank else "Faible endettement",
              d_txt, d_rule, st_debt,
              "Les beaux bénéfices ne doivent pas dépendre d'un levier financier dangereux." if not bank else "Efficacité des charges bancaires (les banques utilisent naturellement l'endettement client)."),
        _crit("sustainable_growth", "Croissance organique soutenable (ROE × rétention)", _fmt(retention_g, 1, " %"),
              "Croissance interne ≥ 10 %/an (≥ 6 % neutre)", st_g,
              "Croissance finançable sans dilution ni dette supplémentaire : ROE multiplié par la part des bénéfices conservée."),
        _crit("consistency", "Constance des bénéfices", f"{pos_y}/{tot_y} positifs · BPA {_fmt(eps_cagr, 1, ' %')}" if tot_y else "—",
              "Bénéfices réguliers et BPA en hausse ≥ 5 %/an", st_cons,
              "Lisibilité des résultats : Buffett préfère les trajectoires prévisibles aux rebonds erratiques."),
        _crit("moat_signal", moat_lbl, moat_txt, moat_rule, st_moat,
              "Des marges supérieures à la concurrence traduisent un avantage concurrentiel (marque, coûts, réseau)."),
        _crit("fair_price", "Prix payé vs juste valeur", up_disp, "Cours au plus près de la juste valeur (potentiel ≥ 10 % idéal)", st_up,
              "Une excellente entreprise achetée trop cher reste un mauvais investissement."),
        _crit("capital_allocation", "Allocation du capital (dividende / réinvestissement)", _fmt(payout, 1, " %"),
              "Payout 20–70 %, ou tout réinvesti à fort ROE", st_cap,
              "Distribuer quand les perspectives sont limitées, réinvestir quand chaque franc réinvesti rapporte fortement."),
    ]
    return _pack_strategy("buffett", "Qualité (style Buffett)", "Rentabilité élevée, moat & prix juste", crits,
                          "Cherche de grandes entreprises à fort ROE, peu endettées, achetées à un prix raisonnable.")


def score_dividend(raw: dict[str, Any], fin: dict | None, yield_sector_median: float | None, upside_pct: float | None) -> dict[str, Any]:
    bank = bool(raw.get("is_bank"))
    dy = _num(raw.get("dividend_yield_pct"))
    payout = _num(raw.get("payout_ratio_pct"))
    roe = _num(raw.get("roe_pct"))
    ndte = _num(raw.get("net_debt_to_equity_pct"))
    g_div = (_num(raw.get("div_cagr3")) * 100.0) if _num(raw.get("div_cagr3")) is not None else None
    div_yrs, cuts = _dividend_stats(raw)

    st_dy = _band_status(dy, 5.0, 2.5, higher_better=True) if dy is not None else "na"

    if dy is None or yield_sector_median is None or yield_sector_median <= 0:
        st_rel = "na"
    else:
        ratio = dy / yield_sector_median
        st_rel = "pass" if ratio >= 1.0 else ("neutral" if ratio >= 0.8 else "fail")

    if payout is None:
        st_pay = "na"
    elif (raw.get("eps") is not None and raw["eps"] <= 0 and dy):
        st_pay = "fail"
    elif 25.0 <= payout <= 70.0:
        st_pay = "pass"
    elif payout == 0:
        st_pay = "fail"  # no dividend -> not a yield stock right now
    elif 15.0 <= payout < 25.0 or 70.0 < payout <= 85.0:
        st_pay = "neutral"
    else:
        st_pay = "fail"

    st_gdiv = _band_status(g_div, 5.0, 0.0, higher_better=True)

    if div_yrs == 0:
        st_cons = "na" if not (raw.get("dividend_series") is not None or raw.get("dividend") is not None) else "fail"
        if dy == 0:
            st_cons = "fail"
    elif div_yrs >= 4 and cuts == 0:
        st_cons = "pass"
    elif div_yrs >= 3 and cuts <= 1:
        st_cons = "neutral"
    else:
        st_cons = "fail"

    dy_net = (dy * 0.90) if dy is not None else None  # IRVM 10% indicatif sur dividendes actions UEMOA
    st_net = _band_status(dy_net, 4.0, 2.5, higher_better=True) if dy_net is not None else "na"

    st_up = _band_status(upside_pct, 10.0, -10.0, higher_better=True)

    if roe is None:
        st_fund = "na"
    elif bank:
        st_fund = "pass" if roe >= 12.0 else ("neutral" if roe >= 8.0 else "fail")
    else:
        if roe >= 12.0 and (ndte is None or ndte <= 60.0):
            st_fund = "pass"
        elif roe >= 8.0 and (ndte is None or ndte <= 100.0):
            st_fund = "neutral"
        else:
            st_fund = "fail"

    crits = [
        _crit("yield", "Rendement du dividende (brut)", _fmt(dy, 2, " %"), "Rendement ≥ 5 % (neutre ≥ 2,5 %)", st_dy,
              "Revenu immédiat rapporté au cours actuel (avant retenue à la source)."),
        _crit("yield_vs_sector", "Rendement face au secteur", _fmt(dy, 2, " %"), "Rendement ≥ médiane du secteur", st_rel,
              f"Médiane de référence : {_fmt(yield_sector_median, 2, ' %')}."),
        _crit("payout", "Distribution soutenable (payout)", _fmt(payout, 1, " %"), "Payout entre 25 % et 70 %", st_pay,
              "Ni trop faible pour un investisseur de rendement, ni supérieur au bénéfice au point de menacer le dividende."),
        _crit("dividend_growth", "Croissance du dividende (3 ans)", _fmt(g_div, 1, " %"), "Croissance du dividende ≥ 5 %/an", st_gdiv,
              "La hausse régulière du dividende protège le pouvoir d'achat des revenus distribués."),
        _crit("consistency", "Fiabilité historique du dividende",
              f"{div_yrs} ans · {cuts} baisse(s)" if div_yrs else "Aucun dividende enregistré", "≥ 4 ans sans réduction du dividende", st_cons,
              "La constance historique est le meilleur indicateur d'une culture de distribution."),
        _crit("net_yield_bond_ref", "Rendement net d'IRVM (indicatif)", _fmt(dy_net, 2, " %"), "Rendement net ≥ 4 % (repère obligations UEMOA)", st_net,
              "Après IRVM indicatif de 10 % sur dividendes : comparer à un taux obligataire UEMOA brut (~6–7 %) pour juger la prime de risque."),
        _crit("value_trap_guard", "Valeur du cours vs piège à dividende", (f"{upside_pct:+.1f} %".replace(".", ",") if upside_pct is not None else "—"),
              "Potentiel juste valeur ≥ 10 % (évite cours ≥ 10 % au-dessus)", st_up,
              "Un dividende élevé ne compense pas une destruction durable de la valeur du titre."),
        _crit("funded_by_profit", "Dividende financé par le profit", _fmt(roe, 1, " %"), "ROE ≥ 12 % et endettement contenu (banque : ROE ≥ 12 %)", st_fund,
              "Un dividende payé à crédit ou par une société peu rentable ne dure pas."),
    ]
    return _pack_strategy("dividend", "Rendement (style Higgins)", "Revenus réguliers & dividende durable", crits,
                          "Évalue le rendement courant, sa couverture par les bénéfices et sa durabilité.")


def _pack_strategy(key: str, name: str, subtitle: str, criteria: list[dict[str, Any]], summary: str) -> dict[str, Any]:
    passed = sum(1 for c in criteria if c["status"] == "pass")
    neutral = sum(1 for c in criteria if c["status"] == "neutral")
    failed = sum(1 for c in criteria if c["status"] == "fail")
    na = sum(1 for c in criteria if c["status"] == "na")
    rated = passed + neutral + failed
    score_pct = round((passed + 0.5 * neutral) / rated * 100.0, 1) if rated >= 4 else None
    if score_pct is None:
        label, tone = "Données insuffisantes", "na"
    elif score_pct >= 80.0:
        label, tone = "Très solide", "good"
    elif score_pct >= 60.0:
        label, tone = "Plutôt solide", "ok"
    elif score_pct >= 40.0:
        label, tone = "Mitigé", "neutral"
    else:
        label, tone = "Peu aligné", "bad"
    return {
        "key": key,
        "name": name,
        "subtitle": subtitle,
        "score_pct": score_pct,
        "label": label,
        "tone": tone,
        "passed": passed,
        "neutral": neutral,
        "failed": failed,
        "na": na,
        "rated": rated,
        "total": len(criteria),
        "summary": summary,
        "criteria": criteria,
    }


def guru_scorecards_for(
    symbol: str,
    raw: dict[str, Any],
    fin: dict | None = None,
    *,
    upside_pct: float | None = None,
    sector_per_median: float | None = None,
    sector_yield_median: float | None = None,
) -> dict[str, Any]:
    """Build all four scorecards for one symbol from cached raw metrics."""
    if not raw:
        return {"symbol": symbol, "strategies": [], "disclaimer": DISCLAIMER}
    strategies = [
        score_graham(raw, fin, upside_pct),
        score_lynch(raw, fin, sector_per_median),
        score_buffett(raw, fin, upside_pct),
        score_dividend(raw, fin, sector_yield_median, upside_pct),
    ]
    best = max((s for s in strategies if s["score_pct"] is not None), key=lambda s: s["score_pct"], default=None)
    return {
        "symbol": symbol,
        "strategies": strategies,
        "best_fit": {"key": best["key"], "name": best["name"], "score_pct": best["score_pct"]} if best else None,
        "disclaimer": DISCLAIMER,
    }
