"""Independent, bounded variation for hair, whiskers and studio expression."""

import numpy as np
from .anatomy import stream

# The first nineteen cuts use authored hair meshes. The short cuts follow the
# actual scalp triangles and need no mesh or opaque shell of their own.
HAIRCUTS = (
    "short01",
    "short02",
    "short03",
    "short04",
    "culturalibre_hair_02",
    "afro01",
    "bob01",
    "bob02",
    "long01",
    "culturalibre_hair_01",
    "ponytail01",
    "braid01",
    "rehmanpolanski_hair_bun_brown",
    "toigo_curled_under_bob",
    "cortu_straight_bangs",
    "sonntag78_junglebook_hair",
    "toigo_blunt_bob",
    "toigo_blunt_bob_with_bangs",
    "toigo_inverted_bob_with_bangs",
    "buzz",
    "crew_fade",
    "temple_fade",
    "receding_crop",
)
CLOSE = frozenset(HAIRCUTS[19:])
BEARDS = (
    "clean",
    "shadow",
    "stubble",
    "moustache",
    "goatee",
    "boxed",
    "full",
    "chinstrap",
    "moustache_stubble",
)


def choose_cut(key, sex, age):
    # Both morphology groups can draw every haircut.
    weights = np.array(
        ([7, 7, 5, 7, 8, 7] + [1.4] * 13 + [5, 7, 5, 2])
        if sex == "M"
        else ([3, 4, 3, 2, 3, 6] + [5] * 13 + [1.8, 1.3, 1.3, 0.5])
    )
    weights = weights**0.56
    weights[-1] *= np.clip((age - 16) / 20, 0.1, 2.1)
    return str(stream(key, "cut-family").choice(HAIRCUTS, p=weights / weights.sum()))


def details(key, age, sex, hair, *, legacy_cut=None):
    def uniform(channel, low, high):
        return float(stream(key, channel).uniform(low, high))

    beard = "clean"
    if sex == "M":
        weights = np.array([4.3, 2.6, 3, 1.75, 1.45, 2.4, 1.6, 1.2, 1.65])
        weights[3:] *= np.clip((age - 16) / 9, 0.22, 1)
        beard = str(
            stream(key, "facial-hair-cut").choice(BEARDS, p=weights / weights.sum())
        )
    tone = uniform("facial-hair-tone", 0.55, 1.16)
    copper = uniform("facial-hair-warmth", -5, 13)
    grey = np.clip((age - uniform("whisker-grey-onset", 32, 55)) / 35, 0, 0.81)
    color = np.asarray(hair) * tone + [copper, 0, -0.42 * copper]
    color = color * (1 - grey) + np.array([155, 150, 143]) * grey
    return dict(
        cut=legacy_cut or choose_cut(key, sex, age),
        beard=beard,
        beard_rgb=color.clip(15, 210).tolist(),
        density=uniform("follicle-density", 0.65, 1),
        beard_length=uniform("whisker-length", 0.75, 1.35),
        hairline=uniform("forehead-margin", -0.005, 0.006),
        volume=uniform("groom-volume", 0.80, 1.15),
        part=uniform("part-offset", -0.012, 0.012),
        temple=uniform("temple-notch", 0.003, 0.015),
        texture=uniform("skin-grain", 0.68, 1.35),
        flush=uniform("capillary-colour", 0.60, 1.55),
        exposure=uniform("skin-weathering", 0.76, 1.24),
        gaze_x=uniform("gaze-horizontal", -0.0011, 0.0011),
        gaze_y=uniform("gaze-vertical", -0.0006, 0.00055),
    )
