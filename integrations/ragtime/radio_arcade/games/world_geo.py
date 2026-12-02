"""Stable 42-region geography for World Conquest.

Geographical centroids and adjacency are bundled, not transmitted. Territory
indices are an immutable part of the game ID 17 wire protocol. The schematic
polygons in world_conquest_regions.geojson are *illustrative*, not legal borders.
"""
from __future__ import annotations

from dataclasses import dataclass

@dataclass(frozen=True)
class Territory:
    name: str
    continent: int
    lon: float
    lat: float
    adjacent: tuple[int, ...] = ()

CONTINENTS = (
    ("North America", 5),
    ("South America", 2),
    ("Europe", 5),
    ("Africa", 3),
    ("Asia", 7),
    ("Australia", 2),
)
# Stable IDs, names, continent, lon/lat, and neighbors (indices).
_DATA = (
    ("Alaska",0,-153,64,(1,3,29)),
    ("Northwest Territory",0,-115,65,(0,2,3,4)),
    ("Greenland",0,-44,72,(1,4,5,13)),
    ("Alberta",0,-113,52,(0,1,4,6)),
    ("Ontario",0,-86,52,(1,2,3,5,6,7)),
    ("Quebec",0,-67,52,(2,4,7)),
    ("Western United States",0,-110,39,(3,4,7,8)),
    ("Eastern United States",0,-82,37,(4,5,6,8)),
    ("Central America",0,-91,20,(6,7,9)),
    ("Venezuela",1,-66,9,(8,10,11)),
    ("Peru",1,-74,-12,(9,11,12)),
    ("Brazil",1,-51,-12,(9,10,12,20)),
    ("Argentina",1,-64,-38,(10,11)),
    ("Iceland",2,-19,65,(2,14,16)),
    ("Scandinavia",2,16,62,(13,15,16,17)),
    ("Ukraine",2,40,53,(14,17,19,26,33,34)),
    ("Great Britain",2,-5,54,(13,14,17,18)),
    ("Northern Europe",2,13,51,(14,15,16,18,19)),
    ("Western Europe",2,-4,43,(16,17,19,20)),
    ("Southern Europe",2,21,40,(15,17,18,20,21,34)),
    ("North Africa",3,8,23,(11,18,19,21,22,23)),
    ("Egypt",3,30,25,(19,20,22,34)),
    ("East Africa",3,38,2,(20,21,23,24,25,34)),
    ("Congo",3,22,-5,(20,22,24)),
    ("South Africa",3,26,-29,(22,23,25)),
    ("Madagascar",3,47,-20,(22,24)),
    ("Ural",4,60,58,(15,27,33,37)),
    ("Siberia",4,88,64,(26,28,30,31,37)),
    ("Yakutsk",4,127,66,(27,29,30)),
    ("Kamchatka",4,157,62,(0,28,30,31,32)),
    ("Irkutsk",4,105,55,(27,28,29,31)),
    ("Mongolia",4,113,44,(27,29,30,32,37)),
    ("Japan",4,139,38,(29,31)),
    ("Afghanistan",4,69,35,(15,26,34,35,37)),
    ("Middle East",4,44,30,(15,19,21,22,33,35)),
    ("India",4,77,20,(33,34,36,37)),
    ("Siam",4,102,15,(35,37,38)),
    ("China",4,104,36,(26,27,31,33,35,36)),
    ("Indonesia",5,115,-3,(36,39,40)),
    ("New Guinea",5,145,-6,(38,40,41)),
    ("Western Australia",5,119,-25,(38,39,41)),
    ("Eastern Australia",5,146,-28,(39,40)),
)
TERRITORIES = tuple(Territory(*row) for row in _DATA)
assert len(TERRITORIES) == 42
assert all(i in TERRITORIES[j].adjacent for j,t in enumerate(TERRITORIES) for i in t.adjacent)
assert all(sum(t.continent == i for t in TERRITORIES) >= 4 for i in range(6))

from functools import lru_cache
from importlib.resources import files
import json

@lru_cache(maxsize=1)
def region_polygon_parts():
    """All the local-only shoreline rings for each territory (including islands).

    The primary-ring API below remains available to older display code.
    GeoJSON v2 uses MultiPolygon; no geometry ever enters the RF codec.
    """
    data = json.loads(files("radio_arcade.games").joinpath(
        "data/world_conquest_regions.geojson").read_text(encoding="utf-8"))
    features = data["features"]
    if len(features) != len(TERRITORIES) or any(f["id"] != i for i,f in enumerate(features)):
        raise ValueError("incompatible world map asset")
    result = []
    for feature in features:
        geometry = feature["geometry"]
        shapes = (geometry["coordinates"] if geometry["type"] == "MultiPolygon"
                  else [geometry["coordinates"]])
        rings = tuple(tuple(tuple(point) for point in part[0]) for part in shapes)
        if not rings or any(len(ring) < 4 or ring[0] != ring[-1] for ring in rings):
            raise ValueError("invalid region geometry")
        result.append(rings)
    return tuple(result)


@lru_cache(maxsize=1)
def region_polygons():
    """Primary map polygon of each stable region, for legacy clients."""
    return tuple(parts[0] for parts in region_polygon_parts())
