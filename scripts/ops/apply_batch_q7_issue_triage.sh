#!/usr/bin/env bash
# Apply Batch Q7 issue actions (comments, closes, needs-king labels).
# Requires: gh CLI authenticated with issues:write on KaluMuso/Convergeo.
set -euo pipefail
REPO="KaluMuso/Convergeo"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DATA="$ROOT/scripts/ops/batch_q7_issue_triage.json"

if ! gh auth status >/dev/null 2>&1; then
  echo "gh not authenticated" >&2
  exit 1
fi

gh label create needs-king --repo "$REPO" \
  --description "Money/auth/security — King must decide (Batch Q7)" \
  --color B60205 2>/dev/null || true

python3 <<'PY' "$DATA" "$REPO"
import json, subprocess, sys

data_path, repo = sys.argv[1], sys.argv[2]

def gh(*args):
    subprocess.run(["gh", *args], check=True)

def issue_comment(num: int, body: str):
    gh("issue", "comment", str(num), "--repo", repo, "--body", body)

def issue_close(num: int):
    gh("issue", "close", str(num), "--repo", repo)

def add_label(num: int, label: str):
    gh("issue", "edit", str(num), "--repo", repo, "--add-label", label)

with open(data_path) as f:
    data = json.load(f)

for item in data.get("close", []):
    issue_comment(item["issue"], item["comment"])
    issue_close(item["issue"])
    print(f"closed #{item['issue']} via PR #{item['pr']}")

for item in data.get("possibly_fixed", []):
    issue_comment(item["issue"], item["comment"])
    print(f"commented possibly-fixed #{item['issue']}")

for item in data.get("comment_only", []):
    issue_comment(item["issue"], item["comment"])
    print(f"commented #{item['issue']}")

close_nums = {x["issue"] for x in data.get("close", [])}
for num in data.get("needs_king_label", {}).get("issue_numbers", []):
    if num in close_nums:
        continue
    add_label(num, "needs-king")
    print(f"labeled needs-king #{num}")
PY

echo "Batch Q7 apply complete."