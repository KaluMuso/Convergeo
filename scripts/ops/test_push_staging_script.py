"""Static guards for scripts/ops/push-staging.ps1.

PowerShell is not available in CI, so these tests read the script text. They pin the three
safety behaviours King asked for; they do not run the script, and nothing here touches staging,
GitHub or a label.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest import TestCase, main

SCRIPT = (Path(__file__).resolve().parent / "push-staging.ps1").read_text()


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


if __name__ == "__main__":
    main()
