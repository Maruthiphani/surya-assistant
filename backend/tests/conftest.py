"""Shared test fixtures.

Dependencies are overridden with fakes so the real LangGraph flow runs without
any API keys or network calls. Auth is overridden to a fixed uid.
"""

import pytest
from fastapi.testclient import TestClient

from app.auth import verify_token
from app.config import Settings, get_settings
from app.deps import get_extractor, get_family_store, get_places
from app.family_store import FamilyData, FamilyStore
from app.gemini import AiExtractor
from app.main import app
from app.places import Candidate, PlacesClient


class FakeExtractor(AiExtractor):
    """Returns a scripted sequence of raw dicts (to test retry/validation)."""

    def __init__(self, outputs: list[dict]):
        self._outputs = outputs
        self.calls = 0

    def extract_raw(self, text, lat, lng) -> dict:
        out = self._outputs[min(self.calls, len(self._outputs) - 1)]
        self.calls += 1
        return out


class FakePlaces(PlacesClient):
    def __init__(self, candidates=None, nearby=None):
        self._candidates = candidates or []
        self._nearby = nearby or []

    def find_candidates(self, query, lat, lng):
        return list(self._candidates)

    def find_nearby(self, query, lat, lng, radius_meters, limit):
        return list(self._nearby)[:limit]


class FakeFamilyStore(FamilyStore):
    """In-memory FamilyStore for tests; mirrors the admin-SDK semantics."""

    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.families: dict[str, FamilyData] = {}
        self.codes: dict[str, str] = {}  # code -> family_id
        self._id_counter = 0

    def get_user_family_id(self, uid):
        return self.users.get(uid, {}).get("familyId")

    def code_exists(self, code):
        return code in self.codes

    def get_family_by_code(self, code):
        family_id = self.codes.get(code)
        if family_id is None:
            return None
        return self.families.get(family_id)

    def get_family(self, family_id):
        return self.families.get(family_id)

    def create_family(self, owner_uid, name, display_name, invite_code):
        self._id_counter += 1
        family_id = f"fam-{self._id_counter}"
        fam = FamilyData(
            id=family_id,
            owner_uid=owner_uid,
            member_uids=[owner_uid],
            name=name,
            invite_code=invite_code,
            member_names={owner_uid: display_name},
        )
        self.families[family_id] = fam
        self.codes[invite_code] = family_id
        self.users.setdefault(owner_uid, {})["familyId"] = family_id
        return fam

    def add_member(self, family_id, uid, display_name):
        fam = self.families[family_id]
        if uid not in fam.member_uids:
            fam.member_uids.append(uid)
        fam.member_names[uid] = display_name
        self.users.setdefault(uid, {})["familyId"] = family_id

    def rotate_code(self, family_id, old_code, new_code):
        fam = self.families[family_id]
        fam.invite_code = new_code
        if old_code and old_code in self.codes:
            del self.codes[old_code]
        self.codes[new_code] = family_id


@pytest.fixture
def make_client():
    """Factory: build a TestClient wired with the given fakes/settings."""

    def _make(
        extractor=None,
        places=None,
        settings=None,
        family_store=None,
        uid="test-uid",
    ):
        if extractor is not None:
            app.dependency_overrides[get_extractor] = lambda: extractor
        if places is not None:
            app.dependency_overrides[get_places] = lambda: places
        if settings is not None:
            app.dependency_overrides[get_settings] = lambda: settings
        if family_store is not None:
            app.dependency_overrides[get_family_store] = lambda: family_store
        app.dependency_overrides[verify_token] = lambda: uid
        return TestClient(app)

    yield _make
    app.dependency_overrides.clear()


@pytest.fixture
def candidate():
    return Candidate(name="Costco", address="1 Main St", lat=34.2, lng=-84.1)


@pytest.fixture
def family_store():
    return FakeFamilyStore()


def settings_with(**kwargs) -> Settings:
    base = dict(auth_disabled=False, gemini_api_key="x", google_places_api_key="")
    base.update(kwargs)
    return Settings(**base)
