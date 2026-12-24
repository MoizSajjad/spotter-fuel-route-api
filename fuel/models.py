from django.db import models


class Place(models.Model):
    """A US city or town, used to look up coordinates without an external call."""

    key = models.CharField(max_length=120, unique=True)  # "normalised name|ST"
    lat = models.FloatField()
    lon = models.FloatField()


class FuelStation(models.Model):
    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=6, decimal_places=3)  # USD per gallon
    lat = models.FloatField()
    lon = models.FloatField()
