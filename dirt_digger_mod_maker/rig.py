# SPDX-License-Identifier: GPL-3.0-or-later
"""Marks parts and puts the visible handles in place: hinges, cylinders, seat, load box, couplings."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import belt
from .model import GEOMETRY, Vehicle, column_of, roundest, tyre, up, wheel_centre
from .shapes import attach, world_of

LOOK = {  # role: (empty style, size)
    "HINGE": ("ARROWS", .30), "RAM_A": ("SPHERE", .09), "RAM_B": ("SPHERE", .09), "COM": ("SPHERE", .16), "SEAT": ("CIRCLE", .22), "CAM": ("CONE", .12),
    "EXIT": ("PLAIN_AXES", .3), "LAMP": ("SINGLE_ARROW", .3), "HITCH": ("SPHERE", .08), "JACK": ("PLAIN_AXES", .2), "TOW": ("SPHERE", .07), "LOAD": ("CUBE", .5), "OTHER": ("PLAIN_AXES", .15), "WINCH": ("SPHERE", .1), "TIE": ("SPHERE", .05),
    "COUPLER": ("SPHERE", .07), "EDGE": ("PLAIN_AXES", .12), "TRACK": ("CIRCLE", .3), "FIFTH": ("PLAIN_AXES", .25), "STATION": ("CUBE", .15), "SPRAY": ("PLAIN_AXES", .2),
}


def handle(scene, role, name, at, parent=None, rot=None, scale=(1, 1, 1)):
    """An empty that stands for one place. It hangs on a part and moves with it."""
    o = bpy.data.objects.new(name, None)
    scene.collection.objects.link(o)
    o.ddm.role = role
    o.empty_display_type, o.empty_display_size = LOOK[role]
    o.show_in_front = role != "LOAD"
    M = Matrix.Translation(at)
    if rot is not None:
        M = M @ rot
    attach(o, parent, M @ Matrix.Diagonal((*scale, 1)))
    return o


def points_of(objs):
    """World points of some objects as modelled (modifiers left out), quick and without a refresh."""
    out = []
    for o in objs:
        M = world_of(o)
        if o.type == "MESH" and len(o.data.vertices):
            a = np.empty(len(o.data.vertices) * 3, "f4")
            o.data.vertices.foreach_get("co", a)
            m = np.array(M, "f4")
            out.append(a.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
        elif o.type in GEOMETRY:
            out.append(np.array([tuple(M @ Vector(c)) for c in o.bound_box], "f4"))
    return np.concatenate(out) if out else np.zeros((0, 3), "f4")


def box_of(o):
    """(low corner, high corner) of a part with its details."""
    fam = [q for q in [o] + list(o.children_recursive) if q.ddm.role in ("NONE", "CAB", "STEERWHEEL") or q is o]
    P = points_of(fam)
    if not len(P):
        c = world_of(o).translation
        return c.copy(), c.copy()
    return Vector(P.min(0).tolist()), Vector(P.max(0).tolist())


def top_of(sel, scene):
    """The objects of a selection that aren't below another selected one."""
    s = set(sel)
    return [o for o in sel if not any(p in s for p in list(up(o))[1:])]


def join_under(objs, root):
    for o in objs:
        if o is not root and root not in up(o) and o not in up(root):
            attach(o, root, world_of(o))


