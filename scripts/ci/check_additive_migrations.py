#!/usr/bin/env python3
"""Additive-migration tripwire for the release workflow.

Scans SQL migration files for statements that drop, rename or rewrite data.
It is a tripwire, not a proof: a human still reads the pending list.

Usage:
    check_additive_migrations.py FILE [FILE ...]
    check_additive_migrations.py --json FILE ...

Exit 0 = no findings, 1 = findings, 2 = usage error.
Override (release run input allow_destructive_migrations) is applied by the
caller, which still prints the findings.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    text: str


# (rule, regex) applied to one normalised statement (comments stripped).
_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("drop-table", re.compile(r"\bDROP\s+TABLE\b", re.I)),
    ("drop-column", re.compile(r"\bDROP\s+COLUMN\b", re.I)),
    ("drop-schema", re.compile(r"\bDROP\s+SCHEMA\b", re.I)),
    ("drop-type", re.compile(r"\bDROP\s+TYPE\b", re.I)),
    ("drop-function", re.compile(r"\bDROP\s+(FUNCTION|PROCEDURE)\b", re.I)),
    ("drop-policy", re.compile(r"\bDROP\s+POLICY\b", re.I)),
    ("rename", re.compile(r"\bRENAME\s+(TO|COLUMN|CONSTRAINT)\b|\bALTER\s+\w+\s+\S+\s+RENAME\b", re.I)),
    ("alter-column-type", re.compile(r"\bALTER\s+COLUMN\s+\S+\s+(SET\s+DATA\s+)?TYPE\b", re.I)),
    ("truncate", re.compile(r"^\s*TRUNCATE\b", re.I)),
    ("delete-from", re.compile(r"^\s*DELETE\s+FROM\b", re.I)),
]
_UPDATE = re.compile(r"^\s*UPDATE\b", re.I)
_SET_NOT_NULL = re.compile(r"\bALTER\s+COLUMN\s+\S+\s+SET\s+NOT\s+NULL\b", re.I)
_HAS_DEFAULT = re.compile(r"\bSET\s+DEFAULT\b|\bDEFAULT\b", re.I)
# A drop is allowed only when the same file re-creates the same object
# (policy name + table, function name): the idempotent-migration pattern.
_DROP_IF_EXISTS_TEMP = re.compile(r"\bDROP\s+TABLE\s+(IF\s+EXISTS\s+)?(pg_temp\.|tmp_|_tmp_)", re.I)


def strip_comments(sql: str) -> str:
    """Remove -- and /* */ comments but keep newlines so line numbers hold.

    String literals and dollar-quoted bodies are left in place; a statement
    that merely mentions DROP inside a string is rare enough to review by eye.
    """
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        two = sql[i : i + 2]
        if two == "--":
            out.append(" ")
            while i < n and sql[i] != "\n":
                i += 1
        elif two == "/*":
            end = sql.find("*/", i + 2)
            end = n if end == -1 else end + 2
            out.append(" " + "\n" * sql.count("\n", i, end))
            i = end
        elif sql[i] == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and sql[j + 1 : j + 2] == "'":
                    j += 2
                elif sql[j] == "'":
                    break
                else:
                    j += 1
            out.append(re.sub(r"[^\n]", " ", sql[i : j + 1]))
            i = j + 1
        else:
            out.append(sql[i])
            i += 1
    return "".join(out)


def _statements(clean: str) -> list[tuple[int, str]]:
    """Split on ; outside of $$ bodies. Returns (first line, statement)."""
    stmts: list[tuple[int, str]] = []
    buf: list[str] = []
    line, start = 1, 1
    in_dollar: str | None = None
    for m in re.finditer(r"\$[A-Za-z_]*\$|;|\n|[^;$\n]+|\$", clean):
        tok = m.group(0)
        if tok == "\n":
            line += 1
            buf.append(tok)
            continue
        if re.fullmatch(r"\$[A-Za-z_]*\$", tok):
            if in_dollar is None:
                in_dollar = tok
            elif in_dollar == tok:
                in_dollar = None
            buf.append(tok)
            continue
        if tok == ";" and in_dollar is None:
            text = "".join(buf)
            if text.strip():
                stmts.append((start, text))
            buf, start = [], line
            continue
        if not buf or not "".join(buf).strip():
            start = line
        buf.append(tok)
    tail = "".join(buf)
    if tail.strip():
        stmts.append((start, tail))
    return stmts


def _outer_where(flat: str) -> bool:
    """True if WHERE appears at parenthesis depth 0 (the UPDATE's own predicate)."""
    depth = 0
    for m in re.finditer(r"[()]|\bWHERE\b|\"[^\"]*\"", flat, re.I):
        tok = m.group(0)
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and tok.upper() == "WHERE":
            return True
    return False


_NAME = r'((?:"[^"]+"|[\w$]+)(?:\.(?:"[^"]+"|[\w$]+))?)'
_DROP_POLICY = re.compile(r"\bDROP\s+POLICY\s+(?:IF\s+EXISTS\s+)?" + _NAME + r"\s+ON\s+" + _NAME, re.I)
_CREATE_POLICY = re.compile(r"\bCREATE\s+POLICY\s+" + _NAME + r"\s+ON\s+" + _NAME, re.I)
_DROP_FUNC = re.compile(r"\bDROP\s+(?:FUNCTION|PROCEDURE)\s+(?:IF\s+EXISTS\s+)?" + _NAME, re.I)
_CREATE_FUNC = re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\s+" + _NAME, re.I)


def _norm(name: str) -> str:
    n = name.replace('"', "").lower()
    return n[7:] if n.startswith("public.") else n


def scan_sql(sql: str, name: str = "<sql>") -> list[Finding]:
    clean = strip_comments(sql)
    created_policies = {(_norm(a), _norm(b)) for a, b in _CREATE_POLICY.findall(clean)}
    created_functions = {_norm(a) for a in _CREATE_FUNC.findall(clean)}
    findings: list[Finding] = []
    for line, stmt in _statements(clean):
        flat = " ".join(stmt.split())
        # Skip the body of CREATE FUNCTION ... $$ ... $$: code inside a
        # function definition is not executed by the migration.
        if re.match(r"^CREATE\b", flat, re.I) and "$" in flat:
            head = flat.split("$", 1)[0]
            flat = head
        hit = False
        for rule, rx in _RULES:
            if not rx.search(flat):
                continue
            if rule == "drop-policy":
                dm = _DROP_POLICY.search(flat)
                if dm and (_norm(dm.group(1)), _norm(dm.group(2))) in created_policies:
                    continue
            if rule == "drop-function":
                dm = _DROP_FUNC.search(flat)
                if dm and _norm(dm.group(1)) in created_functions:
                    continue
            if rule == "drop-table" and _DROP_IF_EXISTS_TEMP.search(flat):
                continue
            findings.append(Finding(name, line, rule, flat[:160]))
            hit = True
        if not hit and _UPDATE.match(flat) and not _outer_where(flat):
            findings.append(Finding(name, line, "update-without-where", flat[:160]))
        if _SET_NOT_NULL.search(flat) and not _HAS_DEFAULT.search(flat):
            findings.append(Finding(name, line, "set-not-null-without-default", flat[:160]))
    return findings


def scan_files(paths: list[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for p in paths:
        findings.extend(scan_sql(p.read_text(encoding="utf-8"), p.name))
    return findings


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    files = [Path(a) for a in argv if not a.startswith("--")]
    if not files:
        print(__doc__, file=sys.stderr)
        return 2
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        print(f"not a file: {', '.join(missing)}", file=sys.stderr)
        return 2
    findings = scan_files(files)
    if as_json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.file}:{f.line}: {f.rule}: {f.text}")
        print(f"{len(findings)} finding(s) in {len(files)} file(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
