# SPDX-License-Identifier: GPL-3.0-or-later
"""The pages of the newer machines: keys and functions, work stations, tracks, the tool of an attachment, the coupler and the bucket edges."""
import json
import math
import re

import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty, StringProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import keys, kit9, moving, ops, rig, rules, view
from .model import GEOMETRY, Vehicle, extra, owner

CONTROL_NAMES = {"pickup": "Pickup truck", "loader": "Wheel loader", "semi": "Semi tractor", "truck": "Truck", "excavator": "Excavator", "miniexcavator": "Mini excavator", "crane": "Crane",
                 "ctl": "Compact track loader"}
CONTROL_HINTS = {"pickup": "Drives and works like the game's pickup.", "loader": "The loader's controls. Quick coupler keys work.", "semi": "Drives as the game's semi tractor.",
                 "truck": "The controls of the game's trucks.", "excavator": "The excavator's controls: arm on the sticks, tracks on the pedals. No quick coupler keys.",
                 "miniexcavator": "The mini excavator's controls: arm on the sticks, tracks on the pedals. No quick coupler keys.", "crane": "The crane's controls.",
                 "ctl": "The compact track loader's controls."}
ORDER = ("swing", "boom", "stick", "bucket", "tip", "aux", "aux2")
waiting = ""                                                 # shown in the menu while a key press is awaited


def usual_controls(s):
    return s.controls or ("excavator" if s.kind == "tracked" else "pickup")


def controls_warnings(s, v, found):
    """Plain advice about the choice of controls, as (level, text)."""
    if s.kind not in ("wheeled", "tracked"):
        return []
    c, out = usual_controls(s), []
    groups = {keys.GROUP.get(n) for n in found}
    if s.kind == "tracked" and {"swing", "stick"} <= groups and c not in rules.EXCAVATOR_CONTROLS:
        out.append(("WARN", "This looks like an excavator (it has swing and stick). Choose Excavator controls, or the game keeps it in work mode."))
    if v.role("COUPLER") and s.kind == "tracked" and c in rules.EXCAVATOR_CONTROLS:
        out.append(("TIP", "Excavator controls have no quick coupler keys: the tool it comes with stays on. To change tools, choose Wheel loader or Pickup truck."))
    return out


def lever_order(found):
    rank = {g: i for i, g in enumerate(ORDER)}
    return sorted(found, key=lambda n: (rank.get(keys.GROUP.get(n), len(ORDER)), n))


def entry(s, name):
    return next((d for d in s.levers if d.name.strip().lower() == name.lower()), None)


def add_entry(s, name):
    d = entry(s, name)
    if d is None:
        d = s.levers.add()
        d.name = name
    return d


def tidy_entry(s, name):
    """A "levers" entry that says nothing any more goes."""
    for i, d in enumerate(s.levers):
        if d.name.strip().lower() == name.lower() and not (d.plus or d.minus or d.pad != "DEFAULT" or d.mode != "DEFAULT" or d.label or d.invert or leftover(d)):
            s.levers.remove(i)
            return


def leftover(d):
    try:
        return {k: x for k, x in json.loads(d.raw or "{}").items() if k not in ("keys", "pad", "invert", "mode", "label")}
    except ValueError:
        return {}


def key_problem(scene, name, plus, minus):
    """Why these two keys can't be given to a lever, "" if they can."""
    bad = keys.refused(plus) or keys.refused(minus)
    if bad:
        return bad + "."
    if plus == minus:
        return "Plus and minus need two different keys."
    for d in scene.ddm.levers:
        n = d.name.strip()
        if n.lower() != name.lower():
            k = next((k for k in (plus, minus) if k in (d.plus.strip(), d.minus.strip())), None)
            if k:
                return "The lever \"%s\" has %s already. No key can do two things." % (n, keys.shown(k))
    return ""


# ---------------------------------------------------------------- renaming a lever everywhere
LIST = ("tip", "boom", "bucket", "steer", "aux1", "aux2")


def clean_name(text):
    return re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")[:24]


def rename(scene, old, new):
    """Every cylinder, motor, action step, station row and "levers" entry that used a lever now uses another name. Returns how many places."""
    s, v, n = scene.ddm, Vehicle(scene), 0
    for a in v.role("RAM_A"):
        if keys.ram_lever(a) != old:
            continue
        x = extra(a)
        if x.pop("lever", None) is not None:
            a.ddm.extra = json.dumps(x) if x else ""
        if new in LIST:
            a.ddm.lever = new
            a.ddm.lever_own = ""
        else:
            a.ddm.lever_own = new
        n += 1
    for h in v.role("HINGE"):
        if keys.motor_lever(h) != old:
            continue
        if h.ddm.motor:
            h.ddm.motor_lever = new
        else:
            x = extra(h)
            x["motor"]["lever"] = new
            h.ddm.extra = json.dumps(x)
        n += 1
    for d in s.actions:
        for t in d.steps:
            if t.lever.strip() == old:
                t.lever = new
                n += 1
    for o in v.role("STATION"):
        w = kit9.words(o.ddm.station_rows)
        if old in w:
            o.ddm.station_rows = ", ".join(dict.fromkeys(new if x == old else x for x in w))
            n += 1
    d = entry(s, old)
    if d is not None:
        if entry(s, new) is None:
            d.name = new
        else:
            s.levers.remove(next(i for i, q in enumerate(s.levers) if q.name.strip().lower() == old.lower()))
        n += 1
    if s.lever_open == old:
        s.lever_open = new
    return n