# ---------------------------------------------------------------- parts
def mark(scene, objs, role, active=None):
    """Gives the selected objects a job. Several objects become one part; wheels are one part each. Returns the part(s)."""
    s = scene.ddm
    s.active = True
    v = Vehicle(scene)
    objs = [o for o in objs if o.type in GEOMETRY]
    if not objs:
        return []
    tops = top_of(objs, scene)
    if role == "WHEEL":
        return [wheel(scene, o) for o in tops]
    if role == "SHAPE":
        for o in tops:
            shape_of(scene, o)
        return tops
    if role == "FIXED" or role == "BED":                     # a bed that only changes its mind
        for o in tops:
            if o.ddm.role == "BED" and role == "FIXED":
                return [fix_bed(scene, o)]
            if o.ddm.fixed == "BED" and role == "BED":
                return [tip_bed(scene, o)]
    if role == "TRACKWHEEL":
        for o in tops:
            clear(scene, o)
            o.ddm.role = role
            attach(o, v.frame, world_of(o))
            belt.mark_wheel(scene, o)
        return tops
    root = active if active in tops else max(tops, key=lambda o: len(o.data.vertices) if o.type == "MESH" else 0)
    if role in ("NONE", "CAB", "STEERWHEEL"):
        for o in tops:
            clear(scene, o)
            o.ddm.role = role
            if v.frame and o is not v.frame:
                attach(o, belt.seat_of(v, o) if role == "CAB" else v.frame, world_of(o))
            if role == "STEERWHEEL":
                steering_wheel(o)
        return tops
    if role == "FRAME":
        if v.frame is not None and v.frame is not root:      # the old frame becomes a detail of the new one
            old = v.frame
            old.ddm.role = "NONE"
            attach(root, None, world_of(root))
            attach(old, root, world_of(old))
            for c in list(old.children):
                attach(c, root, world_of(c))
        clear(scene, root, keep="FRAME")
        root.ddm.role = "FRAME"
        attach(root, None, world_of(root))
        join_under(tops, root)
        for o in scene.objects:                              # parts marked earlier hang on the frame from now on
            if o is not root and o.parent is None and o.ddm.role in ("BED", "MOVING", "WHEEL", "CAB", "STEERWHEEL"):
                attach(o, root, world_of(o))
        if root.ddm.mass == 500:
            lo, hi = box_of(root)
            root.ddm.mass = round(min(60000, max(200, (hi.x - lo.x) * (hi.y - lo.y) * (420 if s.kind == "wheeled" else 200))), -1)
        return [root]
    clear(scene, root)
    join_under(tops, root)
    if role == "FIXED":
        attach(root, v.frame, world_of(root))
        lo, hi = box_of(root)
        root.ddm.mass = max(20, round((hi.x - lo.x) * (hi.y - lo.y) * 190))
        if not v.role("LOAD"):
            load_box(scene, root)
        return [fix_bed(scene, root)]
    root.ddm.role = role
    lo, hi = box_of(root)
    if role == "TRACKLINK":
        root.ddm.link_fixed = False
        attach(root, v.frame, world_of(root))
        for o in v.role("TRACKLINK"):                        # there is only one
            if o is not root:
                o.ddm.role = "NONE"
    elif role == "GATE":
        bed = v.bed()
        root.ddm.gate = "GAME" if bed.ddm.role == "BED" else "FREE"                  # only a bed that tips opens its tailgate
        attach(root, bed, world_of(root))
        root.ddm.mass = max(20, round((hi.y - lo.y) * (hi.z - lo.z) * 90))
        hinge(scene, root, Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z)), 0, 75)
    else:
        if v.frame:
            attach(root, belt.seat_of(v, root), world_of(root))
        d = hi - lo
        root.ddm.mass = max(20, round(d.x * d.y * (190 if role == "BED" else 120)))
        if role == "BED":
            hinge(scene, root, Vector((lo.x + .06 * d.x, (lo.y + hi.y) / 2, lo.z)), -48, 0)
            if not v.role("LOAD"):
                load_box(scene, root)
            for g in v.role("GATE"):
                attach(g, root, world_of(g))
        else:
            hinge(scene, root, Vector((lo.x, (lo.y + hi.y) / 2, (lo.z + hi.z) / 2)), -45, 0)
    return [root]


def unhinge(scene, o):
    for h in [h for h in scene.objects if h.ddm.role == "HINGE" and h.ddm.target is o]:
        bpy.data.objects.remove(h, do_unlink=True)


def fix_bed(scene, o):
    """The bed stands still from now on: no hinge, no cylinder, and its weight belongs to the frame."""
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    for a in [r.a for r in v.rams() if r.moves is o]:
        remove_ram(scene, a)
    unhinge(scene, o)
    o.ddm.role, o.ddm.fixed = "NONE", "BED"
    f = belt.turntable(v) if scene.ddm.kind == "tracked" else None
    f = f if f is not None and f in up(o) else v.frame
    attach(o, f, world_of(o))
    f.ddm.mass += o.ddm.mass
    for g in [g for g in o.children_recursive if g.ddm.role == "GATE" and g.ddm.gate == "GAME"]:     # the game opens a tailgate only by tipping
        unhinge(scene, g)
        g.ddm.role, g.ddm.fixed = "NONE", "GATE"
    bpy.context.view_layer.update()
    return o


