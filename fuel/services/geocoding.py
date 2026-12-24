"""Turn the caller's text into coordinates. "City, ST" never leaves this server."""
import re
from typing import NamedTuple

import httpx
from django.conf import settings
from django.core.cache import cache

from fuel.models import Place

from .errors import LocationNotFound, UpstreamError
from .geo import miles_between, place_key, unit_vectors

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA",
    "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
    "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
_COORDINATES = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


class Location(NamedTuple):
    name: str
    lat: float
    lon: float


def geocode(text):
    """Return a Location for coordinates, "City, ST", or any other US address."""
    if match := _COORDINATES.match(text):
        lat, lon = float(match[1]), float(match[2])
        if not _in_usa(lat, lon):
            raise LocationNotFound(f"'{text}' is not in the USA.")
        return Location(f"{lat}, {lon}", lat, lon)

    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) > 1 and parts[-1].lower() in {"usa", "us", "united states"}:
        parts.pop()
    if len(parts) == 2:
        state = STATES.get(parts[1].lower(), parts[1].upper())
        if len(state) == 2 and state not in STATES.values():
            raise LocationNotFound(f"'{parts[1]}' is not a US state.")
        place = Place.objects.filter(key=place_key(parts[0], state)).first()
        if place:
            return Location(f"{parts[0]}, {state}", place.lat, place.lon)
    return _geocode_online(text)


def _in_usa(lat, lon):
    nearby = Place.objects.filter(lat__range=(lat - 1, lat + 1), lon__range=(lon - 1.5, lon + 1.5))
    points = list(nearby.values_list("lat", "lon"))
    if not points:
        return False
    lats, lons = zip(*points)
    return bool(miles_between(unit_vectors(lats, lons), unit_vectors([lat], [lon])).min() <= 30)


def _geocode_online(text):
    """Fallback for street addresses and unusual spellings: one Nominatim call, cached."""
    cache_key = "geocode:" + text.strip().lower().encode().hex()[:200]
    if location := cache.get(cache_key):
        return location
    try:
        response = httpx.get(
            f"{settings.NOMINATIM_URL}/search",
            params={"q": text, "format": "jsonv2", "limit": 1, "countrycodes": "us"},
            headers={"User-Agent": "fuel-route-planner/1.0"},
            timeout=10,
        )
        response.raise_for_status()
        results = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise UpstreamError("The geocoding service is unavailable. Try the 'City, ST' format.") from exc
    if not results:
        raise LocationNotFound(f"Could not find '{text}' in the USA. Try the 'City, ST' format.")
    best = results[0]
    location = Location(best["display_name"], float(best["lat"]), float(best["lon"]))
    cache.set(cache_key, location)
    return location
