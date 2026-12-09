"""Google Places integration (CLAUDE.md §2).

`PlacesClient` is the interface; `GooglePlacesClient` calls the Places API (v1)
over HTTP. Tests inject a fake, so no key is needed to exercise the graph or the
endpoints. We use Text Search for both cases (it handles chain names and
categories, biased to the user's location) rather than type-based Nearby Search.
"""

from __future__ import annotations

import abc
import math

import httpx

from .schemas import Candidate

_SEARCH_TEXT_URL = "https://places.googleapis.com/v1/places:searchText"
_FIELD_MASK = "places.displayName,places.formattedAddress,places.location"


def _distance_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine great-circle distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def within_radius(
    places: list[Candidate], lat: float, lng: float, radius_meters: float
) -> list[Candidate]:
    return [
        p for p in places
        if _distance_meters(lat, lng, p.lat, p.lng) <= radius_meters
    ]


class PlacesClient(abc.ABC):
    @abc.abstractmethod
    def find_candidates(
        self, query: str, lat: float | None, lng: float | None
    ) -> list[Candidate]:
        """Resolve a *specific* place to 1-3 candidates (picker if >1)."""
        raise NotImplementedError

    @abc.abstractmethod
    def find_nearby(
        self, query: str, lat: float, lng: float, radius_meters: int, limit: int
    ) -> list[Candidate]:
        """Discover matching branches near the user, nearest first."""
        raise NotImplementedError


class GooglePlacesClient(PlacesClient):
    def __init__(self, api_key: str, timeout: float = 10.0) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def _search(
        self,
        query: str,
        lat: float | None,
        lng: float | None,
        *,
        radius_meters: int | None,
        limit: int,
        rank_by_distance: bool,
    ) -> list[Candidate]:
        body: dict = {"textQuery": query, "maxResultCount": limit}
        if lat is not None and lng is not None:
            circle = {
                "center": {"latitude": lat, "longitude": lng},
                "radius": float(radius_meters or 20000),
            }
            # Text Search can't restrict to a circle, so bias here; find_nearby
            # enforces the radius on the results.
            body["locationBias"] = {"circle": circle}
            if rank_by_distance:
                body["rankPreference"] = "DISTANCE"

        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": _FIELD_MASK,
        }
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(_SEARCH_TEXT_URL, json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        results: list[Candidate] = []
        for place in data.get("places", [])[:limit]:
            loc = place.get("location") or {}
            name = (place.get("displayName") or {}).get("text") or query
            results.append(
                Candidate(
                    name=name,
                    address=place.get("formattedAddress", ""),
                    lat=loc.get("latitude", 0.0),
                    lng=loc.get("longitude", 0.0),
                )
            )
        return results

    def find_candidates(
        self, query: str, lat: float | None, lng: float | None
    ) -> list[Candidate]:
        return self._search(
            query, lat, lng, radius_meters=20000, limit=3, rank_by_distance=False
        )

    def find_nearby(
        self, query: str, lat: float, lng: float, radius_meters: int, limit: int
    ) -> list[Candidate]:
        found = self._search(
            query, lat, lng, radius_meters=radius_meters, limit=limit,
            rank_by_distance=True,
        )
        return within_radius(found, lat, lng, radius_meters)
