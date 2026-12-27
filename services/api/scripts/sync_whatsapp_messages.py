"""Regenerate app/data/whatsapp_messages.json from packages/i18n/messages.

The API image only contains services/api, so the replies the WhatsApp webhook sends itself
(STOP and START confirmations, automatic answers) are snapshotted here.
``tests/test_whatsapp_messages.py`` fails when the snapshot drifts from the catalog; run
``uv run python scripts/sync_whatsapp_messages.py``.

Bemba and Nyanja are left out until a fluent speaker has checked these texts: people who use
those languages get the English text. Text still marked "⚠" is left out in every language.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

API_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = API_ROOT.parents[1]
SOURCE_DIR = REPO_ROOT / "packages/i18n/messages"
TARGET = API_ROOT / "app/data/whatsapp_messages.json"
LOCALES = ("en", "fr", "zh")
SECTIONS = ("compliance", "inbound")
UNCHECKED_MARK = "⚠"


def _checked(node: Any) -> Any:
    """The same tree without text that is still waiting for a language check."""
    if not isinstance(node, dict):
        return node
    return {
        key: _checked(value)
        for key, value in node.items()
        if not (isinstance(value, str) and value.lstrip().startswith(UNCHECKED_MARK))
    }


def build_snapshot(source_dir: Path = SOURCE_DIR) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for locale in LOCALES:
        data = json.loads((source_dir / locale / "notifications.json").read_text("utf-8"))
        snapshot[locale] = {section: _checked(data.get(section, {})) for section in SECTIONS}
    return snapshot


def render(snapshot: dict[str, Any]) -> str:
    return json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> None:
    TARGET.write_text(render(build_snapshot()), encoding="utf-8")
    print(f"wrote {TARGET.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
