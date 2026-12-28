"""Run the database test files that need a real Postgres, and fail if any test is skipped.

The API test shards have no Postgres, so these files skip there. This runner applies the
migrations once, gives every file listed in ``scripts/ci/api-db-test-files.txt`` its own copy
of that database, runs a few files at the same time, and fails unless every test in every
file passed.

    SUPABASE_DB_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres \\
      uv run python -m scripts.run_db_tests [tests/test_ledger.py ...]

The server must be local and disposable: databases named ``db_tests_*`` are dropped.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from tests.rls.conftest import PgConn, apply_migrations

API_ROOT = Path(__file__).resolve().parents[1]
LIST_FILE = API_ROOT.parents[1] / "scripts" / "ci" / "api-db-test-files.txt"
TEMPLATE_DB = "db_tests_template"
# Starts from an empty database instead of a copy of the migrated one.
EMPTY_MARK = "empty-database"
# Replays the migrations. They create server-wide roles, so two replays never run at once.
REPLAY_MARK = "replays-migrations"
MARKS = {EMPTY_MARK, REPLAY_MARK}
WORKERS = 4
# The slowest file takes about 20 seconds; a test stuck on a lock must not hang the job.
FILE_TIMEOUT_SECONDS = 300


def read_list(path: Path = LIST_FILE) -> dict[str, set[str]]:
    """Every listed test file with its marks."""
    entries: dict[str, set[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        if words[0] in entries or set(words[1:]) - MARKS:
            raise ValueError(f"{path.name}: listed twice or unknown mark: {line}")
        entries[words[0]] = set(words[1:])
    return entries


def problems_in_report(report: Path) -> tuple[int, list[str]]:
    """(tests that passed, one line per test that did not)."""
    try:
        cases = list(ET.parse(report).getroot().iter("testcase"))
    except (OSError, ET.ParseError) as error:
        return 0, [f"no readable test report: {error}"]
    problems: list[str] = []
    for case in cases:
        for kind in ("skipped", "failure", "error"):
            if case.find(kind) is not None:
                problems.append(f"{kind}: {case.get('classname')}::{case.get('name')}")
                break
    if not cases:
        problems.append("no tests ran")
    return len(cases) - len(problems) if cases else 0, problems


def _database_url(server_url: str, name: str) -> str:
    return urlunsplit(urlsplit(server_url)._replace(path=f"/{name}"))


def _recreate(admin: PgConn, name: str, template: str | None = None) -> None:
    suffix = f" TEMPLATE {template}" if template else ""
    for statement in (
        f"DROP DATABASE IF EXISTS {name} WITH (FORCE)",
        f"CREATE DATABASE {name}{suffix}",
    ):
        result = admin.run(statement)
        if not result.ok:
            raise RuntimeError(f"{statement}: {result.error}")


def _test_environment(server_url: str, slot: int) -> dict[str, str]:
    run_url = _database_url(server_url, f"db_tests_run_{slot}_test")
    return {
        **os.environ,
        "SUPABASE_DB_URL": run_url,
        "ORDER_TEST_DB_URL": run_url,
        "FIXB_TEST_DB_URL": run_url,
        "INTAKE_ATOMIC_TEST_DATABASE_URL": run_url,
        "IN_APP_NOTIF_TEST_DATABASE_URL": _database_url(
            server_url, f"db_tests_scratch_{slot}_test"
        ),
        "LICENCE_SWEEP_PG_DSN": _database_url(server_url, "postgres"),
        "CATALOG_MODERATION_ISOLATED_DB": "1",
        "REFUNDS_OWED_ISOLATED_DB": "1",
        "SOCIAL_CONTACTS_ISOLATED_DB": "1",
    }


def _run_file(
    name: str, marks: set[str], *, server_url: str, slot: int, copy_lock: threading.Lock
) -> tuple[int, list[str]]:
    """Run one file on its own database; print its output in one piece."""
    started = time.monotonic()
    database = f"db_tests_run_{slot}_test"
    with copy_lock:
        _recreate(
            PgConn(_database_url(server_url, "postgres")),
            database,
            None if EMPTY_MARK in marks else TEMPLATE_DB,
        )
    with tempfile.TemporaryDirectory() as reports:
        report = Path(reports) / "report.xml"
        log = Path(reports) / "output.txt"
        with log.open("wb") as output:
            try:
                exit_code = subprocess.run(
                    [sys.executable, "-m", "pytest", name, "-q", "-rs", f"--junit-xml={report}"],
                    cwd=API_ROOT,
                    env=_test_environment(server_url, slot),
                    check=False,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=FILE_TIMEOUT_SECONDS,
                ).returncode
                passed, problems = problems_in_report(report)
            except subprocess.TimeoutExpired:
                exit_code, passed = 1, 0
                problems = [f"stopped after {FILE_TIMEOUT_SECONDS} seconds"]
        text = log.read_text(encoding="utf-8", errors="replace")
    if exit_code != 0 and not problems:
        problems.append(f"pytest exit code {exit_code}")
    seconds = time.monotonic() - started
    print(
        f"::group::{name}: {passed} passed, {len(problems)} not, {seconds:.0f}s\n"
        f"{text}\n::endgroup::",
        flush=True,
    )
    return passed, [f"{name}: {problem}" for problem in problems]


def main(argv: list[str]) -> int:
    server_url = os.environ.get("SUPABASE_DB_URL", "")
    if urlsplit(server_url).hostname not in {"127.0.0.1", "localhost"}:
        print("FAIL: SUPABASE_DB_URL must name a local, disposable Postgres", file=sys.stderr)
        return 2
    entries = read_list()
    if argv:
        unknown = sorted(set(argv) - set(entries))
        if unknown:
            print(f"FAIL: not in {LIST_FILE.name}: {unknown}", file=sys.stderr)
            return 2
        entries = {name: marks for name, marks in entries.items() if name in argv}

    admin = PgConn(_database_url(server_url, "postgres"))
    _recreate(admin, TEMPLATE_DB)
    apply_migrations(PgConn(_database_url(server_url, TEMPLATE_DB)))

    replays = [name for name, marks in entries.items() if REPLAY_MARK in marks]
    # One slot works through the replays in order; the others share the remaining files.
    lanes = [replays] if replays else []
    lanes += [[name] for name in entries if name not in replays]
    copy_lock = threading.Lock()
    slots: queue.SimpleQueue[int] = queue.SimpleQueue()
    for slot in range(WORKERS):
        slots.put(slot)

    def run_lane(names: list[str]) -> list[tuple[int, list[str]]]:
        slot = slots.get()
        try:
            return [
                _run_file(
                    name, entries[name], server_url=server_url, slot=slot, copy_lock=copy_lock
                )
                for name in names
            ]
        finally:
            slots.put(slot)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = [result for lane in pool.map(run_lane, lanes) for result in lane]
    passed_total = sum(passed for passed, _ in results)
    failures = [problem for _, problems in results for problem in problems]

    if failures:
        print(f"FAIL: {len(failures)} database tests skipped or failed", file=sys.stderr)
        print("\n".join(failures), file=sys.stderr)
        return 1
    print(f"OK: {passed_total} database tests in {len(entries)} files passed (0 skipped).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
