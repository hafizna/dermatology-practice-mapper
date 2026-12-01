"""Impor IG followers dari config/clinic_ig_followers.csv ke clinic_candidates_raw.

Isi kolom `followers` (angka, boleh '25k' / '1.2M') dan `checked_on` secara manual,
lalu jalankan:  python scripts/import_ig_followers.py
Baris tambahan untuk handle yang belum ada boleh ditambahkan; kolom brand dipakai
untuk mencocokkan bila handle belum tercatat di database.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import session_scope  # noqa: E402
from src.models import ClinicCandidate  # noqa: E402

CSV_PATH = Path(__file__).resolve().parents[1] / "config" / "clinic_ig_followers.csv"


def parse_followers(value: str) -> int | None:
    v = (value or "").strip().lower().replace(",", ".").replace(" ", "")
    if not v:
        return None
    mult = 1
    if v.endswith(("k", "rb")):
        mult, v = 1_000, v.rstrip("krb")
    elif v.endswith(("m", "jt")):
        mult, v = 1_000_000, v.rstrip("mjt")
    elif v.count(".") >= 1 and len(v.split(".")[-1]) == 3:
        v = v.replace(".", "")  # 25.300 -> 25300
    return int(float(v) * mult)


def main() -> None:
    updated = 0
    with open(CSV_PATH, encoding="utf-8-sig") as f, session_scope() as s:
        for row in csv.DictReader(f):
            n = parse_followers(row.get("followers", ""))
            handle = (row.get("ig_handle") or "").strip().lstrip("@").lower()
            if n is None or not handle:
                continue
            q = s.query(ClinicCandidate).filter(ClinicCandidate.ig_handle == handle)
            if q.count() == 0 and row.get("brand"):
                q = s.query(ClinicCandidate).filter(ClinicCandidate.brand == row["brand"].strip())
            for c in q:
                c.ig_handle, c.ig_followers = handle, n
                updated += 1
    print(f"{updated} lokasi diperbarui dari {CSV_PATH.name}")


if __name__ == "__main__":
    main()
