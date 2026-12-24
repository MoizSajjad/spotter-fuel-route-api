from unittest.mock import Mock, patch

import httpx
from django.core.cache import cache
from django.test import TestCase

from fuel.models import FuelStation, Place
from fuel.services import planner
from fuel.services.geo import place_key
from fuel.services.routing import build_route, decode_polyline

METERS_PER_DEGREE = 111_194.9  # along a meridian


def fake_route(start, finish):
    """A straight road due north, with a point every 0.1 degrees (about 7 miles)."""
    steps = round((finish.lat - start.lat) * 10)
    points = [[start.lon, start.lat + i / 10] for i in range(steps + 1)]
    return build_route(points, (finish.lat - start.lat) * METERS_PER_DEGREE, 3600)


def station(opis_id, lat, price, lon=-100.0):
    return FuelStation(opis_id=opis_id, name=f"Stop {opis_id}", address="I-1", city="Town", state="KS",
                       price=price, lat=lat, lon=lon)


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Place.objects.bulk_create([
            Place(key=place_key("Southville", "KS"), lat=30, lon=-100),
            Place(key=place_key("St. Northville", "KS"), lat=40, lon=-100),
            Place(key=place_key("Nearby", "KS"), lat=32, lon=-100),
        ])
        FuelStation.objects.bulk_create([
            station(1, 30.0, 4.0),
            station(2, 32.0, 3.0),
            station(3, 36.0, 3.5),
            station(4, 34.0, 1.0, lon=-99.0),  # very cheap, but about 57 miles off the road
        ])

    def setUp(self):
        cache.clear()
        planner._stations.cache_clear()
        self.addCleanup(planner._stations.cache_clear)
        patcher = patch("fuel.services.planner.fetch_route", side_effect=fake_route)
        self.fetch_route = patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, start="Southville, KS", finish="Saint Northville, Kansas", path="/api/route/"):
        return self.client.get(path, {"start": start, "finish": finish})

    def test_returns_route_stops_and_total(self):
        body = self.get().json()
        self.assertAlmostEqual(body["distance_miles"], 690.9, delta=1)
        self.assertEqual([s["station_id"] for s in body["fuel_stops"]], [1, 2, 3])
        self.assertAlmostEqual(body["total_gallons"], body["distance_miles"] / 10, delta=0.05)
        self.assertAlmostEqual(sum(s["cost_usd"] for s in body["fuel_stops"]), body["total_fuel_cost_usd"], delta=0.03)
        self.assertEqual(body["route"]["type"], "LineString")
        self.assertIn("/map/?start=Southville", body["map_url"])

    def test_post_works_too(self):
        response = self.client.post("/api/route/", {"start": "Southville, KS", "finish": "Nearby, KS"},
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200)

    def test_map_reuses_the_plan_without_another_routing_call(self):
        self.get()
        response = self.get(path="/map/")
        self.assertContains(response, "Stop 2")
        self.assertEqual(self.fetch_route.call_count, 1)

    def test_same_start_and_finish_costs_nothing(self):
        body = self.get(finish="Southville, KS").json()
        self.assertEqual((body["distance_miles"], body["fuel_stops"], body["total_fuel_cost_usd"]), (0, [], 0))

    def test_missing_input(self):
        response = self.client.get("/api/route/", {"start": "Southville, KS"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("finish", response.json())

    def test_places_outside_the_usa_are_rejected(self):
        for outside in ("Toronto, ON", "51.5, -0.12"):
            with self.subTest(outside):
                self.assertEqual(self.get(start=outside).status_code, 400)
        self.fetch_route.assert_not_called()

    def test_coordinates_are_accepted(self):
        self.assertEqual(self.get(start="30.0, -100.0").status_code, 200)

    @patch("fuel.services.geocoding.httpx.get", side_effect=httpx.ConnectError("down"))
    def test_geocoder_failure_is_a_502(self, _):
        self.assertEqual(self.get(start="1 Main Street, Southville, KS").status_code, 502)

    @patch("fuel.services.geocoding.httpx.get", return_value=Mock(json=list))
    def test_unknown_place_is_a_400(self, _):
        self.assertEqual(self.get(start="Nowhere, KS").status_code, 400)

    def test_prices_not_loaded_is_a_503(self):
        FuelStation.objects.all().delete()
        self.assertEqual(self.get().status_code, 503)


class RoutingTests(TestCase):
    def test_decodes_the_documented_polyline_example(self):
        points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@").tolist()
        self.assertEqual(points, [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]])

    @patch("fuel.services.routing.httpx.get", side_effect=httpx.ReadTimeout("slow"))
    def test_routing_failure_is_a_502(self, _):
        Place.objects.create(key=place_key("A", "KS"), lat=30, lon=-100)
        response = self.client.get("/api/route/", {"start": "A, KS", "finish": "A, KS"})
        self.assertEqual(response.status_code, 502)
