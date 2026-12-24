import csv
from collections import defaultdict

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from fuel.models import FuelStation, Place
from fuel.services.geo import place_key

DATA = settings.BASE_DIR / "data"


class Command(BaseCommand):
    help = "Load US places and fuel prices from the data folder. Safe to run again."

    @transaction.atomic
    def handle(self, *args, **options):
        with open(DATA / "us_places.csv", encoding="utf-8", newline="") as file:
            places = {r["key"]: (float(r["lat"]), float(r["lon"])) for r in csv.DictReader(file)}
        Place.objects.all().delete()
        Place.objects.bulk_create(
            [Place(key=k, lat=lat, lon=lon) for k, (lat, lon) in places.items()], batch_size=5000
        )

        # Some stations appear several times with different prices; use their average.
        rows, prices = {}, defaultdict(list)
        with open(DATA / "fuel-prices-for-be-assessment.csv", encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                station_id = int(row["OPIS Truckstop ID"])
                rows.setdefault(station_id, row)
                prices[station_id].append(float(row["Retail Price"]))

        us_states = {key.rsplit("|", 1)[1] for key in places}
        stations, outside_us, unmatched = [], 0, []
        for station_id, row in rows.items():
            city, state = " ".join(row["City"].split()), row["State"].strip()
            if state not in us_states:
                outside_us += 1
                continue
            point = places.get(place_key(city, state))
            if point is None:
                unmatched.append(f"{city}, {state}")
                continue
            stations.append(
                FuelStation(
                    opis_id=station_id,
                    name=" ".join(row["Truckstop Name"].split()),
                    address=" ".join(row["Address"].split()),
                    city=city,
                    state=state,
                    price=round(sum(prices[station_id]) / len(prices[station_id]), 3),
                    lat=point[0],
                    lon=point[1],
                )
            )
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=2000)
        self.stdout.write(
            f"Loaded {len(places)} places and {len(stations)} stations. "
            f"Skipped {outside_us} outside the US and {len(unmatched)} with an unknown city."
        )
        if unmatched and options["verbosity"] > 1:
            self.stdout.write("Unknown: " + "; ".join(sorted(set(unmatched))))
