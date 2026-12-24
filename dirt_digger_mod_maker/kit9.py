# SPDX-License-Identifier: GPL-3.0-or-later
"""What the modding kit's newer machines add: tracks, couplers, tools, the fifth wheel, actions and work stations. Reads them out of a spec sheet into the scene's settings and places,
and writes them back. A value nobody changed is written exactly as the opened mod had it."""
import json

import bpy
from bpy.app.handlers import persistent

from . import belt, rig, rules
from .model import Vehicle, extra

KIT = 9
PLACE_ROLES = (("TRACK_", "TRACK"), ("COUPLER_", "COUPLER"), ("EDGE_", "EDGE"), ("FIFTH_", "FIFTH"), ("STN_", "STATION"), ("SPRAY_", "SPRAY"))
TOOL_NUMBERS = (("width", "tool_width"), ("mass", "tool_mass"), ("struck_capacity_m3", "tool_struck"), ("heap", "tool_heap"))
MOTOR = (("deg_per_s", "motor_speed"), ("torque_nm", "motor_nm"), ("flow_m3s", "motor_flow"))
SHAPE = (("width", "trk_width"), ("yc", "trk_yc"), ("xe", "trk_xe"), ("re", "trk_re"), ("belt_t", "trk_belt"), ("roller_r", "trk_roller_r"), ("pitch", "trk_pitch"))
BELLY = ("trk_belly_l", "trk_belly_w", "trk_belly_c")
TRACK_START = {"trk_width": .45, "trk_re": .3, "trk_belt": .09, "trk_roller_r": .09, "trk_pitch": .15, "trk_yc": .8, "trk_xe": 1.2, "trk_rollers": "-0.6, -0.2, 0.2, 0.6",
               "trk_belly_l": 2.0, "trk_belly_w": 1.1, "trk_belly_c": .35, "trk_power": 55000, "trk_rpm": 2200, "trk_idle": 1000, "trk_kmh_low": 3.0, "trk_kmh_high": 5.0, "trk_pull_kn": 80, "trk_travel_kw": 40}


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def num(x):
    """A number as a person would write it: no tail from Blender's short floats, whole numbers whole."""
    v = float("%.7g" % x)
    return int(v) if v == int(v) else v


def same(a, b):
    """A Blender field still holds what was put into it."""
    return number(b) and abs(a - b) <= max(abs(b) * 2e-7, 1e-12)


def kept(prop, old, scale=1):
    return old if number(old) and same(prop, old / scale) else num(prop * scale)


def a_dict(x):
    return x if isinstance(x, dict) else {}


def a_list(x):
    return x if isinstance(x, list) else []


def source(s):
    try:
        return a_dict(json.loads(s.source)) if s.source else {}
    except ValueError:
        return {}


def words(text):
    return [w.strip() for w in text.split(",") if w.strip()]


def floats(text):
    out = []
    for w in words(text.replace(";", ",")):
        try:
            out.append(float(w))
        except ValueError:
            pass
    return out


def unextra(o, key):
    x = extra(o)
    if key in x:
        del x[key]
        o.ddm.extra = json.dumps(x) if x else ""


# ---------------------------------------------------------------- places
def claim(scene):
    """Empties named like the game's places get their job."""
    for o in scene.objects:
        if o.type != "EMPTY" or o.ddm.role not in ("NONE", "OTHER"):
            continue
        role = next((r for p, r in PLACE_ROLES if o.name.startswith(p)), None)
        if role:
            o.ddm.role = role
            o.empty_display_type, o.empty_display_size = rig.LOOK[role]
            o.show_in_front = True
    ends = [o for o in scene.objects if o.ddm.role == "TRACK"]
    if ends:
        mid = sum(o.matrix_world.translation.x for o in ends) / len(ends)
        for o in ends:
            o.ddm.track_end = "front" if "Front" in o.name or ("Rear" not in o.name and o.matrix_world.translation.x > mid) else "rear"


