"""Hitung dokter spesialis kulit (SpKK / SpDV / SpDVE) yang disebut di website klinik.

Hasilnya BATAS BAWAH: hanya dokter yang namanya tertulis dengan gelar spesialis
di halaman utama atau halaman dokter yang umum (/dokter, /doctors, ...).
0 artinya tidak ditemukan di website, bukan pasti tidak ada.

  python scripts/count_clinic_specialists.py
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import session_scope  # noqa: E402
from src.models import ClinicCandidate  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
DOCTOR_PATHS = ("dokter", "doctors", "doctor", "our-doctors", "tim-dokter", "about", "tentang-kami", "team")
# "dr. Nama Lengkap, Sp.D.V.E" / "dr Nama SpKK" / "Dr. Nama, M.Ked(DV), Sp.DV"
SPEC_RE = re.compile(
    r"\b[Dd]r\.?\s+((?:[A-Z][A-Za-z'\-]+\.?\s?){1,5}?)[,\s]+(?:[A-Z][A-Za-z().]*,?\s*){0,3}?"
    r"Sp\.?\s?(?:D\.?\s?V\.?(?:\s?E\.?)?|K\.?\s?K\.?)", re.S)
LINK_RE = re.compile(r'href="([^"#]+)"', re.I)


def _get(client: httpx.Client, url: str) -> str:
    try:
        r = client.get(url)
        return r.text[:800_000] if r.status_code == 200 else ""
    except Exception:
        return ""


def _clean(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"&nbsp;|\s+", " ", text)


def count_specialists(url: str) -> int | None:
    if not url or any(h in url for h in ("instagram.com", "linktr.ee", "facebook.com", "wa.me", "tiktok.com")):
        return None
    with httpx.Client(timeout=12, follow_redirects=True, headers={"User-Agent": UA}) as client:
        home = _get(client, url)
        if not home:
            return None
        host = urlparse(url).netloc
        pages = [home]
        links = {urljoin(url, h) for h in LINK_RE.findall(home)}
        cand = [l for l in links if urlparse(l).netloc == host and any(p in l.lower() for p in DOCTOR_PATHS)]
        for l in sorted(cand, key=len)[:4]:
            pages.append(_get(client, l))
    names = set()
    for p in pages:
        for m in SPEC_RE.finditer(_clean(p)):
            name = " ".join(m.group(1).replace(".", " ").split()[:2]).lower()
            if len(name) >= 3:
                names.add(name)
    return len(names)


def main() -> None:
    with session_scope() as s:
        rows = s.query(ClinicCandidate).filter(ClinicCandidate.website.is_not(None)).all()
        urls = sorted({r.website for r in rows})
        print(f"{len(urls)} website", flush=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            result = dict(zip(urls, pool.map(count_specialists, urls)))
        for r in rows:
            r.specialist_count = result.get(r.website)
    found = sum(1 for v in result.values() if v)
    print(f"Website dengan >=1 spesialis kulit tertulis: {found}; tidak terbaca: "
          f"{sum(1 for v in result.values() if v is None)}")


if __name__ == "__main__":
    main()