# ---------------------------------------------------------------- the keys page
def keys_page(l, context):
    from . import ui
    s, sc = context.scene.ddm, context.scene
    v = Vehicle(sc)
    found, said = keys.for_scene(sc, v)
    if rules.has_engine(s.kind):
        c = l.column(align=True)
        c.menu("DDM_MT_controls", text="Controls like: %s" % CONTROL_NAMES.get(usual_controls(s), usual_controls(s)))
        ui.wrap(c, CONTROL_HINTS.get(usual_controls(s), ""), context, "INFO", 8)
        for level, t in controls_warnings(s, v, found):
            ui.wrap(c, t, context, "ERROR" if level == "WARN" else "INFO", 8)
    elif s.kind == "trailer":
        ui.wrap(l, "A trailer has no driver. From the towing machine Page Up / Page Down tips its bed; everything else is worked from the work panel (;) or from a work station on foot.", context, "INFO", 8)
    head = ui.fold(l, "ddm_key_levers", "Levers (%d)" % len(found))
    if head:
        if not found:
            ui.wrap(head, "No levers yet. A cylinder, a motor on a hinge or a ramp makes one (%s)." % view.at(sc, "MOVE"), context, "INFO", 8)
        for n in lever_order(found):
            lever_row(head, context, v, found, said, n)
        for t in problems(found, said):
            ui.wrap(head, t, context, "ERROR", 8)
    t = ui.fold(l, "ddm_key_own", "The machine's own keys", True)
    if t:
        ui.wrap(t, rules.MACHINE_KEYS, context, "NONE", 8)
        if keys.excavator(s.kind, s.controls):
            ui.wrap(t, "On excavator controls: A / D swing, W / S stick, K / I boom, J / L bucket, Q / Z and E / C tracks, T travel speed, Space park brake, camera on the D-pad.", context, "NONE", 8)
    functions_box(l, context, v, found)
    stations_box(l, context, v, found)


def problems(found, said):
    """A line for every clash and every lever without keys."""
    out = []
    for n in lever_order(found):
        e = said[n]
        name = keys.plain(found, n)
        if e["clash"]:
            out.append("%s and %s were given the same key. Change one of them." % (name, keys.plain(found, e["clash"])))
        elif e["lost"] and e["where"] == "spare":
            out.append("%s is on spare keys (%s): %s has its usual ones." % (name, keys.text(e), keys.plain(found, e["lost"])))
        elif e["where"] == "none":
            out.append("%s has no key. Give it keys with \"Press new keys\", or use a lever name the game knows." % name)
    return out


def lever_row(l, context, v, found, said, n):
    from . import ui
    s, e = context.scene.ddm, said[n]
    open_ = s.lever_open == n
    b = l.box()
    r = b.column(align=True)
    r.alert = e["where"] == "none" or bool(e["clash"])
    r.operator("ddm.lever_open", text="%s: %s" % (keys.plain(found, n), keys.text(e)), icon="TRIA_DOWN" if open_ else "TRIA_RIGHT", depress=open_).name = n
    bits = [keys.pad_text(e["pad"])] if e["where"] not in ("use", "panel") else []
    if e["where"] not in ("use", "none"):
        bits.append("one press" if e["mode"] == "press" else "hold")
    if e["work"]:
        bits.append("work mode only")
    if bits:
        ui.wrap(b, ", ".join(bits), context, "NONE", 8)
    if not open_:
        return
    d = entry(s, n)
    c = b.column(align=True)
    if waiting:                                              # right here, where the eyes are after pressing the button
        ui.wrap(c, waiting, context, "REC", 8)
    c.label(text="Lever name: %s" % n)
    c.operator("ddm.lever_rename", text="Rename the lever", icon="GREASEPENCIL").name = n
    if e["where"] == "use":
        ui.wrap(c, "Ramps have no key: the player presses Use on foot behind them.", context, "INFO", 8)
        return
    if s.kind == "trailer":
        ui.wrap(c, "Its keys are fixed. Only its name and one press can be changed.", context, "INFO", 8)
    else:
        c.operator("ddm.key_capture", text="Press new keys", icon="REC").name = n
        c.operator("ddm.lever_swap", text="Swap plus and minus", icon="ARROW_LEFTRIGHT").name = n
    if d is None:
        c.operator("ddm.lever_entry", text="Controller, one press, name ...", icon="ADD").name = n
        return
    q = b.column(align=True)
    if s.kind != "trailer":
        r = q.row(align=True)
        r.prop(d, "plus", text="+")
        r.prop(d, "minus", text="-")
        q.prop(d, "pad")
        if d.pad == "PAIR":
            r = q.row(align=True)
            r.prop(d, "pad_a", text="+")
            r.prop(d, "pad_b", text="-")
        elif d.pad in rules.LEVER_STICKS:
            q.prop(d, "invert")
    q.prop(d, "mode")
    q.prop(d, "label")
    b.operator("ddm.lever_default", text="Back to the game's keys", icon="LOOP_BACK").name = n


# ---------------------------------------------------------------- functions
def groups_of(v):
    return sorted({o.ddm.group.strip() for o in v.role("LAMP") if o.ddm.group.strip()})


def functions_box(l, context, v, found):
    from . import ui
    s = context.scene.ddm
    f = ui.fold(l, "ddm_functions", "Functions (%d)" % len(s.actions))
    if not f:
        return
    ui.wrap(f, "Things the machine does besides moving: lights, a sequence of moves, tanks, service. The player works them on the work panel.", context, "INFO", 8)
    for i, d in enumerate(s.actions):
        b = f.box()
        c = ui.fold(b, "ddm_act_%d" % i, "%s: %s" % (dict((a, t) for a, t, _ in rules.ACTIONS)[d.type], d.label or d.name), i > 0)
        if not c:
            continue
        q = c.column(align=True)
        q.prop(d, "label")
        q.prop(d, "name", text="Id")
        if d.type == "lights":
            q.prop(d, "group")
            g = c.grid_flow(columns=3, even_columns=True, align=True)
            for k in groups_of(v):
                o = g.operator("ddm.group_set", text=k, depress=k == d.group.strip())
                o.index, o.group = i, k
            c.operator("ddm.group_lamps", text="Put the selected lamps in this group", icon="LIGHT_SPOT").index = i
        elif d.type == "sequence":
            sequence_rows(c, context, v, found, i, d)
        else:
            q = c.column(align=True)
            for k in rules.ACTION_FIELDS[d.type]:
                q.prop(d, k)
            ui.wrap(c, "0: the game's usual value.", context, "NONE", 8)
            if d.type == "water":
                c.prop(d, "spray")
                c.operator("ddm.spray_add", text="Place the spray bar", icon="EMPTY_AXIS").index = i
        c.operator("ddm.action_remove", text="Remove this function", icon="X").index = i
    g = f.grid_flow(columns=2, even_columns=True, align=True)
    for k, t, _ in rules.ACTIONS:
        g.operator("ddm.action_add", text="+ " + t).type = k


