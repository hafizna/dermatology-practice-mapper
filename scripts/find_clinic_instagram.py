"""Cari IG handle klinik dari halaman website mereka (link instagram.com/...).

Tidak memanggil Instagram sama sekali; followers tetap diisi terpisah.

  python scripts/find_clinic_instagram.py
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import session_scope  # noqa: E402
from src.models import ClinicCandidate  # noqa: E402

IG_RE = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})", re.I)
NOT_HANDLES = {"p", "reel", "reels", "explore", "stories", "accounts", "sharer", "share", "tv", "about",
               "developer", "legal", "direct", "web", "embed.js", "static", "instagram",
               "whatsapp", "facebook", "meta", "google", "youtube", "twitter", "tiktok", "wix", "shopify", "wordpress",
               "squarespace", "linktree", "username", "yourusername", "_u", "accounts.php"}
SOCIAL_HOSTS = ("instagram.com", "linktr.ee", "facebook.com", "wa.me", "api.whatsapp.com", "tiktok.com")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def handle_from_url(url: str) -> str | None:
    m = IG_RE.search(url or "")
    if m and m.group(1).lower().strip(".") not in NOT_HANDLES:
        return m.group(1).strip(".").lower()
    return None


def find_handle(url: str) -> str | None:
    direct = handle_from_url(url)
    if direct:
        return direct
    if any(h in url for h in SOCIAL_HOSTS[1:]):
        return None
    try:
        r = httpx.get(url, timeout=12, follow_redirects=True, headers={"User-Agent": UA})
        html = r.text[:600_000]
    except Exception:
        return None
    found = [h.strip(".").lower() for h in IG_RE.findall(html) if h.lower().strip(".") not in NOT_HANDLES]
    return Counter(found).most_common(1)[0][0] if found else None


def main() -> None:
    with session_scope() as s:
        rows = (s.query(ClinicCandidate)
                .filter(ClinicCandidate.website.is_not(None), ClinicCandidate.ig_handle.is_(None)).all())
        urls = sorted({r.website for r in rows})
        print(f"{len(rows)} klinik, {len(urls)} website unik", flush=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            result = dict(zip(urls, pool.map(find_handle, urls)))
        hit = 0
        for r in rows:
            h = result.get(r.website)
            if h:
                r.ig_handle = h
                hit += 1
        # Sebar handle ke cabang lain dari brand yang sama yang belum punya handle.
        by_brand = {}
        for r in s.query(ClinicCandidate).filter(ClinicCandidate.ig_handle.is_not(None)):
            by_brand.setdefault(r.brand, Counter())[r.ig_handle] += 1
        # Hanya brand dengan satu handle; brand berakun per cabang (mis. Natasha) dibiarkan.
        by_brand = {b: c for b, c in by_brand.items() if len(c) == 1}
        spread = 0
        for r in s.query(ClinicCandidate).filter(ClinicCandidate.ig_handle.is_(None),
                                                 ClinicCandidate.brand.in_(list(by_brand))):
            r.ig_handle = by_brand[r.brand].most_common(1)[0][0]
            spread += 1
    print(f"Handle dari website: {hit}; disebar ke cabang brand yang sama: {spread}")


if __name__ == "__main__":
    main()
