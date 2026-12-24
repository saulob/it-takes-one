#!/usr/bin/env python3
"""Approximate collision of a cooked level: one oriented box per placed static mesh, from the mesh's ExtendedBounds and
the component's world transform. Read from the installed game's paks; nothing is written.

The boxes are render bounds, not the meshes' collision: close for planks, beams, walls and wire sheets, too coarse for
large rounded meshes, which `boxes` leaves out above `max_extent`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import mechanism_catalog
import ue_assets

LEVEL_DIR = "Nuts/Content/Maps"


@dataclass(frozen=True)
class OrientedBox:
    name: str
    level: str
    mesh: str
    center: tuple[float, float, float]
    axes: tuple[tuple[float, float, float], ...]
    extent: tuple[float, float, float]

    def corners(self):
        return [tuple(self.center[k] + sx * self.extent[0] * self.axes[0][k] + sy * self.extent[1] * self.axes[1][k]
                      + sz * self.extent[2] * self.axes[2][k] for k in range(3))
                for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]

    def bounds(self):
        corners = self.corners()
        return tuple(min(c[k] for c in corners) for k in range(3)), tuple(max(c[k] for c in corners) for k in range(3))

    def local(self, point):
        offset = [point[k] - self.center[k] for k in range(3)]
        return tuple(sum(offset[k] * self.axes[j][k] for k in range(3)) for j in range(3))


def _unit(vector):
    length = math.sqrt(sum(v * v for v in vector)) or 1.0
    return tuple(v / length for v in vector)


def boxes(game: Path, levels: list[str], center, radius: float, max_extent: float = 1200.0) -> list[OrientedBox]:
    """Boxes of the static meshes placed in `levels` (e.g. "Shed/Vacuum/Vacuum_Geo") within `radius` of `center` on the
    horizontal plane, in level space."""
    paks = ue_assets.mounted(Path(game) / mechanism_catalog.PAK_DIR)
    mesh_bounds: dict[str, dict | None] = {}

    def bounds_of(reference: str):
        if reference not in mesh_bounds:
            package = "Nuts/Content" + reference.split(".")[0][len("/Game"):]
            try:
                header, exports = ue_assets.read_asset(paks, package + ".uasset")
                mesh = ue_assets.Package(header, exports)
                mesh_bounds[reference] = next((mesh.values(i).get("ExtendedBounds") for i in range(1, len(mesh.exports) + 1)
                                               if mesh.object_name(mesh.exports[i - 1]["class"]) == "StaticMesh"), None)
            except (FileNotFoundError, ValueError, KeyError):
                mesh_bounds[reference] = None
        return mesh_bounds[reference]

    found: list[OrientedBox] = []
    for level in levels:
        header, exports = ue_assets.read_asset(paks, f"{LEVEL_DIR}/{level}.umap")
        package = ue_assets.Package(header, exports)
        transforms = mechanism_catalog.Transforms(package)
        for index in range(1, len(package.exports) + 1):
            path = package.path(index)
            values = package.values(index)
            reference = values.get("StaticMesh")
            if not isinstance(reference, str) or path not in transforms.index:
                continue
            axes, scale, location = transforms.of(path)
            if math.dist(location[:2], center[:2]) > radius:
                continue
            bounds = bounds_of(reference)
            if not bounds:
                continue
            origin, extent = bounds.get("Origin", (0.0, 0.0, 0.0)), bounds.get("BoxExtent", (0.0, 0.0, 0.0))
            half = tuple(abs(extent[j] * scale[j]) for j in range(3))
            if max(half) > max_extent:
                continue
            middle = tuple(location[k] + sum(origin[j] * scale[j] * axes[j][k] for j in range(3)) for k in range(3))
            parts = path.split(".")
            found.append(OrientedBox(parts[2] if len(parts) > 2 else path, level, reference.rsplit(".", 1)[-1], middle,
                                     tuple(_unit(axis) for axis in axes), half))
    return found
