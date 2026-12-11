"""Exercise rollback output with only local command doubles, never Docker."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BLUEGREEN_IN_REPO = _REPO_ROOT / "infra" / "redeploy-api-bluegreen.sh"
_BLUEGREEN_PLAN = Path("/mnt/project-files/plans/redeploy-api-bluegreen.sh")


def _resolve_bluegreen_script() -> Path | None:
    for candidate in (_BLUEGREEN_IN_REPO, _BLUEGREEN_PLAN):
        if candidate.is_file():
            return candidate
    return None


_BLUEGREEN_SCRIPT = _resolve_bluegreen_script()


def _shell_string_constant(source: str, name: str) -> str | None:
    match = re.search(rf'^{re.escape(name)}="([^"]*)"', source, flags=re.MULTILINE)
    return match.group(1) if match else None


def _stops_named_container(line: str, name: str) -> bool:
    return bool(re.search(r"docker\s+(rm|stop)\b", line)) and name in line


def _first_matching_line_index(
    lines: list[str],
    predicate: Callable[[str, int], bool],
    *,
    start: int = 0,
) -> int | None:
    for index in range(start, len(lines)):
        if predicate(lines[index], index):
            return index
    return None


@pytest.mark.xfail(
    strict=True,
    reason="redeploy script PR not merged",
    condition=_BLUEGREEN_SCRIPT is None,
)
def test_bluegreen_redeploy_starts_new_healthy_before_stopping_old() -> None:
    """Live container stays up until the blue/green candidate passes /healthz."""
    assert _BLUEGREEN_SCRIPT is not None
    source = _BLUEGREEN_SCRIPT.read_text(encoding="utf-8")
    lines = source.splitlines()

    active_name = _shell_string_constant(source, "ACTIVE_NAME") or _shell_string_constant(
        source, "OLD_NAME"
    )
    new_name = _shell_string_constant(source, "NEW_NAME") or _shell_string_constant(
        source, "CANDIDATE_NAME"
    )
    assert active_name and new_name, (
        "expected ACTIVE_NAME/OLD_NAME and NEW_NAME/CANDIDATE_NAME string constants"
    )
    assert active_name != new_name

    new_run_line = _first_matching_line_index(
        lines, lambda line, _index: "docker run" in line and new_name in line
    )
    assert new_run_line is not None, f"missing docker run for new container {new_name!r}"

    new_healthy_line = _first_matching_line_index(
        lines,
        lambda line, index: index > new_run_line
        and "healthy" in line.lower()
        and ("✓" in line or "healthy —" in line.lower()),
        start=new_run_line + 1,
    )
    assert new_healthy_line is not None, "missing post-health success line for the new container"

    stop_old_line = _first_matching_line_index(
        lines,
        lambda line, index: index > new_run_line
        and _stops_named_container(line, active_name)
        and new_name not in line,
        start=new_run_line + 1,
    )
    assert stop_old_line is not None, f"missing docker stop/rm for live container {active_name!r}"
    assert new_healthy_line < stop_old_line, (
        "live container must not be stopped until the new container is confirmed healthy"
    )

    for index, line in enumerate(lines):
        if index >= new_healthy_line:
            break
        if _stops_named_container(line, active_name):
            raise AssertionError(
                "old container stopped before new healthy at "
                f"{_BLUEGREEN_SCRIPT}:{index + 1}: {line.strip()!r}"
            )


def _bash_path(path: Path) -> str:
    resolved = path.resolve().as_posix()
    if os.name == "nt":
        return f"/{resolved[0].lower()}{resolved[2:]}"
    return resolved


def _bash_executable() -> str:
    if os.name == "nt":
        return r"C:\Program Files\Git\bin\bash.exe"
    return shutil.which("bash") or "bash"


def test_api_image_records_its_own_source_revision() -> None:
    dockerfile = Path(__file__).resolve().parents[3] / "infra" / "api.Dockerfile"
    assert 'LABEL org.opencontainers.image.revision="${GIT_SHA}"' in dockerfile.read_text(
        encoding="utf-8"
    )


def test_staging_deploy_requires_full_source_sha() -> None:
    script = Path(__file__).resolve().parents[3] / "infra" / "staging" / "redeploy-api-staging.sh"
    source = script.read_text(encoding="utf-8")
    assert '[[ ! "$TAG" =~ ^[0-9a-f]{40}$ ]]' in source
    assert '-e "GIT_SHA=${TAG}"' in source


@pytest.mark.parametrize(
    ("previous_sha", "candidate_sha", "tag"),
    [
        ("d" * 40, "c" * 40, "c" * 40),
        ("unknown", "c" * 40, "c" * 40),
        ("d" * 7, "c" * 40, "c" * 40),
        ("d" * 40, "e" * 40, "c" * 40),
        ("d" * 40, "c" * 40, "latest"),
    ],
)
def test_failed_redeploy_uses_only_verified_previous_image_identity(
    tmp_path: Path, previous_sha: str, candidate_sha: str, tag: str
) -> None:
    mock_bin = tmp_path / "bin"
    mock_bin.mkdir()
    docker = mock_bin / "docker"
    docker.write_text(
        """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$MOCK_LOG"
