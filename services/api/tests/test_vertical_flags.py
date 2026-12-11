"""Vertical experience flags: default OFF, unknown flag false, read failure fails closed."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.services.coupons.store import flag_enabled, require_flag
from app.services.vertical_flags import (
    BOOKING_SLOTS_LIVE_FLAG,
    CLASSIFIEDS_LIVE_FLAG,
    SUPPLIES_CALCULATOR_FLAG,
    VERTICAL_SHELL_V2_FLAG,
    booking_slots_live,
    classifieds_live,
    supplies_calculator,
    vertical_shell_v2,
)

_FLAG_READERS = (
    (VERTICAL_SHELL_V2_FLAG, vertical_shell_v2),
    (BOOKING_SLOTS_LIVE_FLAG, booking_slots_live),
    (CLASSIFIEDS_LIVE_FLAG, classifieds_live),
    (SUPPLIES_CALCULATOR_FLAG, supplies_calculator),
)


class _FlagsClient:
    def __init__(self, *, flags: dict[str, bool] | None = None, fail: bool = False) -> None:
        self._flags = flags or {}
        self._fail = fail
        self.client = MagicMock()

        chain = self.client.table.return_value.select.return_value.eq
        state: dict[str, str] = {}

        def eq(_col: str, value: str) -> MagicMock:
            state["flag"] = value
            return chain.return_value

        def execute() -> MagicMock:
            if self._fail:
                raise RuntimeError("db down")
            name = state["flag"]
            if name not in self._flags:
                return MagicMock(data=None)
            return MagicMock(data={"enabled": self._flags[name]})

        chain.side_effect = eq
        chain.return_value.maybe_single.return_value.execute.side_effect = execute


@pytest.mark.parametrize(("name", "reader"), _FLAG_READERS)
def test_vertical_flags_default_off_when_row_missing(name: str, reader: object) -> None:
    assert reader(_FlagsClient()) is False  # type: ignore[operator]


@pytest.mark.parametrize(("name", "reader"), _FLAG_READERS)
def test_vertical_flags_true_only_when_enabled(name: str, reader: object) -> None:
    client = _FlagsClient(flags={name: True})
    assert reader(client) is True  # type: ignore[operator]
    off = _FlagsClient(flags={name: False})
    assert reader(off) is False  # type: ignore[operator]


@pytest.mark.parametrize(("name", "reader"), _FLAG_READERS)
def test_vertical_flag_read_failure_fails_closed(name: str, reader: object) -> None:
    assert reader(_FlagsClient(fail=True)) is False  # type: ignore[operator]


def test_unknown_flag_is_false() -> None:
    assert flag_enabled(_FlagsClient(flags={"coupons": True}), "not_a_real_flag") is False


def test_unknown_flag_require_raises_feature_disabled() -> None:
    with pytest.raises(AppError) as exc:
        require_flag(_FlagsClient(), "not_a_real_flag")
    assert exc.value.code == "feature_disabled"
    assert exc.value.http_status == 404


def test_flag_read_error_fails_closed_for_require() -> None:
    with pytest.raises(AppError) as exc:
        require_flag(_FlagsClient(fail=True), VERTICAL_SHELL_V2_FLAG)
    assert exc.value.code == "feature_disabled"