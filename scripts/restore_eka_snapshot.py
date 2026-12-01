"""Restore Eka from the latest local snapshot, with a staged DB and backup."""
from pathlib import Path
import datetime as dt
import os
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def backup(source, target):
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)

def main():
    from src.config import get_settings
    live = Path(get_settings().database_url.removeprefix('sqlite:///'))
    run_dir = ROOT / 'data/processed/refresh_reports' / ('eka-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S'))
    run_dir.mkdir(parents=True)
    backup(live, run_dir / 'before.sqlite')
    staged = run_dir / 'restored.sqlite'
    backup(live, staged)
    os.environ['DERM_MAPPER_DATABASE_URL'] = 'sqlite:///' + staged.as_posix()
    get_settings.cache_clear()
    from src.db import session_scope
    from src.models import Doctor, Hospital, SourceTier
    from src.scrapers.eka import fetch_all_dermatology_doctors
    from src.scrapers.pipeline import persist_raw_doctor_records
    from src.metrics.coverage import build_coverage_matrix
    from src.scoring.core import compute_core_opportunity_scores
    records = fetch_all_dermatology_doctors(jabodetabek_only=True)
    if not records:
        raise RuntimeError('No Eka snapshot; live database unchanged')
    with session_scope() as session:
        hospitals = session.query(Hospital).filter_by(preferred_rank_group='Eka Hospital').all()
        ids = [h.id for h in hospitals]
        for doctor in session.query(Doctor).filter(Doctor.hospital_id.in_(ids)).all():
            session.delete(doctor)
        session.flush()
        summary = persist_raw_doctor_records(session, records, source='eka', preferred_group='Eka Hospital', source_tier=SourceTier.TIER_3_MANUAL)
        if summary['hospital_unmatched'] or not summary['doctors_created']:
            raise RuntimeError(f'Incomplete restoration: {summary}')
        print(summary)
    build_coverage_matrix()
    compute_core_opportunity_scores(universe='preferred_private')
    with sqlite3.connect(staged) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not connection.execute('SELECT count(*) FROM schedule_slots s LEFT JOIN doctors d ON d.id=s.doctor_id WHERE d.id IS NULL').fetchone()[0]
        rows = connection.execute('SELECT h.name,m.n_dermatologists_unique,m.n_sessions_week,m.doctor_hours_week,m.dermatologist_count_status FROM hospitals h JOIN hospital_practice_metrics m ON m.hospital_id=h.id WHERE h.preferred_rank_group=? ORDER BY h.name', ('Eka Hospital',)).fetchall()
        if len(rows) != len(hospitals) or any(not row[1] for row in rows):
            raise RuntimeError(f'Eka branch still empty: {rows}')
        for row in rows:
            print(row)
    backup(staged, live)
    print(f'RESTORED; backup: {run_dir / "before.sqlite"}')

if __name__ == '__main__':
    main()