def track_places(v):
    """{"front": [left, right], "rear": [...]} of the TRACK places."""
    return {e: sorted([o for o in v.role("TRACK") if o.ddm.track_end == e], key=lambda o: -o.matrix_world.translation.y) for e in ("front", "rear")}


def measure_tracks(v):
    """(half the distance between the tracks, half the length between the end wheels) from the places, or None."""
    t = track_places(v)
    if not t["front"] or not t["rear"]:
        return None
    every = t["front"] + t["rear"]
    yc = sum(abs(o.matrix_world.translation.y) for o in every) / len(every)
    f, r = (sum(o.matrix_world.translation.x for o in t[e]) / len(t[e]) for e in ("front", "rear"))
    return round(yc, 3), round(abs(f - r) / 2, 3)


def follow_tracks(scene):
    """A track place was moved: the numbers that say where the tracks are move with it."""
    s = scene.ddm
    if s.kind != "tracked":
        return
    m = measure_tracks(Vehicle(scene))
    if m is None or (abs(m[0] - s.trk_at[0]) < .002 and abs(m[1] - s.trk_at[1]) < .002):
        return
    s.trk_yc, s.trk_xe = m
    s.trk_at = m


def kind_changed(scene):
    """A new kind gets its usual shelf, and a tracked machine numbers to start from."""
    s = scene.ddm
    if s.shelf in rules.SHELF_OF.values():
        s.shelf = rules.SHELF_OF[s.kind]
    if s.kind == "attachment" and s.step in ("ENGINE", "KEYS"):
        s.step = "WHEELS"
    if s.kind == "tracked" and not s.trk_width and not a_dict(source(s).get("tracks")):
        for k, x in TRACK_START.items():
            setattr(s, k, x)


# ---------------------------------------------------------------- reading
def take(scene, q, man=None):
    """What a spec sheet says about these things goes into the settings, onto the places that are in the scene."""
    s = scene.ddm
    claim(scene)
    v = Vehicle(scene)
    named = {}
    for o in scene.objects:
        named.setdefault(v.tag(o), o)

    ramps = a_list(a_dict(q.get("ramps")).get("pins"))
    for n, p in a_dict(q.get("pins")).items():
        h = named.get(n)
        if h is None or h.ddm.role != "HINGE" or not isinstance(p, dict):
            continue
        d = h.ddm
        d.all_round = "limits_deg" not in p
        m = p.get("motor")
        if isinstance(m, dict) and n not in ramps:             # a hand lever that moves along with the ramps is one too
            d.motor, d.motor_lever = True, str(m.get("lever") or "")[:24]
            for k, prop in MOTOR:
                setattr(d, prop, m.get(k) if number(m.get(k)) else 0)
            unextra(h, "motor")

    for w in a_list(q.get("wheels")):
        o = named.get(a_dict(w).get("mesh"))
        if o is None:
            continue
        o.ddm.duals = bool(w.get("duals"))
        if isinstance(w.get("axle"), str) and w["axle"] not in ("front", "rear"):
            o.ddm.axle_name = w["axle"][:24]
            unextra(o, "axle")

    for l in a_list(q.get("lamps")):
        o = named.get(a_dict(l).get("node"))
        if o is not None and o.ddm.role == "LAMP" and isinstance(l.get("group"), str):
            o.ddm.group = l["group"][:24]

    h = a_dict(q.get("hitch"))
    o = named.get(h.get("node"))
    if o is not None and o.ddm.role == "HITCH" and h.get("type") == "kingpin":
        o.ddm.hitch = "kingpin"

    fw = a_dict(q.get("fifth_wheel"))
    o = named.get(fw.get("node"))
    if o is not None and o.ddm.role == "FIFTH":
        if number(fw.get("pitch_deg")):
            o.ddm.fifth_pitch = fw["pitch_deg"]
        if number(fw.get("roll_deg")):
            o.ddm.fifth_roll = fw["roll_deg"]

    for st in a_list(q.get("stations")):
        o = named.get(a_dict(st).get("node"))
        if o is not None and o.ddm.role == "STATION":
            o.ddm.radius_m = st.get("radius_m") if number(st.get("radius_m")) else 0
            o.ddm.station_label = str(st.get("label") or "")[:32]
            o.ddm.station_rows = ", ".join(x for x in a_list(st.get("rows")) if isinstance(x, str))

    s.actions.clear()
    for name, a in a_dict(q.get("actions")).items():
        if not isinstance(a, dict):
            continue
        d = s.actions.add()
        d.raw = json.dumps(a)
        d.name, d.label, d.group = str(name)[:24], str(a.get("label") or "")[:32], str(a.get("group") or "")[:24]
        if a.get("type") in rules.ACTION_FIELDS:
            d.type = a["type"]
        for k in rules.ACTION_FIELDS[d.type]:
            if number(a.get(k)):
                setattr(d, k, a[k])
        sp = named.get(a.get("spray"))
        if sp is not None:
            d.spray = sp
        for t in a_list(a.get("steps")):
            if isinstance(t, dict):
                e = d.steps.add()
                e.raw, e.lever = json.dumps(t), str(t.get("lever") or "")[:24]
                e.to = "-" if t.get("to") == "-" else "+"
                if number(t.get("seconds")):
                    e.seconds = t["seconds"]

    if isinstance(q.get("controls"), str):
        s.controls = q["controls"][:24]
    if "shelf" in q:
        s.shelf = q["shelf"] if q["shelf"] in [k for k, _ in rules.SHELVES] else "OWN"
    elif man is not None:
        s.shelf = "OWN"

    if isinstance(q.get("fits"), str):
        s.fits = q["fits"][:40]
    need = next((n for n in a_list(a_dict(man).get("needs")) if isinstance(n, dict) and n.get("id") == q.get("fits")), None)
    if need and isinstance(need.get("version"), int):
        s.fits_version = need["version"]
    take_tool(s, a_dict(q.get("tool")))
    if q.get("kind") == "tracked":
        take_tracks(s, q)
        belt.take(scene, q, named)
        m = measure_tracks(v)
        if m:
            s.trk_at = m
    s.kit = KIT


