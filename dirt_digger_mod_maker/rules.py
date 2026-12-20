# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's limits (modding kit 6, game 0.5.5) and the words for them. No Blender in here."""
import re

KIT, GAME = 6, "0.5.5"
MAX_BODIES, MAX_WHEELS, MAX_TRIS, MAX_COLOURS, MAX_SHAPES = 24, 16, 300000, 16, 32
MAX_EXTENT = 25.0
MAX_ZIP = 150 * 1024 * 1024
MIN_KG = 5.0
ID_RE = re.compile(r"^[a-z0-9_-]{4,40}$")
NAME_MAX, AUTHOR_MAX, TEXT_MAX, TEXT_SHOWN = 60, 40, 2000, 600
BED = {"length": (0.5, 14.0), "width": (0.5, 3.2), "height": (0.1, 3.0)}
MAX_POWER_KW = 2000
BORE, ROD, CLOSED, STROKE = (0.01, 0.6), (0.005, 0.5), (0.05, 8.0), (0.01, 6.0)
MAX_PUMP = 0.1
PLACES = ("PIN_", "CYL_", "WHL_", "SEAT", "CAM_", "EXIT_", "LAMP_", "EDGE_", "COUPLER_", "TRACK_", "HITCH_", "JACK_", "BED_", "TOW_", "WINCH_", "TIE_")

RINGS, WINCH_KN, WINCH_M, WINCH_V = (4, 16), (1, 300), (2, 60), (.02, .6)
JACK, ROCK, TURNS, MAX_RAMPS = .6, 20, (.25, 4), 4

# What a colour's name makes of it in the game: the first word found counts, in any case
FINISH = (("MIRROR", "Mirror", ("mirror",)), ("GLASS", "Cab glass", ("glass", "window", "windscreen", "windshield")), ("LENS", "Lamp lens", ("lens",)),
          ("CHROME", "Chrome", ("chrome",)), ("RUBBER", "Rubber", ("rubber", "tyre", "tire")), ("PAINT", "Paint", ()))
WEAR = (("NEW", "Like new", ("nowear",)), ("CLEAN", "Light", ("clean",)), ("WORN", "Worn", ("worn",)), ("HEAVY", "Heavy", ("heavywear", "blade", "cuttingedge")), ("OWN", "Normal", ()))


def finish(name):
    """(finish, wear) the game reads out of a material's name."""
    n = name.lower()
    a = next(k for k, _, w in FINISH if not w or any(x in n for x in w))
    b = next(k for k, _, w in WEAR if not w or any(x in n for x in w))
    return a, b if a == "PAINT" else "OWN"


def named(name, kind="", wear=""):
    """The name that gives a material this finish or wear, with the words of the old one taken out."""
    a, b = finish(name)
    a, b = kind or a, wear or b
    t = name
    for _, _, w in (FINISH if kind else ()) + WEAR:
        for x in w:
            t = re.sub(x, "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" _-") or "Paint"
    if kind and a != "PAINT":
        t += " " + {"MIRROR": "mirror", "GLASS": "glass", "LENS": "lens", "CHROME": "chrome", "RUBBER": "rubber"}[a]
    if a == "PAINT" and b != "OWN":
        t += " " + {"NEW": "nowear", "CLEAN": "clean", "WORN": "worn", "HEAVY": "heavywear"}[b]
    return t


LEVERS = {  # lever in the sheet: what the player presses
    "tip": "hold R = up, F = down (controller RB / LB); trailers: Page Up / Page Down from the towing seat",
    "boom": "I / K (controller right stick)",
    "bucket": "L / J (controller right stick sideways)",
    "steer": "bends an articulated machine",
    "aux1": "no key known yet",
    "aux2": "no key known yet",
}

# Word filter: only the two traps met in real tests, it also reads across spaces
FILTER = (("shit", '"...s hit..." (as in "tonnes. Hitches")'), ("twat", 'a T or T2 right before "Wat..."'))


def filter_trap(text):
    t = re.sub("[^a-z]", "", (text or "").lower())
    for word, why in FILTER:
        if word in t:
            return why
    return None


def make_id(name):
    s = re.sub(r"[^a-z0-9]+", "_", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")).strip("_")
    for w in ("dozer", "blade"):
        s = s.replace(w, "x")
    s = s[:40].strip("_")
    return s if len(s) >= 4 else (s + "_mod").strip("_")


# Drive presets: numbers in the style of the kit's pickup and of trucks driven in the game.
DRIVES = {
    "PICKUP": dict(label="Pickup, 3 t", kw=260, nm=900, peak=(1600, 2400), rpm=3200, idle=650, friction=50, inertia=.6, gears=[4.6, 2.92, 2.13, 1.77, 1.52, 1.28, 1.0, .85, .69], reverse=4.7, final=3.55, low=2.6,
                   conv=(2250, 2.1, .87, 32), kmh=140, steer=34, ratio=17, drag=1.9, tank=120, damping=.32, travel=.17, pitch=1.0),
    "LIGHT": dict(label="Light truck, 7 t", kw=220, nm=1050, peak=(1100, 1700), rpm=2600, idle=600, friction=90, inertia=1.3, gears=[6.7, 4.3, 2.9, 2.05, 1.45, 1.0, .78], reverse=6.1, final=4.1, low=2.0,
                  conv=(1700, 1.9, .87, 10), kmh=95, steer=38, ratio=14, drag=5.0, tank=180, damping=.38, travel=.13, pitch=.85),
    "HEAVY": dict(label="Heavy truck, 13 t", kw=480, nm=3200, peak=(900, 1400), rpm=2100, idle=550, friction=190, inertia=3.2, gears=[8.0, 5.6, 3.95, 2.8, 2.0, 1.45, 1.05, .76], reverse=7.4, final=4.5, low=2.0,
                  conv=(1400, 1.9, .87, 8), kmh=89, steer=37, ratio=12, drag=6.2, tank=390, damping=.38, travel=.135, pitch=.7),
    "TRACTOR": dict(label="Farm tractor, 9 t", kw=260, nm=1700, peak=(1000, 1500), rpm=2050, idle=650, friction=130, inertia=2.4, gears=[7.6, 5.4, 3.9, 2.85, 2.1, 1.58, 1.22, 1.0], reverse=6.2, final=12.4, low=1.9,
                    conv=(1500, 1.9, .87, 6), kmh=50, steer=38, ratio=13, drag=6.0, tank=420, damping=.38, travel=.12, pitch=.72),
}
PALETTE = [  # name, colour (linear), metallic, roughness
    ("Petrol", (.012, .115, .135)), ("Berry red", (.22, .012, .030)), ("Signal orange", (.72, .145, .010)), ("Machine yellow", (.75, .36, .008)), ("Forest green", (.018, .105, .030)),
    ("Sky blue", (.030, .17, .42)), ("Sand", (.42, .32, .18)), ("White", (.80, .80, .78)), ("Silver", (.42, .44, .46)), ("Dark grey", (.045, .048, .052)),
    ("Black", (.010, .010, .011)), ("Rubber", (.018, .018, .018)), ("Dark steel", (.07, .07, .075)), ("Steel", (.45, .45, .46)), ("Chrome", (.72, .73, .75)), ("Wood", (.26, .145, .065)),
    ("Lens red", (.55, .010, .008)), ("Lens amber", (.85, .24, .008)), ("Lens white", (.88, .88, .82)), ("Seat", (.030, .032, .038)), ("Cab glass", (.045, .065, .075)), ("Mirror", (.80, .82, .85)),
]
COLOUR = dict(PALETTE)
