"""Build the local R5.9 cutaway mesh from a verified R4 runtime archive."""

import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

import numpy as np
from scipy.spatial import cKDTree, ConvexHull
from scipy.ndimage import distance_transform_edt
from PIL import Image

from backend.cs2_maps import BUILD, RUNTIME_FILES

ROOT = Path(__file__).resolve().parents[1]
FORMAT = 1
REFERENCE_MAPS = tuple(RUNTIME_FILES)
PALETTE = (
    "#bcaa8b",
    "#d8bc92",
    "#af755a",
    "#93714c",
    "#70848a",
    "#7d8470",
    "#aa9575",
    "#9aa9aa",
    "#758691",
    "#bcb39a",
)
MATERIALS = (
    ("plaster", 1),
    ("brick", 2),
    ("tile", 2),
    ("wood", 3),
    ("metal", 4),
    ("grass", 5),
    ("dirt", 6),
    ("sand", 6),
    ("glass", 7),
    ("rubber", 8),
    ("rock", 9),
    ("stone", 9),
)


def visible(record, active):
    tags = set(record["tags"])
    return (
        record.get("instance", -1) in active
        and record.get("group", "default").lower() in ("", "default")
        and not tags
        & {"sky", "blocklos", "navclip", "npcclip", "playerclip", "csgo_grenadeclip"}
        and not record["entity"].startswith(
            ("trigger_", "func_clip", "func_bomb_target")
        )
    )


def primitives(record):
    """Tessellate the exported local sphere/capsule before applying its instance transform."""
    ends = np.array(record["centers"])
    axis = ends[-1] - ends[0]
    axis = (
        axis / np.linalg.norm(axis)
        if np.linalg.norm(axis)
        else np.array([0.0, 0.0, 1.0])
    )
    u = np.cross(axis, [1, 0, 0] if abs(axis[0]) < 0.9 else [0, 1, 0])
    u /= np.linalg.norm(u)
    angles = np.arange(10)[:, None] * np.pi / 5
    ring = u * np.cos(angles) + np.cross(axis, u) * np.sin(angles)
    rings = [
        end + record["radius"] * (np.cos(a) * ring + np.sin(a) * axis)
        for end, arc in (
            (ends[0], [-np.pi / 2, -np.pi / 4, 0]),
            (ends[-1], [0, np.pi / 4, np.pi / 2]),
        )
        for a in arc
    ]
    matrix = np.array(record["transform"]).reshape(4, 3)
    v = np.array(rings) @ matrix[:3] + matrix[3]
    sides = np.roll(v, -1, axis=1)
    return np.concatenate(
        [
            np.stack([v[:-1], sides[:-1], v[1:]], axis=2),
            np.stack([sides[:-1], sides[1:], v[1:]], axis=2),
        ]
    ).reshape(-1, 3, 3)


def surfaces(raw, collision):
    active = {-1, *(i["id"] for i in collision["instances"] if i["active"])}
    table = {
        int(k): next((index for word, index in MATERIALS if word in s.lower()), 0)
        for k, s in collision["surfaces"].items()
    }
    keys = np.array(sorted(table), dtype="<u4")
    values = np.array([table[k] for k in keys], dtype=np.uint8)
    for b in collision["blocks"]:
        if not visible(b, active):
            continue
        off, nv, nf = b["offset"], b["vertices"], b["triangles"]
        vertices = np.frombuffer(raw, "<f4", 3 * nv, off).reshape(-1, 3)
        idx = np.frombuffer(raw, "<i4", 3 * nf, off + 12 * nv).reshape(-1, 3)
        if b["perFace"]:
            hashes = np.frombuffer(raw, "<u4", nf, off + 12 * (nv + nf))
            colors = values[np.searchsorted(keys, hashes)]
        else:
            colors = np.full(nf, table[b["material"]], dtype=np.uint8)
        yield vertices[idx], colors
    for p in collision["primitives"]:
        if visible(p, active):
            triangles = primitives(p)
            yield triangles, np.full(
                len(triangles), table[p["material"]], dtype=np.uint8
            )


def batches(blocks):
    # Source files may contain thousands of tiny brush blocks on one floor.
    triangles, tags, count = [], [], 0
    for faces, colors in blocks:
        triangles.append(faces)
        tags.append(colors)
        count += len(faces)
        if count >= 20000:
            yield np.concatenate(triangles), np.concatenate(tags)
            triangles, tags, count = [], [], 0
    if count:
        yield np.concatenate(triangles), np.concatenate(tags)