def take_tool(s, t):
    s.tool_kind = t["kind"] if t.get("kind") in rules.TOOLS else "NONE"
    for k, prop in TOOL_NUMBERS:
        setattr(s, prop, t[k] if number(t.get(k)) else 0)
    s.tool_teeth = t["teeth"] if isinstance(t.get("teeth"), int) else -1
    s.tool_cavity.clear()
    for pt in a_list(t.get("cavity_xz")):
        if isinstance(pt, list) and len(pt) == 2 and all(number(x) for x in pt):
            e = s.tool_cavity.add()
            e.x, e.z = pt
    tip = t.get("tooth_tip_xz")
    s.tool_has_tip = isinstance(tip, list) and len(tip) == 2 and all(number(x) for x in tip)
    if s.tool_has_tip:
        s.tool_tip_x, s.tool_tip_z = tip


def track_blocks(q):
    """The three places of a sheet that say something about the tracks."""
    M = a_dict(q.get("machine"))
    return a_dict(q.get("tracks")), a_dict(M.get("tracks")), a_dict(M.get("engine"))


def speeds(top, eng):
    x = eng.get("travel_kmh") or top.get("speeds_kmh")
    return [v for v in a_list(x) if number(v)]


def take_tracks(s, q):
    top, mt, eng = track_blocks(q)
    for k, prop in SHAPE:
        x = top.get(k, mt.get(k))
        setattr(s, prop, x if number(x) else 0)
    s.trk_rollers = ", ".join("%g" % num(x) for x in a_list(top.get("roller_x", mt.get("roller_x"))) if number(x))
    belly = a_list(mt.get("belly"))
    for i, prop in enumerate(BELLY):
        setattr(s, prop, belly[i] if len(belly) == 3 and number(belly[i]) else 0)
    power = eng.get("power_w", eng.get("power"))
    s.trk_power = power if number(power) else 0
    s.trk_rpm, s.trk_idle = (eng[k] if number(eng.get(k)) else 0 for k in ("governed_rpm", "idle_rpm"))
    sp = speeds(top, eng)
    s.trk_kmh_low, s.trk_kmh_high = (sp + [0, 0])[0], (sp + [0, 0])[1]
    for prop, ek, tk in (("trk_pull_kn", "tractive_kn", "tractive_n"), ("trk_travel_kw", "travel_kw", "power_w")):
        x = eng[ek] if number(eng.get(ek)) else top[tk] / 1000 if number(top.get(tk)) else 0
        setattr(s, prop, x)