def sequence_rows(c, context, v, found, i, d):
    from . import ui
    c.label(text="Steps, one after another:")
    for j, t in enumerate(d.steps):
        b = c.box()
        r = b.row(align=True)
        o = r.operator("ddm.step_lever", text="%d  %s" % (j + 1, keys.plain(found, t.lever) if t.lever in found else t.lever or "Choose a lever"), icon="DOWNARROW_HLT")
        o.index, o.step = i, j
        for dirn, ic in ((-1, "TRIA_UP"), (1, "TRIA_DOWN")):
            o = r.operator("ddm.step_move", text="", icon=ic)
            o.index, o.step, o.way = i, j, dirn
        o = r.operator("ddm.step_remove", text="", icon="X")
        o.index, o.step = i, j
        r = b.row(align=True)
        r.prop(t, "to", expand=True)
        r.prop(t, "seconds")
        if t.lever and t.lever not in found:
            ui.wrap(b, "No lever is called \"%s\"." % t.lever, context, "ERROR", 8)
    c.operator("ddm.step_add", text="Add a step", icon="ADD").index = i


def stations_box(l, context, v, found):
    from . import ui
    s = context.scene.ddm
    st = v.role("STATION")
    f = ui.fold(l, "ddm_stations", "Work stations (%d)" % len(st), True)
    if not f:
        return
    ui.wrap(f, "A place on foot where Use opens the work panel. From the seat the panel is on ; as well.", context, "INFO", 8)
    names = [*found, *(d.name for d in s.actions)]
    said = {d.name: d.label or d.name for d in s.actions}
    for i, o in enumerate(st):
        b = f.box()
        c = ui.fold(b, "ddm_st_%d" % i, o.ddm.station_label or o.name, i > 0)
        if not c:
            continue
        q = c.column(align=True)
        q.operator("ddm.goto", text="Select it, then move it with G", icon="RESTRICT_SELECT_OFF").target = o.name
        q.prop(o.ddm, "station_label")
        q.prop(o.ddm, "radius_m")
        c.label(text="Shows (none ticked: all of them):")
        have = kit9.words(o.ddm.station_rows)
        g = c.grid_flow(columns=2, even_columns=True, align=True)
        for n in names:
            p = g.operator("ddm.station_row", text=keys.plain(found, n) if n in found else said.get(n, n), icon="CHECKBOX_HLT" if n in have else "CHECKBOX_DEHLT", depress=n in have)
            p.name, p.row = o.name, n
        c.operator("ddm.station_remove", text="Remove this station", icon="X").name = o.name
    f.operator("ddm.station_add", text="Add a work station", icon="ADD")


# ---------------------------------------------------------------- coupler, edges, spray and stations
def bounds(v):
    """(low, high) of the whole machine."""
    P = [rig.box_of(o) for o in v.parts()] or [rig.box_of(v.frame)]
    return Vector((min(a[0] for a, _ in P), min(a[1] for a, _ in P), min(a[2] for a, _ in P))), Vector((max(b[0] for _, b in P), max(b[1] for _, b in P), max(b[2] for _, b in P)))


def front_part(v):
    """The part that reaches furthest forward: where a coupler or a bucket edge sits."""
    return max([o for o in v.parts() if v.physics(o)], key=lambda o: rig.box_of(o)[1].x)


def drop(v, role):
    for o in list(v.role(role)):
        bpy.data.objects.remove(o)


def coupler(scene, kind):
    """Sets the coupler: two pins, a quick plate, or none. The attachment has the other side of it, at its back."""
    v = Vehicle(scene)
    drop(v, "COUPLER")
    scene.ddm.coupler_kind = kind
    if kind == "NONE" or v.frame is None:
        return []
    v = Vehicle(scene)
    if scene.ddm.kind == "attachment":
        part = v.frame
        lo, hi = rig.box_of(part)
        x, z = lo.x + .02, (lo.z + hi.z) / 2
    else:
        part = front_part(v)
        lo, hi = rig.box_of(part)
        x, z = hi.x + .02, lo.z + (hi.z - lo.z) * .3
    if kind == "PINS":
        out = [rig.handle(scene, "COUPLER", "COUPLER_PinTop", (x, 0, z + .15), part), rig.handle(scene, "COUPLER", "COUPLER_PinBottom", (x, 0, z - .15), part)]
    else:
        out = [rig.handle(scene, "COUPLER", "COUPLER_Plate", (x, 0, z), part)]
    bpy.context.view_layer.update()
    return out


def edges(scene):
    """The two ends of the digging edge, at the front bottom."""
    v = Vehicle(scene)
    part = v.frame if scene.ddm.kind == "attachment" else front_part(v)
    lo, hi = rig.box_of(part)
    drop(v, "EDGE")
    out = [rig.handle(scene, "EDGE", "EDGE_" + n, (hi.x, y, lo.z + .01), part) for n, y in (("L", hi.y), ("R", lo.y))]
    bpy.context.view_layer.update()
    return out


def track_meshes(v):
    return [o for o in v.scene.objects if o.type == "MESH" and o.ddm.role in ("NONE", "OTHER", "FRAME") and not o.get("ddm_beam") and not o.hide_render and re.search(r"(?i)track|belt|crawler", o.name) and not o.name.startswith("TRACK_")]


