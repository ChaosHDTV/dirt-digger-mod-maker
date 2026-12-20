# SPDX-License-Identifier: GPL-3.0-or-later
"""Whole axles: what they do, copies of them, and whether their wheels turn round their own middle."""
import math

import bpy
import numpy as np
from bpy.props import IntProperty, StringProperty
from mathutils import Matrix, Vector

from . import loose as loose_pieces
from . import moving, ops, view
from .model import Vehicle, roundest, tyre, up, wheel_centre
from .shapes import attach, world_of


def true_run(v, w):
    """(degrees its axle points away from straight sideways, metres its turning point lies off its middle, the axle) as it is modelled."""
    P = roundest(v.details(w), True)
    if P is None:
        return 0.0, 0.0, Vector((0, 1, 0))
    c = (P.min(0) + P.max(0)) / 2
    e, V = np.linalg.eigh(np.cov((P - c).T))
    n = Vector(V[:, 0 if e[1] - e[0] > e[2] - e[1] else 2].tolist())         # the axis that differs from the two equal ones
    if n.y < 0:
        n.negate()
    a = n.orthogonal().normalized()
    b = n.cross(a)
    A, B = (P - c) @ np.array(a, "f4"), (P - c) @ np.array(b, "f4")
    mid = Vector(c.tolist()) + a * float(A.max() + A.min()) / 2 + b * float(B.max() + B.min()) / 2
    d = mid - wheel_centre(w)
    d -= n * d.dot(n)
    return math.degrees(math.acos(min(1.0, abs(n.y)))), d.length, n


def look(v):
    """Writes down for every wheel whether it would wobble, for the names in the view and the check."""
    seen = {}
    for w in v.wheels():
        key = (w.data, tuple(round(x, 4) for r in w.matrix_world.to_3x3() for x in r), tuple(round(x, 4) for x in w.ddm.center), len(v.details(w)))
        if key not in seen or len(v.details(w)) > 1:
            seen[key] = true_run(v, w)[:2]
        t, off = seen[key]
        if abs(w.ddm.tilt - t) > .05:
            w.ddm.tilt = t
        if abs(w.ddm.off - off) > 5e-4:
            w.ddm.off = off


def wobbles(w):
    return w.ddm.tilt > 1.2 or w.ddm.off > max(.012, .025 * w.ddm.radius)


def straighten(scene, w):
    """Turns the model until its axle points sideways, and puts the turning point in its middle."""
    v = Vehicle(scene)
    _, _, n = true_run(v, w)
    c = wheel_centre(w)
    R = n.rotation_difference(Vector((0, 1, 0))).to_matrix().to_4x4()
    attach(w, w.parent, Matrix.Translation(c) @ R @ Matrix.Translation(-c) @ world_of(w))
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    m, _, _ = tyre(v.points(w), roundest(v.details(w)))
    w.ddm.center = w.matrix_world.inverted() @ m
    w.ddm.tilt = w.ddm.off = 0


def wheels_at(v, i):
    xs = v.axles()
    return [w for w in v.wheels() if 0 <= i < len(xs) and abs(wheel_centre(w).x - xs[i]) <= .25]


# ---------------------------------------------------------------- an axle and everything that moves along with it
def zone(v, ws):
    """(x, height, radius, half the width, the same up to the inner side of the wheels) of the room in which parts of the frame belong to this axle."""
    C = [wheel_centre(w) for w in ws]
    return sum(c.x for c in C) / len(C), sum(c.z for c in C) / len(C), max(w.ddm.radius for w in ws), max(abs(c.y) + w.ddm.width / 2 for c, w in zip(C, ws)), min(abs(c.y) - w.ddm.width / 2 for c, w in zip(C, ws))


