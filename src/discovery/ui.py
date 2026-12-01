"""Tab 'Klinik': kandidat klinik kecantikan/kulit dari discovery Google Places."""
from __future__ import annotations

from html import escape

import folium
import pandas as pd
import streamlit as st
from sqlalchemy import inspect, text
from streamlit_folium import st_folium

from src.discovery.categorize import SHORTLIST

CATEGORY_LABELS = {
    "klinik_utama": "Klinik utama (kulit/estetik)",
    "klinik_kulit_sp": "Klinik/praktik spesialis kulit",
    "klinik_kecantikan": "Klinik kecantikan",
    "praktik_dokter": "Praktik dokter perorangan",
    "klinik_utama_nonkulit": "Klinik utama non-kulit",
    "klinik_umum": "Klinik umum/pratama",
    "beauty_nonmedis": "Salon/spa (non-medis)",
    "toko_produk": "Toko/brand produk",
    "rumah_sakit": "Rumah sakit",
    "apotek": "Apotek", "gigi": "Gigi", "lab": "Lab", "puskesmas": "Puskesmas", "lainnya": "Lainnya",
}
CATEGORY_COLORS = {"klinik_utama": "#7b2cbf", "klinik_kulit_sp": "#d62828", "klinik_kecantikan": "#f77f00"}


@st.cache_data(ttl=600)
def _load(_engine) -> pd.DataFrame:
    if "clinic_candidates_raw" not in inspect(_engine).get_table_names():
        return pd.DataFrame()
    with _engine.connect() as conn:
        return pd.read_sql(text(
            "select place_id, name, brand, category, category_confidence, region, area, address, lat, lon, "
            "rating, review_count, website, phone, ig_handle, ig_followers, specialist_count, maps_url, "
            "keyword_hits, enriched_at from clinic_candidates_raw"), conn)


@st.cache_data(ttl=600)
def _load_hospitals(_engine) -> pd.DataFrame:
    with _engine.connect() as conn:
        return pd.read_sql(text(
            "select name, lat, lon from hospitals where lat is not null and lon is not null "
            "and duplicate_of_hospital_id is null"), conn)