def nav_samples(areas):
    samples = []
    for area in areas:
        vertices = np.array(area["corners"])
        for i in range(1, len(vertices) - 1):
            a, b, c = vertices[[0, i, i + 1]]
            n = max(
                1, int(np.ceil(max(np.linalg.norm(b - a), np.linalg.norm(c - a)) / 42))
            )
            for j in range(n + 1):
                k = np.arange(n + 1 - j)[:, None]
                samples.extend(a + ((b - a) * j + (c - a) * k) / n)
    return np.unique(np.round(samples, 1), axis=0)


def subdivide(tri, colors):
    """Bisect long edges so large architectural faces survive the local NAV cutaway."""
    while len(tri):
        span = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2)
        long = span.max(axis=1) > 160
        if not long.all():
            yield tri[~long], colors[~long]
        edges = span[long].argmax(axis=1)
        ix = np.arange(len(edges))
        t = tri[long]
        a, b, c = (t[ix, (edges + j) % 3] for j in range(3))
        mid = (a + b) / 2
        tri = np.concatenate((np.stack((a, mid, c), 1), np.stack((mid, b, c), 1)))
        colors = np.tile(colors[long], 2)


def clip_plane(tri, colors, distances):
    """Clip at the interpolated zero contour without collapsing walls onto floors."""
    inside = distances >= 0
    count = inside.sum(axis=1)
    output = [tri[count == 3]]
    materials = [colors[count == 3]]
    for n in (1, 2):
        take = count == n
        if not take.any():
            continue
        t, d = tri[take], distances[take]
        row = np.arange(len(t))
        lone = (inside[take] if n == 1 else ~inside[take]).argmax(axis=1)
        a, b, c = (t[row, (lone + i) % 3] for i in range(3))
        da, db, dc = (d[row, (lone + i) % 3, None] for i in range(3))
        ab, ac = a + (b - a) * da / (da - db), a + (c - a) * da / (da - dc)
        if n == 1:
            output.append(np.stack((a, ab, ac), axis=1))
        else:
            output.extend((np.stack((ab, b, c), axis=1), np.stack((ab, c, ac), axis=1)))
            materials.append(colors[take])
        materials.append(colors[take])
    return np.concatenate(output), np.concatenate(materials)


