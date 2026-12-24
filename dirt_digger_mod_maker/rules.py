# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's limits (modding kit 9, game 0.5.12) and the words for them. No Blender in here."""
import re
import struct

KIT, GAME = 9, "0.5.12"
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
PLACES = ("PIN_", "CYL_", "WHL_", "SEAT", "CAM_", "EXIT_", "LAMP_", "EDGE_", "COUPLER_", "TRACK_", "HITCH_", "JACK_", "BED_", "TOW_", "WINCH_", "TIE_", "FIFTH_", "STN_", "SPRAY_", "AERO_", "THRUST_")

# ---- the kinds of machine
KINDS = ("wheeled", "tracked", "trailer", "attachment")


def has_engine(kind):
    """It drives itself: engine, fuel, sound, a driver's seat, camera and way out."""
    return kind in ("wheeled", "tracked")


has_seat = has_engine


def rolls(kind):
    """It stands on wheels (axles, springs, a dump bed)."""
    return kind in ("wheeled", "trailer")


def has_bed(kind):
    """It can carry a bed that holds dirt. Tracked machines since game 0.5.11."""
    return kind != "attachment"


def has_steering(kind):
    return kind == "wheeled"


def towed(kind):
    return kind == "trailer"


SHELVES = (("truck", "Truck"), ("pickup", "Pickup"), ("rigid", "Haul truck"), ("tractor", "Tractor"), ("semi", "Semi"), ("adt", "Articulated truck"), ("loader", "Loader"), ("trailer", "Trailer"),
           ("excavator", "Excavator"), ("ctl", "Compact track loader"), ("attachment", "Attachment"))      # only ever add at the end: saved files keep the number
SHELF_OF = {"wheeled": "truck", "tracked": "excavator", "trailer": "trailer", "attachment": "attachment"}
# which game machine's controls a machine can use
CONTROLS = ("pickup", "loader", "semi", "truck", "excavator", "miniexcavator", "crane", "ctl")
EXCAVATOR_CONTROLS = ("excavator", "miniexcavator")

# ---- actions and work stations
ACTIONS = (("lights", "Lights", "Switches the lamps of one group"), ("sequence", "Sequence", "Runs levers one after another"), ("fuel", "Fuel tank", "Refuels other machines"),
           ("water", "Water tank", "Fills from open water and sprays it"), ("service", "Service", "Opens the upkeep menu for a machine near it"))
ACTION_FIELDS = {"lights": (), "sequence": (), "fuel": ("capacity_l", "pump_lpm", "reach_m"), "water": ("capacity_l", "fill_lps", "spray_lps", "spray_width_m", "reach_m"), "service": ("reach_m",)}
ACTION_RANGE = {"fuel": {"capacity_l": (50, 40000), "pump_lpm": (5, 400), "reach_m": (1, 20)},
                "water": {"capacity_l": (100, 40000), "fill_lps": (1, 100), "spray_lps": (.5, 50), "spray_width_m": (.5, 6), "reach_m": (1, 20)}, "service": {"reach_m": (2, 25)}}
MAX_ACTIONS, MAX_STATIONS, MAX_STEPS, MAX_ROWS, ACTION_NAME = 12, 6, 8, 16, 24
ACTION_RE = re.compile(r"^[a-z0-9_]{1,24}$")
STEP_SECONDS, STATION_RADIUS = (1, 60), (.5, 4)

# ---- tracks, attachments, semi trailers
TRACK_WIDTH, TRACK_POWER, TRACK_PULL, TRACK_KMH = (.15, 1.2), (1e3, 2e6), (1e2, 2e6), 60
LINK_TRIS, TRACK_LINKS = 600, (12, 120)                     # one link of a moving track, and links on each side
BELLY = ((0, 25), (0, 25), (0, 5))
TOOLS = ("bucket", "forks", "hook")
PITCH, ROLL = (3, 25), (0, 8)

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
    "aux1": "O / U (controller RB / LB when the body doesn't use them)",
    "aux2": "Home / End (controller D-pad up / down, in work mode)",
}

