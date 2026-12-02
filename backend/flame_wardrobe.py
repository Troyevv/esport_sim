"""Registered artwork and parametric kits in the studio garment coordinate system."""

import base64
import binascii
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path
from . import club_art

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "backend/data"
TEMPLATES = json.loads((DATA / "kit-templates.json").read_bytes())
BRAND_PALETTES = json.loads((DATA / "club-palettes.json").read_bytes())
BADGE_SURFACES = json.loads((DATA / "badge-surfaces.json").read_bytes())
NEUTRAL = {"primary": "#535d65", "accent": "#909a9d", "pattern": "plain"}
PUBLIC = ROOT / "frontend/public"
if not PUBLIC.exists():
    PUBLIC = ROOT / "frontend/dist"


@lru_cache(maxsize=1)
def artwork():
    return json.loads((ROOT / "frontend/src/kitArt.json").read_bytes())


@lru_cache(maxsize=1)
def designs():
    return json.loads((ROOT / "tools/scene_sources/kit-designs.json").read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signature(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def local_badge(asset, personal):
    if not isinstance(asset, dict):
        return None
    url = asset.get("image", "")
    if url.startswith("data:image/") and ";base64," in url:
        try:
            return base64.b64decode(url.split(",", 1)[1], validate=True)
        except (ValueError, binascii.Error):
            return None
    if url.startswith("/api/database/club-art/"):
        path = club_art.ROOT / Path(url).name
        return path.read_bytes() if path.is_file() else None
    if personal and url.startswith("/api/database/personal-image/"):
        found = personal.image(url.rsplit("/", 1)[1])
        return found[0] if found else None
    return None


def image_bytes(raw):
    from PIL import Image, UnidentifiedImageError

    if not raw:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > 16_000_000:
                return None
            im.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None
    return raw


@lru_cache(maxsize=400)
def texture_digest(path, mtime_ns, size):
    return digest(path.read_bytes())


def palette(raw):
    import numpy as np
    from PIL import Image

    if not raw:
        return NEUTRAL.copy()
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    im.thumbnail((64, 64))
    pixels = np.array(im)
    rgb = pixels[:, :, :3][pixels[:, :, 3] > 180]
    if not len(rgb):
        return NEUTRAL.copy()
    # Ignore the background/neutral field if there is a substantial brand colour.
    saturated = rgb[np.ptp(rgb, axis=1) > 42]
    pixels = saturated if len(saturated) > max(3, len(rgb) * 0.035) else rgb
    bins, counts = np.unique(pixels // 24, axis=0, return_counts=True)
    accent = np.median(pixels[(pixels // 24 == bins[counts.argmax()]).all(1)], axis=0)
    primary = accent * 0.33 + [19, 21, 24]
    if np.max(accent) < 75:
        accent = np.array([183, 188, 191])
    hexcolor = lambda c: "#%02x%02x%02x" % tuple(np.uint8(c))
    return dict(primary=hexcolor(primary), accent=hexcolor(accent), pattern="raglan")


def club_specs(pack, badges, personal):
    clubs = {}
    images = {}
    primary = {
        t.get("organization"): t
        for t in pack.get("teams", {}).values()
        if t.get("organization") and t.get("teamType") == "main"
    }
    for tid, t in pack.get("teams", {}).items():
        oid = t.get("organization")
        org = pack.get("organizations", {}).get(oid, {})
        own = t.get("kit")
        senior = primary.get(oid, {}) if t.get("teamType") == "academy" else {}
        badge = (
            badges.get("teams/" + tid)
            or club_art.archive_badge(pack["id"], t)
            or t.get("logo")
        )
        parent = (
            badges.get("organizations/" + str(oid))
            or org.get("logo")
            or club_art.stock(org.get("name"))
        )
        mark = badge or parent or {}
        raw = image_bytes(local_badge(mark, personal))
        brand = None
        for name in (t["name"], org.get("name"), senior.get("name")):
            canonical = club_art.ALIASES.get(name, name)
            brand = BRAND_PALETTES.get(canonical) or designs().get(canonical)
            if brand:
                break
        reference = parent if t.get("teamType") == "academy" and parent else mark
        brand_mark = None
        if reference and not reference.get("changes", "").startswith("Игровая эмблема"):
            brand_mark = (
                raw
                if reference is mark
                else image_bytes(local_badge(reference, personal))
            )
        fallback = palette(brand_mark)
        if brand:
            fallback = dict(primary=brand["base"], accent=brand["accent"])
        if brand or brand_mark:
            patterns = sorted(TEMPLATES)
            fallback["pattern"] = patterns[
                int(signature(senior.get("name") or t["name"])[:8], 16) % len(patterns)
            ]
        design = own or org.get("kit") or senior.get("kit") or fallback
        emblem = digest(raw) if raw else None
        if emblem:
            images[emblem] = raw
        art = artwork().get(tid)
        if art and art.get("source"):
            path = PUBLIC / "portraits/kits" / (tid + ".webp")
            stat = path.stat()
            art = {
                **art,
                "sha256": texture_digest(path, stat.st_mtime_ns, stat.st_size),
            }
        clubs[tid] = dict(
            id=tid,
            name=t["name"],
            design=design,
            custom=bool(own or org.get("kit") or senior.get("kit")),
            emblem=emblem,
            surface=BADGE_SURFACES.get(t["name"])
            if mark.get("license", "").startswith(
                ("PD-textlogo", "CC BY", "Условия Team Spirit")
            )
            else None,
            art=art if art and art.get("source") else None,
            badgeLicense=(badge or parent or {}).get("license")
            if isinstance(badge or parent, dict)
            else None,
        )
    return clubs, images


def template_image(design):
    from PIL import Image
    from resvg_py import svg_to_bytes

    template = TEMPLATES[design["pattern"]]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="560" viewBox="0 0 240 280">'
        f'<rect width="240" height="280" fill="{design["primary"]}"/><path d="{template["path"]}" fill="{design["accent"]}"/></svg>'
    )
    return Image.open(io.BytesIO(svg_to_bytes(svg_string=svg))).convert("RGBA")


def compose(plate, design, logo, texture, rig, surface=None):
    """Sample a registered garment on the visible surface; hair occludes cloth."""
    import cv2
    import numpy as np
    from PIL import Image

    base = np.array(Image.open(plate / "base.png").convert("RGB"))
    uv = (
        cv2.imdecode(
            np.fromfile(plate / "uv.png", dtype=np.uint8), cv2.IMREAD_UNCHANGED
        )[:, :, ::-1].astype("f")
        / 65535
    )
    mask = uv[:, :, 2]
    region = mask > 0.001
    u, v = (uv[:, :, i][region] / mask[region] for i in (0, 1))
    meta = json.loads((plate / "info.json").read_bytes())
    # Rest metres -> registered shoulder span and front collar seat.
    x = ((u - 0.5) * 0.60) / (2 * meta["shoulder_width"])
    y = (((v - 1) * 0.45 - 0.062) + 0.136) / (2 * meta["shoulder_width"])
    textile = template_image(design)
    if texture:
        img = Image.open(io.BytesIO(texture)).convert("RGBA")
        scale = 240 / rig["span"]
        dx = 240 - rig["collar"][0] * scale * 2
        dy = 314 - rig["collar"][1] * scale * 2
        layer = img.transform(
            textile.size,
            Image.Transform.AFFINE,
            (0.5 / scale, 0, -dx * 0.5 / scale, 0, 0.5 / scale, -dy * 0.5 / scale),
            Image.Resampling.BILINEAR,
        )
        textile.alpha_composite(layer)
    px = (240 + 480 * x).astype("f")
    py = (314 - 480 * y).astype("f")

    def sample(canvas):
        arr = np.array(canvas)
        return np.concatenate(
            [
                cv2.remap(
                    arr,
                    px[i : i + 20000, None],
                    py[i : i + 20000, None],
                    cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE,
                )[:, 0]
                for i in range(0, len(px), 20000)
            ]
        )

    uvcolors = sample(textile.convert("RGB"))
    shade = base[region].mean(1, keepdims=True)
    toned = np.clip(
        uvcolors * (shade / 116) ** 0.78 + np.maximum(0, shade - 140) * 0.12, 0, 255
    )
    if logo:
        badge = Image.open(io.BytesIO(logo)).convert("RGBA")
        box = badge.getbbox()
        if box:
            badge = badge.crop(box)
            badge.thumbnail((51, 49), Image.Resampling.LANCZOS)
            patch = Image.new("RGBA", textile.size)
            if surface:
                patch.paste(
                    surface,
                    (
                        326 - badge.width // 2 - 3,
                        385 - badge.height // 2 - 3,
                        326 + (badge.width + 1) // 2 + 3,
                        385 + (badge.height + 1) // 2 + 3,
                    ),
                )
            patch.alpha_composite(
                badge, (326 - badge.width // 2, 385 - badge.height // 2)
            )
            ink = sample(patch)
            opacity = ink[:, 3:4] / 255
            toned = toned * (1 - opacity) + ink[:, :3] * opacity
    a = mask[region, None]
    base[region] = (base[region] * (1 - a) + toned * a).astype("uint8")
    return Image.fromarray(base)
