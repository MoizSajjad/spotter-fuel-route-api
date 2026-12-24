"""Puts the pieces together: coordinates -> route -> stations on the route -> cheapest stops."""
from functools import lru_cache

import numpy as np
from django.conf import settings
from django.core.cache import cache

from fuel.models import FuelStation

from .errors import PlanError
from .geo import miles_between, unit_vectors
from .geocoding import geocode
from .optimizer import Pump, drop_minor_stops, plan_purchases, total_cost
from .routing import fetch_route

MAP_POINTS = 2000  # enough for a smooth line without sending every point


class StationsNotLoaded(PlanError):
    status = 503


@lru_cache(maxsize=1)
def _stations():
    """All stations, kept in memory because they only change when load_data runs."""
    stations = list(FuelStation.objects.all())
    if not stations:
        load = "Fuel prices are not loaded. Run: python manage.py load_data"
        raise StationsNotLoaded(load)
    return stations, unit_vectors([s.lat for s in stations], [s.lon for s in stations])


def plan_trip(start, finish):
    cache_key = "plan:" + f"{start.strip().lower()}>{finish.strip().lower()}".encode().hex()
    if (plan := cache.get(cache_key)) is None:
        plan = _plan_trip(start, finish)
        cache.set(cache_key, plan)
    return plan


def _plan_trip(start, finish):
    origin, destination = geocode(start), geocode(finish)
    route = fetch_route(origin, destination)
    trip = (route.distance_miles, settings.VEHICLE_RANGE_MILES, settings.VEHICLE_MPG)
    purchases = plan_purchases([_start_pump(origin), *_pumps_along(route)], *trip)
    purchases = drop_minor_stops(purchases, settings.MIN_SAVING_PER_STOP_USD, *trip)
    return {
        "start": {"query": start, "matched": origin.name, "lat": origin.lat, "lon": origin.lon},
        "finish": {"query": finish, "matched": destination.name, "lat": destination.lat, "lon": destination.lon},
        "distance_miles": round(route.distance_miles, 1),
        "duration_hours": round(route.duration_hours, 1),
        "total_gallons": round(sum(p.gallons for p in purchases), 2),
        "total_fuel_cost_usd": round(total_cost(purchases), 2),
        "fuel_stops": [_describe(p) for p in purchases],
        "assumptions": {
            "range_miles": settings.VEHICLE_RANGE_MILES,
            "mpg": settings.VEHICLE_MPG,
            "starting_fuel_gallons": 0,
            "station_location": "city centre, because the price file has no coordinates",
            "min_saving_per_extra_stop_usd": settings.MIN_SAVING_PER_STOP_USD,
            "max_miles_from_route": settings.STATION_CORRIDOR_MILES,
        },
        "route": {"type": "LineString", "coordinates": _line(route)},
    }


def _start_pump(origin):
    """First fill-up: the cheapest station near the start, or the nearest one if none are close."""
    stations, vectors = _stations()
    distances = miles_between(vectors, unit_vectors([origin.lat], [origin.lon]))
    near = np.flatnonzero(distances <= settings.START_FILL_RADIUS_MILES)
    index = min(near, key=lambda i: (stations[i].price, distances[i])) if len(near) else int(distances.argmin())
    return Pump(mile=0.0, price=float(stations[index].price), station=stations[index])


def _pumps_along(route):
    """Stations within the corridor, each placed at its closest point on the route."""
    stations, vectors = _stations()
    # One sample per mile is plenty for a 10 mile corridor and keeps the matrix small.
    marks = np.arange(0, route.distance_miles + 1, 1.0)
    samples = np.unique(np.clip(np.searchsorted(route.miles, marks), 0, len(route.miles) - 1))
    closeness = vectors.astype(np.float32) @ route.vectors[samples].T.astype(np.float32)
    nearest = samples[closeness.argmax(axis=1)]
    off_route = miles_between(vectors, route.vectors[nearest])
    return [
        Pump(mile=float(route.miles[nearest[i]]), price=float(stations[i].price), station=stations[i])
        for i in np.flatnonzero(off_route <= settings.STATION_CORRIDOR_MILES)
    ]


def _describe(purchase):
    station = purchase.pump.station
    return {
        "mile": round(purchase.pump.mile, 1),
        "station_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "lat": station.lat,
        "lon": station.lon,
        "price_per_gallon": float(station.price),
        "gallons": round(purchase.gallons, 2),
        "cost_usd": round(purchase.cost, 2),
    }


def _line(route):
    step = max(1, len(route.lats) // MAP_POINTS)
    keep = np.unique(np.append(np.arange(0, len(route.lats), step), len(route.lats) - 1))
    return [[round(float(route.lons[i]), 5), round(float(route.lats[i]), 5)] for i in keep]
