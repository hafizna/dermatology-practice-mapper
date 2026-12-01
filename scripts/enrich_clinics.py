"""Enrichment rating / jumlah review / website / telepon via Place Details (New).

Field ini SKU Enterprise (kuota gratis lebih kecil), jadi dibatasi --limit dan
hanya kandidat prioritas yang belum pernah di-enrich.

  python scripts/enrich_clinics.py --limit 900
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import case

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import session_scope  # noqa: E402
from src.discovery.places import load_api_key  # noqa: E402
from src.models import ClinicCandidate  # noqa: E402

FIELDS = "rating,userRatingCount,websiteUri,nationalPhoneNumber"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=900)
    ap.add_argument("--include-medium", action="store_true", help="ikutkan klinik_kecantikan confidence medium")
    args = ap.parse_args()
    key = load_api_key()
    confs = ["high", "medium"] if args.include_medium else ["high"]
    prio = case((ClinicCandidate.category == "klinik_utama", 0),
                (ClinicCandidate.category == "klinik_kulit_sp", 1), else_=2)
    done = failed = 0
    with session_scope() as s, httpx.Client(timeout=20) as client:
        q = (s.query(ClinicCandidate)
             .filter(ClinicCandidate.enriched_at.is_(None))
             .filter((ClinicCandidate.category.in_(["klinik_utama", "klinik_kulit_sp"]))
                     | ((ClinicCandidate.category == "klinik_kecantikan")
                        & ClinicCandidate.category_confidence.in_(confs)))
             .order_by(prio, ClinicCandidate.keyword_hits.desc())
             .limit(args.limit))
        rows = q.all()
        print(f"Akan enrich {len(rows)} klinik", flush=True)
        for i, row in enumerate(rows, 1):
            r = client.get(f"https://places.googleapis.com/v1/places/{row.place_id}",
                           headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS})
            if r.status_code != 200:
                failed += 1
                print(f"  gagal {row.name}: {r.status_code}", flush=True)
                if r.status_code in (403, 429):
                    break
                continue
            d = r.json()
            row.rating = d.get("rating")
            row.review_count = d.get("userRatingCount", 0)
            row.website = d.get("websiteUri")
            row.phone = d.get("nationalPhoneNumber")
            row.enriched_at = dt.datetime.now(dt.timezone.utc)
            done += 1
            if i % 50 == 0:
                s.commit()
                print(f"  {i}/{len(rows)}", flush=True)
            time.sleep(0.05)
    print(f"Selesai: {done} di-enrich, {failed} gagal.")


if __name__ == "__main__":
    main()
