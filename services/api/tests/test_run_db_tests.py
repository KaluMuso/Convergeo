"""The database test runner fails on a skipped, failed or missing test (no Postgres needed)."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest
from scripts.run_db_tests import API_ROOT, _run_file, main, problems_in_report, read_list


def _report(tmp_path: Path, cases: str) -> Path:
    path = tmp_path / "report.xml"
    path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")
    return path


def test_all_passed(tmp_path: Path) -> None:
    report = _report(tmp_path, '<testcase name="a"/><testcase name="b"/>')
    assert problems_in_report(report) == (2, [])


@pytest.mark.parametrize("kind", ["skipped", "failure", "error"])
def test_a_test_that_did_not_pass_is_a_problem(tmp_path: Path, kind: str) -> None:
    report = _report(
        tmp_path, f'<testcase name="a"/><testcase classname="t" name="b"><{kind}/></testcase>'
    )
    assert problems_in_report(report) == (1, [f"{kind}: t::b"])


def test_an_empty_or_missing_report_is_a_problem(tmp_path: Path) -> None:
    assert problems_in_report(_report(tmp_path, "")) == (0, ["no tests ran"])
    passed, problems = problems_in_report(tmp_path / "nothing.xml")
    assert passed == 0 and len(problems) == 1


def test_only_a_local_database_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres@db.example.com:5432/postgres")
    assert main([]) == 2
    monkeypatch.delenv("SUPABASE_DB_URL")
    assert main([]) == 2


def test_every_listed_file_exists_once_in_order() -> None:
    names = list(read_list())
    assert names == sorted(names)
    assert [name for name in names if not (API_ROOT / name).is_file()] == []


@pytest.mark.parametrize("line", ["tests/test_a.py empty-databse", "tests/test_b.py"])
def test_a_repeated_file_or_misspelt_mark_is_refused(tmp_path: Path, line: str) -> None:
    listing = tmp_path / "list.txt"
    listing.write_text(f"tests/test_b.py replays-migrations\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="listed twice or unknown mark"):
        read_list(listing)


def test_a_stuck_file_is_stopped_and_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def stuck(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="pytest", timeout=300)

    monkeypatch.setattr("scripts.run_db_tests._recreate", lambda *_args: None)
    monkeypatch.setattr("scripts.run_db_tests.subprocess.run", stuck)
    result = _run_file(
        "tests/test_x.py",
        set(),
        server_url="postgresql://postgres@127.0.0.1/postgres",
        slot=0,
        copy_lock=threading.Lock(),
    )
    assert result == (0, ["tests/test_x.py: stopped after 300 seconds"])
