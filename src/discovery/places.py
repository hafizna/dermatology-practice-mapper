"""Google Places (New) Text Search discovery for clinics in Jabodetabek.

Hanya memakai field SKU "Pro" (id, nama, alamat, lokasi, tipe) supaya
discovery masuk kuota gratis; rating/website diambil terpisah untuk
kandidat terpilih saja.
"""
from __future__ import annotations

import datetime as dt
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join(
    "places." + f
    for f in ("id", "displayName", "formattedAddress", "location", "types",
              "primaryType", "businessStatus", "googleMapsUri")
) + ",nextPageToken"

KEYWORDS = [
    "klinik kecantikan",
    "klinik kulit",
    "klinik dermatologi",
    "skin clinic",
    "aesthetic clinic",
    "klinik utama kulit dan kelamin",
    "dokter spesialis kulit",
    "laser clinic",
]

AREAS: dict[str, list[str]] = {
    "Jakarta Selatan": ["Kebayoran Baru", "Kebayoran Lama", "Pesanggrahan", "Cilandak", "Pasar Minggu",
                        "Jagakarsa", "Mampang Prapatan", "Pancoran", "Tebet", "Setiabudi"],
    "Jakarta Pusat": ["Gambir", "Tanah Abang", "Menteng", "Senen", "Cempaka Putih", "Johar Baru",
                      "Kemayoran", "Sawah Besar"],
    "Jakarta Barat": ["Kembangan", "Kebon Jeruk", "Palmerah", "Grogol Petamburan", "Tambora",
                      "Taman Sari", "Cengkareng", "Kalideres"],
    "Jakarta Utara": ["Penjaringan", "Pademangan", "Tanjung Priok", "Koja", "Kelapa Gading", "Cilincing"],
    "Jakarta Timur": ["Matraman", "Pulo Gadung", "Jatinegara", "Duren Sawit", "Kramat Jati", "Makasar",
                      "Pasar Rebo", "Ciracas", "Cipayung", "Cakung"],
    "Depok": ["Beji", "Pancoran Mas", "Cimanggis", "Sukmajaya", "Cinere", "Limo", "Sawangan",
              "Bojongsari", "Cipayung Depok", "Cilodong", "Tapos"],
    "Tangerang Selatan": ["Serpong BSD", "Serpong Utara", "Pondok Aren Bintaro", "Ciputat",
                          "Ciputat Timur", "Pamulang", "Setu"],
    "Bekasi": ["Bekasi Barat", "Bekasi Timur", "Bekasi Selatan", "Bekasi Utara", "Medan Satria",
               "Rawalumbu", "Jatiasih", "Jatisampurna", "Pondok Gede", "Pondok Melati", "Mustika Jaya",
               "Bantargebang"],
}

# Kotak kasar Jabodetabek inti; hasil di luar ini dibuang oleh API.
BOUNDS = {"low": {"latitude": -6.50, "longitude": 106.55},
          "high": {"latitude": -6.08, "longitude": 107.10}}


@dataclass
class Hit:
    place: dict
    region: str
    area: str
    keywords: set[str] = field(default_factory=set)


def load_api_key() -> str:
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if key:
        return key
    secrets = Path(__file__).resolve().parents[2] / ".streamlit" / "secrets.toml"
    if secrets.exists():
        import tomllib
        key = tomllib.loads(secrets.read_text(encoding="utf-8-sig")).get("GOOGLE_MAPS_API_KEY", "")
    if not key:
        raise RuntimeError("GOOGLE_MAPS_API_KEY tidak ditemukan (env atau .streamlit/secrets.toml).")
    return key


def search(client: httpx.Client, key: str, query: str, max_pages: int) -> tuple[list[dict], int]:
    places: list[dict] = []
    token, calls = None, 0
    for _ in range(max_pages):
        body = {"textQuery": query, "pageSize": 20, "languageCode": "id", "regionCode": "ID",
                "locationRestriction": {"rectangle": BOUNDS}}
        if token:
            body["pageToken"] = token
        resp = client.post(SEARCH_URL, json=body, headers={
            "X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELD_MASK})
        calls += 1
        resp.raise_for_status()
        data = resp.json()
        places.extend(data.get("places", []))
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(0.3)
    return places, calls


def discover(regions: list[str] | None = None, keywords: list[str] | None = None,
             max_pages: int = 3, progress=print) -> tuple[dict[str, Hit], int]:
    key = load_api_key()
    hits: dict[str, Hit] = {}
    total_calls = 0
    with httpx.Client(timeout=30) as client:
        for region, areas in AREAS.items():
            if regions and region not in regions:
                continue
            for area in areas:
                for kw in keywords or KEYWORDS:
                    places, calls = search(client, key, f"{kw} {area} {region}", max_pages)
                    total_calls += calls
                    for p in places:
                        h = hits.get(p["id"])
                        if h is None:
                            h = hits[p["id"]] = Hit(p, region, area)
                        h.keywords.add(kw)
                progress(f"[{region} / {area}] unik={len(hits)} calls={total_calls}")
    return hits, total_calls


def upsert(hits: dict[str, Hit]) -> tuple[int, int]:
    from src.db import init_db, session_scope
    from src.models import ClinicCandidate

    init_db()
    now = dt.datetime.now(dt.timezone.utc)
    new = updated = 0
    with session_scope() as s:
        for pid, h in hits.items():
            p = h.place
            row = s.get(ClinicCandidate, pid)
            if row is None:
                row = ClinicCandidate(place_id=pid, first_seen_at=now, region=h.region, area=h.area)
                s.add(row)
                new += 1
                prev: set[str] = set()
            else:
                updated += 1
                prev = set(filter(None, (row.matched_keywords or "").split("|")))
            loc = p.get("location", {})
            row.name = p.get("displayName", {}).get("text", "")
            row.address = p.get("formattedAddress")
            row.lat, row.lon = loc.get("latitude"), loc.get("longitude")
            row.primary_type = p.get("primaryType")
            row.types = ",".join(p.get("types", []))
            row.business_status = p.get("businessStatus")
            row.maps_url = p.get("googleMapsUri")
            kws = prev | h.keywords
            row.matched_keywords = "|".join(sorted(kws))
            row.keyword_hits = len(kws)
            row.last_seen_at = now
    return new, updated
