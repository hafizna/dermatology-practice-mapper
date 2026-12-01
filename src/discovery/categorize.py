"""Rule-based kategorisasi kandidat klinik dari Google Places.

Urutan aturan penting: yang paling spesifik / eksklusi dulu. Hasilnya
(category, confidence, reason). confidence "low" = perlu review manual.

Kategori:
  klinik_utama        nama eksplisit "klinik utama" / "main clinic"
  klinik_kulit_sp     ada penanda spesialis kulit (SpDV, SpKK, dermatolog, kulit & kelamin)
  klinik_kecantikan   klinik kecantikan/estetik medis (target utama, belum tentu ada spesialis)
  praktik_dokter      praktik perorangan "dr. X"
  klinik_umum         klinik pratama / umum / BPJS
  rumah_sakit, apotek, gigi, lab, puskesmas, beauty_nonmedis, toko_produk, lainnya  -> eksklusi
"""
from __future__ import annotations

import re

SHORTLIST = {"klinik_utama", "klinik_kulit_sp", "klinik_kecantikan"}


def _has(text: str, *patterns: str) -> bool:
    return any(re.search(p, text) for p in patterns)


RE_RS = (r"\brs\b", r"\brsu\b", r"\brsia\b", r"rumah sakit", r"\bhospital\b", r"\bsiloam\b", r"\bmayapada\b")
RE_UTAMA = (r"klinik utama", r"\bkl?\.? ?utama\b", r"main clinic")
RE_SP = (r"sp\.? ?d\.? ?v", r"sp\.? ?kk", r"dermatolog", r"kulit (dan|&) kelamin", r"\bdermato", r"spdve?\b")
RE_AESTH = (r"aesthetic", r"estetik", r"estetika", r"esthetic", r"\bskin", r"kecantikan", r"beauty clinic",
            r"\bderma", r"glow", r"laser", r"klinik kulit", r"skincare clinic", r"anti ?aging", r"wellness clinic")
RE_CLINIC_WORD = (r"klinik", r"clinic", r"\bdr\.?\b", r"dokter")
RE_PRATAMA = (r"pratama", r"\bbpjs\b", r"klinik umum", r"24 ?jam", r"praktek dokter umum", r"poliklinik")
RE_APOTEK = (r"apotek", r"apotik", r"pharmacy", r"\bkimia farma\b", r"guardian", r"watsons")
RE_GIGI = (r"\bgigi\b", r"dental", r"dentist", r"orthodont")
RE_LAB = (r"\blab\b", r"laborator", r"prodia", r"pramita", r"\bkimia farma diagnost")
RE_PUSKESMAS = (r"puskesmas",)
RE_SALON = (r"salon", r"\bspa\b", r"barber", r"nail", r"lash", r"eyelash", r"brow", r"waxing", r"massage",
            r"pijat", r"refleksi", r"facial(?! clinic)", r"make ?up", r"mua\b", r"sulam", r"henna", r"rambut")
RE_STORE = (r"\bstore\b", r"\bshop\b", r"\btoko\b", r"official", r"distributor", r"\bagen\b", r"reseller",
            r"kosmetik", r"cosmetic", r"skincare(?! clinic)", r"\bpt\b", r"\bcv\b", r"factory", r"maklon")

T_RS = {"hospital", "general_hospital"}
T_APOTEK = {"pharmacy", "drugstore"}
T_GIGI = {"dental_clinic", "dentist"}
T_LAB = {"medical_lab"}
T_SALON = {"beauty_salon", "beautician", "spa", "nail_salon", "hair_salon", "hair_care", "barber_shop",
           "massage", "sauna", "wellness_center"}
T_STORE = {"store", "cosmetics_store", "wholesaler", "manufacturer", "shopping_mall", "corporate_office",
           "health_and_beauty_store"}