def measure_tracks(scene):
    """Puts the four TRACK_ places and the undercarriage numbers from the track parts, else from the frame's size.
    Returns "parts" or "frame" (what it went by)."""
    from . import belt
    s, v = scene.ddm, Vehicle(scene)
    bpy.context.view_layer.update()
    M = track_meshes(v)
    P = [rig.box_of(o) for o in M]
    by = "parts"
    if P:
        lo = Vector((min(a.x for a, _ in P), min(a.y for a, _ in P), min(a.z for a, _ in P)))
        hi = Vector((max(b.x for _, b in P), max(b.y for _, b in P), max(b.z for _, b in P)))
        one = [q for q in P if (q[0].y + q[1].y) > 0] or P
        width = max(b.y for _, b in one) - min(a.y for a, _ in one)
    else:
        by = "frame"
        lo, hi = rig.box_of(v.frame)
        lo, hi = lo.copy(), hi.copy()
        width = (hi.y - lo.y) * .18
        lo.z, hi.z = 0.0, max(.4, (hi.z - lo.z) * .25)
    ends = [belt.axle(o) for o in v.role("TRACKWHEEL") if o.ddm.track_job != "ROLLER"]
    link = v.one("TRACKLINK")
    if link is not None and len(ends) > 1:                   # a moving track: its end wheels and the link say it all
        by, a, b = "parts", *belt.box_of(v, link)
        r, width = max(c.z for c in ends), b.y - a.y
        y = max(abs(c.y) for c in ends) + width / 2
        lo, hi = Vector((min(c.x for c in ends) - r, -y, 0)), Vector((max(c.x for c in ends) + r, y, 2 * r))
    re_ = max(.08, min(.8, (hi.z - max(0.0, lo.z)) / 2))
    s.trk_width = round(max(rules.TRACK_WIDTH[0], min(rules.TRACK_WIDTH[1], width)), 3)
    s.trk_re = round(re_, 3)
    yc = round((hi.y - lo.y) / 2 - s.trk_width / 2, 3)
    xe = round(max(.2, (hi.x - lo.x) / 2 - re_), 3)
    mid = (hi.x + lo.x) / 2
    drop(v, "TRACK")
    for end, x in (("Front", mid + xe), ("Rear", mid - xe)):
        for side, y in (("L", yc), ("R", -yc)):
            o = rig.handle(scene, "TRACK", "TRACK_%s%s" % (end, side), (x, y, re_), v.frame)
            o.ddm.track_end = end.lower()
    s.trk_yc, s.trk_xe = yc, xe
    s.trk_at = (yc, xe)
    for k, x in kit9.TRACK_START.items():
        if not getattr(s, k):
            setattr(s, k, x)
    s.trk_rollers = ", ".join("%g" % round(mid - xe + 2 * xe * (i + 1) / 5 - mid, 3) for i in range(4))
    s.trk_belly_l = s.trk_belly_l or round(2 * xe * .8, 2)
    s.trk_belly_w = s.trk_belly_w or round(max(.3, 2 * yc - s.trk_width), 2)
    bpy.context.view_layer.update()
    return by


def tracks_page(l, context):
    from . import ui
    s = context.scene.ddm
    v = Vehicle(context.scene)
    l.operator("ddm.tracks_measure", text="Measure from the model", icon="MODIFIER")
    ui.wrap(l, "It reads the parts whose name has \"track\" or \"belt\" in it, else the size of the frame, and places the four track ends.", context, "INFO", 8)
    n = len(v.role("TRACK"))
    ui.wrap(l, "%d of 4 track end places. Move them with G, the numbers follow." % n, context, "CHECKMARK" if n == 4 else "ERROR", 8)
    from . import belt
    belt.panel(l, context)
    c = ui.fold(l, "ddm_tracks", "Belt and undercarriage")
    if c:
        q = c.column(align=True)
        for k, t in (("trk_width", "Shoe width"), ("trk_yc", "Sideways from the middle"), ("trk_xe", "Half length, end to end"), ("trk_re", "Half height of the track"), ("trk_belt", "Track thickness"),
                     ("trk_roller_r", "Lower roller radius"), ("trk_rollers", "Rollers at (forward +)"), ("trk_pitch", "Distance between shoes")):
            q.prop(s, k, text=t)
        c.label(text="Flat belly underneath:")
        q = c.column(align=True)
        for k, t in (("trk_belly_l", "Length"), ("trk_belly_w", "Width"), ("trk_belly_c", "Above the ground")):
            q.prop(s, k, text=t)
    c = ui.fold(l, "ddm_track_travel", "Travel and pulling")
    if c:
        q = c.column(align=True)
        for k, t in (("trk_kmh_low", "Slow speed (km/h)"), ("trk_kmh_high", "Fast speed (km/h)"), ("trk_pull_kn", "Pulling force (kN)"), ("trk_travel_kw", "Travel motor power (kW)")):
            q.prop(s, k, text=t)
    ui.weight_fold(l, context, s, v)


# ---------------------------------------------------------------- the tool
def tool_bvh(v):
    """The bucket's surface in the coupler's own frame (x forward, z up) as a tree for rays, and its corners."""
    deps = bpy.context.evaluated_depsgraph_get()
    at = v.role("COUPLER")[0].matrix_world.translation
    V, F = [], []
    for o in [v.frame, *v.frame.children_recursive]:
        if o.type != "MESH" or o.ddm.role not in ("FRAME", "NONE", "OTHER"):
            continue
        ev = o.evaluated_get(deps)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        n = len(V)
        V += [tuple(o.matrix_world @ p.co - at) for p in me.vertices]
        F += [tuple(n + i for i in t.vertices) for t in me.loop_triangles]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(V, F), np.array(V) if V else np.zeros((0, 3))


def profile_from_mesh(tree, P):
    """The inside of a bucket seen from the side, from the back wall down to the tooth tips, or None if the rays don't find one."""
    lo, hi = P.min(0), P.max(0)
    y = (lo[1] + hi[1]) / 2
    H, L = hi[2] - lo[2], hi[0] - lo[0]
    top = hi[2] - H * .08
    mid_x = lo[0] + L * .6
    back = []
    for k in range(5):
        z = top - (top - (lo[2] + H * .25)) * k / 4
        hit = tree.ray_cast(Vector((hi[0] - L * .15, y, z)), Vector((-1, 0, 0)), L)
        if hit[0] is None or hit[0].x > lo[0] + L * .6:
            return None
        back.append((hit[0].x, z))
    floor = []
    for k in range(5):
        x = back[-1][0] + .04 + (mid_x - back[-1][0]) * k / 4
        hit = tree.ray_cast(Vector((x, y, top)), Vector((0, 0, -1)), H * 1.5)
        if hit[0] is None or hit[0].z > lo[2] + H * .5:
            return None
        floor.append((x, hit[0].z))
    tip = (hi[0] - .03, floor[-1][1])
    out = back + floor + [tip]
    return [(round(float(a), 3), round(float(b), 3)) for a, b in out]


