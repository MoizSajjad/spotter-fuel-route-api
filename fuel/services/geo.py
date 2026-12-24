"""Distances on the globe, plus the place-name key shared by the importer and the API."""
import re

import numpy as np

EARTH_RADIUS_MILES = 3958.8
_ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}


def place_key(name, state):
    words = re.sub(r"[^a-z0-9 ]", "", re.sub(r"[-/]", " ", name.lower())).split()
    return "".join(_ABBREVIATIONS.get(w, w) for w in words) + "|" + state.strip().upper()


def unit_vectors(lat, lon):
    """Points as 3D unit vectors, so closeness is a plain dot product."""
    lat, lon = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1)


def miles_between(a, b):
    """Great-circle miles between matching rows of two unit-vector arrays."""
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(np.linalg.norm(a - b, axis=-1) / 2, 0, 1))
