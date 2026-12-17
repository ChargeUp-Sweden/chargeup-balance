"""Föreslå elområde (SE1–SE4) från hemmets plats i Home Assistant.

Gränserna kommer från entsoe-py (MIT, se data/LICENSE-entsoe-py.md).
Kunden bekräftar alltid förslaget i installationen.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
AREAS = ("SE1", "SE2", "SE3", "SE4")
# Kustlinjen i kartan är grov. Ligger punkten utanför alla områden tas det
# närmaste området om det är högst så här långt bort.
MAX_FALLBACK_KM = 30.0


def _load_polygons() -> dict[str, list[list[list[tuple[float, float]]]]]:
    """Läs alla områden som listor av polygoner (ringar av (lon, lat))."""
    result: dict[str, list] = {}
    for area in AREAS:
        raw = json.loads((DATA_DIR / f"SE_{area[2]}.geojson").read_text("utf-8"))
        polys: list = []
        for feature in raw["features"]:
            geom = feature["geometry"]
            if geom["type"] == "Polygon":
                parts = [geom["coordinates"]]
            elif geom["type"] == "MultiPolygon":
                parts = geom["coordinates"]
            else:
                continue
            for poly in parts:
                polys.append([[(p[0], p[1]) for p in ring] for ring in poly])
        result[area] = polys
    return result


def _in_ring(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _in_polygon(lon: float, lat: float, poly: list) -> bool:
    if not _in_ring(lon, lat, poly[0]):
        return False
    return not any(_in_ring(lon, lat, hole) for hole in poly[1:])


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def suggest_area(lat: float | None, lon: float | None) -> str | None:
    """Ge elområdet för platsen, eller None om det inte går att avgöra."""
    if lat is None or lon is None:
        return None
    polygons = _load_polygons()
    for area, polys in polygons.items():
        if any(_in_polygon(lon, lat, poly) for poly in polys):
            return area
    best_area, best_km = None, float("inf")
    for area, polys in polygons.items():
        for poly in polys:
            for x, y in poly[0]:
                d = _km(lat, lon, y, x)
                if d < best_km:
                    best_area, best_km = area, d
    return best_area if best_km <= MAX_FALLBACK_KM else None