# ---------------------------------------------------------------- writing
def write_tracks(v, src):
    """(the sheet's "tracks" without its places, machine.tracks, machine.engine). A number nobody changed stays as each block had it; a changed one goes into both, so they stay in step."""
    s = v.s
    top_old, mt_old, eng_old = track_blocks(src)
    top, mt, eng = dict(top_old), dict(mt_old), dict(eng_old)

    def put(value, places):
        """places: (new block, old block, key, factor). The first that had the key says what was there."""
        first = next(((o[k] / f) for _, o, k, f in places if number(o.get(k))), None)
        if first is not None and same(value, first) or first is None and not value:
            return
        for d, _, k, f in places:
            if value:
                d[k] = num(value * f)
            else:
                d.pop(k, None)

    for k, prop in SHAPE:
        put(getattr(s, prop), ((top, top_old, k, 1), (mt, mt_old, k, 1)))
    xs, old = floats(s.trk_rollers), top_old.get("roller_x", mt_old.get("roller_x"))
    if not (isinstance(old, list) and len(old) == len(xs) and all(number(b) and abs(a - b) < 1e-5 for a, b in zip(xs, old))) and (xs or old):
        top["roller_x"], mt["roller_x"] = [num(x) for x in xs], [num(x) for x in xs]
    belly, was = [getattr(s, p) for p in BELLY], a_list(mt_old.get("belly"))
    if len(was) == 3:
        mt["belly"] = [kept(a, b) for a, b in zip(belly, was)]
    elif any(belly):
        mt["belly"] = [num(a) for a in belly]
    # the drive goes by "power", the game's shop by "power_w" (without it, it takes 55 kW): a new machine says both, an opened one what it said
    put(s.trk_power, [(eng, eng_old, k, 1) for k in ("power", "power_w") if k in eng_old or not {"power", "power_w"} & set(eng_old)])
    put(s.trk_rpm, ((eng, eng_old, "governed_rpm", 1),))
    put(s.trk_idle, ((eng, eng_old, "idle_rpm", 1),))
    sp, was = [x for x in (s.trk_kmh_low, s.trk_kmh_high) if x], speeds(top_old, eng_old)
    if not (len(sp) == len(was[:2]) and all(same(a, b) for a, b in zip(sp, was))) and (sp or was):
        eng["travel_kmh"], top["speeds_kmh"] = [num(x) for x in sp], [num(x) for x in sp]
    put(s.trk_pull_kn, ((eng, eng_old, "tractive_kn", 1), (top, top_old, "tractive_n", 1000)))
    put(s.trk_travel_kw, ((eng, eng_old, "travel_kw", 1), (top, top_old, "power_w", 1000)))
    return top, mt, eng


def in_order(names, old):
    """The old order when the same places are still there."""
    old = a_list(old)
    return list(old) if sorted(map(str, old)) == sorted(names) else names


def coupler_names(old, places):
    """The places the coupler is: the ones the opened mod named, else all of them (a machine may carry others for other couplers)."""
    was = a_list(old.get("pins")) or ([old["plate"]] if old.get("plate") else [])
    return was if was and all(n in places for n in was) else places


