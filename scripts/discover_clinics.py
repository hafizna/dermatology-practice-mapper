"""Discovery klinik via Google Places Text Search -> tabel clinic_candidates_raw.

Contoh:
  python scripts/discover_clinics.py --regions "Jakarta Selatan" --max-pages 1   # tes murah
  python scripts/discover_clinics.py                                             # semua Jabodetabek
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.discovery.places import AREAS, KEYWORDS, discover, upsert  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regions", nargs="*", choices=list(AREAS), help="default: semua")
    ap.add_argument("--keywords", nargs="*", help="default: daftar KEYWORDS")
    ap.add_argument("--max-pages", type=int, default=3)
    args = ap.parse_args()
    total_hits = total_calls = total_new = 0
    for region in args.regions or list(AREAS):
        # Simpan per wilayah supaya run yang terputus tidak kehilangan semua hasil.
        hits, calls = discover([region], args.keywords or KEYWORDS, args.max_pages)
        new, updated = upsert(hits)
        total_hits += len(hits); total_calls += calls; total_new += new
        print(f"== {region}: {len(hits)} unik, {new} baru, {updated} update, {calls} calls", flush=True)
    print(f"Selesai: {total_hits} hit (per wilayah), {total_new} baru, {total_calls} API calls.")


if __name__ == "__main__":
    main()
