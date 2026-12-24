"""Cheapest way to fuel a trip with a limited tank.

At each station:
  1. If a cheaper station (or the finish) is within range, buy just enough to get there.
  2. Otherwise this is the cheapest fuel around, so fill up and go to the cheapest one in range.
This greedy rule is optimal when price is the only cost.

On its own it would stop for a gallon or two to save a few cents, so `drop_minor_stops` then
removes stops that save less than a set amount.
"""
from dataclasses import dataclass

from .errors import NoFeasiblePlan


@dataclass(frozen=True)
class Pump:
    mile: float
    price: float
    station: object = None


@dataclass(frozen=True)
class Purchase:
    pump: Pump
    gallons: float

    @property
    def cost(self):
        return self.gallons * self.pump.price


def plan_purchases(pumps, trip_miles, range_miles, mpg):
    """`pumps` must include one at mile 0, where the vehicle starts with an empty tank."""
    finish = Pump(mile=trip_miles, price=float("-inf"))
    stops = sorted((p for p in pumps if p.mile < trip_miles), key=lambda p: (p.mile, p.price)) + [finish]
    purchases, here, fuel = [], 0, 0.0  # fuel is measured in miles

    while stops[here] is not finish:
        current = stops[here]
        reachable = [i for i in range(here + 1, len(stops)) if stops[i].mile - current.mile <= range_miles]
        if not reachable:
            raise NoFeasiblePlan(
                f"No fuel station within {range_miles} miles after mile {current.mile:.0f} of this route."
            )
        cheaper = next((i for i in reachable if stops[i].price < current.price), None)
        if cheaper is not None:
            target, needed = cheaper, stops[cheaper].mile - current.mile
        else:
            target, needed = min(reachable, key=lambda i: (stops[i].price, -stops[i].mile)), range_miles
        bought = max(0.0, needed - fuel)
        if bought > 0:
            purchases.append(Purchase(current, bought / mpg))
        fuel += bought - (stops[target].mile - current.mile)
        here = target
    return purchases


def total_cost(purchases):
    return sum(p.cost for p in purchases)


def drop_minor_stops(purchases, min_saving, trip_miles, range_miles, mpg):
    """Remove stops, least useful first, while each removal costs less than `min_saving` dollars."""
    while True:
        best = None
        for skipped in purchases[1:]:  # the first fill-up is always needed
            pumps = [p.pump for p in purchases if p is not skipped]
            try:
                candidate = plan_purchases(pumps, trip_miles, range_miles, mpg)
            except NoFeasiblePlan:
                continue
            if best is None or total_cost(candidate) < total_cost(best):
                best = candidate
        if best is None or total_cost(best) - total_cost(purchases) >= min_saving:
            return purchases
        purchases = best
