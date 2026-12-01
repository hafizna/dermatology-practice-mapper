"""Mandaya official public doctor search (verified 2026-10-16).

robots.txt has no restrictions. The /wp-json/lima/dokter/id API was
inspected, but its hospital_work fields are empty and it has no session
times. Use the site's own public GET search response for branch and
weekly schedule evidence instead. Never infer branch from doctor name.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from src.parsing.credentials import is_dermatologist_credential
from src.scrapers.base import BaseScraper, HospitalRef, RawDoctorRecord, StructureChangedError

SITE_BASE = "https://mandayahospitalgroup.com"
SEARCH_URL = f"{SITE_BASE}/wp-admin/admin-ajax.php"


def _parse_doctor_cards(html: str) -> list[RawDoctorRecord]:
    tree = HTMLParser(html)
    cards = tree.css(".item-dokter-container")
    if not cards:
        raise StructureChangedError("Mandaya: doctor search returned no cards")
    records = []
    for card in cards:
        name_node = card.css_first(".doctor-name")
        branch_node = card.css_first(".schedule-location .col-md-7")
        link = card.css_first('.doctor-info a[href*="/dokter/"]')
        if name_node is None or branch_node is None or link is None:
            raise StructureChangedError("Mandaya: missing doctor identity or branch")
        name = name_node.text(strip=True).replace("\u2060", "").strip()
        if not is_dermatologist_credential(name):
            continue
        branch = branch_node.text(separator=" ", strip=True).strip()
        entries = []
        for row in card.css(".table-jadwal tbody tr"):
            cells = row.css("td")
            if len(cells) != 2:
                raise StructureChangedError("Mandaya: unexpected schedule row")
            for time_node in cells[1].css("div") or [cells[1]]:
                entries.append({"day_text": cells[0].text(strip=True),
                                "time_text": time_node.text(separator=" ", strip=True)})
        records.append(RawDoctorRecord(
            raw_name=name, raw_credentials_text=name,
            raw_schedule_entries=entries,
            source_url=urljoin(SITE_BASE, link.attributes["href"]),
            raw_payload={"branch_name": branch, "card_html": card.html},
        ))
    total = re.search(r"of\s+(\d+)\s+results", tree.text())
    if total is None or int(total[1]) != len(cards):
        raise StructureChangedError("Mandaya: search incomplete or pagination changed")
    return records


class MandayaScraper(BaseScraper):
    group_name = "mandaya"
    base_urls = [SITE_BASE]
    requires_js = False

    def _records(self):
        return _parse_doctor_cards(self._get_html(
            SEARCH_URL, hospital_slug="_group", cache_key="dermatology",
            params={"action": "get_spesial_adv", "spesialis": "kulit-dan-kelamin"},
        ))

    def discover_hospitals(self) -> list[HospitalRef]:
        return [HospitalRef(name=name, url=SEARCH_URL)
                for name in dict.fromkeys(r.raw_payload["branch_name"] for r in self._records())]

    def fetch_doctors(self, hospital: HospitalRef) -> list[RawDoctorRecord]:
        return [r for r in self._records() if r.raw_payload["branch_name"] == hospital.name]

    def fetch_all_dermatology_doctors(self, *, jabodetabek_only=True) -> list[RawDoctorRecord]:
        records = self._records()
        if jabodetabek_only:
            records = [r for r in records if r.raw_payload["branch_name"] in
                       {"Mandaya Royal Hospital Puri", "Mandaya Royal Puri"}]
        return list({(r.source_url, r.raw_payload["branch_name"]): r for r in records}.values())