def tip_bed(scene, o):
    """And back: hinge, tailgate and a cylinder."""
    f = Vehicle(scene).frame
    f.ddm.mass = max(50, f.ddm.mass - o.ddm.mass)
    o.ddm.role, o.ddm.fixed = "BED", ""
    for g in [g for g in o.children_recursive if g.ddm.fixed == "GATE"]:
        g.ddm.role, g.ddm.fixed, g.ddm.gate = "GATE", "", "GAME"
        lo, hi = box_of(g)
        hinge(scene, g, Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z)), 0, 75)
    lo, hi = box_of(o)
    hinge(scene, o, Vector((lo.x + .06 * (hi.x - lo.x), (lo.y + hi.y) / 2, lo.z)), -48, 0)
    if not Vehicle(scene).role("LOAD"):
        load_box(scene, o)
    for a in guess_ram(scene, o):
        a.ddm.mount = a.ddm.partner.ddm.mount = "PIN"
    return o


def steering_wheel(o):
    """Finds the hub and the way of the column, so it turns round its own middle."""
    bpy.context.view_layer.update()
    c, n = column_of(o)
    o.ddm.center, o.ddm.column = c, n


def clear(scene, o, keep=None):
    """Takes a job away again, with the handles that only made sense for it."""
    if o.ddm.fixed:
        f = Vehicle(scene).frame
        if o.ddm.fixed == "BED":
            if f:
                f.ddm.mass = max(50, f.ddm.mass - o.ddm.mass)
            for b in [b for b in scene.objects if b.ddm.role == "LOAD"]:
                bpy.data.objects.remove(b, do_unlink=True)
            for g in o.children_recursive:
                if g.ddm.fixed == "GATE":
                    g.ddm.fixed = ""
        o.ddm.fixed = ""
    if o.ddm.role == keep or o.ddm.role in ("NONE", "CAB", "STEERWHEEL"):
        o.hide_render = False if o.ddm.role != "NONE" else o.hide_render
        return
    was = o.ddm.role
    for h in [h for h in scene.objects if h.ddm.role == "HINGE" and h.ddm.target is o]:
        bpy.data.objects.remove(h, do_unlink=True)
    for a in [a for a in scene.objects if a.ddm.role == "RAM_A" and (o in up(a.parent) or (a.ddm.partner and o in up(a.ddm.partner.parent)))]:
        if was != "FRAME":
            remove_ram(scene, a)
    if was == "BED":
        for b in [b for b in scene.objects if b.ddm.role == "LOAD"]:
            bpy.data.objects.remove(b, do_unlink=True)
    if was == "SHAPE":
        o.display_type, o.hide_render = "TEXTURED", False
    o.ddm.role = "NONE"


def wheel(scene, o):
    clear(scene, o)
    v = Vehicle(scene)
    P = points_of([o] + [c for c in o.children_recursive if c.ddm.role == "NONE"])
    c, r, w = tyre(P, roundest([o] + [c for c in o.children_recursive if c.ddm.role == "NONE"])) if len(P) else (world_of(o).translation, .5, .3)
    o.ddm.role = "WHEEL"
    o.ddm.center = world_of(o).inverted() @ c
    o.ddm.radius, o.ddm.width, o.ddm.auto_tyre = r, w, True
    if v.frame:
        attach(o, v.frame, world_of(o))
    return o


def measure_wheels(scene, all_=False):
    """Radius and width from the wheels as they are modelled now. Returns how many were wrong."""
    v, n = None, 0
    if not any(o.ddm.role == "WHEEL" and (all_ or o.ddm.auto_tyre) for o in scene.objects):
        return 0
    v = Vehicle(scene)
    for w in v.wheels():
        if not all_ and not w.ddm.auto_tyre:
            continue
        P = v.points(w)
        if not len(P):
            continue
        c, r, b = tyre(P, roundest(v.details(w)))
        old = wheel_centre(w)
        if abs(w.ddm.radius - r) > .002 or abs(w.ddm.width - b) > .002:
            w.ddm.radius, w.ddm.width = max(.05, r), max(.03, b)
            n += 1
        if (c - old).length > .04:                           # the middle of the wheel was modelled somewhere else
            w.ddm.center = w.matrix_world.inverted() @ c
            n += 1
        if all_ and not w.ddm.auto_tyre:
            w.ddm.auto_tyre = True
    return n


def guess_wheels(scene):
    """Sizes from the model, then the usual truck: the front axles steer, the others drive. Trailers just roll."""
    bpy.context.view_layer.update()
    measure_wheels(scene, True)
    v = Vehicle(scene)
    xs = v.axles()
    front = xs[:1]
    if len(xs) > 3 and xs[0] - xs[1] < xs[1] - xs[2]:        # two axles close together at the front: both steer
        front = xs[:2]
    for w in v.wheels():
        x = wheel_centre(w).x
        first = any(abs(x - q) < .25 for q in front)
        w.ddm.steer = first and scene.ddm.kind == "wheeled"
        w.ddm.drive = "NO" if scene.ddm.kind == "trailer" else "4WD" if first else "YES"


