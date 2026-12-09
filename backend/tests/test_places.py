from app.places import within_radius
from app.schemas import Candidate


def _at(lat: float, lng: float) -> Candidate:
    return Candidate(name="Costco", address="", lat=lat, lng=lng)


def test_within_radius_drops_branches_past_the_radius():
    # ~1.1 km and ~33 km north of the user; 0,0 is a place with no location.
    near, far, missing = _at(34.01, -84.0), _at(34.3, -84.0), _at(0.0, 0.0)
    assert within_radius([near, far, missing], 34.0, -84.0, 20000) == [near]
