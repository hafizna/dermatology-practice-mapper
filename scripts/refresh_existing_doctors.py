"""Refresh mapped hospitals from live sources, preserving unavailable sources.

Work on a SQLite backup, validate/recompute it, then copy it into the live DB.
Manual Eka snapshots are left untouched. Raw fetches run in separate processes
so each adapter's warnings can be audited before replacing any existing data.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import json
import os
from pathlib import Path
import pickle
import sqlite3
import subprocess
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def backup(source: Path, destination: Path) -> None:
    with sqlite3.connect(source) as src, sqlite3.connect(destination) as dst:
        src.backup(dst)


def read_log(path: Path) -> str:
    content = path.read_bytes()
    return content.decode("utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", errors="replace")


def worker(source: str, output: Path) -> None:
    from src.scrapers.registry import ADAPTERS
    records = ADAPTERS[source](use_cache=False).fetch_all_dermatology_doctors(jabodetabek_only=True)
    with output.open("wb") as handle:
        pickle.dump(records, handle)
    print(f"FETCH_COMPLETE {source}: {len(records)} records", flush=True)


def main(replay_run: Path | None = None) -> None:
    from src.config import get_settings, get_sources_config
    from scripts.run_pipeline_all import NETWORK_SOURCES

    live = Path(get_settings().database_url.removeprefix("sqlite:///"))
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).strftime("%Y%m%d-%H%M%S")
    run_dir = live.parent / "refresh_reports" / stamp
    run_dir.mkdir(parents=True)
    original = run_dir / "before.sqlite"
    staged = run_dir / "refreshed.sqlite"
    backup(live, original)
    backup(original, staged)
    os.environ["DERM_MAPPER_DATABASE_URL"] = "sqlite:///" + staged.as_posix()
    get_settings.cache_clear()

    from src.db import session_scope
    from src.models import Doctor, Hospital, ScheduleSlot
    from src.scrapers.pipeline import persist_raw_doctor_records

    def fetch(source: str):
        if replay_run is not None:
            log_path = replay_run / f"{source}.log"
            if source == "emc" and (replay_run / "emc-retry.log").exists():
                log_path = replay_run / "emc-retry.log"
            code = 0 if f"FETCH_COMPLETE {source}:" in read_log(log_path) else 1
            return source, code, log_path, replay_run / f"{source}.pickle"
        log_path = run_dir / f"{source}.log"
        payload_path = run_dir / f"{source}.pickle"
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--worker", source, "--output", str(payload_path)],
                stdout=log, stderr=subprocess.STDOUT, cwd=ROOT, timeout=1800,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        return source, result.returncode, log_path, payload_path

    results = {"eka": {"status": "preserved_manual_snapshot"}}
    groups = {source: group for source, _, group in NETWORK_SOURCES}
    cfg = get_sources_config()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(fetch, source) for source in groups]
        for future in as_completed(futures):
            try:
                source, code, log_path, payload_path = future.result()
            except Exception as exc:
                raise RuntimeError("Worker failed; live database remains unchanged") from exc
            log_text = read_log(log_path)
            issues = [line for line in log_text.splitlines() if any(token in line for token in (
                "fetch_failed", "branches_incomplete", "entries_missing_slug", "entries_missing_clinic",
            ))]
            # Branch fetch failures omit that branch entirely: only hospitals
            # with fresh records are replaced below. Doctor-detail failures
            # can leave incomplete records at an otherwise fetched hospital.
            unsafe_issues = [line for line in issues if not any(token in line for token in (
                "branch_schedule_fetch_failed", "branch_fetch_failed", "branches_incomplete",
            ))]
            if code or unsafe_issues:
                results[source] = {"status": "preserved_fetch_failure", "returncode": code, "issues": issues, "log": str(log_path)}
                print(f"{source}: source unavailable/incomplete, previous data preserved", flush=True)
                continue
            with payload_path.open("rb") as handle:
                records = pickle.load(handle)
            if not records:
                results[source] = {"status": "preserved_empty_response"}
                continue
            domains = {(urlparse(url).hostname or "").removeprefix("www.") for url in cfg.doctor_schedule_sources[source].base_urls}
            with session_scope() as session:
                group_ids = {hospital.id for hospital in session.query(Hospital).filter(Hospital.preferred_rank_group == groups[source])}
                old = {doctor.id: doctor.hospital_id for doctor in session.query(Doctor).all()
                       if (urlparse(doctor.source_url or "").hostname or "").removeprefix("www.") in domains
                       or doctor.hospital_id in group_ids}
                before_ids = {doctor.id for doctor in session.query(Doctor).all()}
                summary = persist_raw_doctor_records(session, records, source=source, preferred_group=groups[source])
                session.flush()
                added = [doctor for doctor in session.query(Doctor).all() if doctor.id not in before_ids]
                if not added:
                    raise RuntimeError(f"{source}: fetched records did not match any mapped hospital")
                updated_hospitals = {doctor.hospital_id for doctor in added}
                obsolete_ids = [key for key, hospital_id in old.items() if hospital_id in updated_hospitals]
                session.query(ScheduleSlot).filter(ScheduleSlot.doctor_id.in_(obsolete_ids)).delete(synchronize_session=False)
                session.query(Doctor).filter(Doctor.id.in_(obsolete_ids)).delete(synchronize_session=False)
                summary["hospitals_updated"] = len(updated_hospitals)
                summary["hospitals_preserved_no_fresh_records"] = len(set(old.values()) - updated_hospitals)
                summary["old_doctors_replaced"] = len(obsolete_ids)
            results[source] = {"status": "updated_partial" if issues else "updated", "issues": issues, **summary}
            print(f"{source}: {summary}", flush=True)
            (run_dir / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    from src.metrics.coverage import build_coverage_matrix
    from src.scoring.core import compute_core_opportunity_scores
    build_coverage_matrix()
    compute_core_opportunity_scores(universe="preferred_private")
    with sqlite3.connect(staged) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Database integrity check failed")
        if connection.execute("SELECT count(*) FROM schedule_slots s LEFT JOIN doctors d ON d.id=s.doctor_id WHERE d.id IS NULL").fetchone()[0]:
            raise RuntimeError("Orphan schedules found")
        results["totals"] = {table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                             for table in ("hospitals", "doctors", "schedule_slots")}
    results["completed_at_wib"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).isoformat()
    (run_dir / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    backup(staged, live)
    print(f"REFRESH_COMPLETE {run_dir}\n{results['totals']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--replay-run", type=Path, help="Apply audited raw results from an earlier refresh run")
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.output)
    else:
        main(args.replay_run)
