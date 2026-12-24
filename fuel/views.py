from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .services.errors import PlanError
from .services.planner import plan_trip


class TripSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)


class RoutePlanView(APIView):
    """GET or POST `start` and `finish`; returns the route, fuel stops and total fuel cost."""

    def get(self, request):
        return self._plan(request, request.query_params)

    def post(self, request):
        return self._plan(request, request.data)

    def _plan(self, request, data):
        trip = TripSerializer(data=data)
        trip.is_valid(raise_exception=True)
        try:
            plan = plan_trip(**trip.validated_data)
        except PlanError as exc:
            return Response({"error": str(exc)}, status=exc.status)
        map_path = f"{reverse('route-map')}?{urlencode(trip.validated_data)}"
        return Response({"map_url": request.build_absolute_uri(map_path), **plan})


def route_map(request):
    """The same plan drawn on a map. Uses the cached plan, so it normally adds no routing call."""
    trip = TripSerializer(data=request.GET)
    if not trip.is_valid():
        return render(request, "fuel/map.html", {"error": "Add ?start=City, ST&finish=City, ST"}, status=400)
    try:
        return render(request, "fuel/map.html", {"plan": plan_trip(**trip.validated_data)})
    except PlanError as exc:
        return render(request, "fuel/map.html", {"error": str(exc)}, status=exc.status)
