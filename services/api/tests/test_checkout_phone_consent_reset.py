"""Changing the confirmed profile phone clears the old number's WhatsApp consent."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from tests.test_checkout import _ContactFlowHelpers


class TestPhoneChangeResetsWhatsappConsent(_ContactFlowHelpers):
    def _service_with_prefs(
        self, auth_phone: str, profile_phone: str | None, notif_prefs: dict[str, Any] | None
    ) -> tuple[MagicMock, MagicMock]:
        service, profile_table = self._service(
            self._auth_user(auth_phone, True), profile_phone=profile_phone
        )
        row = MagicMock(data={"phone": profile_phone, "notif_prefs": notif_prefs})
        select_eq = profile_table.select.return_value.eq.return_value
        select_eq.maybe_single.return_value.execute.return_value = row
        select_eq.is_.return_value.maybe_single.return_value.execute.return_value = row
        return service, profile_table

    def test_changing_the_number_clears_opt_in_and_whatsapp_preference(self) -> None:
        service, profile_table = self._service_with_prefs(
            "260971000002", "+260971000001", {"whatsapp": True, "email": True}
        )
        response = self._post(service, {})
        assert response.status_code == 200
        assert response.json()["phone"] == "+260971000002"
        # One write: the phone and the consent reset change together or not at all.
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000002",
                "notif_prefs": {"whatsapp": False, "email": True},
                "whatsapp_opt_in_at": None,
            }
        )

    def test_first_phone_on_a_phoneless_account_with_a_yes_preference_needs_fresh_consent(
        self,
    ) -> None:
        # The account ticked WhatsApp before it had any number: that "yes" is not consent for
        # the number being bound now.
        service, profile_table = self._service_with_prefs(
            "260971000099", None, {"whatsapp": True, "email": True}
        )
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 200
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000099",
                "notif_prefs": {"whatsapp": False, "email": True},
                "whatsapp_opt_in_at": None,
            }
        )

    def test_same_number_keeps_consent(self) -> None:
        service, profile_table = self._service_with_prefs(
            "260971000001", "+260971000001", {"whatsapp": True}
        )
        response = self._post(service, {})
        assert response.status_code == 200
        assert response.json()["skipped"] is True
        profile_table.update.assert_not_called()

    def test_change_with_no_stored_preferences_still_records_whatsapp_off(self) -> None:
        service, profile_table = self._service_with_prefs("260971000002", "+260971000001", None)
        response = self._post(service, {})
        assert response.status_code == 200
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000002",
                "notif_prefs": {"whatsapp": False},
                "whatsapp_opt_in_at": None,
            }
        )

    def test_rejected_phone_never_resets_consent(self) -> None:
        # Mismatch with the confirmed number: refused before any write.
        service, profile_table = self._service_with_prefs(
            "260971000002", "+260971000001", {"whatsapp": True}
        )
        response = self._post(service, {"phone": "971000555"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_mismatch"
        profile_table.update.assert_not_called()