T_MEDICAL = {"skin_care_clinic", "medical_clinic", "doctor", "health", "medical_center"}
T_JUNK = {"government_office", "educational_institution", "veterinary_care", "consultant", "service",
          "point_of_interest"}


def categorize(name: str, primary_type: str | None, types: str | None, keyword_hits: int = 0) -> tuple[str, str, str]:
    n = (name or "").lower()
    pt = primary_type or ""
    ts = set(filter(None, (types or "").split(","))) | {pt}

    # --- eksklusi kuat ---
    if _has(n, *RE_PUSKESMAS):
        return "puskesmas", "high", "nama puskesmas"
    if pt in T_RS or _has(n, *RE_RS):
        return "rumah_sakit", "high", "tipe/nama RS"
    if _has(n, *RE_GIGI) or pt in T_GIGI:
        return "gigi", "high", "gigi/dental"
    if pt in T_LAB or _has(n, *RE_LAB):
        return "lab", "high", "laboratorium"
    if pt in T_APOTEK or (_has(n, *RE_APOTEK) and not _has(n, *RE_CLINIC_WORD)):
        return "apotek", "high", "apotek/drugstore"
    if _has(n, r"\bsunat", r"khitan", r"circumcision"):
        return "lainnya", "high", "klinik sunat"
    if pt == "veterinary_care" or _has(n, r"hewan", r"\bvet", r"pet "):
        return "lainnya", "high", "hewan"

    medical_name = _has(n, *RE_CLINIC_WORD)

    # --- positif, spesifik dulu ---
    if _has(n, *RE_SP):
        return "klinik_kulit_sp", "high", "penanda spesialis kulit di nama"
    if _has(n, *RE_UTAMA):
        if _has(n, *RE_AESTH) or pt == "skin_care_clinic":
            return "klinik_utama", "high", "nama 'klinik utama' + estetik/kulit"
        if keyword_hits >= 3:
            return "klinik_utama", "medium", "nama 'klinik utama', banyak keyword kulit"
        return "klinik_utama_nonkulit", "medium", "klinik utama tanpa penanda kulit"

    if pt in T_STORE or (_has(n, *RE_STORE) and not medical_name):
        return "toko_produk", "medium" if medical_name else "high", "toko/brand/produsen"
    if (pt in T_SALON or _has(n, *RE_SALON)) and not medical_name:
        return "beauty_nonmedis", "high", "salon/spa tanpa kata klinik/dokter"

    if _has(n, *RE_PRATAMA) and not _has(n, *RE_AESTH):
        return "klinik_umum", "high", "pratama/umum/BPJS"

    if _has(n, r"^dr\.? ", r"^dokter ") and not _has(n, r"klinik", r"clinic"):
        conf = "medium" if _has(n, *RE_AESTH) or pt == "skin_care_clinic" else "low"
        return "praktik_dokter", conf, "praktik perorangan"

    if medical_name and (_has(n, *RE_AESTH) or pt == "skin_care_clinic"):
        return "klinik_kecantikan", "high" if _has(n, *RE_AESTH) else "medium", "klinik + kata estetik/skin"
    if pt == "skin_care_clinic":
        # Nama brand tanpa kata klinik (mis. 'ZAP Kemang'); Google bilang skin care clinic.
        return "klinik_kecantikan", "medium" if keyword_hits >= 3 else "low", "tipe Google skin_care_clinic"
    if (pt in T_SALON or _has(n, *RE_SALON)) and medical_name:
        return "klinik_kecantikan", "low", "salon tapi bernama klinik"
    if pt in T_MEDICAL or medical_name:
        if _has(n, *RE_AESTH) or keyword_hits >= 4:
            return "klinik_kecantikan", "low", "medis + banyak keyword kecantikan"
        return "klinik_umum", "medium", "klinik medis tanpa penanda estetik"
    if pt in T_JUNK:
        return "lainnya", "high", f"tipe {pt}"
    return "lainnya", "low", f"tidak dikenali ({pt or 'tanpa tipe'})"
