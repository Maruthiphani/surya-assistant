"""Persistence contract for family operations (CLAUDE.md §10, Phase 7a).

All membership mutations — create, join by code, rotate code — go through this
store. The production implementation uses the Firebase Admin SDK (which bypasses
Firestore security rules), so the rules can safely forbid client-side writes to
`memberUids`, `ownerUid`, and `inviteCode`.

Tests inject the in-memory fake in `tests/conftest.py`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class FamilyData:
    """Plain-data snapshot of a family doc, used as the return type."""

    id: str
    owner_uid: str
    member_uids: list[str]
    name: str
    invite_code: str
    member_names: dict[str, str] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class FamilyStore(ABC):
    """Admin-authoritative persistence for `families/*` + `familyCodes/*`."""

    @abstractmethod
    def get_user_family_id(self, uid: str) -> str | None:
        """Return the familyId the user points at, or None."""

    @abstractmethod
    def code_exists(self, code: str) -> bool:
        """Is `familyCodes/{code}` taken?"""

    @abstractmethod
    def get_family_by_code(self, code: str) -> FamilyData | None:
        """Resolve a code → family (None if the code is unknown or the family
        doc it points to no longer exists)."""

    @abstractmethod
    def get_family(self, family_id: str) -> FamilyData | None:
        """Read a family doc (None if it doesn't exist)."""

    @abstractmethod
    def create_family(
        self,
        owner_uid: str,
        name: str,
        display_name: str,
        invite_code: str,
    ) -> FamilyData:
        """Atomically create the family doc, the code-lookup doc, and point the
        owner's `users/{uid}.familyId` at it."""

    @abstractmethod
    def add_member(self, family_id: str, uid: str, display_name: str) -> None:
        """Atomically add [uid] to `memberUids`, write `memberNames.{uid}`, and
        point `users/{uid}.familyId` at the family."""

    @abstractmethod
    def rotate_code(self, family_id: str, old_code: str, new_code: str) -> None:
        """Atomically delete the old `familyCodes/{old}` doc, create a new one
        pointing at the same family, and update the family's `inviteCode`."""


class FirestoreFamilyStore(FamilyStore):
    """Production implementation backed by the Firebase Admin SDK.

    The Admin SDK bypasses the Firestore security rules, which is why the
    tightened rules can deny all client-side writes to `memberUids`/
    `ownerUid`/`inviteCode` without losing functionality.
    """

    def __init__(self, db: Any) -> None:  # google.cloud.firestore.Client
        self._db = db

    def get_user_family_id(self, uid: str) -> str | None:
        snap = self._db.collection("users").document(uid).get()
        if not snap.exists:
            return None
        family_id = snap.to_dict().get("familyId")
        return family_id or None

    def code_exists(self, code: str) -> bool:
        return self._db.collection("familyCodes").document(code).get().exists

    def get_family_by_code(self, code: str) -> FamilyData | None:
        snap = self._db.collection("familyCodes").document(code).get()
        if not snap.exists:
            return None
        family_id = (snap.to_dict() or {}).get("familyId")
        if not family_id:
            return None
        return self.get_family(family_id)

    def get_family(self, family_id: str) -> FamilyData | None:
        snap = self._db.collection("families").document(family_id).get()
        if not snap.exists:
            return None
        return _family_from_dict(family_id, snap.to_dict() or {})

    def create_family(self, owner_uid, name, display_name, invite_code):
        from firebase_admin import firestore as admin_firestore

        fam_ref = self._db.collection("families").document()
        fam_id = fam_ref.id
        payload = {
            "ownerUid": owner_uid,
            "memberUids": [owner_uid],
            "name": name,
            "inviteCode": invite_code,
            "memberNames": {owner_uid: display_name},
            "createdAt": admin_firestore.SERVER_TIMESTAMP,
        }
        batch = self._db.batch()
        batch.set(fam_ref, payload)
        batch.set(
            self._db.collection("familyCodes").document(invite_code),
            {"familyId": fam_id},
        )
        batch.set(
            self._db.collection("users").document(owner_uid),
            {"familyId": fam_id},
            merge=True,
        )
        batch.commit()
        return FamilyData(
            id=fam_id,
            owner_uid=owner_uid,
            member_uids=[owner_uid],
            name=name,
            invite_code=invite_code,
            member_names={owner_uid: display_name},
        )

    def add_member(self, family_id, uid, display_name):
        from firebase_admin import firestore as admin_firestore

        batch = self._db.batch()
        batch.update(
            self._db.collection("families").document(family_id),
            {
                "memberUids": admin_firestore.ArrayUnion([uid]),
                f"memberNames.{uid}": display_name,
            },
        )
        batch.set(
            self._db.collection("users").document(uid),
            {"familyId": family_id},
            merge=True,
        )
        batch.commit()

    def rotate_code(self, family_id, old_code, new_code):
        batch = self._db.batch()
        batch.update(
            self._db.collection("families").document(family_id),
            {"inviteCode": new_code},
        )
        if old_code:
            batch.delete(self._db.collection("familyCodes").document(old_code))
        batch.set(
            self._db.collection("familyCodes").document(new_code),
            {"familyId": family_id},
        )
        batch.commit()


def _family_from_dict(family_id: str, d: dict[str, Any]) -> FamilyData:
    created = d.get("createdAt")
    if not isinstance(created, datetime):
        created = datetime.now(timezone.utc)
    return FamilyData(
        id=family_id,
        owner_uid=str(d.get("ownerUid", "")),
        member_uids=[str(x) for x in (d.get("memberUids") or [])],
        name=str(d.get("name", "")),
        invite_code=str(d.get("inviteCode", "")),
        member_names={str(k): str(v) for k, v in (d.get("memberNames") or {}).items()},
        created_at=created,
    )
