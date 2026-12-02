#!/usr/bin/env python3
"""Regenerate offline-only World Conquest territory artwork from Natural Earth.

Inputs: Natural Earth ne_110m_land.shp (public domain), plus the existing
42 territory centers. Game IDs, adjacency, rules and RF bytes are unaffected.

    uv venv /tmp/risk-map
    uv pip install --python /tmp/risk-map/bin/python shapely pyshp
    curl -L https://naciscdn.org/naturalearth/110m/physical/ne_110m_land.zip -o /tmp/land.zip
    unzip /tmp/land.zip -d /tmp/land
    /tmp/risk-map/bin/python tools/build_world_conquest_atlas.py --land /tmp/land/ne_110m_land.shp
"""
import argparse
import json
from pathlib import Path

import shapefile
from shapely.geometry import Polygon, box, shape
from shapely.ops import unary_union
from shapely.validation import make_valid


def halfplane(poly, a, b, c):
    """Clip a convex polygon to a*x+b*y <= c."""
    result = []
    for p, q in zip(poly, poly[1:] + poly[:1]):
        dp, dq = a*p[0] + b*p[1] - c, a*q[0] + b*q[1] - c
        if dp <= 0:
            result.append(p)
        if (dp < 0 < dq) or (dq < 0 < dp):
            t = dp / (dp-dq)
            result.append((p[0] + t*(q[0]-p[0]), p[1] + t*(q[1]-p[1])))
    return result


def cell(index, centers):
    """Antimeridian-aware, latitude-weighted territory Voronoi cell."""
    xi, yi = centers[index]
    poly = [(-180, -59), (180, -59), (180, 86), (-180, 86)]
    for j, (xj, yj) in enumerate(centers):
        if index == j:
            continue
        for xj_wrapped in (xj-360, xj, xj+360):
            weight = 1.30**2
            a = 2*(xj_wrapped-xi)
            b = 2*(yj-yi)*weight
            c = xj_wrapped**2-xi**2 + (yj**2-yi**2)*weight
            poly = halfplane(poly, a, b, c)
            if len(poly) < 3:
                return Polygon()
    return Polygon(poly)


def pieces(g):
    if g.geom_type == "Polygon":
        return [g]
    return [p for child in getattr(g, "geoms", ()) for p in pieces(child)]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--land", required=True, type=Path, help="ne_110m_land.shp")
    cli.add_argument("--output", type=Path,
                     default=Path("radio_arcade/games/data/world_conquest_regions.geojson"))
    args = cli.parse_args()
    data = json.loads(args.output.read_text(encoding="utf-8"))
    features = data["features"]
    assert len(features) == 42 and [f["id"] for f in features] == list(range(42))
    centers = [f["properties"]["center"] for f in features]
    reader = shapefile.Reader(str(args.land))
    land = unary_union([make_valid(shape(s.__geo_interface__)) for s in reader.shapes()])
    land = land.intersection(box(-180, -59, 180, 86)).buffer(0)
    for index, feature in enumerate(features):
        clipped = cell(index, centers).intersection(land).buffer(0)
        regions = [p for p in pieces(clipped) if p.area >= 0.2]
        if not regions:
            regions = sorted(pieces(clipped), key=lambda p:p.area, reverse=True)[:1]
        if not regions:
            raise ValueError("No land assigned to territory " + str(index))
        regions.sort(key=lambda p:p.area, reverse=True)
        rings = []
        for region in regions:
            poly = region.simplify(0.25, preserve_topology=True)
            ring = [[round(x, 3), round(y, 3)] for x, y in poly.exterior.coords]
            if len(ring) >= 4:
                rings.append([ring])
        feature["geometry"] = {"type": "MultiPolygon", "coordinates": rings}
    data["description"] = ("Schematic 42-territory game map; Voronoi regions clipped "
                           "to Natural Earth 110m coastlines, not political borders.")
    data["source"] = "Natural Earth ne_110m_land (public domain), https://www.naturalearthdata.com/"
    args.output.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False)+"\n",
                           encoding="utf-8")
    print("Wrote", args.output, "with", sum(len(f["geometry"]["coordinates"])
                                            for f in features), "coastal polygon pieces")


if __name__ == "__main__":
    main()
