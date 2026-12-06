"""Places and travel time from free OpenStreetMap services (no API key).

  geocode        Nominatim   address/place -> coordinates
  find_nearby    Overpass    nearest bus stops, beaches, supermarkets...
  travel_time    OSRM        walking / driving route time between two places

Answers are cached in state/cache/geo.json: faster repeat runs, fewer calls
to volunteer-run servers (Nominatim asks for at most 1 request per second).
"""
from __future__ import annotations

import hashlib
import json
import math
import time

import httpx

from shared.http import make_client
from shared.state import load_json, save_json

USER_AGENT = "trip-agent/1.0 (course project)"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = ("https://overpass-api.de/api/interpreter",          # public servers are often
            "https://overpass.kumi.systems/api/interpreter",    # busy: try mirrors in order
            "https://overpass.private.coffee/api/interpreter")
OSRM = {"walk": "https://routing.openstreetmap.de/routed-foot/route/v1/foot",
        "drive": "https://routing.openstreetmap.de/routed-car/route/v1/driving"}
WALK_M_PER_MIN = 80  # ~4.8 km/h
# kind -> (OSM key, OSM value, Nominatim search phrase)
KINDS = {
    "bus_stop": ("highway", "bus_stop", "bus stop"),
    "beach": ("natural", "beach", "beach"),
    "supermarket": ("shop", "supermarket", "supermarket"),
    "pharmacy": ("amenity", "pharmacy", "pharmacy"),
    "restaurant": ("amenity", "restaurant", "restaurant"),
    "train_station": ("railway", "station", "train station"),
    "attraction": ("tourism", "attraction", "attraction"),
}
CACHE = "cache/geo.json"

_client: httpx.Client | None = None
_last_nominatim = 0.0
_overpass_down = False


def set_client(client: httpx.Client | None) -> None:
    global _client, _overpass_down
    _client = client
    _overpass_down = False


def _http() -> httpx.Client:
    global _client
    if _client is None:
        _client = make_client({"User-Agent": USER_AGENT}, timeout=20)
    return _client


def _cached(kind: str, params: dict, fetch):
    key = kind + ":" + hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()
    cache = load_json(CACHE, {})
    if key not in cache:
        cache[key] = fetch()
        save_json(CACHE, cache)
    return cache[key]


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def _nominatim(params: dict) -> list[dict]:
    global _last_nominatim
    wait = 1.1 - (time.monotonic() - _last_nominatim)
    if wait > 0:
        time.sleep(wait)
    _last_nominatim = time.monotonic()
    r = _http().get(NOMINATIM, params={"format": "jsonv2", **params})
    r.raise_for_status()
    return r.json()


def geocode(place: str) -> dict:
    place = place.strip()
    if not place:
        raise ValueError("place must not be empty")

    def fetch():
        hits = _nominatim({"q": place, "limit": 1})
        if not hits:
            return None
        return {"name": hits[0]["display_name"][:120],
                "lat": float(hits[0]["lat"]), "lon": float(hits[0]["lon"])}

    hit = _cached("geocode", {"q": place.lower()}, fetch)
    if hit is None:
        raise ValueError(f"place not found: {place!r} - try adding the city name")
    return hit


def find_nearby(place: str, kind: str, radius_m: int = 1000, limit: int = 3) -> dict:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    radius_m = max(100, min(int(radius_m), 5000))
    origin = geocode(place)
    lat, lon = origin["lat"], origin["lon"]

    key, value, phrase = KINDS[kind]

    def from_overpass():
        global _overpass_down
        if _overpass_down:
            return None
        query = (f'[out:json][timeout:15];nwr["{key}"="{value}"]'
                 f"(around:{radius_m},{lat},{lon});out center 40;")
        for server in OVERPASS:
            try:
                r = _http().post(server, data={"data": query}, timeout=8)
                r.raise_for_status()
                elements = r.json().get("elements", [])
                break
            except (httpx.HTTPError, ValueError):
                continue
        else:
            _overpass_down = True  # don't wait on dead mirrors again this run
            return None
        out = []
        for el in elements:
            pos = (el.get("lat") or el.get("center", {}).get("lat"),
                   el.get("lon") or el.get("center", {}).get("lon"))
            if None not in pos:
                out.append({"name": el.get("tags", {}).get("name", ""), "lat": pos[0], "lon": pos[1]})
        return out

    def from_nominatim():
        # Fallback when Overpass is down or blocked by a network filter.
        d_lat = radius_m / 111_000
        d_lon = d_lat / max(math.cos(math.radians(lat)), 0.1)
        hits = _nominatim({"q": phrase, "limit": 40, "bounded": 1,
                           "viewbox": f"{lon - d_lon},{lat + d_lat},{lon + d_lon},{lat - d_lat}"})
        return [{"name": h.get("name", ""), "lat": float(h["lat"]), "lon": float(h["lon"])}
                for h in hits if (h.get("category"), h.get("type")) == (key, value)]

    def fetch():
        places = from_overpass()
        return from_nominatim() if places is None else places

    places = _cached("nearby", {"lat": round(lat, 5), "lon": round(lon, 5),
                                "kind": kind, "r": radius_m}, fetch)
    ranked = sorted(
        ({"name": p["name"] or "(unnamed)",
          "meters": round(haversine_m((lat, lon), (p["lat"], p["lon"])))} for p in places),
        key=lambda p: p["meters"],
    )[:max(1, min(int(limit), 10))]
    for p in ranked:  # straight line x1.3 for streets
        p["walk_min_est"] = math.ceil(p["meters"] * 1.3 / WALK_M_PER_MIN)
    return {"origin": origin["name"], "kind": kind, "radius_m": radius_m,
            "found": len(places), "nearest": ranked}


def travel_time(origin: str, destination: str, mode: str = "walk") -> dict:
    if mode not in OSRM:
        raise ValueError(f"mode must be one of {sorted(OSRM)}")
    a, b = geocode(origin), geocode(destination)

    def fetch():
        url = f"{OSRM[mode]}/{a['lon']},{a['lat']};{b['lon']},{b['lat']}"
        r = _http().get(url, params={"overview": "false"})
        r.raise_for_status()
        route = r.json()["routes"][0]
        return {"meters": round(route["distance"]), "minutes": math.ceil(route["duration"] / 60)}

    try:
        route = _cached("route", {"a": a, "b": b, "mode": mode}, fetch)
        source = "osrm"
    except (httpx.HTTPError, KeyError, IndexError):
        meters = haversine_m((a["lat"], a["lon"]), (b["lat"], b["lon"])) * 1.3
        speed = WALK_M_PER_MIN if mode == "walk" else 500  # ~30 km/h in town
        route = {"meters": round(meters), "minutes": math.ceil(meters / speed)}
        source = "estimate (routing service unavailable)"
    return {"from": a["name"], "to": b["name"], "mode": mode, **route, "source": source}