def write_tool(v, src, spot):
    s = v.s
    old = a_dict(src.get("tool"))
    t = dict(old)
    if s.tool_kind != "NONE":
        t["kind"] = s.tool_kind
    for k, prop in TOOL_NUMBERS:
        x = getattr(s, prop)
        if x or k in old:
            t[k] = kept(x, old.get(k))
    if s.tool_teeth >= 0:
        t["teeth"] = s.tool_teeth
    else:
        t.pop("teeth", None)
    was = a_list(old.get("cavity_xz"))
    if s.tool_cavity:
        t["cavity_xz"] = [[kept(p.x, was[i][0]), kept(p.z, was[i][1])] if i < len(was) and len(a_list(was[i])) == 2 else [num(p.x), num(p.z)] for i, p in enumerate(s.tool_cavity)]
    else:
        t.pop("cavity_xz", None)
    if s.tool_has_tip:
        tip = a_list(old.get("tooth_tip_xz"))
        tip = tip if len(tip) == 2 else [None, None]
        t["tooth_tip_xz"] = [kept(s.tool_tip_x, tip[0]), kept(s.tool_tip_z, tip[1])]
    else:
        t.pop("tooth_tip_xz", None)
    edges = sorted(v.role("EDGE"), key=lambda o: -o.matrix_world.translation.y)
    named = {o: spot(o, "EDGE_") for o in edges}
    line = [named[o] for o in edges if not named[o].startswith("EDGE_Tip")]
    if line:
        t["edge"] = in_order(line, old.get("edge"))
    else:
        t.pop("edge", None)
    return t


def write_action(d, spot):
    try:
        old = a_dict(json.loads(d.raw)) if d.raw else {}
    except ValueError:
        old = {}
    a = dict(old)
    mine = rules.ACTION_FIELDS[d.type]
    if old.get("type") not in (None, d.type):                 # another kind of action now: the other kind's fields go
        for k in ("group", "steps", "spray") + sum(rules.ACTION_FIELDS.values(), ()):
            a.pop(k, None)
    a["type"] = d.type
    if d.label.strip():
        a["label"] = d.label.strip()
    else:
        a.pop("label", None)
    for k in mine:
        x = getattr(d, k)
        if x:
            a[k] = kept(x, old.get(k))
        elif old.get(k) != 0:
            a.pop(k, None)
    if d.type == "lights":
        a["group"] = d.group.strip()
    elif d.type == "sequence":
        steps = []
        for e in d.steps:
            was = a_dict(json.loads(e.raw)) if e.raw else {}
            t = dict(was, lever=e.lever.strip(), to=e.to)
            if e.seconds:
                t["seconds"] = kept(e.seconds, was.get("seconds"))
            else:
                t.pop("seconds", None)
            steps.append(t)
        a["steps"] = steps
    elif d.type == "water":
        sp = d.spray if d.spray is not None and d.spray.ddm.role == "SPRAY" else None
        if sp is not None:
            a["spray"] = spot(sp, "SPRAY_")
        elif "spray" in old:
            a.pop("spray", None)
    return a


