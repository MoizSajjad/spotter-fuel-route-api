"""The single call to the free OSRM routing API."""
from dataclasses import dataclass

import httpx
import numpy as np
from django.conf import settings

from .errors import NoFeasiblePlan, UpstreamError
from .geo import miles_between, unit_vectors

METERS_PER_MILE = 1609.344


@dataclass
class Route:
    distance_miles: float
    duration_hours: float
    lats: np.ndarray
    lons: np.ndarray
    vectors: np.ndarray  # the same points as unit vectors
    miles: np.ndarray  # driving miles from the start at each point


def fetch_route(start, finish):
    coordinates = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in (start, finish))
    try:
        response = httpx.get(
            f"{settings.OSRM_URL}/route/v1/driving/{coordinates}",
            params={"overview": "full", "geometries": "polyline"},  # far smaller than GeoJSON
            timeout=20,
        )
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise UpstreamError("The routing service is unavailable. Please try again.") from exc
    if body.get("code") in {"NoRoute", "NoSegment"}:
        raise NoFeasiblePlan("There is no driving route between these locations.")
    if body.get("code") != "Ok":
        raise UpstreamError("The routing service returned an error. Please try again.")
    route = body["routes"][0]
    return build_route(decode_polyline(route["geometry"]), route["distance"], route["duration"])


def decode_polyline(encoded):
    """Decode Google's polyline format into [lon, lat] pairs."""
    values, value, shift = [], 0, 0
    for char in encoded:
        chunk = ord(char) - 63
        value |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:
            values.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    lats_lons = np.array(values).reshape(-1, 2).cumsum(axis=0) / 1e5
    return lats_lons[:, ::-1]


def build_route(coordinates, distance_meters, duration_seconds):
    lons, lats = np.array(coordinates, dtype=float).T
    vectors = unit_vectors(lats, lons)
    miles = np.concatenate([[0.0], np.cumsum(miles_between(vectors[1:], vectors[:-1]))])
    distance = distance_meters / METERS_PER_MILE
    if miles[-1] > 0:
        miles *= distance / miles[-1]  # make the last point match the reported driving distance
    return Route(distance, duration_seconds / 3600, lats, lons, vectors, miles)
