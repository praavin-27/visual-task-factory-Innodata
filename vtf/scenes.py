"""Stage 3: scenes of coloured shapes with exact, known contents.

Drawn with Pillow (not matplotlib) so every shape sits at a pixel position we
chose. Shapes are placed on a jittered grid, so they can never overlap and a
count is never ambiguous.

The scene record is the SOURCE OF TRUTH: shape, colour, size and centre of
every object. Stage 4 asks questions from it; stage 5 re-measures the PNG and
must agree.
"""
import hashlib
import json
import math
import os
from dataclasses import dataclass, asdict, field

from PIL import Image, ImageDraw

from .seeding import rng_for, stable_int

W, H = 640, 420
MARGIN = 26
GRID_COLS, GRID_ROWS = 5, 3
BG = (255, 255, 255)

# Exact RGB, so the verifier can match colours without tolerance guesswork.
COLORS = {
    "red": (224, 49, 49),
    "blue": (25, 113, 194),
    "green": (47, 158, 68),
    "yellow": (240, 180, 41),
    "purple": (132, 94, 247),
    "orange": (247, 103, 7),
}
SHAPES = ("circle", "square", "triangle", "diamond")
SIZES = {"small": 26, "large": 46}
RADIUS_RANGE = (18, 48)   # drawn per object, so "the largest" is usually unique


@dataclass
class SceneObject:
    obj_id: int
    shape: str
    color: str
    size: str      # small | large
    radius: int    # half-width in pixels
    cx: int
    cy: int

    def to_dict(self):
        return asdict(self)


@dataclass
class SceneData:
    scene_id: str
    width: int
    height: int
    objects: list = field(default_factory=list)

    def to_dict(self):
        return {"scene_id": self.scene_id, "width": self.width, "height": self.height,
                "objects": [o.to_dict() for o in self.objects]}

    # ---- queries used by stage 4 to build answers --------------------------
    def count_color(self, color):
        return sum(1 for o in self.objects if o.color == color)

    def count_shape(self, shape):
        return sum(1 for o in self.objects if o.shape == shape)

    def extreme(self, axis):
        """Return the single object at an edge, or None if it is not unique."""
        keyf = {"left": lambda o: o.cx, "right": lambda o: -o.cx,
                "top": lambda o: o.cy, "bottom": lambda o: -o.cy}[axis]
        ordered = sorted(self.objects, key=keyf)
        if len(ordered) < 2 or keyf(ordered[0]) == keyf(ordered[1]):
            return None
        return ordered[0]

    def unique_largest(self):
        ordered = sorted(self.objects, key=lambda o: -o.radius)
        if len(ordered) < 2 or ordered[0].radius == ordered[1].radius:
            return None
        return ordered[0]

    def left_of(self, obj):
        return [o for o in self.objects if o.cx < obj.cx]


def _cell_centre(col, row):
    cw = (W - 2 * MARGIN) / GRID_COLS
    ch = (H - 2 * MARGIN) / GRID_ROWS
    return MARGIN + cw * (col + 0.5), MARGIN + ch * (row + 0.5)


def make_scene(seed: int, index: int = 0, n_objects: int = None,
               jitter: int = 8) -> SceneData:
    scene_id = f"scene-s{seed}-{index:03d}"
    rng = rng_for(seed, f"scene:{scene_id}")
    n = n_objects if n_objects is not None else rng.randint(4, 9)
    n = max(2, min(n, GRID_COLS * GRID_ROWS))

    cells = rng.sample([(c, r) for r in range(GRID_ROWS) for c in range(GRID_COLS)], n)
    objects = []
    for i, (col, row) in enumerate(cells):
        x, y = _cell_centre(col, row)
        radius = rng.randint(*RADIUS_RANGE)
        objects.append(SceneObject(
            obj_id=i,
            shape=rng.choice(SHAPES),
            color=rng.choice(sorted(COLORS)),
            size="large" if radius >= 34 else "small",
            radius=radius,
            cx=int(round(x + rng.randint(-jitter, jitter))),
            cy=int(round(y + rng.randint(-jitter, jitter))),
        ))
    # stable order: left to right, so records read naturally
    objects.sort(key=lambda o: (o.cx, o.cy))
    for i, o in enumerate(objects):
        o.obj_id = i
    return SceneData(scene_id, W, H, objects)


def _polygon(shape, cx, cy, r):
    if shape == "square":
        return [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    if shape == "triangle":
        return [(cx, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    if shape == "diamond":
        return [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    raise ValueError(shape)


def draw_scene(scene: SceneData, path: str, noise: float = 0.0) -> None:
    img = Image.new("RGB", (scene.width, scene.height), BG)
    d = ImageDraw.Draw(img)
    for o in scene.objects:
        fill = COLORS[o.color]
        r = o.radius
        if o.shape == "circle":
            d.ellipse([o.cx - r, o.cy - r, o.cx + r, o.cy + r], fill=fill)
        else:
            d.polygon(_polygon(o.shape, o.cx, o.cy, r), fill=fill)
    if noise > 0:  # stage 7 uses this; deterministic from the scene id
        rng = rng_for(stable_int(scene.scene_id), "noise")
        for _ in range(int(noise * scene.width * scene.height / 100)):
            x, y = rng.randrange(scene.width), rng.randrange(scene.height)
            g = rng.randrange(150, 220)
            img.putpixel((x, y), (g, g, g))
    img.save(path, format="PNG")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def generate_scene(seed: int, index: int, out_dir: str, n_objects=None,
                   factors: dict = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    factors = factors or {}
    scene = make_scene(seed, index, n_objects or factors.get("n_elements"))
    img = os.path.join(out_dir, scene.scene_id + ".png")
    draw_scene(scene, img, noise=float(factors.get("noise", 0.0)))
    rec = {"data": scene.to_dict(), "image": os.path.basename(img),
           "image_sha256": sha256_file(img), "kind": "scene", "factors": factors}
    with open(os.path.join(out_dir, scene.scene_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
    return rec


def generate_scenes(seed: int, count: int, out_dir: str) -> list:
    return [generate_scene(seed, i, out_dir) for i in range(count)]
