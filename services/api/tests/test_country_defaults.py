import pytest
from app.core.country import ZAMBIA, get_country
from app.services.payments.money import SUPPORTED_CURRENCY


def test_zambia_defaults_pinned() -> None:
    assert (ZAMBIA.code, ZAMBIA.currency, ZAMBIA.calling_code) == ("ZM", "ZMW", "260")
    assert ZAMBIA.minor_units_per_major == 100
    assert SUPPORTED_CURRENCY == ZAMBIA.currency


def test_get_country_case_insensitive_and_rejects_unknown() -> None:
    assert get_country("zm") is ZAMBIA
    with pytest.raises(KeyError):
        get_country("KE")