def render_clinics(engine) -> None:
    st.subheader("Kandidat klinik")
    df = _load(engine)
    if df.empty:
        st.info("Belum ada data klinik. Jalankan `python scripts/discover_clinics.py` lalu "
                "`python scripts/categorize_clinics.py`.")
        return
    st.caption("Sumber: pencarian keyword di Google Maps, dikategorikan otomatis dari nama dan tipe tempat. "
               "Jumlah review dipakai sebagai proxy volume pasien; rating klinik kecantikan sering "
               "terdongkrak insentif review, jadi jangan dibaca sebagai kualitas.")

    c1, c2, c3 = st.columns(3)
    cats = [c for c in CATEGORY_LABELS if c in set(df["category"].dropna())]
    sel_cat = c1.multiselect("Kategori", cats, default=[c for c in cats if c in SHORTLIST],
                             format_func=lambda c: CATEGORY_LABELS.get(c, c))
    regions = sorted(df["region"].dropna().unique())
    sel_reg = c2.multiselect("Wilayah", regions, default=[])
    conf = c3.multiselect("Keyakinan kategori", ["high", "medium", "low"], default=["high", "medium"])
    c4, c5, c6 = st.columns(3)
    min_rev = c4.number_input("Review minimum", min_value=0, value=0, step=50)
    only_enriched = c5.checkbox("Hanya yang sudah punya data review", value=False)
    show_rs = c6.checkbox("Tampilkan RS (abu-abu)", value=False)
    query = st.text_input("Cari nama/brand", "")

    f = df[df["category"].isin(sel_cat) & df["category_confidence"].isin(conf)]
    if sel_reg:
        f = f[f["region"].isin(sel_reg)]
    if only_enriched:
        f = f[f["enriched_at"].notna()]
    if min_rev:
        f = f[f["review_count"].fillna(0) >= min_rev]
    if query.strip():
        q = query.strip().lower()
        f = f[f["name"].str.lower().str.contains(q, regex=False) | f["brand"].fillna("").str.contains(q, regex=False)]

    m1, m2, m3 = st.columns(3)
    m1.metric("Lokasi", f"{len(f):,}")
    m2.metric("Brand", f"{f['brand'].nunique():,}")
    m3.metric("Sudah punya data review", f"{f['enriched_at'].notna().sum():,}")

    f = f.assign(instagram=f["ig_handle"].map(lambda h: f"https://instagram.com/{h}" if isinstance(h, str) and h else None))
    st.caption("IG diambil dari link di website klinik (belum diverifikasi). Spesialis kulit = jumlah dokter "
               "bergelar SpKK/SpDV(E) yang tertulis di website: batas bawah, kosong = website tidak terbaca.")
    ig_col = st.column_config.LinkColumn("instagram", display_text=r"https://instagram\.com/(.*)")
    view_brand = st.toggle("Ringkas per brand", value=False)
    if view_brand:
        g = (f.groupby("brand", dropna=False)
             .agg(cabang=("place_id", "count"), total_review=("review_count", "sum"),
                  rating=("rating", "mean"), spesialis=("specialist_count", "max"),
                  instagram=("instagram", lambda s: next((x for x in s if x), None)),
                  ig_followers=("ig_followers", "max"),
                  wilayah=("region", lambda s: ", ".join(sorted(set(s.dropna())))),
                  contoh=("name", "first"), website=("website", lambda s: next((x for x in s if x), None)))
             .reset_index().sort_values("total_review", ascending=False))
        st.dataframe(g, hide_index=True, width="stretch", column_config={
            "rating": st.column_config.NumberColumn(format="%.2f"),
            "spesialis": st.column_config.NumberColumn("spesialis kulit"),
            "instagram": ig_col,
            "website": st.column_config.LinkColumn()})
    else:
        t = f.sort_values("review_count", ascending=False, na_position="last")
        st.dataframe(t[["name", "brand", "category", "region", "area", "review_count", "rating",
                        "specialist_count", "instagram", "ig_followers", "website", "maps_url"]],
                     hide_index=True, width="stretch", column_config={
            "category": st.column_config.TextColumn("kategori"),
            "review_count": st.column_config.NumberColumn("review"),
            "rating": st.column_config.NumberColumn(format="%.1f"),
            "specialist_count": st.column_config.NumberColumn("spesialis kulit"),
            "instagram": ig_col,
            "website": st.column_config.LinkColumn(),
            "maps_url": st.column_config.LinkColumn("maps", display_text="buka")})

    pts = f.dropna(subset=["lat", "lon"])
    if pts.empty:
        return
    fmap = folium.Map(location=[pts["lat"].mean(), pts["lon"].mean()], zoom_start=10, tiles="OpenStreetMap")
    if show_rs:
        for _, h in _load_hospitals(engine).iterrows():
            folium.CircleMarker([h["lat"], h["lon"]], radius=3, color="#666", fill=True, fill_opacity=0.6,
                                weight=1, tooltip=escape(f"RS: {h['name']}")).add_to(fmap)
    max_rev = max(float(pts["review_count"].fillna(0).max()), 1.0)
    for _, r in pts.iterrows():
        rev = r["review_count"]
        radius = 3 + 9 * ((rev or 0) / max_rev) ** 0.5 if pd.notna(rev) else 3
        tip = f"{r['name']} · {int(rev):,} review" if pd.notna(rev) else r["name"]
        folium.CircleMarker([r["lat"], r["lon"]], radius=radius, weight=1,
                            color=CATEGORY_COLORS.get(r["category"], "#999"), fill=True, fill_opacity=0.6,
                            tooltip=escape(tip)).add_to(fmap)
    st.caption("🟣 klinik utama · 🔴 spesialis kulit · 🟠 klinik kecantikan · ukuran = jumlah review "
               "(titik kecil = belum ada data review).")
    st_folium(fmap, height=560, use_container_width=True, returned_objects=[], key="clinic_map")