def floor_atlas(gameplay, overview, radars, size=384):
    """Rasterize actual NAV elevations and signed walkway distance in radar coordinates."""
    extent = 1024 * overview["scale"]
    step = extent / size
    origin = np.array([overview["pos_x"], overview["pos_y"]])
    fields = {layer: np.full((size, size), -np.inf) for layer in radars}
    sections = overview.get("verticalsections") or {"default": {}}
    for area in gameplay["areas"]:
        corners = np.asarray(area["corners"], dtype=float)
        xy = (corners[:, :2] - origin) * [1 / step, -1 / step]
        for j in range(1, len(xy) - 1):
            ids = [0, j, j + 1]
            a, b, c = xy[ids]
            left, top = np.maximum(0, np.floor(np.min(xy[ids], axis=0))).astype(int)
            right, bottom = np.minimum(size, np.ceil(np.max(xy[ids], axis=0))).astype(
                int
            )
            if right <= left or bottom <= top:
                continue
            y, x = np.ogrid[top:bottom, left:right]
            x, y = x + 0.5 - a[0], y + 0.5 - a[1]
            ab, ac = b - a, c - a
            det = ab[0] * ac[1] - ac[0] * ab[1]
            if abs(det) < 1e-8:
                continue
            u, v = (x * ac[1] - y * ac[0]) / det, (y * ab[0] - x * ab[1]) / det
            inside = (u >= 0) & (v >= 0) & (u + v <= 1)
            za, zb, zc = corners[ids, 2]
            heights = za + u * (zb - za) + v * (zc - za)
            for layer, field in fields.items():
                section = sections[layer]
                good = (
                    inside
                    & (heights >= float(section.get("AltitudeMin", -1e9)))
                    & (heights < float(section.get("AltitudeMax", 1e9)))
                )
                region = field[top:bottom, left:right]
                np.maximum(region, heights, out=region, where=good)
    result = {}
    for layer, field in fields.items():
        valid = np.isfinite(field)
        outside, idx = distance_transform_edt(~valid, return_indices=True)
        height = np.rint(field[tuple(idx)]).astype(np.int32) + 32768
        distance = np.clip(
            128 + (distance_transform_edt(valid) - outside) * step, 0, 255
        )
        with Image.open(BytesIO(radars[layer])) as im:
            rgba = np.asarray(
                im.convert("RGBA").resize((size, size), Image.Resampling.BOX)
            )
        tone = np.where(
            rgba[:, :, 3] > 64, 32 + np.mean(rgba[:, :, :3], axis=2) * 0.85, 0
        )
        result[layer] = np.stack(
            (height % 256, height // 256, distance, tone), axis=2
        ).astype("u1")
    return result


def compile_mesh(raw, collision, nav, overview):
    groups = {}
    sections = overview.get("verticalsections") or {"default": {}}
    surfaces_by_floor = {}
    for layer, section in sections.items():
        low, high = (
            float(section.get(k, default))
            for k, default in (("AltitudeMin", -1e8), ("AltitudeMax", 1e8))
        )
        points = nav[(nav[:, 2] >= low) & (nav[:, 2] < high)]
        if len(points):
            surfaces_by_floor[layer] = points, cKDTree(points * [1, 1, 1.8])
    for tri, colors in batches(surfaces(raw, collision)):
        for t, mat in subdivide(tri, colors):
            centers = t.mean(axis=1)
            for layer, (points, tree) in surfaces_by_floor.items():
                distance, nearest = tree.query(
                    (centers - [0, 0, 24]) * [1, 1, 1.8], distance_upper_bound=205
                )
                keep = np.isfinite(distance)
                if not keep.any():
                    continue
                faces, materials = t[keep], mat[keep]
                # Each plane is sampled at the face vertices. Adjacent walls retain
                # their true profile when a roof continues over the playable space.
                for plane in ("radius", "roof", "base"):
                    if not len(faces):
                        break
                    vertex = faces.reshape(-1, 3)
                    _, ids = tree.query((vertex - [0, 0, 18]) * [1, 1, 1.8])
                    delta = vertex - points[ids]
                    if plane == "radius":
                        d = 126 - np.linalg.norm(delta[:, :2], axis=1)
                    elif plane == "roof":
                        d = 76 - delta[:, 2]
                    else:
                        d = delta[:, 2] + 30
                    faces, materials = clip_plane(faces, materials, d.reshape(-1, 3))
                if not len(faces):
                    continue
                # Client world axes: radar X, altitude, radar Y; 12 Hammer units per sim unit.
                faces = faces[:, :, [0, 2, 1]]
                faces[:, :, 0] -= overview["pos_x"]
                faces[:, :, 2] = overview["pos_y"] - faces[:, :, 2]
                tiles = np.floor(faces.mean(axis=1)[:, [0, 2]] / 1024).astype(int)
                for tile in np.unique(tiles, axis=0):
                    take = (tiles == tile).all(axis=1)
                    groups.setdefault((layer, *tile), []).append(
                        (faces[take], materials[take])
                    )
    return groups


def precision_areas(gameplay, overview):
    points = []
    for area in gameplay["areas"]:
        corners = np.asarray(area["corners"])
        span = np.ptp(corners, axis=0)
        if span[2] >= 4 or min(span[:2]) < 24:
            points.extend([corners.mean(axis=0), *corners])
    for ladder in gameplay["ladders"]:
        points.extend((ladder["top"], ladder["bottom"]))
    p = np.asarray(points)
    return cKDTree(
        np.column_stack(
            (p[:, 0] - overview["pos_x"], p[:, 2], overview["pos_y"] - p[:, 1])
        )
    )


def encode(groups, grid, critical):
    chunks, payload = [], bytearray()
    for (layer, _, _), parts in sorted(groups.items()):
        faces = np.concatenate([t for t, _ in parts])
        colors = np.concatenate([m for _, m in parts])
        xyz = np.rint(faces / grid).astype(np.int32) * grid
        # Do not collapse narrow ledges, stairs or ladder mounts at the mobile LOD.
        coords, inverse = np.unique(faces.reshape(-1, 3), axis=0, return_inverse=True)
        distances, _ = critical.query(coords, distance_upper_bound=56)
        keep_precision = np.isfinite(distances)[inverse].reshape(faces.shape[:2])
        xyz[keep_precision] = np.rint(faces[keep_precision]).astype(np.int32)
        normal = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
        keep = (normal != 0).any(axis=1)
        if not keep.any():
            continue
        corners = np.column_stack(
            (xyz[keep].reshape(-1, 3), np.repeat(colors[keep], 3))
        )
        vertices, idx = np.unique(corners, axis=0, return_inverse=True)
        if np.max(np.abs(vertices)) > 32767:
            raise ValueError("Geometry exceeds packed coordinate range")
        chunks.append(
            dict(
                layer=layer,
                vertices=len(vertices),
                indices=idx.size,
                offset=len(payload),
            )
        )
        payload.extend(vertices.astype("<i2").tobytes())
        payload.extend(idx.astype("<u4").tobytes())
    return chunks, payload


def landmarks(gameplay, overview):
    def sim(p):
        return [
            (p[0] - overview["pos_x"]) / 12,
            (overview["pos_y"] - p[1]) / 12,
            p[2] / 12,
        ]

    sites = []
    for target in gameplay["targets"]:
        for solid in target["solids"]:
            vertices = np.asarray(solid["vertices"])
            xy = np.unique(vertices[:, :2], axis=0)
            if len(xy) < 3 or np.linalg.matrix_rank(xy - xy[0]) < 2:
                continue
            footprint = xy[ConvexHull(xy).vertices]
            sites.append(
                dict(
                    name=target["site"],
                    points=[sim([x, y, vertices[:, 2].min()]) for x, y in footprint],
                )
            )
    return dict(
        sites=sites,
        places=[
            dict(name=p["name"], point=sim(p["position"])) for p in gameplay["places"]
        ],
    )


def build(name, destination, installed=None):
    names = ("collision.bin", "collision.json", "gameplay.json", "provenance.json")
    radar_files = {
        ("lower" if "_lower" in f else "default"): f
        for f in RUNTIME_FILES[name]
        if f.endswith(".png")
    }
    names = (*names, *radar_files.values())
    if installed is None:
        archive = ROOT / "resources/cs2" / str(BUILD) / (name + ".zip")
        with ZipFile(archive) as z:
            files = {f: z.read(f) for f in names}
    else:
        files = {f: (installed / name / f).read_bytes() for f in names}
    sources = {f: hashlib.sha256(data).hexdigest() for f, data in files.items()}
    if any(RUNTIME_FILES[name][f] != h for f, h in sources.items()):
        raise ValueError(f"{name}: исходный пакет не совпадает с манифестом R4")
    provenance, gameplay, collision = (
        json.loads(files[f + ".json"]) for f in ("provenance", "gameplay", "collision")
    )
    if (
        provenance["map"] != name
        or int(provenance["steamBuild"]) != BUILD
        or collision["format"] != 1
    ):
        raise ValueError("Несовместимая версия карты")
    groups = compile_mesh(
        files["collision.bin"],
        collision,
        nav_samples(gameplay["areas"]),
        provenance["overview"],
    )
    atlases = floor_atlas(
        gameplay, provenance["overview"], {k: files[v] for k, v in radar_files.items()}
    )
    destination = destination / str(BUILD) / f"v{FORMAT}" / name
    destination.mkdir(parents=True, exist_ok=True)
    digests = {}
    critical = precision_areas(gameplay, provenance["overview"])
    for lod, grid in (("normal", 2), ("mobile", 6)):
        chunks, payload = encode(groups, grid, critical)
        atlas = {}
        for layer, pixels in atlases.items():
            atlas[layer] = {"size": len(pixels), "offset": len(payload)}
            payload.extend(pixels.tobytes())
        meta = dict(
            **landmarks(gameplay, provenance["overview"]),
            atlas=atlas,
            format=FORMAT,
            map=name,
            build=BUILD,
            palette=PALETTE,
            chunks=chunks,
            sources=sources,
            worldPhysics=provenance["worldPhysicsSha256"],
            lod=lod,
        )
        header = json.dumps(meta, separators=(",", ":")).encode()
        header += b" " * (-len(header) % 4)
        blob = gzip.compress(
            struct.pack("<I", len(header)) + header + payload, compresslevel=9, mtime=0
        )
        output = destination / (lod + ".mesh.gz")
        with NamedTemporaryFile(dir=destination, delete=False) as temp:
            temp.write(blob)
        Path(temp.name).replace(output)
        digests[lod] = hashlib.sha256(blob).hexdigest()
        print(
            name,
            lod,
            sum(c["indices"] // 3 for c in chunks),
            len(blob),
            hashlib.sha256(blob).hexdigest(),
        )

    with NamedTemporaryFile(dir=destination, delete=False, mode="w") as temp:
        json.dump(digests, temp)
    Path(temp.name).replace(destination / "sha256.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", choices=RUNTIME_FILES, action="append")
    parser.add_argument(
        "--out", type=Path, default=ROOT / "runtime-data/maps" / str(BUILD) / "tactical"
    )
    args = parser.parse_args()
    for map_id in args.map or REFERENCE_MAPS:
        build(map_id, args.out)