# The kit's "Default keys" table: lever, other names, keyboard, controller
DEFAULT_KEYS = (
    ("boom", "lift, luff", "I / K", "right stick up / down"),
    ("bucket", "tilt, crowd, telescope, extend", "J / L", "right stick left / right"),
    ("tip", "bed, body, dump", "R / F", "RB / LB"),
    ("aux1", "aux", "O / U", "RB / LB when the body doesn't have them"),
    ("swing", "slew, rotate (work mode)", ", / .", "left stick left / right"),
    ("stick", "arm, hoist, winch (work mode)", "Y / H", "left stick up / down"),
    ("aux2", "outriggers, jack (work mode)", "Home / End", "D-pad up / down"),
)
MACHINE_KEYS = "The machine's own keys (no lever can use them): Space parking brake, E / Q gears, T automatic, G drive mode, X diff lock, B work mode, C cab view, Tab next machine, Z tailgate lock, N steering mode, Page Up / Page Down a towed body, F7 lights."

# A lever's own controls (kit 7, "levers")
MAX_LEVERS, LEVER_LABEL = 16, 32
LEVER_TAKEN = set("W A S D Q E T G B X Z N C V M".split()) | {"SpaceBar", "Space", "Escape", "Tab", "Enter", "BackSpace", "PageUp", "PageDown", "Tilde"} | {"F%d" % i for i in range(1, 13)}
LEVER_KEYS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") | {"Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"} \
    | {"Insert", "Delete", "Home", "End", "Up", "Down", "Left", "Right", "Comma", "Period", "Slash", "Semicolon", "Apostrophe", "LeftBracket", "RightBracket", "Backslash", "Hyphen",
       "Equals", "Underscore", "Add", "Subtract", "Multiply", "Divide", "Decimal"} | {"NumPad" + n for n in ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")}
LEVER_STICKS = ("left_x", "left_y", "right_x", "right_y")
LEVER_PADS = ("rb", "lb", "y", "l3", "dpad_up", "dpad_down")
# the lever names the game puts on keys by itself: a lever of your own name needs keys or a pad
LEVER_KNOWN = {"boom", "lift", "luff", "bucket", "tilt", "crowd", "telescope", "extend", "tip", "bed", "body", "dump", "aux", "aux1", "swing", "slew", "rotate", "stick", "arm", "hoist", "winch",
               "aux2", "outriggers", "jack", "roll", "pitch", "yaw", "steer"}

# Baked textures (kit 7, "textures")
TEX_SIDES = {1 << i for i in range(2, 13)}
TEX_MAX_BYTES, TEX_MAX_MP, TEX_MAX_MATERIALS, TEX_MAX_LIVERIES = 48 * 1024 * 1024, 120, 16, 6
TEX_FILE = re.compile(r"^textures/[a-z0-9_-]+\.(png|jpg)$")
TEX_ID = re.compile(r"^[a-z0-9_-]{1,20}$")
TEX_LAYERS = (("base", "Machine"), ("wear", "Wear"), ("dirt", "Dirt"))
TEX_MAPS = ("color", "roughness", "metallic", "normal")


def image_size(data):
    """(width, height) of a PNG or JPEG file's bytes, or None when it is neither."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        if data[:2] == b"\xff\xd8":
            i, n = 2, len(data)
            while i + 9 < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                m = data[i + 1]
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
                    i += 1 if m == 0xFF else 2
                    continue
                size = struct.unpack(">H", data[i + 2:i + 4])[0]
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + size
    except (struct.error, IndexError):
        pass
    return None


def tex_files(block):
    """Every picture file a textures block names: [path]."""
    out = []

    def see(d):
        if isinstance(d, dict):
            for k in TEX_MAPS:
                if isinstance(d.get(k), str) and d[k] not in out:
                    out.append(d[k])
    if isinstance(block, dict):
        for k in ("base", "wear", "dirt"):
            see(block.get(k))
        for L in block.get("liveries") if isinstance(block.get("liveries"), list) else ():
            see(L)
    return out


def tex_meta(data):
    """(bytes, width, height) of a picture's bytes, what tex_problems wants. Width and height are 0 for something that is no PNG or JPEG."""
    w, h = image_size(data) or (0, 0)
    return len(data), w, h


def tex_problems(block, files):
    """What breaks the kit's rules about pictures: [text]. files: {path: (bytes, width, height)}, see tex_meta. None of it stops the pack: the game leaves that picture out."""
    out = []
    if not isinstance(block, dict):
        return ["The textures part of the sheet can't be read, so the machine stays in flat colours"]
    mats = block.get("materials")
    if isinstance(mats, list) and len(mats) > TEX_MAX_MATERIALS:
        out.append("Pictures go on %d materials, the game takes %d at most" % (len(mats), TEX_MAX_MATERIALS))
    L = block.get("liveries")
    if isinstance(L, list):
        if len(L) > TEX_MAX_LIVERIES:
            out.append("The machine has %d liveries, the game takes %d at most" % (len(L), TEX_MAX_LIVERIES))
        seen = set()
        for x in L:
            i, n = (x.get("id"), x.get("name")) if isinstance(x, dict) else (None, None)
            if not isinstance(i, str) or not TEX_ID.match(i):
                out.append("A livery id must be 1 to 20 of a-z 0-9 _ - (it is \"%s\")" % str(i)[:24])
            elif i in seen:
                out.append("Two liveries have the id \"%s\"" % i)
            seen.add(i)
            if not isinstance(n, str) or not 1 <= len(n) <= 40:
                out.append("Livery \"%s\" needs a name of 1 to 40 characters" % str(i)[:20])
            if not isinstance(x, dict) or not isinstance(x.get("color"), str):
                out.append("Livery \"%s\" has no colour picture" % str(i)[:20])
    if not isinstance(block.get("base"), dict) or not isinstance(block["base"].get("color"), str):
        out.append("The textures have no base colour picture, so the machine stays in flat colours")
    mp = 0.0
    for f in tex_files(block):
        if f not in files:
            out.append("The picture \"%s\" is not in the mod, so that layer is left out" % f)
            continue
        if not TEX_FILE.match(f):
            out.append("The picture name \"%s\" must be a-z 0-9 _ - in the folder textures, ending .png or .jpg" % f)
        n, w, h = files[f]
        if n > TEX_MAX_BYTES:
            out.append("\"%s\" is %d MB, the game takes 48 MB a picture" % (f, n >> 20))
        if not w or not h:
            out.append("\"%s\" is not a PNG or JPEG picture" % f)
            continue
        if w not in TEX_SIDES or h not in TEX_SIDES:
            out.append("\"%s\" is %d x %d: each side must be 4, 8, 16 ... 2048 or 4096" % (f, w, h))
        mp += w * h / 1e6
    if mp > TEX_MAX_MP:
        out.append("The pictures add up to %.0f megapixels, the game takes %d at most per machine" % (mp, TEX_MAX_MP))
    return out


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


def marks(kind):
    """What a piece of the model can be on this kind of machine."""
    return {"trailer": ("FRAME", "WHEEL", "BED", "FIXED", "GATE", "MOVING", "CAB", "NONE"), "tracked": ("FRAME", "BED", "FIXED", "GATE", "MOVING", "CAB", "TRACKLINK", "TRACKWHEEL", "NONE"),
            "attachment": ("FRAME", "FIXED", "NONE")}.get(kind, ("FRAME", "WHEEL", "BED", "FIXED", "GATE", "MOVING", "CAB", "STEERWHEEL", "NONE"))


def pieces(kind):
    """The ready pieces that make sense on this kind of machine."""
    return {"trailer": ("FRAME", "WHEELS", "BED", "TUB", "DECK", "RAMPS", "BOX", "TUBE"), "tracked": ("FRAME", "BED", "TUB", "DECK", "CAB", "BOX", "TUBE"),
            "attachment": ("BOX", "TUBE")}.get(kind, ("FRAME", "WHEELS", "BED", "TUB", "DECK", "CAB", "RAMPS", "BOX", "TUBE"))
