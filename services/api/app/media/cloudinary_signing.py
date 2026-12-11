from __future__ import annotations

import hashlib
import re
from typing import Any, Final
from urllib.parse import unquote

CLOUDINARY_URL_PATTERN = re.compile(
    r"^cloudinary://(?P<api_key>[^:]+):(?P<api_secret>[^@]+)@(?P<cloud_name>.+)$"
)

DEFAULT_ALLOWED_FORMATS = "jpg,png,webp,avif"


class CloudinaryUrlError(ValueError):
    """Raised when CLOUDINARY_URL cannot be parsed."""


class CloudinaryPrefixError(ValueError):
    """Raised when an asset outside the configured folder prefix is touched."""


def normalize_folder_prefix(prefix: str | None) -> str:
    """Return the prefix without surrounding slashes/spaces ("" when unset)."""
    return (prefix or "").strip().strip("/")


def prefixed_folder(folder: str, prefix: str | None) -> str:
    """Put ``folder`` under ``prefix`` (e.g. ``staging/listings/<id>``).

    Staging shares the production Cloudinary cloud, so staging must only ever
    sign uploads into its own ``staging/`` prefix. An unset prefix (production,
    dev) leaves the folder unchanged. Idempotent: an already-prefixed folder is
    not prefixed twice.
    """
    clean = normalize_folder_prefix(prefix)
    if not clean:
        return folder
    if folder == clean or folder.startswith(f"{clean}/"):
        return folder
    return f"{clean}/{folder.lstrip('/')}"


def assert_within_prefix(public_id: str, prefix: str | None) -> str:
    """Refuse a public_id outside the prefix (guard for any delete/overwrite/rename).

    No Cloudinary admin call exists in the API today; any future one must run
    its target public_id through this first. With no prefix configured every
    public_id is allowed.
    """
    clean = normalize_folder_prefix(prefix)
    if not clean:
        return public_id
    if ".." in public_id.split("/") or not public_id.startswith(f"{clean}/"):
        raise CloudinaryPrefixError(
            f"public_id {public_id!r} is outside the configured Cloudinary prefix"
        )
    return public_id


def parse_cloudinary_url(url: str) -> tuple[str, str, str]:
    """Parse cloudinary://<api_key>:<api_secret>@<cloud_name> into credentials."""
    match = CLOUDINARY_URL_PATTERN.match(url.strip())
    if not match:
        raise CloudinaryUrlError(
            "CLOUDINARY_URL must match cloudinary://<api_key>:<api_secret>@<cloud_name>"
        )

    cloud_name = unquote(match.group("cloud_name"))
    api_key = unquote(match.group("api_key"))
    api_secret = unquote(match.group("api_secret"))
    if not cloud_name or not api_key or not api_secret:
        raise CloudinaryUrlError("CLOUDINARY_URL is missing cloud_name, api_key, or api_secret")

    return cloud_name, api_key, api_secret


def sign_upload_parameters(params: dict[str, Any], api_secret: str) -> str:
    """Compute Cloudinary's SHA-1 upload signature for the given parameters."""
    serialized = [
        f"{key}={value}" for key, value in params.items() if value is not None and value != ""
    ]
    to_sign = "&".join(sorted(serialized)) + api_secret
    return hashlib.sha1(to_sign.encode("utf-8")).hexdigest()


def build_signed_params(
    *,
    folder: str,
    public_id: str | None,
    timestamp: int,
    api_secret: str,
    allowed_formats: str = DEFAULT_ALLOWED_FORMATS,
    max_bytes: int,
    folder_prefix: str | None = None,
) -> dict[str, str | int]:
    """Build signed Cloudinary upload parameters without exposing api_secret."""
    folder = prefixed_folder(folder, folder_prefix)
    # Cloudinary does not include ``max_file_size`` in its upload signature
    # (it is not an Upload API parameter), so signing it makes every upload fail
    # with 401 "Invalid Signature". It is still returned for the client-side
    # size check; Cloudinary ignores it.
    params_to_sign: dict[str, Any] = {
        "allowed_formats": allowed_formats,
        "folder": folder,
        "timestamp": timestamp,
    }
    if public_id:
        params_to_sign["public_id"] = public_id

    signature = sign_upload_parameters(params_to_sign, api_secret)
    signed: dict[str, str | int] = {
        "allowed_formats": allowed_formats,
        "folder": folder,
        "max_file_size": max_bytes,
        "signature": signature,
        "timestamp": timestamp,
    }
    if public_id:
        signed["public_id"] = public_id

    return signed


# ---------------------------------------------------------------------------
# M17-P02 — video (clip) preset
# ---------------------------------------------------------------------------
# Deliberately a SEPARATE set of constants and a separate builder rather than
# widening the image path. A video preset that leaked into `listing` signing
# would raise the image size cap eightfold and admit video formats to a surface
# that has never accepted them; keeping the two apart makes that impossible by
# construction rather than by review.
CLIP_ALLOWED_FORMATS = "mp4,mov,webm"

