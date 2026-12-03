"""Build the Concept Lab 3D models (glTF binary) from simple shapes.

    pip install trimesh   # dev-only tool, not an app dependency
    python scripts/make_models.py

Writes frontend/public/models/*.glb. Units are metres, so the models are table-sized in AR
(about 60 cm wide). Colours follow the InternForge palette.
"""

from pathlib import Path

import numpy as np
import trimesh

OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "models"

CHARCOAL = [55, 65, 81, 255]
DARK = [31, 41, 55, 255]
ORANGE = [249, 115, 22, 255]
AMBER = [253, 230, 138, 255]
BLUE = [96, 165, 250, 255]
GREY = [107, 114, 128, 255]
LIGHT = [229, 231, 235, 255]


def paint(mesh: trimesh.Trimesh, rgba) -> trimesh.Trimesh:
    material = trimesh.visual.material.PBRMaterial(
        baseColorFactor=[c / 255 for c in rgba], metallicFactor=0.0, roughnessFactor=0.7
    )
    mesh.visual = trimesh.visual.TextureVisuals(material=material)
    return mesh


def box(size, at, rgba):
    m = trimesh.creation.box(extents=size)
    m.apply_translation(at)
    return paint(m, rgba)


def cylinder(radius, height, at, rgba, sections=48):
    m = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))  # stand upright (Y up)
    m.apply_translation(at)
    return paint(m, rgba)


def sphere(radius, at, rgba):
    m = trimesh.creation.icosphere(subdivisions=2, radius=radius)
    m.apply_translation(at)
    return paint(m, rgba)


def path(points, rgba, radius=0.006):
    parts = []
    for a, b in zip(points, points[1:]):
        a, b = np.array(a, float), np.array(b, float)
        seg = trimesh.creation.cylinder(radius=radius, segment=[a, b], sections=12)
        parts.append(paint(seg, rgba))
    return parts


def save(name: str, parts: list[trimesh.Trimesh]) -> None:
    scene = trimesh.Scene()
    for i, p in enumerate(parts):
        scene.add_geometry(p, node_name=f"{name}_{i}")
    OUT.mkdir(parents=True, exist_ok=True)
    data = scene.export(file_type="glb")
    (OUT / f"{name}.glb").write_bytes(data)
    print(f"{name}.glb  {len(data) / 1024:.0f} KB")


def jwt_login():
    """Browser (left) -> API server (middle, tall) -> database (right), with a JWT token in flight."""
    base = box([0.66, 0.01, 0.30], [0, 0.005, 0], LIGHT)
    browser = [box([0.14, 0.10, 0.02], [-0.22, 0.09, 0], CHARCOAL),        # screen
               box([0.12, 0.075, 0.021], [-0.22, 0.093, 0.001], BLUE),     # display
               box([0.04, 0.04, 0.02], [-0.22, 0.02, 0], DARK)]            # stand
    server = [box([0.12, 0.20, 0.12], [0, 0.11, 0], ORANGE)] + [
        box([0.10, 0.008, 0.002], [0, y, 0.061], DARK) for y in (0.06, 0.10, 0.14, 0.18)]
    database = [cylinder(0.055, 0.12, [0.22, 0.07, 0], GREY),
                cylinder(0.056, 0.01, [0.22, 0.135, 0], LIGHT)]
    token = [box([0.07, 0.035, 0.008], [-0.11, 0.20, 0], AMBER)]
    flow = (path([[-0.16, 0.12, 0], [-0.11, 0.18, 0], [-0.06, 0.17, 0]], ORANGE)
            + path([[0.06, 0.12, 0], [0.16, 0.10, 0]], GREY))
    save("jwt-login", [base] + browser + server + database + token + flow)


def rag():
    """Question card -> vector -> point cloud of notes (nearest lit) -> AI model -> answer card."""
    rng = np.random.default_rng(7)
    base = box([0.70, 0.01, 0.34], [0, 0.005, 0], LIGHT)
    question = [box([0.12, 0.07, 0.01], [-0.27, 0.12, 0], CHARCOAL), box([0.09, 0.008, 0.011], [-0.27, 0.13, 0.001], LIGHT)]
    vector = [box([0.10, 0.025, 0.01], [-0.27, 0.05, 0], BLUE)]
    cube_edges = []
    c, s = np.array([0.0, 0.13, 0.0]), 0.10
    corners = [c + s * np.array([x, y, z]) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    for i, a in enumerate(corners):
        for b in corners[i + 1:]:
            if np.isclose(np.abs(a - b).sum(), 2 * s):
                cube_edges += path([a, b], [148, 163, 184, 255], radius=0.0025)
    notes = [sphere(0.009, c + rng.uniform(-0.085, 0.085, 3), GREY) for _ in range(28)]
    query_point = c + np.array([0.02, 0.01, 0.02])
    nearest = [sphere(0.013, query_point + d, ORANGE) for d in ([0.03, 0.02, 0], [-0.02, 0.03, 0.01], [0.01, -0.03, -0.02])]
    query = [box([0.022, 0.022, 0.022], query_point, BLUE)]
    model = [box([0.11, 0.11, 0.11], [0.26, 0.10, 0], ORANGE)]
    answer = [box([0.16, 0.06, 0.01], [0.26, 0.24, 0], CHARCOAL), box([0.12, 0.008, 0.011], [0.26, 0.25, 0.001], LIGHT)]
    flow = (path([[-0.27, 0.085, 0], [-0.27, 0.065, 0]], BLUE)
            + path([[-0.22, 0.05, 0], [-0.08, 0.10, 0]], BLUE)
            + path([[0.10, 0.13, 0], [0.205, 0.10, 0]], ORANGE)
            + path([[0.26, 0.155, 0], [0.26, 0.21, 0]], GREY))
    save("rag", [base] + question + vector + cube_edges + notes + nearest + query + model + answer + flow)


if __name__ == "__main__":
    jwt_login()
    rag()
