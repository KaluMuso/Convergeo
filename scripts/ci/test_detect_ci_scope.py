"""Unit tests for detect_ci_scope.py (CI-SPEED tier selection)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from detect_ci_scope import OUTPUTS, classify, lane2_files


def pr(files: list[str] | None, base: str = "release/2026-11-next", head: str = "feat/x"):
    return classify(files, event_name="pull_request", base_ref=base, head_ref=head)


class DetectCiScopeTests(unittest.TestCase):
    def test_push_and_schedule_run_everything(self) -> None:
        for event in ("push", "schedule", "workflow_dispatch"):
            result = classify([], event_name=event)
            self.assertTrue(all(result[k] for k in OUTPUTS if k != "docs_only"), event)
            self.assertFalse(result["docs_only"])

    def test_unknown_diff_fails_open(self) -> None:
        result = pr(None)
        self.assertTrue(all(result[k] for k in OUTPUTS if k != "docs_only"))

    def test_coordinator_review_lane_runs_everything(self) -> None:
        result = pr(["docs/a.md"], head="codex/coordinator-ci-review-1")
        self.assertTrue(result["run_typegen"] and result["run_heavy"])

    def test_docs_only_skips_everything_heavy(self) -> None:
        result = pr(["docs/plan/00-status.md", "README.md", "prompts/x.md"], base="master")
        self.assertTrue(result["docs_only"])
        self.assertTrue(result["run_js"])  # lint-only in the js workflow job
        self.assertFalse(result["run_python"])
        for key in ("run_security", "run_db_light", "run_typegen", "run_heavy", "run_perf"):
            self.assertFalse(result[key], key)

    def test_frontend_files_read_by_api_tests_keep_python(self) -> None:
        for path in ("packages/analytics/events.json", "packages/types/src/db.ts",
                     "packages/i18n/messages/en.json", "e2e/fixtures/seed.generated.ts",
                     "apps/customer/package.json", "apps/admin/lib/roles-api.ts",
                     "pnpm-lock.yaml"):
            self.assertTrue(pr([path], base="master")["run_python"], path)

    def test_mixed_with_unknown_paths_never_skips(self) -> None:
        for files in (["apps/customer/a.tsx", "docs/ops/lenco/f2-required-nodes.txt"],
                      ["apps/customer/a.tsx", "scripts/ops/x.py"]):
            self.assertTrue(pr(files, base="master")["run_python"], files)
        self.assertTrue(pr(["services/api/app/x.py", "scripts/a.mjs"], base="master")["run_js"])

    def test_api_only_skips_js_and_perf(self) -> None:
        result = pr(["services/api/app/routers/catalog.py"], base="master")
        self.assertFalse(result["run_js"] or result["run_perf"])
        self.assertTrue(result["run_python"] and result["run_security"])

    def test_money_and_migrations_never_skip(self) -> None:
        for path in ("services/api/app/services/payments/x.py",
                     "supabase/migrations/20261211000000_x.sql", ".github/workflows/ci.yml"):
            result = pr([path], base="master")
            # run_perf is frontend-bundle only (unchanged behaviour), so exclude it here.
            self.assertTrue(
                all(result[k] for k in OUTPUTS if k not in ("docs_only", "run_perf")), path
            )

    def test_test_only_skips_heavy_tiers_but_keeps_unit_gates(self) -> None:
        result = pr(["services/api/tests/test_orders_unit.py"], base="master")
        self.assertTrue(result["run_python"])
        for key in ("run_security", "run_db_light", "run_typegen", "run_heavy", "run_perf"):
            self.assertFalse(result[key], key)

    def test_copy_only_skips_heavy_tiers_but_keeps_unit_gates(self) -> None:
        for files in (["packages/i18n/messages/en.json", "packages/i18n/messages/bem.json"],
                      ["apps/customer/messages/en.json"],
                      ["packages/i18n/messages/en.json", "apps/vendor/lib/x.test.ts"]):
            result = pr(files, base="master")
            self.assertTrue(result["run_js"], files)
            for key in ("run_security", "run_db_light", "run_typegen", "run_heavy", "run_perf"):
                self.assertFalse(result[key], (files, key))

    def test_copy_plus_code_or_money_never_skips(self) -> None:
        for files in (["packages/i18n/messages/en.json", "apps/customer/app/page.tsx"],
                      ["packages/i18n/messages/en.json", "services/api/app/main.py"],
                      ["packages/i18n/messages/en.json", "supabase/migrations/2026_x.sql"],
                      ["apps/customer/lib/auth.test.ts"]):
            self.assertTrue(pr(files, base="master")["run_security"], files)

    def test_test_only_exceptions_keep_normal_tiering(self) -> None:
        for path in ("services/api/tests/rls/test_x.py",
                     "services/api/tests/test_cart_add_idempotency_db.py",
                     "services/api/tests/test_f1_payout_real_stack.py",
                     "services/api/tests/conftest.py"):
            self.assertTrue(pr([path], base="master")["run_heavy"], path)

    def test_heavy_job_test_files_are_never_test_only(self) -> None:
        # Scan the same sources as the classifier, independently: every API test named in
        # any workflow or scripts/ci txt/json/py file must keep normal tiering.
        root = Path(__file__).resolve().parents[2]
        skip = {"pytest-file-weights.json", "detect_ci_scope.py", "test_detect_ci_scope.py"}
        files = list((root / ".github/workflows").glob("*.yml"))
        for ext in ("txt", "json", "py"):
            files += list((root / "scripts/ci").glob(f"*.{ext}"))
        named: set[str] = set()
        for f in files:
            if f.name not in skip:
                named.update(re.findall(r"\btests/(test_[A-Za-z0-9_]+)\.py", f.read_text(errors="replace")))
        self.assertGreater(len(named), 30, "scan found too few test files")
        for name in sorted(named | {"test_authz_matrix", "test_x_pg", "test_y_db", "test_z_real_stack"}):
            result = pr([f"services/api/tests/{name}.py"], base="master")
            self.assertTrue(result["run_security"] and result["run_heavy"], name)
        for name in ("test_order_creation", "test_checkout", "test_prepaid_settlement",
                     "test_kyc_approve_atomic", "test_vendor_onboarding_beta"):
            self.assertIn(name, named)

    def test_lane2_files_flag_money_auth_migration_and_ci(self) -> None:
        for path in ("supabase/migrations/2026_x.sql", ".github/workflows/ci.yml",
                     "scripts/ci/detect_ci_scope.py", "services/api/app/services/payments/x.py",
                     "services/api/app/core/auth.py"):
            self.assertEqual(lane2_files([path]), [path])
        self.assertEqual(lane2_files(["apps/customer/app/page.tsx", "docs/a.md"]), [])

    def test_docs_txt_is_not_docs_only(self) -> None:
        result = pr(["docs/ops/lenco/f2-required-nodes.txt"])
        self.assertFalse(result["docs_only"])

    def test_empty_diff_is_not_docs_only(self) -> None:
        self.assertFalse(pr([])["docs_only"])

    def test_workflow_or_ci_script_change_runs_everything(self) -> None:
        for path in (".github/workflows/ci.yml", "scripts/ci/run-critical-real-stack.sh",
                     "services/api/uv.lock"):
            result = pr([path])
            self.assertTrue(
                result["run_typegen"] and result["run_heavy"] and result["run_perf"], path
            )

    def test_frontend_only_skips_python_db_and_real_stack(self) -> None:
        result = pr(["apps/customer/app/page.tsx"], base="master")
        self.assertTrue(result["run_js"] and result["run_security"])
        self.assertFalse(result["run_python"])
        for key in ("run_db_light", "run_typegen", "run_heavy"):
            self.assertFalse(result[key], key)
        self.assertTrue(result["run_perf"])  # into master
        self.assertFalse(pr(["apps/customer/app/page.tsx"])["run_perf"])  # into release

    def test_api_into_master_runs_backend_gates_not_perf(self) -> None:
        result = pr(["services/api/app/services/search/x.py"], base="master")
        self.assertTrue(
            result["run_python"] and result["run_security"] and result["run_db_light"]
        )
        self.assertTrue(result["run_typegen"] and result["run_heavy"])
        self.assertFalse(result["run_perf"])

    def test_packages_ui_skips_heavy_db(self) -> None:
        result = pr(["packages/ui/src/button.tsx"], base="master")
        self.assertTrue(result["run_js"] and result["run_perf"])
        for key in ("run_db_light", "run_typegen", "run_heavy"):
            self.assertFalse(result[key], key)

    def test_non_money_api_into_release_skips_heavy_and_typegen(self) -> None:
        result = pr(["services/api/app/services/search/x.py"])
        self.assertTrue(result["run_db_light"])
        for key in ("run_typegen", "run_heavy", "run_perf"):
            self.assertFalse(result[key], key)

    def test_typegen_inputs_run_typegen_on_release_prs(self) -> None:
        for path in (
            "supabase/migrations/20261101000000_x.sql",
            "packages/types/src/index.ts",
            "packages/types/src/db.ts",
        ):
            result = pr([path], base="release/2026-11-next")
            self.assertTrue(result["run_typegen"], path)
        self.assertFalse(pr(["packages/ui/src/x.tsx"])["run_typegen"])

    def test_money_paths_keep_real_stack_on_release_prs(self) -> None:
        for path in (
            "services/api/app/services/ledger/post.py",
            "services/api/app/services/payments/lenco.py",
            "services/api/app/routers/webhooks_lenco.py",
            "services/api/app/core/auth.py",
        ):
            result = pr([path])
            self.assertTrue(result["run_heavy"], path)
            self.assertFalse(result["run_perf"], path)
        migration = pr(["supabase/migrations/20261101000000_x.sql"])
        self.assertTrue(migration["run_heavy"] and migration["run_typegen"])

    def test_money_plus_ui_runs_perf_on_release(self) -> None:
        result = pr(
            [
                "services/api/app/services/payments/lenco.py",
                "apps/customer/app/page.tsx",
            ]
        )
        self.assertTrue(result["run_heavy"] and result["run_perf"])

    def test_unclassified_change_runs_everything(self) -> None:
        self.assertTrue(pr(["Makefile"])["run_heavy"])


if __name__ == "__main__":
    unittest.main()