def profile_from_box(P):
    lo, hi = P.min(0), P.max(0)
    H, L = hi[2] - lo[2], hi[0] - lo[0]
    t, top, floor = .04, hi[2] - H * .1, lo[2] + .04
    return [(round(float(a), 3), round(float(b), 3)) for a, b in
            ((lo[0] + L * .2, top), (lo[0] + t, top - H * .2), (lo[0] + t, floor + H * .2), (lo[0] + L * .2, floor), (hi[0] - .03, floor))]


def area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def measure_tool(scene):
    """Width, cavity, edge, teeth tips and struck volume of a bucket from its model. Returns "mesh" or "box": what the profile came from."""
    s, v = scene.ddm, Vehicle(scene)
    bpy.context.view_layer.update()
    if not v.role("COUPLER"):
        coupler(scene, "PLATE")
        v = Vehicle(scene)
    tree, P = tool_bvh(v)
    lo, hi = P.min(0), P.max(0)
    s.tool_width = round(float(hi[1] - lo[1]), 2)
    pts = profile_from_mesh(tree, P)
    by = "mesh"
    if pts is None:
        pts, by = profile_from_box(P), "box"
    s.tool_cavity.clear()
    for x, z in pts:
        e = s.tool_cavity.add()
        e.x, e.z = x, z
    s.tool_has_tip, s.tool_tip_x, s.tool_tip_z = True, round(float(hi[0]), 3), round(float(pts[-1][1]), 3)
    s.tool_struck = round(area(pts) * max(.05, s.tool_width - .1), 3)
    if not s.tool_heap:
        s.tool_heap = .4
    if not s.tool_mass:
        s.tool_mass = round(v.frame.ddm.mass or 200)
    edges(scene)
    at = v.role("COUPLER")[0].matrix_world.translation
    for o in Vehicle(scene).role("EDGE"):
        M = o.matrix_world.copy()
        M.translation = Vector((at.x + float(hi[0]), M.translation.y, at.z + float(pts[-1][1])))
        o.matrix_world = M
    bpy.context.view_layer.update()
    return by


def tool_page(l, context):
    from . import ui
    s = context.scene.ddm
    v = Vehicle(context.scene)
    l.prop(s, "tool_kind", text="Tool")
    if s.tool_kind in ("forks", "hook"):
        ui.wrap(l, "Only buckets dig for now. Forks and hooks are solid steel: they push and carry what lies on them.", context, "INFO", 8)
    else:
        ui.wrap(l, "Only buckets dig. Forks and hooks are solid steel for now.", context, "INFO", 8)
    l.operator("ddm.tool_measure", text="Measure the bucket from the model", icon="MODIFIER")
    if context.scene.get("ddm_measured"):
        ui.wrap(l, context.scene["ddm_measured"], context, "CHECKMARK", 8)
    c = ui.fold(l, "ddm_tool", "Bucket numbers")
    if c:
        q = c.column(align=True)
        for k in ("tool_width", "tool_mass", "tool_struck", "tool_heap", "tool_teeth"):
            q.prop(s, k)
        q.prop(s, "tool_has_tip")
        if s.tool_has_tip:
            r = q.row(align=True)
            r.prop(s, "tool_tip_x")
            r.prop(s, "tool_tip_z")
        c.label(text="Cavity outline: %d points" % len(s.tool_cavity))
    c = ui.fold(l, "ddm_tool_fits", "Goes on")
    if c:
        q = c.column(align=True)
        q.prop(s, "fits")
        q.prop(s, "fits_version")
        ui.wrap(c, "The file id of the machine (Start, under Name and text) and the lowest version of its mod.", context, "INFO", 8)
        coupler_box(c, context, v)
    ui.weight_fold(l, context, s, v)


def coupler_box(l, context, v):
    from . import ui
    n = len(v.role("COUPLER"))
    now = "PINS" if n == 2 else "PLATE" if n == 1 else "NONE"
    l.label(text="Coupler:")
    r = l.row(align=True)
    for k, t in (("PINS", "Two pins"), ("PLATE", "Quick plate"), ("NONE", "None")):
        r.operator("ddm.coupler", text=t, depress=k == now).kind = k
    ui.wrap(l, "Machine and tool need the same kind, and pins the same distance apart. Move the places with G.", context, "INFO", 8)


# ---------------------------------------------------------------- the buttons
class DDM_MT_controls(bpy.types.Menu):
    bl_idname = "DDM_MT_controls"
    bl_label = "Controls like"

    def draw(self, context):
        for k in rules.CONTROLS:
            self.layout.operator("ddm.controls", text=CONTROL_NAMES[k], icon="CHECKMARK" if k == usual_controls(context.scene.ddm) else "BLANK1").what = k


class DDM_OT_controls(ops.Vehicled, bpy.types.Operator):
    """Which game machine's keys and behaviour this one uses"""
    bl_idname = "ddm.controls"
    bl_label = "Controls like"
    what: EnumProperty(items=[(k, CONTROL_NAMES[k], CONTROL_HINTS[k]) for k in rules.CONTROLS])

    def execute(self, context):
        context.scene.ddm.controls = self.what
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_lever_open(ops.Vehicled, bpy.types.Operator):
    """Shows or hides what can be changed for this lever"""
    bl_idname = "ddm.lever_open"
    bl_label = "Lever"
    name: StringProperty()

    def execute(self, context):
        s = context.scene.ddm
        s.lever_open = "" if s.lever_open == self.name else self.name
        view.redraw()
        return {"FINISHED"}


class DDM_OT_lever_entry(ops.Vehicled, bpy.types.Operator):
    """Lets you change the controller, one press and the name of this lever. What you leave as it is stays the game's"""
    bl_idname = "ddm.lever_entry"
    bl_label = "Change controller and name"
    name: StringProperty()

    def execute(self, context):
        add_entry(context.scene.ddm, self.name)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_lever_default(ops.Vehicled, bpy.types.Operator):
    """The lever goes back to the keys and buttons the game gives it by its name"""
    bl_idname = "ddm.lever_default"
    bl_label = "Back to the game's keys"
    name: StringProperty()

    def execute(self, context):
        s = context.scene.ddm
        d = entry(s, self.name)
        if d is not None:
            d.plus, d.minus, d.pad, d.mode, d.label, d.invert = "", "", "DEFAULT", "DEFAULT", "", False
            tidy_entry(s, self.name)
        ops.refresh(context.scene)
        return {"FINISHED"}