def guess_engine(scene):
    """An engine that suits the weight, and springs for what the bed holds."""
    s, v = scene.ddm, Vehicle(scene)
    if v.frame is None:
        return
    m = v.mass()
    load = round(v.volume() * s.dirt * 800, -2) if v.bed() is not v.frame and v.volume() else round(m * .6, -2)
    full = m + load                                          # it has to pull away loaded too
    want = "PICKUP" if m < 4500 and full < 12000 else "LIGHT" if m < 8500 and full < 16000 else "HEAVY"
    if s.kind == "wheeled" and s.drive != want:
        s.drive = want
    if abs(s.payload - load) > 100:
        s.payload = load


def shape_of(scene, o):
    """Makes a mesh an invisible solid block of the part it hangs on."""
    v = Vehicle(scene)
    part = None
    for p in list(up(o))[1:]:
        if v.physics(p):
            part = p
            break
    part = part or v.frame
    o.ddm.role = "SHAPE"
    o.display_type, o.hide_render = "WIRE", True
    if part:
        attach(o, part, world_of(o))
        part.ddm.collision = "MANUAL"
    return o


def add_shape(scene, part, P, name=None):
    """A new collision block from world points."""
    from .build import hull
    from .model import safe
    pts, tri = hull(P)
    me = bpy.data.meshes.new("Collision")
    me.from_pydata(pts.tolist(), [], tri.tolist())
    o = bpy.data.objects.new(name or "Solid_%s" % safe(part.name), me)
    scene.collection.objects.link(o)
    o.ddm.role = "SHAPE"
    o.display_type, o.hide_render = "WIRE", True
    o.color = (.1, .9, .4, 1)
    attach(o, part, Matrix.Identity(4))
    part.ddm.collision = "MANUAL"
    return o


# ---------------------------------------------------------------- handles
def hinge(scene, part, at, lo, hi, axis="y", name=None):
    for h in [h for h in scene.objects if h.ddm.role == "HINGE" and h.ddm.target is part]:
        bpy.data.objects.remove(h, do_unlink=True)
    h = handle(scene, "HINGE", name or "PIN_%s" % part.name.replace(".", "_"), at, part.parent)
    h.ddm.target, h.ddm.axis, h.ddm.lo, h.ddm.hi = part, axis, lo, hi
    return h


def load_box(scene, bed, room=None):
    """The box the dirt lies in, guessed from the bed's shape or given as x0, x1, y0, y1, z0, z1."""
    if room is None:
        lo, hi = box_of(bed)
        d = hi - lo
        w = min(3.2, d.y * .94)
        c = (lo.y + hi.y) / 2
        room = (lo.x + .03, lo.x + min(14, d.x * .96), c - w / 2, c + w / 2, lo.z + d.z * .15, hi.z - .02)
    x0, x1, y0, y1, z0, z1 = room
    b = handle(scene, "LOAD", "BED_Load", ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), bed, scale=(x1 - x0, y1 - y0, z1 - z0))
    return b


def ram(scene, name, a, b, part_a, part_b, lever="tip", seconds=8, thick=.09):
    A = handle(scene, "RAM_A", "CYL_%s_A" % name, a, part_a)
    B = handle(scene, "RAM_B", "CYL_%s_B" % name, b, part_b)
    A.ddm.partner, B.ddm.partner = B, A
    A.ddm.lever, A.ddm.seconds, A.ddm.tube_r = lever, seconds, thick
    return A


def remove_ram(scene, a):
    for o in [o for o in scene.objects if o.ddm.role == "RAMMESH" and o.ddm.partner is a]:
        bpy.data.objects.remove(o, do_unlink=True)
    if a.ddm.partner:
        bpy.data.objects.remove(a.ddm.partner, do_unlink=True)
    bpy.data.objects.remove(a, do_unlink=True)


