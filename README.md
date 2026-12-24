# Fuel Route Planner

A Django API that takes a start and a finish in the USA and returns the driving route, the most cost-effective places to refuel, and the total fuel cost. It assumes a 500 mile range and 10 miles per gallon.

## Run it

Needs Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_data       # loads cities and fuel prices, once
python manage.py runserver
```

No API keys are needed. Run the tests with `python manage.py test`.

## Use it

```
GET  http://127.0.0.1:8000/api/route/?start=New York, NY&finish=Los Angeles, CA
POST http://127.0.0.1:8000/api/route/   {"start": "New York, NY", "finish": "Los Angeles, CA"}
```

`start` and `finish` can be `City, ST`, a street address, or `lat,lon`. Shortened response:

```json
{
  "map_url": "http://127.0.0.1:8000/map/?start=New+York%2C+NY&finish=Los+Angeles%2C+CA",
  "distance_miles": 2810.5,
  "total_gallons": 281.05,
  "total_fuel_cost_usd": 859.36,
  "fuel_stops": [{"mile": 0.0, "name": "...", "price_per_gallon": 3.099, "gallons": 7.0, "cost_usd": 21.69}],
  "route": {"type": "LineString", "coordinates": [[-74.0, 40.7]]}
}
```

Open `map_url` in a browser to see the route and stops on a map.

| Status | Meaning |
| --- | --- |
| 400 | Missing input, or a place that is unknown or outside the USA |
| 422 | No driving route, or no fuel station within range on part of it |
| 502 | The routing or geocoding service is unavailable |
| 503 | `load_data` has not been run |

## How it works

1. **Find the places.** City names are looked up in a local table, so `City, ST` needs no external call. Other addresses use one Nominatim call each.
2. **Get the route.** One call to OSRM returns the whole route.
3. **Find stations on the route.** Every station within 10 miles of the route is placed at its closest route mile. This is one NumPy matrix product.
4. **Choose the stops.** If cheaper fuel is within range, buy just enough to reach it. Otherwise fill up and drive to the cheapest station in range. This is optimal on price alone, and the tests check it against brute force.
5. **Remove pointless stops.** A stop is dropped if it saves less than $5, so nobody pulls over for one gallon.

A request makes one external call for `City, ST` input and at most three for street addresses. Results are cached for an hour, so the map page normally makes no further routing call.

## Assumptions

- **The tank starts empty**, so the total covers every gallon the trip uses. The first fill-up is at the cheapest station within 25 miles of the start, or the nearest one if there is none.
- **Stations sit at their city's centre**, because the price file has no coordinates. The distance to leave the route for a station is not counted.
- **A station listed more than once** uses its average price. Stations outside the USA are skipped.
- The range, mpg, 10 mile corridor and $5 threshold are settings in `config/settings.py`.

## Data and services

Fuel prices: the file supplied with the exercise. City coordinates (`data/us_places.csv`): US Census Bureau Gazetteer and [GeoNames](https://www.geonames.org) (CC BY 4.0). Routing: [OSRM](https://project-osrm.org) demo server. Geocoding and map tiles: OpenStreetMap contributors. The public OSRM and Nominatim servers are for light use; set `OSRM_URL` and `NOMINATIM_URL` to use your own.