def swap(scene, name):
    """Plus becomes minus on the keys and on the controller. Returns why it can't, or ""."""
    s = scene.ddm
    _, said = keys.for_scene(scene)
    e = said.get(name)
    if e is None or not e["plus"]:
        return "This lever has no keys to swap."
    bad = keys.refused(e["plus"]) or keys.refused(e["minus"])
    if bad:
        return "These are the machine's own driving keys, a mod can't write them. Turn the cylinder round instead: \"Swap the keys\" on the cylinder."
    d = add_entry(s, name)
    if not d.plus and isinstance(e["pad"], str) and e["pad"] in rules.LEVER_STICKS and d.pad == "DEFAULT":
        d.pad, d.invert = e["pad"], True
    elif not d.plus and isinstance(e["pad"], tuple) and d.pad == "DEFAULT" and set(e["pad"]) <= set(rules.LEVER_PADS):
        d.pad = "PAIR"
        d.pad_a, d.pad_b = e["pad"][1], e["pad"][0]
    elif d.pad == "PAIR":
        d.pad_a, d.pad_b = d.pad_b, d.pad_a
    elif d.pad in rules.LEVER_STICKS:
        d.invert = not d.invert
    d.plus, d.minus = e["minus"], e["plus"]
    return ""


class DDM_OT_lever_swap(ops.Vehicled, bpy.types.Operator):
    """The key that pushed now pulls, and the other way round"""
    bl_idname = "ddm.lever_swap"
    bl_label = "Swap plus and minus"
    name: StringProperty()

    def execute(self, context):
        why = swap(context.scene, self.name)
        if why:
            self.report({"WARNING"}, why)
            return {"CANCELLED"}
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_key_capture(ops.Vehicled, bpy.types.Operator):
    """Press the key that pushes it out or up, then the one that pulls it back. Esc stops"""
    bl_idname = "ddm.key_capture"
    bl_label = "Press new keys"
    name: StringProperty(name="Lever")
    plus: StringProperty(name="Plus key")
    minus: StringProperty(name="Minus key")

    def execute(self, context):
        why = key_problem(context.scene, self.name, self.plus, self.minus)
        if why:
            self.report({"WARNING"}, why)
            return {"CANCELLED"}
        d = add_entry(context.scene.ddm, self.name)
        d.plus, d.minus = self.plus, self.minus
        ops.refresh(context.scene)
        return {"FINISHED"}

    def invoke(self, context, event):
        if not context.window:
            return self.execute(context)
        self.got = []
        self.say(context, "Press the PLUS key for \"%s\" (pushes out or up). Esc stops." % self.name)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def say(self, context, text):
        global waiting
        waiting = text
        if context.workspace:
            context.workspace.status_text_set(text or None)
        view.redraw()

    def modal(self, context, event):
        if event.value != "PRESS" or "MOUSE" in event.type or event.type in ("WINDOW_DEACTIVATE", "TIMER", "LEFT_SHIFT", "RIGHT_SHIFT", "LEFT_CTRL", "RIGHT_CTRL", "LEFT_ALT", "RIGHT_ALT", "OSKEY"):
            return {"RUNNING_MODAL"} if event.type not in ("MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "TIMER") else {"PASS_THROUGH"}
        if event.type in ("ESC", "RIGHTMOUSE"):
            self.say(context, "")
            return {"CANCELLED"}
        name = keys.NAMED.get(event.type, {"SPACE": "Space", "RET": "Enter", "TAB": "Tab", "BACK_SPACE": "BackSpace"}.get(event.type, event.type.title()))
        bad = keys.refused(name)
        if bad:
            self.say(context, bad + ". Press another one.")
            return {"RUNNING_MODAL"}
        if not self.got:
            self.got.append(name)
            self.say(context, "Plus: %s. Now press the MINUS key (pulls back)." % keys.shown(name))
            return {"RUNNING_MODAL"}
        why = key_problem(context.scene, self.name, self.got[0], name)
        if why:
            self.say(context, why + " Press another minus key.")
            return {"RUNNING_MODAL"}
        self.plus, self.minus = self.got[0], name
        self.say(context, "")
        return self.execute(context)


def lever_items(self, context):
    found = keys.machine_levers(Vehicle(context.scene))
    return [(n, "%s (%s)" % (keys.plain(found, n), n), "") for n in lever_order(found)] or [("NONE", "No levers", "")]


_names = []                                                  # Blender keeps only a pointer to these strings


def known_items(self, context):
    global _names
    have = [n for n in keys.machine_levers(Vehicle(context.scene)) if n != self.name]
    _names = [("OWN", "A name of my own", "")] + [(n, "%s (%s)" % (n, keys.text(keys.solve([n], context.scene.ddm.kind, context.scene.ddm.controls)[n])), "")
                                                 for n in dict.fromkeys(("boom", "stick", "bucket", "swing", "tip", "aux1", "aux2", "blade", *have)) if n != self.name]
    return _names


class DDM_OT_lever_rename(ops.Vehicled, bpy.types.Operator):
    """Gives the lever another name everywhere it is used: cylinders, motors, sequences, stations. Its name decides its keys"""
    bl_idname = "ddm.lever_rename"
    bl_label = "Rename the lever"
    name: StringProperty()
    choice: EnumProperty(name="New name", items=known_items)
    own: StringProperty(name="My own name", description="Small letters, figures and _. It needs keys of its own", maxlen=24)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Rename")

    def draw(self, context):
        c = self.layout.column()
        c.prop(self, "choice")
        if self.choice == "OWN":
            c.prop(self, "own")

    def execute(self, context):
        new = clean_name(self.own) if self.choice == "OWN" or not self.properties.is_property_set("choice") and self.own else self.choice
        if not new or new == "OWN":
            self.report({"WARNING"}, "Type a name first")
            return {"CANCELLED"}
        if any(d.name == new for d in context.scene.ddm.actions):
            self.report({"WARNING"}, "A function has that name already")
            return {"CANCELLED"}
        if new == "steer":
            self.report({"WARNING"}, "\"steer\" is the steering itself")
            return {"CANCELLED"}
        rename(context.scene, self.name, new)
        ops.refresh(context.scene)
        return {"FINISHED"}


def free_name(s, base, taken):
    used = {d.name for d in s.actions} | set(taken)
    n, k = base, 2
    while n in used:
        n, k = "%s%d" % (base, k), k + 1
    return n


class DDM_OT_action_add(ops.Vehicled, bpy.types.Operator):
    """Adds a function the machine can do"""
    bl_idname = "ddm.action_add"
    bl_label = "Add a function"
    type: EnumProperty(name="Does", items=rules.ACTIONS)

    def execute(self, context):
        s, v = context.scene.ddm, Vehicle(context.scene)
        if len(s.actions) >= rules.MAX_ACTIONS:
            self.report({"WARNING"}, "A machine takes %d functions at most" % rules.MAX_ACTIONS)
            return {"CANCELLED"}
        if self.type in ("fuel", "water") and any(d.type == self.type for d in s.actions):
            self.report({"WARNING"}, "A machine has one %s tank at most" % self.type)
            return {"CANCELLED"}
        levers = keys.machine_levers(v)
        d = s.actions.add()
        base, label = {"lights": ("lights", "Lights"), "sequence": ("sequence", "Raise and fold"), "fuel": ("refuel", "Fuel tank"), "water": ("water", "Water"), "service": ("service", "Service")}[self.type]
        d.name, d.type, d.label = free_name(s, base, levers), self.type, label
        for k, x in {"fuel": dict(capacity_l=1000, pump_lpm=76, reach_m=8), "water": dict(capacity_l=2000, fill_lps=20, spray_lps=8, spray_width_m=2.5, reach_m=8), "service": dict(reach_m=10)}.get(self.type, {}).items():
            setattr(d, k, x)
        if self.type == "lights":
            d.group = next(iter(groups_of(v)), "")
            if not d.group:                                  # no lamp has a group yet: the work lamps, else the headlamps, get one
                d.group = "flood"
                lamps = v.role("LAMP")
                for o in [o for o in lamps if o.ddm.lamp == "work"] or [o for o in lamps if o.ddm.lamp == "head"]:
                    o.ddm.group = d.group
        if self.type == "sequence":
            t = d.steps.add()
            t.lever = next(iter(lever_order(levers)), "")
        if self.type == "water" and v.frame is not None and not v.role("SPRAY"):
            add_spray(context.scene, d)
        ops.refresh(context.scene)
        return {"FINISHED"}


class Indexed(ops.Vehicled):
    index: IntProperty()

    def action(self, context):
        A = context.scene.ddm.actions
        return A[self.index] if 0 <= self.index < len(A) else None


class DDM_OT_action_remove(Indexed, bpy.types.Operator):
    """Takes this function away"""
    bl_idname = "ddm.action_remove"
    bl_label = "Remove the function"

    def execute(self, context):
        s = context.scene.ddm
        d = self.action(context)
        if d is None:
            return {"CANCELLED"}
        name, group = d.name, d.group.strip() if d.type == "lights" else ""
        s.actions.remove(self.index)
        if group and not any(a.type == "lights" and a.group.strip() == group for a in s.actions):
            for o in Vehicle(context.scene).role("LAMP"):
                if o.ddm.group.strip() == group:             # nothing would switch them on any more: back to F7
                    o.ddm.group = ""
        for o in Vehicle(context.scene).role("STATION"):
            o.ddm.station_rows = ", ".join(x for x in kit9.words(o.ddm.station_rows) if x != name)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_group_set(Indexed, bpy.types.Operator):
    """This function switches the lamps of this group"""
    bl_idname = "ddm.group_set"
    bl_label = "Use this group"
    group: StringProperty()

    def execute(self, context):
        d = self.action(context)
        if d is None:
            return {"CANCELLED"}
        d.group = self.group
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_group_lamps(Indexed, bpy.types.Operator):
    """Puts the selected lamps into this function's group. F7 no longer switches them, the work panel does"""
    bl_idname = "ddm.group_lamps"
    bl_label = "Put the selected lamps in this group"

    def execute(self, context):
        d = self.action(context)
        lamps = [o for o in context.selected_objects if o.ddm.role == "LAMP"]
        if d is None or not lamps:
            self.report({"WARNING"}, "Click the lamps first (Shift for several)")
            return {"CANCELLED"}
        d.group = clean_name(d.group) or "flood"
        for o in lamps:
            o.ddm.group = d.group
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_step_add(Indexed, bpy.types.Operator):
    """Adds another step to the sequence"""
    bl_idname = "ddm.step_add"
    bl_label = "Add a step"

    def execute(self, context):
        d = self.action(context)
        if d is None or len(d.steps) >= rules.MAX_STEPS:
            self.report({"WARNING"}, "A sequence has %d steps at most" % rules.MAX_STEPS)
            return {"CANCELLED"}
        last = d.steps[-1].lever if len(d.steps) else next(iter(lever_order(keys.machine_levers(Vehicle(context.scene)))), "")
        d.steps.add().lever = last
        ops.refresh(context.scene)
        return {"FINISHED"}


class Stepped(Indexed):
    step: IntProperty()

    def steps(self, context):
        d = self.action(context)
        return d.steps if d is not None and 0 <= self.step < len(d.steps) else None


class DDM_OT_step_remove(Stepped, bpy.types.Operator):
    """Takes this step out"""
    bl_idname = "ddm.step_remove"
    bl_label = "Remove the step"

    def execute(self, context):
        q = self.steps(context)
        if q is None:
            return {"CANCELLED"}
        q.remove(self.step)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_step_move(Stepped, bpy.types.Operator):
    """Moves this step earlier or later"""
    bl_idname = "ddm.step_move"
    bl_label = "Move the step"
    way: IntProperty()

    def execute(self, context):
        q = self.steps(context)
        if q is None or not 0 <= self.step + self.way < len(q):
            return {"CANCELLED"}
        q.move(self.step, self.step + self.way)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_step_lever(Stepped, bpy.types.Operator):
    """Which lever this step runs"""
    bl_idname = "ddm.step_lever"
    bl_label = "Lever of this step"
    lever: EnumProperty(name="Lever", items=lever_items)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context):
        q = self.steps(context)
        if q is None or self.lever == "NONE":
            return {"CANCELLED"}
        q[self.step].lever = self.lever
        ops.refresh(context.scene)
        return {"FINISHED"}