#: D-V3: 80 MB upload ceiling.
MAX_CLIP_BYTES = 83_886_080

#: D-V3: <=60s. Cloudinary rejects longer input at upload, before we pay to
#: transcode it — cheaper than accepting the bytes and rejecting at callback.
MAX_CLIP_DURATION_S = 60

#: D-V4: progressive H.264 MP4 at two ceilings (480p cellular / 720p Wi-Fi) plus
#: a WebP poster. Deliberately NOT HLS: hls.js is ~70 KB gz and would consume
#: half a customer route budget on its own, and native <video> plays progressive
#: MP4 everywhere with range-request seeking.
CLIP_EAGER_TRANSFORMATIONS = (
    "c_limit,h_854,w_480,vc_h264,f_mp4/"
    "c_limit,h_1280,w_720,vc_h264,f_mp4/"
    "so_0,w_480,c_limit,f_webp,q_auto"
)

#: M17 customer clips — 30 MB / 30 s, metadata stripped on stored + eager outputs.
MAX_CUSTOMER_CLIP_BYTES: Final = 31_457_280
MAX_CUSTOMER_CLIP_DURATION_S: Final = 30
CUSTOMER_CLIP_FOLDER: Final = "customer-clips"
CUSTOMER_CLIP_EAGER_TRANSFORMATIONS = (
    "fl_strip_profile,c_limit,h_854,w_480,vc_h264,f_mp4/"
    "so_0,w_480,c_limit,fl_strip_profile,f_webp,q_auto"
)


def build_signed_clip_params(
    *,
    folder: str,
    public_id: str | None,
    timestamp: int,
    api_secret: str,
    notification_url: str | None = None,
    eager: str = CLIP_EAGER_TRANSFORMATIONS,
    allowed_formats: str = CLIP_ALLOWED_FORMATS,
    max_bytes: int = MAX_CLIP_BYTES,
    max_duration_s: int = MAX_CLIP_DURATION_S,
    folder_prefix: str | None = None,
) -> dict[str, str | int]:
    """Build signed Cloudinary params for a vendor clip upload.

    Every parameter that goes into the signature is also returned to the client.
    That symmetry is the whole point: a signed-but-unreturned parameter is the
    documented cause of Cloudinary's ``#416 Invalid Signature`` (see the note on
    ``SignUploadResponse`` in ``routers/media.py``), and adding eager/notification
    parameters here is exactly where that bug would reappear.

    ``api_secret`` is used to compute the signature and never returned.
    """
    folder = prefixed_folder(folder, folder_prefix)
    params_to_sign: dict[str, Any] = {
        "allowed_formats": allowed_formats,
        "eager": eager,
        # Async so no request — and no vendor — waits on transcoding.
        "eager_async": "true",
        "folder": folder,
        # Not signed: see build_signed_params.
        "timestamp": timestamp,
    }
    if max_duration_s:
        params_to_sign["duration"] = max_duration_s
    if notification_url:
        params_to_sign["eager_notification_url"] = notification_url
        params_to_sign["notification_url"] = notification_url
    if public_id:
        params_to_sign["public_id"] = public_id

    signature = sign_upload_parameters(params_to_sign, api_secret)

    signed: dict[str, str | int] = {
        key: value for key, value in params_to_sign.items() if value is not None
    }
    signed["max_file_size"] = max_bytes
    signed["signature"] = signature
    return signed


def build_signed_customer_clip_params(
    *,
    folder: str,
    public_id: str | None,
    timestamp: int,
    api_secret: str,
    notification_url: str | None = None,
    eager: str = CUSTOMER_CLIP_EAGER_TRANSFORMATIONS,
    allowed_formats: str = CLIP_ALLOWED_FORMATS,
    max_bytes: int = MAX_CUSTOMER_CLIP_BYTES,
    max_duration_s: int = MAX_CUSTOMER_CLIP_DURATION_S,
    folder_prefix: str | None = None,
) -> dict[str, str | int]:
    """Signed direct upload params for shopper clips (non-shoppable surface)."""
    return build_signed_clip_params(
        folder=folder,
        public_id=public_id,
        timestamp=timestamp,
        api_secret=api_secret,
        notification_url=notification_url,
        eager=eager,
        allowed_formats=allowed_formats,
        max_bytes=max_bytes,
        max_duration_s=max_duration_s,
        folder_prefix=folder_prefix,
    )


def is_customer_clip_public_id(public_id: str, *, folder_prefix: str | None = None) -> bool:
    """True when Cloudinary ``public_id`` lives under the customer-clips folder."""
    folder = prefixed_folder(CUSTOMER_CLIP_FOLDER, folder_prefix)
    normalized = public_id.strip().lstrip("/")
    return normalized == folder or normalized.startswith(f"{folder}/")