def fits(lo, hi, x, z, r, half, inner, others):
    """Which boxes (rows of lo and hi) are an axle beam, a spring, a shock absorber or something small on one of them."""
    c, d = (lo + hi) / 2, hi - lo
    near = (np.abs(c[:, 0] - x) < .75 * r) & (d[:, 0] < 2 * r) & (np.maximum(np.abs(lo[:, 1]), np.abs(hi[:, 1])) < half + .05)
    for q in others:                                         # between two axles the closer one gets it
        near &= np.abs(c[:, 0] - x) <= np.abs(c[:, 0] - q)
    core = near & ((lo[:, 2] < z + .12 * r) | (c[:, 2] < z + .25 * r)) & (hi[:, 2] < z + 1.9 * r)
    side = np.maximum(np.abs(lo[:, 1]), np.abs(hi[:, 1]))    # springs, shock absorbers and arms above it: what touches the axle, but no cross member and no mudguard
    more = near & ~core & (np.abs(c[:, 0] - x) < .45 * r) & (side < inner + .03) & (d[:, 1] < .6) & (c[:, 2] < z + 1.1 * r)
    out, new = core.copy(), list(np.flatnonzero(core))
    while new:
        i = new.pop()
        t = more & ~out & (lo < hi[i] + .02).all(1) & (hi > lo[i] - .02).all(1)
        out |= t
        new += list(np.flatnonzero(t))
    for i in np.flatnonzero(core):
        out |= near & (lo >= lo[i] - .04).all(1) & (hi <= hi[i] + .04).all(1)
    return out


def loose(v):
    """Objects of their own that hang on the frame and may go along with an axle."""
    return [o for o in v.details(v.frame) if o is not v.frame and o.ddm.role == "NONE" and not o.ddm.fixed and not o.ddm.made and o.type in ("MESH", "CURVE")] if v.frame else []


def members(v, ws):
    """What moves along with these wheels: what was added by hand, and what lies at the axle unless it was taken out."""
    if not ws:
        return []
    out, xs = [], [x for x in v.axles() if abs(x - zone(v, ws)[0]) > .25]
    for o in loose(v):
        if o.ddm.axle_in == "YES":
            if o.ddm.axle_of in ws:
                out.append(o)
        elif o.ddm.axle_in == "AUTO" and len(o.bound_box):
            B = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
            if fits(B.min(0)[None], B.max(0)[None], *zone(v, ws), xs)[0]:
                out.append(o)
    return out


def take_out(scene, ws):
    """The axle, springs and so on that are part of the frame's mesh become an object of their own, so they can move. Nothing looks different. Returns it or None."""
    v = Vehicle(scene)
    f = v.frame
    if f is None or f.type != "MESH" or not ws:
        return None
    at, n = loose_pieces.pieces(f.data)
    if not n:
        return None
    lo, hi = loose_pieces.bounds(loose_pieces.world(f), at, n)
    good = fits(lo, hi, *zone(v, ws), [x for x in v.axles() if abs(x - zone(v, ws)[0]) > .25])[at]
    if good.all():
        return None
    o = loose_pieces.cut(scene, f, good, "Axle parts", f)
    if o is not None:
        o.ddm.axle_in, o.ddm.axle_of = "YES", ws[0]
    return o


def group(scene, ws, split=True):
    """The wheels last, so one of them is the active object. split: parts of the frame's mesh are taken out first if nothing else belongs to the axle yet."""
    M = members(Vehicle(scene), ws)
    if split and not M:
        o = take_out(scene, ws)
        M = [o] if o else []
    return M + list(ws)


def index_of(v, w):
    return next((i for i, x in enumerate(v.axles()) if abs(x - wheel_centre(w).x) <= .25), 0)


def shift(scene, ws, dx):
    """Moves an axle with all its parts along the vehicle. It stops before the next axle."""
    v = Vehicle(scene)
    x = zone(v, ws)[0]
    lo = max([q for q in v.axles() if q < x - .25], default=-1e9) + .3
    hi = min([q for q in v.axles() if q > x + .25], default=1e9) - .3
    dx = min(max(x + dx, min(lo, x)), max(hi, x)) - x
    if abs(dx) < 1e-5:
        return 0.0
    G = group(scene, ws)
    for o in G:
        if not any(p in G for p in up(o.parent)):
            attach(o, o.parent, Matrix.Translation((dx, 0, 0)) @ world_of(o))
    bpy.context.view_layer.update()
    return dx


def copy(scene, ws, dx):
    """The same axle again, dx further along, with everything that belongs to it."""
    from .make import copy_wheel
    M = [o for o in group(scene, ws) if o not in ws]
    out = []
    for w in ws:
        c = wheel_centre(w)
        out.append(copy_wheel(scene, w, Vector((c.x + dx, c.y, c.z))))
    new = {}
    for o in M:
        for q in [o] + [x for x in o.children_recursive if x.ddm.role == "NONE" and x not in M]:
            n = q.copy()
            (q.users_collection[0] if q.users_collection else scene.collection).objects.link(n)
            attach(n, new.get(q.parent, q.parent), Matrix.Translation((dx, 0, 0)) @ world_of(q))
            new[q] = n
        new[o].ddm.axle_in, new[o].ddm.axle_of = "YES", out[0]
    return out