def write(sheet, src, v, spot):
    """Puts the sheet's blocks of the newer machines together. spot(object, prefix) places a node in the model and says its name."""
    s, kind = v.s, v.s.kind
    old = a_dict(src.get("coupler"))
    ps = [spot(o, "COUPLER_") for o in sorted(v.role("COUPLER"), key=lambda o: -o.matrix_world.translation.y)]
    if ps:
        c = {k: x for k, x in old.items() if k not in ("pins", "plate")}
        named = coupler_names(old, ps)
        if len(named) == 1:
            c["plate"] = named[0]
        else:
            c["pins"] = in_order(named, old.get("pins"))
        sheet["coupler"] = c

    old = a_dict(src.get("fifth_wheel"))
    o = v.one("FIFTH")
    if o is not None and kind != "attachment":
        f = dict(old, node=spot(o, "FIFTH_"))
        for k, x, usual in (("pitch_deg", o.ddm.fifth_pitch, 15), ("roll_deg", o.ddm.fifth_roll, 3)):
            if k in old or abs(x - usual) > 1e-4:
                f[k] = kept(x, old.get(k))
        sheet["fifth_wheel"] = f

    was = {a_dict(t).get("node"): a_dict(t) for t in a_list(src.get("stations"))}
    order = list(was)
    stations = []
    for o in v.role("STATION"):
        n = spot(o, "STN_")
        d, t = o.ddm, dict(was.get(n, {}), node=n)
        if d.radius_m:
            t["radius_m"] = kept(d.radius_m, t.get("radius_m"))
        elif t.get("radius_m") != 0:
            t.pop("radius_m", None)
        if d.station_label.strip():
            t["label"] = d.station_label.strip()
        else:
            t.pop("label", None)
        if words(d.station_rows):
            t["rows"] = words(d.station_rows)
        elif t.get("rows") != []:
            t.pop("rows", None)
        stations.append(t)
    if stations or src.get("stations") == []:
        sheet["stations"] = sorted(stations, key=lambda t: order.index(t["node"]) if t["node"] in order else len(order))

    for o in v.role("SPRAY"):
        spot(o, "SPRAY_")
    if s.actions or src.get("actions") == {}:
        sheet["actions"] = {d.name.strip(): write_action(d, spot) for d in s.actions if d.name.strip()}

    if kind == "attachment":
        if s.fits.strip():
            sheet["fits"] = s.fits.strip()
        t = write_tool(v, src, spot)
        if t:
            sheet["tool"] = t
    else:                                                    # kept as they are, the game ignores them
        for k in ("fits", "tool"):
            if k in src:
                sheet[k] = src[k]

    for o in v.role("EDGE") if kind != "attachment" else ():
        spot(o, "EDGE_")
    ends = {e: [spot(o, "TRACK_") for o in obs] for e, obs in track_places(v).items()}
    if kind == "tracked":
        for e, names in ends.items():
            sheet["tracks"].pop(e, None)
            if names:
                sheet["tracks"][e] = in_order(names, a_dict(src.get("tracks")).get(e))
        belt.write(v, sheet["tracks"], a_dict(src.get("tracks")), in_order)


def manifest(man, s, old):
    """What the mod is, and what an attachment needs."""
    if s.kind != "attachment":
        return
    man["types"] = ["attachment"]
    fits = s.fits.strip()
    needs, found = [], False
    for n in a_list(old.get("needs")):
        if fits and (n == fits or isinstance(n, dict) and n.get("id") == fits):
            found = True
            if isinstance(n, dict) and n.get("version") != s.fits_version:
                n = dict(n, version=s.fits_version)
        needs.append(n)
    if fits and not found:
        needs.append({"id": fits, "version": s.fits_version})
    man["needs"] = needs


# ---------------------------------------------------------------- files from before
def migrate(scene):
    """A .blend saved by an earlier version: what its sheet says about these things goes into the new settings."""
    s = scene.ddm
    if s.kit >= KIT or s.mod != "VEHICLE" or not s.active:
        return
    q = source(s)
    if not q.get("bodies"):                                  # not an opened sheet (pictures alone are kept there too)
        return
    try:
        man = json.loads(s.manifest) if s.manifest else None
    except ValueError:
        man = None
    shelf = s.shelf
    take(scene, q, man)
    if q.get("shelf") in ("truck", "pickup", "rigid", "tractor", "semi", "adt", "loader", "trailer") or shelf != "truck":
        s.shelf = shelf                                      # it could be chosen before: what was chosen stays
    r = a_dict(q.get("machine")).get("reverse")
    if number(r) and r < 0 and s.gear_reverse <= .0501:       # the minus sign used to be lost
        s.gear_reverse = -r


@persistent
def _load_post(*a):
    for sc in bpy.data.scenes:
        if hasattr(sc, "ddm"):
            migrate(sc)


def register():
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)


def unregister():
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
