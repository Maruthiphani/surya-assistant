"""Server-authoritative family endpoints (CLAUDE.md §10, Phase 7a — Option A).

Firestore rules deny client-side writes to `memberUids`, `ownerUid`, and
`inviteCode`. All of those paths — create a family, join by code, rotate the
invite code — go through this router. The backend verifies the caller's
Firebase ID token and uses the Admin SDK (via FamilyStore) to perform the
writes, so each operation enforces its own access rules authoritatively.

Join is the key change vs. the previous client-only flow: the caller must
present a valid 6-char code that the server can resolve, rather than relying on
a Firestore rule that only checked the shape of a non-member update.
"""

from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status

from .auth import verify_token
from .deps import get_family_store
from .family_store import FamilyStore
from .schemas import (
    FamilyCreateRequest,
    FamilyCreateResponse,
    FamilyJoinRequest,
    FamilyJoinResponse,
    FamilyRotateCodeRequest,
    FamilyRotateCodeResponse,
)

# Invite-code alphabet matches app/lib/models/family.dart: omits I, O, 0, 1 so
# codes are easy to read aloud and type. Keep in sync with the Dart generator.
_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_INVITE_CODE_LENGTH = 6
_CODE_PATTERN = re.compile(rf"^[{re.escape(_INVITE_ALPHABET)}]{{{_INVITE_CODE_LENGTH}}}$")

_MAX_FAMILY_NAME_LEN = 80
_MAX_DISPLAY_NAME_LEN = 40
_DEFAULT_FAMILY_NAME = "My family"
_DEFAULT_DISPLAY_NAME = "Member"
_UNIQUE_CODE_ATTEMPTS = 8


router = APIRouter(prefix="/v1/family", tags=["family"])


@router.post("/create", response_model=FamilyCreateResponse)
def create_family(
    req: FamilyCreateRequest,
    uid: str = Depends(verify_token),
    store: FamilyStore = Depends(get_family_store),
) -> FamilyCreateResponse:
    """Create a new family owned by the caller."""
    if store.get_user_family_id(uid):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already in a family.",
        )
    name = _clean_family_name(req.name)
    display = _clean_display_name(req.display_name)
    code = _reserve_unique_code(store)
    fam = store.create_family(uid, name, display, code)
    return FamilyCreateResponse(family_id=fam.id, invite_code=code)


@router.post("/join", response_model=FamilyJoinResponse)
def join_family(
    req: FamilyJoinRequest,
    uid: str = Depends(verify_token),
    store: FamilyStore = Depends(get_family_store),
) -> FamilyJoinResponse:
    """Join an existing family by its 6-char invite code."""
    code = _normalize_code(req.code)
    if not _CODE_PATTERN.match(code):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No family found for that code.",
        )
    fam = store.get_family_by_code(code)
    # Guard against a stale `familyCodes` doc that points to a deleted family,
    # or one whose inviteCode has since been rotated.
    if fam is None or fam.invite_code != code:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No family found for that code.",
        )
    if uid in fam.member_uids:
        # Idempotent: re-joining the same family is harmless.
        return FamilyJoinResponse(family_id=fam.id)
    existing = store.get_user_family_id(uid)
    if existing and existing != fam.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already in a different family.",
        )
    display = _clean_display_name(req.display_name)
    store.add_member(fam.id, uid, display)
    return FamilyJoinResponse(family_id=fam.id)


@router.post("/rotate-code", response_model=FamilyRotateCodeResponse)
def rotate_code(
    req: FamilyRotateCodeRequest,
    uid: str = Depends(verify_token),
    store: FamilyStore = Depends(get_family_store),
) -> FamilyRotateCodeResponse:
    """Owner-only: invalidate the current code and issue a new one."""
    fam = store.get_family(req.family_id)
    if fam is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Family not found."
        )
    if fam.owner_uid != uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner can rotate the invite code.",
        )
    new_code = _reserve_unique_code(store, forbid={fam.invite_code})
    store.rotate_code(fam.id, fam.invite_code, new_code)
    return FamilyRotateCodeResponse(invite_code=new_code)


# --- helpers ---------------------------------------------------------------

def _generate_invite_code() -> str:
    """Six-char code from the shared alphabet using a CSPRNG."""
    return "".join(
        secrets.choice(_INVITE_ALPHABET) for _ in range(_INVITE_CODE_LENGTH)
    )


def _normalize_code(raw: str) -> str:
    """Match the Dart `normalizeInviteCode`: uppercase, strip non-alphanumerics."""
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


def _clean_display_name(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return _DEFAULT_DISPLAY_NAME
    return s[:_MAX_DISPLAY_NAME_LEN]


def _clean_family_name(raw: str) -> str:
    s = (raw or "").strip() or _DEFAULT_FAMILY_NAME
    return s[:_MAX_FAMILY_NAME_LEN]


def _reserve_unique_code(
    store: FamilyStore, *, forbid: set[str] | None = None
) -> str:
    """Try a few random codes until one is free. Space is ~1e9 so collisions
    are astronomically rare; we surface instead of looping forever."""
    forbid = forbid or set()
    for _ in range(_UNIQUE_CODE_ATTEMPTS):
        code = _generate_invite_code()
        if code in forbid:
            continue
        if not store.code_exists(code):
            return code
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Could not generate an invite code. Please try again.",
    )