def guess_ram(scene, part, double=False):
    """A cylinder for a part with a hinge, at a place where it has a good lever arm."""
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    h = v.hinge(part)
    if h is None:
        return []
    base = v.parent_part(part)
    p = h.matrix_world.translation
    lo, hi = box_of(part)
    blo, bhi = box_of(base)
    far = h.ddm.lo if abs(h.ddm.lo) > abs(h.ddm.hi) else h.ddm.hi
    mid = (lo.y + hi.y) / 2
    if h.ddm.axis == "y":
        d = 1 if (lo.x + hi.x) / 2 >= p.x else -1
        L = max(.3, (hi.x - p.x) if d > 0 else (p.x - lo.x))
        if part.ddm.role == "BED":                           # under the bed, between the frame's beams
            B, A = Vector((p.x + d * L * .76, mid, p.z + .10)), Vector((p.x + d * L * .40, mid, p.z - .26))
        else:
            B = Vector((p.x + d * L * .5, mid, (lo.z + hi.z) / 2))
            lift = (far < 0) == (d > 0)
            A = Vector((p.x + d * L * .12, mid, p.z + (-.35 if lift else .35) * max(.5, L)))
    elif h.ddm.axis == "z":
        L = max(.3, max(hi.x - p.x, p.x - lo.x))
        d = 1 if (lo.x + hi.x) / 2 >= p.x else -1
        B, A = Vector((p.x + d * L * .5, p.y, p.z)), Vector((p.x - d * L * .2, p.y + (.3 if far < 0 else -.3) * L, p.z))
    else:
        L = max(.3, hi.y - lo.y)
        B, A = Vector((p.x, p.y + L * .35, p.z)), Vector((p.x, p.y + L * .25, p.z - .4 * L))
    lever = "tip" if part.ddm.role == "BED" else "boom"
    n = part.name.replace(".", "_")
    base_name = {"BED": "Hoist"}.get(part.ddm.role, n)
    out = []
    for s in ((-1, 1) if double else (0,)):
        off = Vector((0, s * min(.45, (hi.y - lo.y) * .25), 0)) if h.ddm.axis == "y" else Vector()
        nm = base_name + ("" if not s else "_L" if s > 0 else "_R")
        k, want = 2, nm
        while "CYL_%s_A" % nm in scene.objects:
            nm, k = "%s%d" % (want, k), k + 1
        out.append(ram(scene, nm, A + off, B + off, base, part, lever, 8 if part.ddm.role == "BED" else 3, .09 if part.ddm.role == "BED" else .05))
    return out


def seat_set(scene, at=None):
    """Seat, eyes and way out in one go."""
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    f = v.frame
    cab = v.role("CAB")
    if at is None:
        lo, hi = box_of(cab[0] if cab else f)
        at = Vector(((lo.x + hi.x) / 2, (hi.y - lo.y) * .22, lo.z + (hi.z - lo.z) * .38)) if cab else Vector((hi.x - 1.3, .5, lo.z + (hi.z - lo.z) * .55))
        side = hi.y
    else:
        side = box_of(f)[1].y
    out = []
    for role, name, p, r in (("SEAT", "SEAT", at, None), ("CAM", "CAM_Cab", at + Vector((.12, 0, .80)), None), ("EXIT", "EXIT_L", Vector((at.x, side + .9, .3)), Matrix.Rotation(math.pi / 2, 4, "Z"))):
        old = v.one(role)
        if old:
            attach(old, f, Matrix.Translation(p))
            out.append(old)
        else:
            out.append(handle(scene, role, name, p, f, r))
    return out


def com_handle(scene):
    v = Vehicle(scene)
    if v.one("COM"):
        return v.one("COM")
    bpy.context.view_layer.update()
    return handle(scene, "COM", "Weight_centre", Vehicle(scene).com(), v.frame)


def stand(scene, turn=False):
    """Puts the vehicle on the ground, in the middle, and (if asked) turns a front that faces -Y to +X."""
    bpy.context.view_layer.update()
    tops = [o for o in scene.objects if o.parent is None and (o.ddm.role != "NONE" or o.type in GEOMETRY)]
    if turn:
        R = Matrix.Rotation(math.pi / 2, 4, "Z")
        for o in tops:
            o.matrix_basis = R @ o.matrix_basis
        bpy.context.view_layer.update()
    v = Vehicle(scene)
    ws = v.wheels()
    if not ws:
        return Vector()
    f, r = v.front_back()
    z = min(wheel_centre(w).z - w.ddm.radius for w in ws)
    y = sum(wheel_centre(w).y for w in ws) / len(ws)
    d = Vector((-(f + r) / 2, -y, -z))
    for o in tops:
        o.matrix_basis = Matrix.Translation(d) @ o.matrix_basis
    bpy.context.view_layer.update()
    return d


def pose(scene, part, deg):
    """World matrices of everything that turns with a part, without touching the scene: {object: matrix}"""
    from .model import turn
    v = Vehicle(scene)
    h = v.hinge(part)
    T = turn(h, deg)
    return {o: T @ o.matrix_world for o in [part] + list(part.children_recursive)}
