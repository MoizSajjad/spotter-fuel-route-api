import random

from django.test import SimpleTestCase

from fuel.services.errors import NoFeasiblePlan
from fuel.services.optimizer import Pump, drop_minor_stops, plan_purchases, total_cost


def cheapest_by_brute_force(pumps, trip, tank):
    """Try every whole-mile fuel level at every pump (1 mile of fuel = 1 gallon here)."""
    pumps = sorted(pumps, key=lambda p: (p.mile, p.price))
    costs = {0: 0.0}  # fuel in the tank -> cheapest way to have it
    for i, pump in enumerate(pumps):
        filled = {}
        for fuel, cost in costs.items():
            for level in range(fuel, tank + 1):
                option = cost + (level - fuel) * pump.price
                if option < filled.get(level, float("inf")):
                    filled[level] = option
        gap = (pumps[i + 1].mile if i + 1 < len(pumps) else trip) - pump.mile
        costs = {level - gap: cost for level, cost in filled.items() if level >= gap}
    return min(costs.values(), default=None)


class PlanPurchasesTests(SimpleTestCase):
    def test_short_trip_needs_only_the_first_fill_up(self):
        stops = plan_purchases([Pump(0, 3.0), Pump(50, 3.5)], 200, 500, 10)
        self.assertEqual([(s.pump.mile, s.gallons) for s in stops], [(0, 20)])

    def test_buys_just_enough_to_reach_cheaper_fuel(self):
        stops = plan_purchases([Pump(0, 4.0), Pump(100, 3.0)], 300, 500, 10)
        self.assertEqual([(s.pump.mile, s.gallons) for s in stops], [(0, 10), (100, 20)])

    def test_fills_up_before_expensive_fuel(self):
        stops = plan_purchases([Pump(0, 3.0), Pump(400, 5.0)], 700, 500, 10)
        self.assertEqual([(s.pump.mile, s.gallons) for s in stops], [(0, 50), (400, 20)])

    def test_gap_longer_than_the_range_is_reported(self):
        with self.assertRaises(NoFeasiblePlan):
            plan_purchases([Pump(0, 3.0), Pump(501, 3.0)], 900, 500, 10)

    def test_gap_equal_to_the_range_is_allowed(self):
        self.assertEqual(len(plan_purchases([Pump(0, 3.0), Pump(500, 3.0)], 900, 500, 10)), 2)

    def test_matches_brute_force_on_random_trips(self):
        rng = random.Random(7)
        feasible = 0
        for _ in range(300):
            trip, tank = rng.randint(20, 60), rng.randint(10, 20)
            miles = rng.sample(range(1, trip), rng.randint(1, 8))
            pumps = [Pump(m, rng.randint(20, 60) / 10) for m in [0, *miles]]
            expected = cheapest_by_brute_force(pumps, trip, tank)
            if expected is None:
                with self.assertRaises(NoFeasiblePlan):
                    plan_purchases(pumps, trip, tank, 1)
                continue
            feasible += 1
            self.assertAlmostEqual(total_cost(plan_purchases(pumps, trip, tank, 1)), expected, places=6)
        self.assertGreater(feasible, 100)


class DropMinorStopsTests(SimpleTestCase):
    def plan(self, pumps, trip, min_saving):
        return drop_minor_stops(plan_purchases(pumps, trip, 500, 10), min_saving, trip, 500, 10)

    def test_drops_a_stop_that_saves_cents(self):
        stops = self.plan([Pump(0, 3.01), Pump(100, 3.0)], 300, 5)
        self.assertEqual([(s.pump.mile, s.gallons) for s in stops], [(0, 30)])

    def test_keeps_a_stop_that_saves_real_money(self):
        self.assertEqual(len(self.plan([Pump(0, 4.0), Pump(100, 3.0)], 300, 5)), 2)

    def test_keeps_stops_needed_to_finish(self):
        self.assertEqual(len(self.plan([Pump(0, 3.0), Pump(450, 3.0)], 900, 1000)), 2)
