#!/usr/bin/env python3
"""Generate reproducible illustrative 42-region GeoJSON for World Conquest.

These are intentionally *schematic* region polygons, not political borders.
Territory coordinates, ID order, and adjacency live in world_geo.py. Replacing
the art with licensed, surveyed boundaries does not change the game protocol.
"""
import json
from pathlib import Path
from radio_arcade.games.world_geo import CONTINENTS, TERRITORIES

LAND = (
    [(-168,70),(-125,72),(-101,82),(-47,86),(-37,60),(-59,44),(-77,15),(-94,7),(-115,16),(-131,33),(-166,55)],
    [(-82,14),(-58,16),(-41,7),(-35,-9),(-50,-32),(-70,-57),(-81,-16)],
    [(-26,70),(24,73),(56,61),(51,38),(31,34),(11,32),(-13,36),(-26,57)],
    [(-20,38),(32,40),(53,24),(55,-11),(33,-36),(13,-39),(-15,-10)],
    [(33,80),(96,83),(179,75),(178,52),(143,22),(129,-2),(102,-6),(75,13),(48,28),(34,52)],
    [(95,8),(153,5),(166,-12),(155,-47),(113,-47),(100,-17)],
)

def clip(poly, p, q):
    # Keep points closer to p than q in the equirectangular drawing plane.
    # Latitude stretched so region selection is visually balanced.
    px,py = p[0],p[1]*1.6
    qx,qy = q[0],q[1]*1.6
    nx,ny = qx-px,qy-py
    mid = (px+qx)*nx/2 + (py+qy)*ny/2
    def distance(a): return (a[0]*nx+a[1]*1.6*ny) - mid
    output=[]
    for a,b in zip(poly,poly[1:]+poly[:1]):
        da,db=distance(a),distance(b)
        if da<=1e-8: output.append(a)
        if (da<0 and db>0) or (da>0 and db<0):
            f=da/(da-db)
            output.append((a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1])))
    return output

features=[]
for i,site in enumerate(TERRITORIES):
    polygon=list(LAND[site.continent])
    for j,other in enumerate(TERRITORIES):
        if j != i and other.continent == site.continent:
            polygon = clip(polygon,(site.lon,site.lat),(other.lon,other.lat))
            if not polygon: raise RuntimeError("empty region "+site.name)
    ring=[[round(lon,3),round(lat,3)] for lon,lat in polygon]
    ring.append(ring[0])
    features.append(dict(type="Feature",id=i,
                         properties=dict(id=i,name=site.name,continent=CONTINENTS[site.continent][0],
                                         center=[site.lon,site.lat],neighbors=list(site.adjacent)),
                         geometry=dict(type="Polygon",coordinates=[ring])))
out=dict(type="FeatureCollection",description="Schematic game territories; not geopolitical borders",features=features)
destination=Path("radio_arcade/games/data/world_conquest_regions.geojson")
destination.write_text(json.dumps(out,separators=(",",":"),ensure_ascii=False)+"\n",encoding="utf-8")
print(destination,len(features),"regions",destination.stat().st_size,"bytes local-only")
