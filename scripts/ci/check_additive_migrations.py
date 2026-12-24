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
    ("drop-schema", re.compile(r"\bDROP\s+SCHEMA\b", re.I)),
    ("drop-type", re.compile(r"\bDROP\s+TYPE\b", re.I)),
    ("drop-function", re.compile(r"\bDROP\s+(FUNCTION|PROCEDURE)\b", re.I)),
    ("drop-policy", re.compile(r"\bDROP\s+POLICY\b", re.I)),
    ("rename", re.compile(r"\bRENAME\s+(TO|COLUMN|CONSTRAINT)\b|\bALTER\s+\w+\s+\S+\s+RENAME\b", re.I)),
    ("truncate", re.compile(r"^\s*TRUNCATE\b", re.I)),
]
_ALTER_TABLE = re.compile(r"^\s*ALTER\s+TABLE\b", re.I)
# COLUMN is optional in PostgreSQL: ALTER TABLE t DROP a / ALTER a TYPE int.
_DROP_COLUMN = re.compile(
    r"(?:^|,|\s)DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?(?!CONSTRAINT\b|NOT\b|DEFAULT\b|IDENTITY\b|EXPRESSION\b)[\w\"]",
    re.I,
)
_ALTER_TYPE = re.compile(r"\bALTER\s+(?:COLUMN\s+)?(?:\"[^\"]+\"|\w+)\s+(?:SET\s+DATA\s+)?TYPE\b", re.I)
_ID = r'(?:"(?:[^"]|"")+"|\w+)'
_MUTATION = re.compile(
    r"\bDELETE\s+FROM\b|\bUPDATE\s+(?:ONLY\s+)?" + _ID + r"(?:\." + _ID + r")*(?:\s*\*)?(?:\s+(?:AS\s+)?" + _ID + r")?\s+SET\b",
    re.I,
)
_NOT_NULL_ACTION = re.compile(r"\bALTER\s+(?:COLUMN\s+)?(\"[^\"]+\"|\w+)\s+SET\s+NOT\s+NULL\b", re.I)
_DEFAULT_ACTION = re.compile(r"\bALTER\s+(?:COLUMN\s+)?(\"[^\"]+\"|\w+)\s+SET\s+DEFAULT\b", re.I)
_DROP_TABLE_TARGETS = re.compile(r"\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(.+?)(?:\s+(?:CASCADE|RESTRICT))?\s*$", re.I)
# A drop is allowed only when the same file re-creates the same object
# (policy name + table, function name): the idempotent-migration pattern.


