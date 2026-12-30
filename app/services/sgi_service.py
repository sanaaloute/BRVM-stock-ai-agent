"""SGI broker profiles: sync the scraped broker list into the local DB and
serve list/detail from there (the app renders details in-app)."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select, update

from app.db import engine as db_engine
from app.db import migrate as db_migrate
from app.db import models as db_models

logger = logging.getLogger(__name__)


def sync_sgi_to_db() -> int:
    """Import the local sgi_brvm.json into sgi_brokers (upsert by name)."""
    from app.scrapers.sgi_brvm import load_sgi_local

    data = load_sgi_local() or {}
    entries = data.get("sgi") or data.get("brokers") or []
    if not entries:
        return 0
    db_migrate.ensure_schema()
    now = datetime.now(timezone.utc)
    with db_engine.session_scope() as s:
        existing = {r[0]: r[1] for r in s.execute(select(db_models.SgiBroker.name, db_models.SgiBroker.id)).all()}
        for e in entries:
            name = (e.get("name") or "").strip()
            if not name:
                continue
            fields = {
                "country": e.get("country"),
                "country_code": e.get("country_code"),
                "phone": e.get("phone"),
                "email": e.get("email"),
                "website": e.get("website"),
                "address": e.get("address"),
                "info": e.get("info"),
                "min_amount": e.get("min_amount"),
                "note": e.get("note"),
                "other_countries": e.get("other_countries"),
                "raw_json": json.dumps(e, ensure_ascii=False),
                "updated_at": now,
            }
            if name in existing:
                s.execute(update(db_models.SgiBroker).where(db_models.SgiBroker.id == existing[name]).values(**fields))
            else:
                s.execute(db_models.SgiBroker.__table__.insert().values(name=name, **fields))
    return len(entries)


def _row_to_dict(r: db_models.SgiBroker, *, detail: bool = False) -> dict[str, Any]:
    out = {
        "id": r.id,
        "name": r.name,
        "country": r.country,
        "country_code": r.country_code,
        "phone": r.phone,
        "email": r.email,
        "website": r.website,
        "address": r.address,
        "min_amount": r.min_amount,
        "note": r.note,
        "other_countries": r.other_countries,
    }
    if detail:
        out["info"] = r.info
        out["detail_text"] = r.detail_text
    return out


def list_brokers(country: str | None = None) -> list[dict[str, Any]]:
    db_migrate.ensure_schema()
    stmt = select(db_models.SgiBroker).order_by(db_models.SgiBroker.country, db_models.SgiBroker.name)
    if country:
        stmt = stmt.where(db_models.SgiBroker.country.ilike(f"%{country}%"))
    with db_engine.session_scope() as s:
        return [_row_to_dict(r) for r in s.execute(stmt).scalars().all()]


def get_broker(broker_id: int) -> dict[str, Any] | None:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        r = s.execute(select(db_models.SgiBroker).where(db_models.SgiBroker.id == broker_id)).scalars().first()
        return _row_to_dict(r, detail=True) if r else None


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def brokers_count() -> int:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        return len(s.execute(select(db_models.SgiBroker.id)).all())


def _parse_rating_5(note: str | None) -> tuple[float | None, str]:
    raw = (note or "").strip()
    m = re.match(r"^\s*([\d.,]+)", raw)
    if not m:
        return None, raw
    try:
        val = float(m.group(1).replace(" ", "").replace(",", "."))
    except ValueError:
        return None, raw
    if 0.0 <= val <= 5.0:
        return round(val, 3), raw
    return None, raw


def _parse_min_deposit(min_amount: str | None) -> float | None:
    m = re.search(r"([\d\s\u00a0\u202f]+)\s*FCFA", (min_amount or "").upper())
    if not m:
        return None
    digits = re.sub(r"\D", "", m.group(1))
    return float(digits) if digits else None


def broker_rankings(country: str | None = None, sort: str = "rating") -> dict[str, Any]:
    """Deterministic SGI comparison/ranking from local registry data only.

    Criteria (no fabricated fee schedules):
    - public rating out of 5 (note), when present;
    - minimum opening deposit amount (min_amount), when stated;
    - home country and other operating countries (multi-pays coverage).
    """
    from app.scrapers.sgi_brvm import load_sgi_local

    brokers = list_brokers(country=country)
    entries_json = { (e.get("name") or "").strip(): e for e in (load_sgi_local() or {}).get("sgi") or [] }
    rows: list[dict[str, Any]] = []
    for b in brokers:
        name = b["name"]
        raw = entries_json.get(name) or {}
        rating, note_raw = _parse_rating_5(b.get("note"))
        min_dep = _parse_min_deposit(b.get("min_amount"))
        min_disp = (b.get("min_amount") or "").split("NB :")[0].strip()
        countries = [c for c in re.split(r"[,;/]+", (b.get("other_countries") or "")) if c.strip()]
        rows.append({
            "id": b["id"],
            "name": name,
            "country": b.get("country") or "",
            "other_countries": [c.strip() for c in countries][:8],
            "coverage_count": 1 + len(countries),
            "rating_5": rating,
            "rating_display": note_raw,
            "min_deposit_fcfa": min_dep,
            "min_deposit_display": min_disp or None,
            "website": b.get("website"),
            "has_website": bool(b.get("website")),
        })
    if sort == "min_deposit":
        rows.sort(key=lambda r: (r["min_deposit_fcfa"] is None, r["min_deposit_fcfa"] or 0.0, -(r["rating_5"] or 0.0)))
    else:
        rows.sort(key=lambda r: (r["rating_5"] is None, -(r["rating_5"] or 0.0), r["min_deposit_fcfa"] if r["min_deposit_fcfa"] is not None else 1e15))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    countries_list = sorted({r["country"] for r in rows if r["country"]})
    return {
        "items": rows,
        "count": len(rows),
        "sort": sort if sort in ("rating", "min_deposit") else "rating",
        "countries": countries_list,
        "note": (
            "Classement indicatif à partir de la note publique /5 et du dépôt initial minimum renseignés dans l'annuaire des SGI. "
            "Les frais de courtage, droits de garde et conditions d'ouverture évoluent : comparez toujours la grille tarifaire officielle "
            "de chaque SGI agréée (CREPMF) et vérifiez la SGI auprès de la BRVM avant d'ouvrir un compte."
        ),
    }
