"""Staging shares the prod Cloudinary cloud: uploads stay under CLOUDINARY_FOLDER_PREFIX."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from app.media.cloudinary_signing import (
    CloudinaryPrefixError,
    assert_within_prefix,
    build_signed_clip_params,
    build_signed_params,
    normalize_folder_prefix,
    prefixed_folder,
    sign_upload_parameters,
)
from app.settings import Settings

SECRET = "test-api-secret"


def test_prefix_applied_to_image_and_clip_folders() -> None:
    img = build_signed_params(
        folder="listings/v1",
        public_id="abc",
        timestamp=1,
        api_secret=SECRET,
        max_bytes=10,
        folder_prefix="staging",
    )
    clip = build_signed_clip_params(
        folder="clips/v1",
        public_id="c1",
        timestamp=1,
        api_secret=SECRET,
        folder_prefix="/staging/",
    )
    assert img["folder"] == "staging/listings/v1"
    assert clip["folder"] == "staging/clips/v1"


def test_signature_covers_the_prefixed_folder() -> None:
    signed = build_signed_params(
        folder="listings/v1",
        public_id=None,
        timestamp=5,
        api_secret=SECRET,
        max_bytes=10,
        folder_prefix="staging",
    )
    expected = sign_upload_parameters(
        {
            "allowed_formats": signed["allowed_formats"],
            "folder": "staging/listings/v1",
            "timestamp": 5,
        },
        SECRET,
    )
    assert signed["signature"] == expected


def test_no_prefix_leaves_folder_unchanged() -> None:
    for prefix in (None, "", "  ", "/"):
        assert prefixed_folder("listings/v1", prefix) == "listings/v1"
    signed = build_signed_params(
        folder="listings/v1", public_id=None, timestamp=1, api_secret=SECRET, max_bytes=1
    )
    assert signed["folder"] == "listings/v1"


def test_prefix_is_idempotent() -> None:
    assert prefixed_folder("staging/listings/v1", "staging") == "staging/listings/v1"
    assert prefixed_folder("staging", "staging") == "staging"
    # a folder that merely starts with the same letters is still prefixed
    assert prefixed_folder("stagingfoo/x", "staging") == "staging/stagingfoo/x"


@pytest.mark.parametrize(
    "public_id",
    ["listings/v1/abc", "stagingx/abc", "staging", "staging/../listings/v1/abc", "/staging/a"],
)
def test_guard_refuses_ids_outside_prefix(public_id: str) -> None:
    with pytest.raises(CloudinaryPrefixError):
        assert_within_prefix(public_id, "staging")


def test_guard_allows_ids_inside_prefix_and_everything_without_prefix() -> None:
    assert assert_within_prefix("staging/listings/v1/abc", "staging") == "staging/listings/v1/abc"
    assert assert_within_prefix("listings/v1/abc", None) == "listings/v1/abc"
    assert normalize_folder_prefix(" /staging/ ") == "staging"


def _settings() -> Settings:
    return Settings(
        SUPABASE_URL="http://x.test",
        SUPABASE_SERVICE_ROLE_KEY="k",
        SUPABASE_ANON_KEY="k",
    )


def test_setting_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDINARY_FOLDER_PREFIX", "staging")
    assert _settings().cloudinary_folder_prefix == "staging"
    monkeypatch.delenv("CLOUDINARY_FOLDER_PREFIX")
    assert _settings().cloudinary_folder_prefix == ""


def test_every_signing_call_site_passes_the_prefix() -> None:
    """A new signer that forgets the prefix would write staging uploads into prod folders."""
    app_dir = Path(__file__).resolve().parents[1] / "app"
    offenders: list[str] = []
    for path in app_dir.rglob("*.py"):
        if path.name == "cloudinary_signing.py":
            continue
        text = path.read_text()
        for match in re.finditer(r"\bbuild_signed_(?:clip_)?params\(", text):
            call = text[match.start() : text.index("\n    )", match.start())]
            if "folder_prefix=settings.cloudinary_folder_prefix" not in call:
                offenders.append(f"{path.name}@{match.start()}")
    assert not offenders, offenders
