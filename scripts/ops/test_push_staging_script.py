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

    def test_row_pattern_reads_all_three_cli_table_shapes(self) -> None:
        pattern = re.search(r"\$MigrationRowPattern = '(.+)'", SCRIPT)
        assert pattern is not None
        row = re.compile(pattern.group(1))
        samples = {
            "pipes": ("   20261223221000 |                | 2026-12-23 22:10:00", "20261223221000", None),
            "pipes both": ("   20261222170000 | 20261222170000 | 2026-12-22 17:00:00", "20261222170000", "20261222170000"),
            "box": ("   20261222170000 \u2502 20261222170000 \u2502 2026-12-22 17:00:00", "20261222170000", "20261222170000"),
            "box remote only": ("                  \u2502 20261220120000 \u2502 2026-12-20", None, "20261220120000"),
            "backticks": ("   `20261222170000` | `20261222170000` | 2026-12-22", "20261222170000", "20261222170000"),
        }
        for name, (line, local, remote) in samples.items():
            with self.subTest(name):
                m = row.match(line)
                self.assertIsNotNone(m, line)
                assert m is not None
                self.assertEqual((m.group(1), m.group(2)), (local, remote))
        for header in ("   Local          | Remote         | Time (UTC)", "   -------------- | -------------- | -----"):
            self.assertIsNone(row.match(header), header)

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

    def test_requires_powershell_7(self) -> None:
        self.assertEqual(SCRIPT.splitlines()[0], "#requires -Version 7.0")


if __name__ == "__main__":
    main()