class DDM_OT_axle(ops.Vehicled, bpy.types.Operator):
    """Changes a whole axle"""
    bl_idname = "ddm.axle"
    bl_label = "Change the axle"
    index: IntProperty(options={"HIDDEN"})
    what: StringProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, context, p):
        return {"STEER": "All wheels of this axle steer, or none", "NO": "This axle only rolls", "4WD": "Driven when the player switches to four-wheel drive (G)", "YES": "Always driven",
                "COPY": "The same axle again behind this one", "REMOVE": "Takes this axle's wheels away", "STRAIGHT": "Turns its wheels until they run true", "PICK": "Selects the whole axle, with its wheels and parts", "MOVE": "Moves the whole axle forwards or back with the mouse. Click to let go, Esc puts it back",
                "JOIN": "The selected part moves along with this axle", "LEAVE": "The selected part stays where it is when this axle moves",
                "LIKE": "Gives the wheels on both sides the same distance from the middle and the same height"}.get(p.what, "")

    def invoke(self, context, event):
        if self.what != "MOVE" or context.area is None:
            return self.execute(context)
        r = self.execute(context)
        if r == {"FINISHED"}:
            win = next((q for q in context.area.regions if q.type == "WINDOW"), None)
            with context.temp_override(region=win):
                bpy.ops.transform.translate("INVOKE_DEFAULT", orient_type="GLOBAL", constraint_axis=(True, False, False))
        return r

    def execute(self, context):
        sc = context.scene
        sc.ddm.axle = max(0, self.index)
        if self.what == "PICK":
            ws = wheels_at(Vehicle(sc), self.index)
            ops.only(context, group(sc, ws, False))
            return {"FINISHED"} if ws else {"CANCELLED"}
        moving.rest(sc)
        v = Vehicle(sc)
        ws = wheels_at(v, self.index)
        if not ws:
            return {"CANCELLED"}
        k = self.what
        if k == "MOVE":
            G = group(sc, ws)
            ops.refresh(sc)
            ops.only(context, G)
            return {"FINISHED"}
        if k in ("JOIN", "LEAVE"):
            for o in loose(v):
                if o.select_get():
                    o.ddm.axle_in, o.ddm.axle_of = ("YES", ws[0]) if k == "JOIN" else ("NO", None)
            view.redraw()
            return {"FINISHED"}
        if k == "STEER":
            on = not all(w.ddm.steer for w in ws)
            for w in ws:
                w.ddm.steer = on
        elif k in ("NO", "4WD", "YES"):
            for w in ws:
                w.ddm.drive = k
        elif k == "COPY":
            if len(v.wheels()) + len(ws) > 16:
                self.report({"WARNING"}, "The game takes 16 wheels at most")
                return {"CANCELLED"}
            xs, r = v.axles(), max(w.ddm.radius for w in ws)
            gap = r * 2.5
            if self.index + 1 < len(xs):                     # between two axles there may be less room
                gap = min(gap, xs[self.index] - xs[self.index + 1] - r * 2.05)
            if gap < r * 2.05:                               # no room: behind the last one
                gap = xs[self.index] - xs[-1] + r * 2.5
            ws = copy(sc, ws, -gap)
        elif k == "REMOVE":
            gone = {x for w in group(sc, ws) for x in [w] + [c for c in w.children_recursive if c.ddm.role == "NONE"]}
            for w in ws:
                for c in list(w.children):
                    if c not in gone:
                        attach(c, v.frame, world_of(c))
            bpy.data.batch_remove(list(gone))
            ws = []
        elif k == "STRAIGHT":
            for w in ws:
                straighten(sc, w)
        elif k == "LIKE":
            y = sum(abs(wheel_centre(w).y) for w in ws) / len(ws)
            x, z = (sum(wheel_centre(w)[i] for w in ws) / len(ws) for i in (0, 2))
            for w in ws:
                c = wheel_centre(w)
                attach(w, w.parent, Matrix.Translation(Vector((x, math.copysign(y, c.y) if abs(c.y) > .05 else 0, z)) - c) @ world_of(w))
        ops.refresh(sc)
        if ws:
            ops.only(context, group(sc, ws, False) if k == "COPY" else ws)
            sc.ddm.axle = index_of(Vehicle(sc), ws[0])
        return {"FINISHED"}


def register():
    bpy.utils.register_class(DDM_OT_axle)


def unregister():
    bpy.utils.unregister_class(DDM_OT_axle)
