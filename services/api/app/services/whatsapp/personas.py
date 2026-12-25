"""Who is writing: admin, shop, courier, customer or a number we do not know.

Worked out again on every message, because numbers change hands. The session remembers only
which menu a person with several roles chose, never the right to use it. A role whose flag
is off does not count. A database or sign-in service error is raised, so that nobody is
treated as somebody else because a check could not run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.services.identity import lookup_confirmed_phone_strict
from app.services.whatsapp.bindings import resolve_bound_vendor
from app.services.whatsapp.flags import PERSONA_FLAGS, flags_on
from app.services.whatsapp.phones import e164, rows

Persona = Literal["admin", "vendor", "courier", "customer", "unknown"]
# Few profiles share a number. More than this are not checked, and match nobody new.
_MOST_PROFILES = 5
_ADMIN_ROLES = frozenset({"admin", "superadmin"})


@dataclass(frozen=True)
class Role:
    persona: Persona
    profile_id: str | None = None
    vendor_id: str | None = None


UNKNOWN = Role("unknown")


@dataclass(frozen=True)
class Sender:
    # None while a person with several roles still has to choose a menu.
    role: Role | None
    choices: tuple[Role, ...] = ()
    # True for a number with any role, also one whose menu is switched off.
    recognised: bool = False
    node: str = "root"
    state: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Service:
    """The client the way the sign-in lookup takes it."""

    client: Any


def _confirmed(client: Any, profile_id: str, phone: str) -> bool:
    """The sign-in service holds this very number for the account, confirmed by a code."""
    held = lookup_confirmed_phone_strict(_Service(client), user_id=profile_id)
    return e164(held) == phone


def _admin(client: Any, phone: str) -> Role | None:
    """A live allowlist row AND the admin role. Neither is enough alone."""
    listed = rows(
        client.table("admin_whatsapp_allowlist")
        .select("profile_id")
        .eq("phone", phone)
        .is_("revoked_at", "null")
        .limit(2)
        .execute()
    )
    if len(listed) != 1:
        return None
    profile_id = str(listed[0]["profile_id"])
    held = rows(client.table("user_roles").select("role").eq("user_id", profile_id).execute())
    if not _ADMIN_ROLES.intersection(str(row.get("role")) for row in held):
        return None
    return Role("admin", profile_id=profile_id)


def _vendor(client: Any, phone: str) -> Role | None:
    found = resolve_bound_vendor(client, phone)
    if found is None or not _confirmed(client, found["owner_user_id"], phone):
        return None
    return Role("vendor", profile_id=found["owner_user_id"], vendor_id=found["vendor_id"])


def _courier(_client: Any, _phone: str) -> Role | None:
    """Couriers get their own bound numbers in a later change. Until then nobody is one."""
    return None


def _customer(client: Any, phone: str) -> Role | None:
    """The one live account that confirmed this number. A copy on another profile is ignored."""
    digits = phone[1:]
    forms = [phone, digits]
    if digits.startswith("260"):
        forms.append(f"0{digits[3:]}")
    found = rows(
        client.table("profiles")
        .select("id")
        .in_("phone", forms)
        .is_("deleted_at", "null")
        .limit(_MOST_PROFILES)
        .execute()
    )
    owners = [str(row["id"]) for row in found if _confirmed(client, str(row["id"]), phone)]
    return Role("customer", profile_id=owners[0]) if len(owners) == 1 else None


# In order of rank, which is also the order of the choices.
_RESOLVERS = (_admin, _vendor, _courier, _customer)


def _same(row: dict[str, Any], role: Role) -> bool:
    return (row.get("persona"), row.get("profile_id"), row.get("vendor_id")) == (
        role.persona,
        role.profile_id,
        role.vendor_id,
    )


def enter(client: Any, session_id: str, role: Role) -> None:
    """Start this role's main menu. Whatever the session held before is dropped."""
    saved = rows(
        client.table("wa_sessions")
        .update(
            {
                "persona": role.persona,
                "profile_id": role.profile_id,
                "vendor_id": role.vendor_id,
                "node": "root",
                "state": {},
            }
        )
        .eq("id", session_id)
        .execute()
    )
    if not saved:
        # The number, shop or account changed a moment ago, which ends the session.
        raise RuntimeError("session ended")


def identify(client: Any, *, phone: str, session_id: str) -> Sender | None:
    """The sender and their place in the menus, or None when no menu is on for them."""
    enabled = flags_on(client, tuple(PERSONA_FLAGS.values()))
    if not enabled:
        return None
    held = [role for role in (resolve(client, phone) for resolve in _RESOLVERS) if role]
    usable = tuple(role for role in held if PERSONA_FLAGS[role.persona] in enabled)
    if not usable and PERSONA_FLAGS["unknown"] not in enabled:
        return None
    session = rows(
        client.table("wa_sessions")
        .select("persona, profile_id, vendor_id, node, state")
        .eq("id", session_id)
        .limit(1)
        .execute()
    )
    if not session:
        raise RuntimeError("session ended")

    for role in usable or (UNKNOWN,):
        if _same(session[0], role):
            return Sender(
                role=role,
                choices=usable if len(usable) > 1 else (),
                recognised=bool(held),
                node=str(session[0].get("node") or "root"),
                state=session[0].get("state") or {},
            )
    if len(usable) > 1:
        return Sender(role=None, choices=usable, recognised=True)
    role = usable[0] if usable else UNKNOWN
    enter(client, session_id, role)
    return Sender(role=role, recognised=bool(held))
