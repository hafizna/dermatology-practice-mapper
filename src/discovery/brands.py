"""Kelompokkan cabang ke brand dengan membuang kata lokasi/generik dari nama."""
from __future__ import annotations

import re
from collections import Counter

from src.discovery.places import AREAS

LOCATION_WORDS = {w.lower() for areas in AREAS.values() for a in areas for w in a.split()} | {
    w.lower() for r in AREAS for w in r.split()} | {
    "jakarta", "jkt", "jaksel", "jakbar", "jaktim", "jakut", "jakpus", "tangsel", "tangerang", "bsd", "bintaro",
    "serpong", "gading", "kelapa", "kemang", "senopati", "pik", "puri", "alam", "sutera", "cibubur", "cinere",
    "summarecon", "mall", "plaza", "square", "city", "town", "mega", "grand", "indonesia", "lippo", "aeon",
    "pondok", "indah", "kuningan", "sudirman", "thamrin", "blok", "m", "kota", "kasablanka", "kokas", "cbd",
    "central", "park", "residence", "boulevard", "raya", "jl", "jalan", "cabang", "branch", "outlet", "store",
    "barat", "timur", "utara", "selatan", "pusat", "baru", "lama", "green", "sedayu", "trans", "studio",
    "margonda", "galaxy", "harapan", "kalimalang", "sentul", "karawaci", "cikarang", "kebayoran", "fatmawati",
    "pluit", "sunter", "rawamangun", "cempaka", "putih", "tebet", "menteng", "cilandak", "ciputat", "pamulang",
}
GENERIC = {"klinik", "clinic", "skin", "skincare", "care", "aesthetic", "estetik", "beauty", "kecantikan",
           "kulit", "dan", "&", "and", "the", "by", "center", "centre", "house", "studio", "utama", "laser",
           "derma", "dermatology", "dr", "dokter", "spesialis", "medical", "medika", "pt", "cv",
           "praktek", "praktik", "pratama", "perawatan", "wajah", "diri", "rumah", "express", "aesthetics",
           "esthetic", "estetika", "treatment", "salon", "spa", "mandiri", "dra", "drg", "sp", "kk", "dv"}


def brand_key(name: str) -> str:
    n = (name or "").lower()
    n = re.split(r"\s[-|–—]\s|\(|,", n)[0]          # buang suffix lokasi setelah ' - ', '(', ','
    tokens = re.findall(r"[a-z0-9']+", n)
    kept = [t for t in tokens if t not in LOCATION_WORDS and not t.isdigit()]
    core = [t for t in kept if t not in GENERIC]
    return " ".join(core or kept or tokens)


def assign_brands(names: list[str]) -> list[str]:
    """Brand per nama; key dengan token pertama yang sama dan sering muncul digabung."""
    keys = [brand_key(n) for n in names]
    first = Counter(k.split()[0] for k in keys if k)
    out = []
    for k in keys:
        head = k.split()[0] if k else ""
        # 'natasha skin', 'natasha' -> 'natasha' bila token pertama dipakai >=3 kali & cukup khas
        mergeable = head and head not in GENERIC and first[head] >= 3 and len(head) >= 3
        out.append(head if mergeable else k)
    return out
