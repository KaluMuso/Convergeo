"""Static guards for scripts/ops/push-staging.ps1.

PowerShell is not available in CI, so these tests read the script text. They pin the three
safety behaviours King asked for; they do not run the script, and nothing here touches staging,
GitHub or a label.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest import TestCase, main

SCRIPT = (Path(__file__).resolve().parent / "push-staging.ps1").read_text(encoding="utf-8")


class PushStagingScriptTests(TestCase):
    def test_label_is_added_once_and_only_after_the_head_recheck(self) -> None:
        self.assertEqual(SCRIPT.count("'--add-label'"), 1)
        self.assertLess(
            SCRIPT.index("Assert-PrHeadUnchanged -Number $PrNumber"),
            SCRIPT.index("'--add-label'"),
        )

    def test_head_recheck_compares_commit_and_open_state(self) -> None:
        body = SCRIPT[SCRIPT.index("function Assert-PrHeadUnchanged") :]
        body = body[: body.index("\n}\n")]
        self.assertIn("headRefOid", body)
        self.assertIn("-ne 'OPEN'", body)
        self.assertIn("Fail ", body)

    def test_nothing_to_push_asks_before_labelling(self) -> None:
        block = SCRIPT[SCRIPT.index("Nothing to push") :]
        block = block[: block.index("$maxRemote")]
        self.assertIn("Read-Host", block)
        self.assertIn("-notmatch '^(y|yes)$'", block)
        self.assertIn("return", block)
        self.assertIn("not file content", block)

    def test_cli_prompt_is_answered_only_after_our_own_confirmation(self) -> None:
        self.assertEqual(SCRIPT.count("'--yes'"), 1)
        self.assertLess(SCRIPT.index("Push these to STAGING"), SCRIPT.index("'--yes'"))
        self.assertIn("Invoke-Live supabase ($pushArgs + '--yes')", SCRIPT)

    def test_push_output_is_not_captured(self) -> None:
        live = SCRIPT[SCRIPT.index("function Invoke-Live") :]
        live = live[: live.index("\n}\n")]
        self.assertNotIn("2>&1", live)
        self.assertNotIn("ForEach-Object", live)

    def test_prod_is_still_refused_and_only_staging_is_linked(self) -> None:
        self.assertIn("$linked -eq $ProdRef", SCRIPT)
        self.assertRegex(SCRIPT, r"\$linked -ne \$StagingRef")
        self.assertEqual(len(re.findall(r"'link', '--project-ref'", SCRIPT)), 1)
        self.assertIn("'--project-ref', $StagingRef", SCRIPT)

    def test_table_parser_reads_every_cli_shape_and_never_misplaces_columns(self) -> None:
        """A Python mirror of Get-MigrationRows (same split + header-position algorithm)."""
        pattern = re.search(r"\$CellSplitPattern = '(.+)'", SCRIPT)
        assert pattern is not None
        split = re.compile(pattern.group(1))

        def cells(line: str) -> list[str]:
            return [c.strip(" `\t\r") for c in split.split(line)]

        def parse(lines: list[str]) -> list[tuple[str | None, str | None]]:
            header = next(
                (i for i, ln in enumerate(lines) if "local" in ln.lower() and "remote" in ln.lower()), None
            )
            if header is None:
                raise ValueError("no header")
            hc = [c.lower() for c in cells(lines[header])]
            li, ri = hc.index("local"), hc.index("remote")
            rows: list[tuple[str | None, str | None]] = []
            for ln in lines[header + 1 :]:
                if not re.search(r"\d{14}", ln):
                    continue
                c = cells(ln)
                if len(c) <= max(li, ri):
                    raise ValueError(ln)
                for v in (c[li], c[ri]):
                    if v != "" and not re.fullmatch(r"\d{14}", v):
                        raise ValueError(ln)
                rows.append((c[li] or None, c[ri] or None))
            if not rows:
                raise ValueError("no rows")
            return rows

        pending, applied = "20261223221000", "20261222170000"
        shapes = {
            "pipes": [
                "   Local          | Remote         | Time (UTC)",
                "  ----------------|----------------|---------------------",
                f"   {applied} | {applied} | 2026-12-22 17:00:00",
                f"   {pending} |                | 2026-12-23 22:10:00",
            ],
            "box": [
                "   Local          \u2502 Remote         \u2502 Time (UTC)",
                f"   {applied} \u2502 {applied} \u2502 2026-12-22",
                f"   {pending} \u2502                \u2502 2026-12-23",
            ],
            "outer border": [
                "| Local          | Remote         | Time (UTC) |",
                "|----------------|----------------|------------|",
                f"| {applied} | {applied} | 2026-12-22 |",
                f"| {pending} |                | 2026-12-23 |",
            ],
            "backticks": [
                "   Local          | Remote         | Time (UTC)",
                f"   `{applied}` | `{applied}` | 2026-12-22",
                f"   `{pending}` | ` ` | 2026-12-23",
            ],
        }
        for name, lines in shapes.items():
            with self.subTest(name):
                self.assertEqual(parse(lines), [(applied, applied), (pending, None)])
        with self.subTest("capital header"):
            lines = ["LOCAL | REMOTE | TIME", f"{pending} |  | t"]
            self.assertEqual(parse(lines), [(pending, None)])
        with self.subTest("remote only"):
            lines = ["Local | Remote | Time", "      | 20261220120000 | 2026-12-20"]
            self.assertEqual(parse(lines), [(None, "20261220120000")])
        for bad in (
            ["no header here", f"{pending} | | x"],
            ["Local | Remote | Time"],
            ["Local | Remote | Time", f"{pending}x |  | t"],
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse(bad)

    def test_script_uses_the_header_position_parser(self) -> None:
        body = SCRIPT[SCRIPT.index("function Get-MigrationRows") :]
        body = body[: body.index("function Assert-PrMigrationsOnStaging")]
        for needle in ("IndexOf($cells, 'local')", "IndexOf($cells, 'remote')", "ToLowerInvariant()", "-split $CellSplitPattern",
                       "Unreadable migration row", "Could not find the Local | Remote header"):
            self.assertIn(needle, body)
        self.assertNotIn("MigrationRowPattern", SCRIPT)

    def test_unparsed_table_fails_instead_of_reading_as_nothing_to_push(self) -> None:
        body = SCRIPT[SCRIPT.index("function Get-MigrationRows") :]
        body = body[: body.index("function Assert-PrMigrationsOnStaging")]
        self.assertIn("$parsed.Count -eq 0", body)
        self.assertIn("Fail ", body)

    def test_pr_migrations_must_be_on_staging_before_the_question_and_before_the_label(self) -> None:
        asks = SCRIPT.index("Add the '$Label' label")
        first = SCRIPT.index("Assert-PrMigrationsOnStaging -Files $prFiles")
        self.assertLess(first, asks)
        push = SCRIPT.index("Invoke-Live supabase ($pushArgs + '--yes')")
        second = SCRIPT.index("Assert-PrMigrationsOnStaging -Files $prFiles", push)
        self.assertLess(second, SCRIPT.index("'--add-label'"))

    def test_script_is_pure_ascii(self) -> None:
        """Windows PowerShell 5.1 reads a BOM-less file as ANSI, so any non-ASCII byte can break parsing."""
        self.assertTrue(SCRIPT.isascii(), [ln for ln in SCRIPT.splitlines() if not ln.isascii()])
        self.assertIn("[|\\u2502]", SCRIPT)
        self.assertIn("[Console]::OutputEncoding", SCRIPT)
        self.assertGreater(SCRIPT.index("[Console]::OutputEncoding"), SCRIPT.index("exit 1"))

    def test_old_powershell_gets_a_plain_message_before_anything_runs(self) -> None:
        guard = SCRIPT.index("$PSVersionTable.PSVersion.Major -lt 7")
        self.assertLess(guard, SCRIPT.index("$ErrorActionPreference"))
        self.assertLess(guard, SCRIPT.index("Get-Command $tool"))
        block = SCRIPT[guard : SCRIPT.index("$ErrorActionPreference")]
        for needle in ("PowerShell 7", "winget install --id Microsoft.PowerShell", "pwsh", "exit 1"):
            self.assertIn(needle, block)
        self.assertNotIn("#requires", SCRIPT)

if __name__ == "__main__":
    main()