def add_spray(scene, d):
    v = Vehicle(scene)
    lo, hi = rig.box_of(v.frame)
    o = next(iter(v.role("SPRAY")), None) or rig.handle(scene, "SPRAY", "SPRAY_Bar", (lo.x, 0, max(.4, lo.z)), v.frame)
    bpy.context.view_layer.update()
    d.spray = o
    return o


class DDM_OT_spray_add(Indexed, bpy.types.Operator):
    """Places the spray bar at the back. Move it where the water should come out"""
    bl_idname = "ddm.spray_add"
    bl_label = "Place the spray bar"

    def execute(self, context):
        d = self.action(context)
        if d is None or Vehicle(context.scene).frame is None:
            return {"CANCELLED"}
        o = add_spray(context.scene, d)
        ops.refresh(context.scene)
        ops.only(context, [o])
        return {"FINISHED"}


class DDM_OT_station_add(ops.Vehicled, bpy.types.Operator):
    """Adds a work station at the machine's side, at chest height. Move it with G"""
    bl_idname = "ddm.station_add"
    bl_label = "Add a work station"

    def execute(self, context):
        v = Vehicle(context.scene)
        if v.frame is None or len(v.role("STATION")) >= rules.MAX_STATIONS:
            self.report({"WARNING"}, "A machine has %d work stations at most, and needs a frame" % rules.MAX_STATIONS)
            return {"CANCELLED"}
        bpy.context.view_layer.update()
        lo, hi = rig.box_of(v.frame)
        x = (lo.x + hi.x) / 2 - .9 * len(v.role("STATION"))
        o = rig.handle(context.scene, "STATION", "STN_Panel", (x, hi.y + .15, 1.3), v.frame)
        o.ddm.radius_m, o.ddm.station_label = 1.5, "Work panel"
        ops.refresh(context.scene)
        ops.only(context, [o])
        return {"FINISHED"}