_DOLLAR_OPEN = re.compile(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$")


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
            # PostgreSQL block comments nest.
            depth, j = 1, i + 2
            while j < n and depth:
                if sql.startswith("/*", j):
                    depth += 1
                    j += 2
                elif sql.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            out.append(" " + "\n" * sql.count("\n", i, j))
            i = j
        elif sql[i] == "$" and (dm := _DOLLAR_OPEN.match(sql, i)) and (i == 0 or not (sql[i - 1].isalnum() or sql[i - 1] == "_")):
            tag = dm.group(0)
            end = sql.find(tag, dm.end())
            end = n if end == -1 else end
            # Keep the delimiters; strip comments/strings inside the body so a
            # lone apostrophe in a $$...$$ literal cannot blank what follows.
            out.append(tag + strip_comments(sql[dm.end() : end]))
            if end < n:
                out.append(tag)
            i = end + len(tag) if end < n else n
        elif sql[i] == '"':
            # Quoted identifier: keep verbatim ("" is an escaped quote).
            j = i + 1
            while j < n:
                if sql[j] == '"' and sql[j + 1 : j + 2] == '"':
                    j += 2
                elif sql[j] == '"':
                    break
                else:
                    j += 1
            out.append(sql[i : j + 1])
            i = j + 1
        elif sql[i] == "'":
            j = i + 1
            escaped = i > 0 and sql[i - 1] in "eE" and (i < 2 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            while j < n:
                if escaped and sql[j] == "\\":
                    j += 2
                elif sql[j] == "'" and sql[j + 1 : j + 2] == "'":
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
    for m in re.finditer(r'"(?:[^"]|"")*"|\$(?:[A-Za-z_][A-Za-z_0-9]*)?\$|;|\n|[^;$"\n]+|[$"]', clean):
        tok = m.group(0)
        if tok == "\n":
            line += 1
            buf.append(tok)
            continue
        if tok.startswith('"') and len(tok) > 1:
            buf.append(tok)
            continue
        prev = buf[-1][-1:] if buf else ""
        if re.fullmatch(r"\$(?:[A-Za-z_][A-Za-z_0-9]*)?\$", tok) and (
            in_dollar is not None or not (prev.isalnum() or prev == "_")
        ):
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


def _unfiltered_mutations(flat: str) -> list[tuple[str, str]]:
    """Find DELETE FROM / UPDATE..SET at any depth (CTEs, subqueries) with no
    WHERE at the same depth before the enclosing statement or paren ends."""
    out: list[tuple[str, str]] = []
    for m in _MUTATION.finditer(flat):
        depth = flat.count("(", 0, m.start()) - flat.count(")", 0, m.start())
        d, has_where = depth, False
        for t in re.finditer(r"[()]|\bWHERE\b|\bRETURNING\b", flat[m.end():], re.I):
            tok = t.group(0)
            if tok == "(":
                d += 1
            elif tok == ")":
                d -= 1
                if d < depth:
                    break
            elif d == depth and tok.upper() == "WHERE":
                has_where = True
                break
        if not has_where:
            kind = "delete-from" if m.group(0).upper().startswith("DELETE") else "update-without-where"
            out.append((kind, m.group(0)))
    return out


def _split_top_level(text: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in text:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def _only_temp_tables(flat: str) -> bool:
    m = _DROP_TABLE_TARGETS.search(flat)
    if not m:
        return False
    targets = [t.strip().strip('"').lower() for t in _split_top_level(m.group(1))]
    return all(t.startswith("pg_temp.") for t in targets)


_NAME = r'((?:"[^"]+"|[\w$]+)(?:\.(?:"[^"]+"|[\w$]+))?)'
_DROP_POLICY = re.compile(r"\bDROP\s+POLICY\s+(?:IF\s+EXISTS\s+)?" + _NAME + r"\s+ON\s+" + _NAME, re.I)
_CREATE_POLICY = re.compile(r"\bCREATE\s+POLICY\s+" + _NAME + r"\s+ON\s+" + _NAME, re.I)
_DROP_FUNC = re.compile(r"\bDROP\s+(?:FUNCTION|PROCEDURE)\s+(?:IF\s+EXISTS\s+)?" + _NAME, re.I)
_CREATE_FUNC = re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\s+" + _NAME, re.I)


def _norm(name: str) -> str:
    """Quoted identifiers keep their case; unquoted ones fold to lower case."""
    parts = re.findall(r'"((?:[^"]|"")*)"|([^."]+)', name)
    ids = [q.replace('""', '"') if q or not u else u.lower() for q, u in parts]
    if len(ids) > 1 and ids[0] == "public":
        ids = ids[1:]
    return ".".join(ids)


_CONTROL = re.compile(
    r'"(?:[^"]|"")*"|\b(?:BEGIN|THEN|ELSE|ELSIF|LOOP|EXCEPTION)\b|\bEND(?:\s+(?:IF|LOOP))?\b', re.I
)


def _expand_do(stmts: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Replace each DO block with its inner statements, in order.

    A DO block executes during the migration, so its statements get their own
    positions (drop-then-recreate inside one block is therefore ordered).
    Dynamic SQL passed to EXECUTE is blanked and not scanned; a human still
    reads the pending list.
    """
    out: list[tuple[int, str]] = []
    for line, st in stmts:
        flat = " ".join(st.split())
        if re.match(r"^DO\b", flat, re.I) and "$" in flat:
            dm = re.search(r"\$([A-Za-z_][A-Za-z_0-9]*|)\$(.*)\$\1\$", flat)
            body = dm.group(2) if dm else ""
            body = _CONTROL.sub(lambda m: m.group(0) if m.group(0).startswith('"') else ";", body)
            for piece in body.split(";"):
                if piece.strip():
                    out.append((line, piece))
        else:
            out.append((line, st))
    return out


def _check_statement(
    flat: str,
    line: int,
    name: str,
    created_policies: dict[tuple[str, str], int],
    created_functions: dict[str, int],
    findings: list[Finding],
    idx: int = 0,
) -> None:
    # Skip the body of CREATE FUNCTION ... $$ ... $$: code inside a
    # function definition is not executed by the migration.
    if re.match(r"^CREATE\b", flat, re.I) and "$" in flat:
        head = flat.split("$", 1)[0]
        flat = head
    for rule, rx in _RULES:
        if not rx.search(flat):
            continue
        if rule == "drop-policy":
            dm = _DROP_POLICY.search(flat)
            if dm and created_policies.get((_norm(dm.group(1)), _norm(dm.group(2))), -1) > idx:
                continue
        if rule == "drop-function":
            dm = _DROP_FUNC.search(flat)
            if dm and created_functions.get(_norm(dm.group(1)), -1) > idx:
                continue
        if rule == "drop-table" and _only_temp_tables(flat):
            continue
        findings.append(Finding(name, line, rule, flat[:160]))
    if _ALTER_TABLE.match(flat):
        if _DROP_COLUMN.search(flat):
            findings.append(Finding(name, line, "drop-column", flat[:160]))
        if _ALTER_TYPE.search(flat):
            findings.append(Finding(name, line, "alter-column-type", flat[:160]))
        actions = _split_top_level(flat)
        defaulted = {c.strip('"').lower() for a in actions for c in _DEFAULT_ACTION.findall(a)}
        for a in actions:
            for col in _NOT_NULL_ACTION.findall(a):
                if col.strip('"').lower() not in defaulted:
                    findings.append(Finding(name, line, "set-not-null-without-default", flat[:160]))
    for kind, text in _unfiltered_mutations(flat):
        findings.append(Finding(name, line, kind, text))


def scan_sql(sql: str, name: str = "<sql>") -> list[Finding]:
    clean = strip_comments(sql)
    # A drop is excused only by a re-create that executes AFTER it (so skip
    # CREATE FUNCTION bodies, and respect statement order).
    stmts = _expand_do(_statements(clean))
    created_policies: dict[tuple[str, str], int] = {}
    created_functions: dict[str, int] = {}
    for i, (_, st) in enumerate(stmts):
        text = " ".join(st.split())
        if re.match(r"^CREATE\b", text, re.I) and "$" in text:
            text = text.split("$", 1)[0]
        for a_, b_ in _CREATE_POLICY.findall(text):
            created_policies[(_norm(a_), _norm(b_))] = i
        for a_ in _CREATE_FUNC.findall(text):
            created_functions[_norm(a_)] = i
    findings: list[Finding] = []
    for i, (line, stmt) in enumerate(stmts):
        _check_statement(" ".join(stmt.split()), line, name, created_policies, created_functions, findings, i)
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