case "$1" in
  pull|rm|run|ps) exit 0 ;;
  inspect) printf 'sha256:%064d\\n' 1 ;;
  image)
    if [[ "$3" == sha256:* ]]; then
      printf '%s\\n' "$MOCK_PREV_SHA"
    elif [[ "$5" == *RepoDigests* ]]; then
      printf 'ghcr.io/kalumuso/convergeo-api@sha256:%064d\\n' 2
    else
      printf '%s\\n' "$MOCK_CANDIDATE_SHA"
    fi ;;
  *) exit 99 ;;
esac
""",
        encoding="utf-8",
        newline="\n",
    )
    docker.chmod(0o755)
    for name, body in (
        ("curl", "exit 22"),
        ("sleep", "exit 0"),
        ("seq", "printf '1\\n'"),
    ):
        mock_command = mock_bin / name
        mock_command.write_text(
            f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8", newline="\n"
        )
        mock_command.chmod(0o755)
    env_file = tmp_path / "api.env"
    env_file.write_text(f"GIT_SHA={'b' * 40}\n", encoding="utf-8")
    log = tmp_path / "docker.log"
    environment = {
        **os.environ,
        "API_ENV_FILE": _bash_path(env_file),
        "MOCK_LOG": _bash_path(log),
        "MOCK_PREV_SHA": previous_sha,
        "MOCK_CANDIDATE_SHA": candidate_sha,
    }
    candidate = "c" * 40
    script = Path(__file__).resolve().parents[3] / "infra" / "redeploy-api.sh"
    command = (
        f"PATH={shlex.quote(_bash_path(mock_bin))}:$PATH "
        f"bash {shlex.quote(_bash_path(script))} {tag}"
    )
    result = subprocess.run(
        [_bash_executable(), "-c", command],
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert f"image inspect ghcr.io/kalumuso/convergeo-api:{tag}" in calls
    if candidate_sha != candidate:
        assert "candidate image source SHA differs" in result.stderr
        assert "rm -f" not in calls and "run -d" not in calls
        return
    assert "inspect --format {{.Image}}" in calls
    previous_image_id = "sha256:" + "0" * 63 + "1"
    assert f"image inspect {previous_image_id}" in calls
    expected_tag = candidate if tag != "latest" else "0" * 63 + "2"
    assert f"API_IMAGE_TAG={expected_tag}" in calls
    assert f"--env-file {_bash_path(env_file)} -e GIT_SHA={candidate}" in calls
    if previous_sha == "d" * 40:
        rollback = next(line for line in result.stderr.splitlines() if "rollback:" in line)
        assert f"GIT_SHA={previous_sha}" in rollback
        assert f"API_IMAGE_TAG={previous_sha}" in rollback
        assert "sha256:" in rollback
        assert candidate not in rollback
    else:
        assert "verify its identity before redeploying" in result.stderr
        assert "rollback: docker rm" not in result.stderr