class DDM_OT_station_remove(ops.Vehicled, bpy.types.Operator):
    """Takes this work station away"""
    bl_idname = "ddm.station_remove"
    bl_label = "Remove the station"
    name: StringProperty()

    def execute(self, context):
        o = context.scene.objects.get(self.name)
        if o is None or o.ddm.role != "STATION":
            return {"CANCELLED"}
        bpy.data.objects.remove(o)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_station_row(ops.Vehicled, bpy.types.Operator):
    """Shows this on the station's panel. With nothing ticked it shows everything"""
    bl_idname = "ddm.station_row"
    bl_label = "Show on this station"
    name: StringProperty()
    row: StringProperty()

    def execute(self, context):
        o = context.scene.objects.get(self.name)
        if o is None:
            return {"CANCELLED"}
        w = kit9.words(o.ddm.station_rows)
        w = [x for x in w if x != self.row] if self.row in w else w + [self.row]
        if len(w) > rules.MAX_ROWS:
            self.report({"WARNING"}, "A station shows %d rows at most" % rules.MAX_ROWS)
            return {"CANCELLED"}
        o.ddm.station_rows = ", ".join(w)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_coupler(ops.Vehicled, bpy.types.Operator):
    """How an attachment goes on: two pins like a loader's, one quick-attach plate, or nothing. Switching replaces the places"""
    bl_idname = "ddm.coupler"
    bl_label = "Coupler"
    kind: EnumProperty(name="Coupler", items=[("PINS", "Two pins", "Pin-on: two places"), ("PLATE", "Quick plate", "One place"), ("NONE", "None", "")])

    def execute(self, context):
        if Vehicle(context.scene).frame is None:
            return {"CANCELLED"}
        moving.rest(context.scene)
        out = coupler(context.scene, self.kind)
        ops.refresh(context.scene)
        ops.only(context, out)
        return {"FINISHED"}


class DDM_OT_edges(ops.Vehicled, bpy.types.Operator):
    """Places the two ends of the digging edge at the front bottom. Move them with G"""
    bl_idname = "ddm.edges"
    bl_label = "Place the bucket edges"

    def execute(self, context):
        if Vehicle(context.scene).frame is None:
            return {"CANCELLED"}
        moving.rest(context.scene)
        out = edges(context.scene)
        ops.refresh(context.scene)
        ops.only(context, out)
        return {"FINISHED"}


class DDM_OT_tracks_measure(ops.Vehicled, bpy.types.Operator):
    """Places the four track ends and fills in the undercarriage numbers from the model"""
    bl_idname = "ddm.tracks_measure"
    bl_label = "Measure from the model"

    def execute(self, context):
        if context.scene.ddm.kind != "tracked" or Vehicle(context.scene).frame is None:
            self.report({"WARNING"}, "Only a tracked machine with a frame has tracks to measure")
            return {"CANCELLED"}
        moving.rest(context.scene)
        by = measure_tracks(context.scene)
        ops.refresh(context.scene)
        self.report({"INFO"}, "Measured from the %s" % ("track parts" if by == "parts" else "frame: name your track parts with \"track\" for a better fit"))
        return {"FINISHED"}


class DDM_OT_tool_measure(ops.Vehicled, bpy.types.Operator):
    """Works out width, edge, teeth tips, inside outline and volume of the bucket from its model"""
    bl_idname = "ddm.tool_measure"
    bl_label = "Measure the bucket from the model"

    def execute(self, context):
        sc = context.scene
        if sc.ddm.kind != "attachment" or Vehicle(sc).frame is None:
            self.report({"WARNING"}, "Mark the bucket as the frame of an attachment first")
            return {"CANCELLED"}
        moving.rest(sc)
        if sc.ddm.tool_kind == "NONE":
            sc.ddm.tool_kind = "bucket"
        by = measure_tool(sc)
        sc["ddm_measured"] = "Measured from the model's inside walls." if by == "mesh" else "The inside was not clear in the mesh, so it was taken from the bucket's outer box."
        ops.refresh(sc)
        self.report({"INFO"}, sc["ddm_measured"])
        return {"FINISHED"}


classes = tuple(c for n, c in sorted(globals().items()) if n.startswith(("DDM_OT_", "DDM_MT_")))


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
