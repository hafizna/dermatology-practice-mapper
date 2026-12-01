"""Isi kolom category/category_confidence di clinic_candidates_raw.

Baris dengan notes diawali 'manual:' tidak ditimpa (hasil review manual).
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import init_db, session_scope  # noqa: E402
from src.discovery.brands import assign_brands  # noqa: E402
from src.discovery.categorize import SHORTLIST, categorize  # noqa: E402
from src.models import ClinicCandidate  # noqa: E402


def _ensure_columns() -> None:
    # create_all tidak menambah kolom ke tabel lama; tambahkan manual di SQLite.
    from sqlalchemy import inspect, text
    from src.db import get_engine
    eng = get_engine()
    have = {c["name"] for c in inspect(eng).get_columns("clinic_candidates_raw")}
    with eng.begin() as conn:
        for col, typ in (("brand", "VARCHAR"), ("enriched_at", "DATETIME")):
            if col not in have:
                conn.execute(text(f"ALTER TABLE clinic_candidates_raw ADD COLUMN {col} {typ}"))


def main() -> None:
    init_db()
    _ensure_columns()
    counts: Counter = Counter()
    with session_scope() as s:
        rows = s.query(ClinicCandidate).all()
        for row, brand in zip(rows, assign_brands([r.name for r in rows])):
            row.brand = brand
            if (row.notes or "").startswith("manual:"):
                counts[(row.category, "manual")] += 1
                continue
            cat, conf, _ = categorize(row.name, row.primary_type, row.types, row.keyword_hits or 0)
            row.category, row.category_confidence = cat, conf
            counts[(cat, conf)] += 1
    by_cat: Counter = Counter()
    for (cat, _), n in counts.items():
        by_cat[cat] += n
    for cat, n in by_cat.most_common():
        detail = ", ".join(f"{c}={counts[(cat, c)]}" for c in ("high", "medium", "low", "manual") if counts[(cat, c)])
        mark = "*" if cat in SHORTLIST else " "
        print(f"{mark} {cat:20s} {n:5d}  ({detail})")
    print(f"\nShortlist (*): {sum(n for c, n in by_cat.items() if c in SHORTLIST)}")


if __name__ == "__main__":
    main()
