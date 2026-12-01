import pytest

from src.parsing.schedule import parse_schedule_entries
from src.scrapers.base import StructureChangedError
from src.scrapers.mandaya import MandayaScraper, _parse_doctor_cards
from src.scrapers.pipeline import extract_hospital_names


def _listing(branch="Mandaya Royal Hospital Puri", time="<div>09:00 - 11:00</div><div>17:00 - 19:00</div>"):
    return f'''<div class="item-dokter-container">
    <div class="doctor-info"><a href="/dokter/example/"><h3 class="doctor-name">dr. Contoh, Sp.DVE</h3></a></div>
    <div class="schedule-location"><div class="col-md-7"><i></i> {branch}</div></div>
    <div class="table-jadwal"><table><tbody><tr><td>MONDAY</td><td>{time}</td></tr></tbody></table></div>
    </div><p>Page : 1 - 0 of 1 results</p>'''


def test_branch_and_multiple_sessions(monkeypatch):
    scraper = MandayaScraper()
    monkeypatch.setattr(scraper, "_get_html", lambda *a, **kw: _listing())
    records = scraper.fetch_all_dermatology_doctors()
    assert len(records) == 1
    assert extract_hospital_names(records[0], source="mandaya") == ["Mandaya Royal Hospital Puri"]
    slots = parse_schedule_entries(records[0].raw_schedule_entries, source="mandaya")
    assert len(slots) == 2
    assert all(slot.day_of_week == 0 for slot in slots)


def test_karawang_outside_scope(monkeypatch):
    scraper = MandayaScraper()
    monkeypatch.setattr(scraper, "_get_html", lambda *a, **kw: _listing("Mandaya Hospital Karawang"))
    assert scraper.fetch_all_dermatology_doctors() == []
    assert len(scraper.fetch_all_dermatology_doctors(jabodetabek_only=False)) == 1


def test_unknown_schedule_preserved():
    record = _parse_doctor_cards(_listing(time="Sesuai perjanjian"))[0]
    slots = parse_schedule_entries(record.raw_schedule_entries, source="mandaya")
    assert not slots or all(s.start_time is None for s in slots)


@pytest.mark.parametrize("html", ["<html></html>", _listing().replace("of 1 results", "of 20 results")])
def test_incomplete_response_rejected(html):
    with pytest.raises(StructureChangedError):
        _parse_doctor_cards(html)
