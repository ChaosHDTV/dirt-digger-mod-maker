# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads the vehicle out of the Blender scene: which object is which part, what hangs on what, sizes, weights, cylinders."""
import json
import math
import re

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import keys, rules
from .props import BODY, MESHY

AX = {"x": Vector((1, 0, 0)), "y": Vector((0, 1, 0)), "z": Vector((0, 0, 1))}
GEOMETRY = {"MESH", "CURVE", "SURFACE", "FONT", "META"}


def up(o):
    while o is not None:
        yield o
        o = o.parent


def owner(o):
    """The part an object belongs to: itself, or the nearest part above it."""
    for p in up(o):
        if p.ddm.role in BODY:
            return p
    return None


def safe(name):
    return "".join(c if c.isalnum() and c.isascii() or c in "_-" else "_" for c in name) or "Part"


class Vehicle:
    """A snapshot of the scene. Cheap to make: no mesh is read until it is asked for."""
    def __init__(self, scene):
        self.scene, self.s = scene, scene.ddm
        self.objects = [o for o in scene.objects]
        self.by = {}
        for o in self.objects:
            self.by.setdefault(o.ddm.role, []).append(o)
        for v in self.by.values():
            v.sort(key=lambda o: o.name)
        f = self.by.get("FRAME", [])
        self.frame = f[0] if f else None
        self.kids = {}
        for o in self.objects:
            b = owner(o)
            if b is not None:
                self.kids.setdefault(b, []).append(o)
        self._hinge = {}
        for h in self.by.get("HINGE", []):
            if h.ddm.target is not None:
                self._hinge.setdefault(h.ddm.target, h)

    def tag(self, o):
        """The object's name in the finished mod. Blender's .001 endings go, two equal names get a number."""
        if not hasattr(self, "_tag"):
            self._tag, used = {}, set()
            for q in sorted(self.objects, key=lambda q: q.name):
                n = safe(re.sub(r"\.\d{3}$", "", q.name))
                m, k = n, 2
                while m in used:
                    m, k = "%s_%d" % (n, k), k + 1
                used.add(m)
                self._tag[q] = m
        return self._tag.get(o) or safe(o.name)

    def role(self, *names):
        return [o for n in names for o in self.by.get(n, [])]

    def one(self, name):
        v = self.by.get(name, [])
        return v[0] if v else None

    def bed(self):
        """The bed, tipping or fixed. Without one it is the frame."""
        return self.one("BED") or next((o for o in self.by.get("NONE", []) if o.ddm.fixed == "BED"), None) or self.frame

    def deck(self):
        """What things stand on: the bed or a flat deck. Without one it is the frame."""
        b = self.bed()
        return b if b is not self.frame else next((o for o in self.by.get("NONE", []) if o.ddm.fixed == "DECK"), None) or b

    def hinge(self, body):
        return self._hinge.get(body)

    def physics(self, o):
        return o.ddm.role in ("FRAME", "BED", "MOVING") or (o.ddm.role == "GATE" and o.ddm.gate == "FREE")

    def parts(self):
        """Every part of the finished vehicle, the frame first, parents before children."""
        out = [o for o in self.role("FRAME", "BED", "GATE", "MOVING", "WHEEL", "STEERWHEEL", "JACKLEG", "TRACKLINK", "TRACKWHEEL", "RAMMESH", "RAMOWN") if o.ddm.role != "RAMOWN" or self.ram_of(o)]
        return sorted(out, key=lambda o: (0 if o is self.frame else 1, sum(1 for _ in up(o)), o.name))

    def ram_of(self, mesh):
        for a in self.by.get("RAM_A", []):
            if mesh in (a.ddm.own_tube, a.ddm.own_rod):
                return a
        return None

    def parent_part(self, o):
        """The solid part another part hangs on."""
        p = o.parent
        for q in up(p):
            if q.ddm.role in BODY and (self.physics(q)):
                return q
        return self.frame if o is not self.frame else None

    def details(self, body):
        """The objects whose shape makes up a part."""
        out = []
        for o in self.kids.get(body, []) if body.ddm.role in BODY else [body] + list(body.children_recursive):      # a fixed bed is part of the frame
            if (o is body or o.ddm.role in MESHY) and o.type in GEOMETRY and not o.hide_render:
                out.append(o)
        return out

    # ---- shapes
    def depsgraph(self):
        """Blender's evaluated scene (modifiers applied), also when another scene is on screen."""
        if getattr(self, "_dg", None) is None:
            vl = bpy.context.view_layer if bpy.context.scene == self.scene else self.scene.view_layers[0]
            vl.update()
            self._dg = vl.depsgraph
        return self._dg

    def corners(self, body):
        """World triangles (n, 3, 3) of a part, details and modifiers included."""
        if not hasattr(self, "_tri"):
            self._tri = {}
        if body in self._tri:
            return self._tri[body]
        dg, res = self.depsgraph(), []
        for o in self.details(body):
            e = o.evaluated_get(dg)
            try:
                m = e.to_mesh()
            except RuntimeError:
                m = None
            if m is None:
                continue
            m.calc_loop_triangles()
            a, t = np.empty(len(m.vertices) * 3, "f4"), np.empty(len(m.loop_triangles) * 3, "i4")
            m.vertices.foreach_get("co", a)
            m.loop_triangles.foreach_get("vertices", t)
            e.to_mesh_clear()
            res.append(apply(o.matrix_world, a.reshape(-1, 3))[t].reshape(-1, 3, 3))
        self._tri[body] = np.concatenate(res) if res else np.zeros((0, 3, 3), "f4")
        return self._tri[body]

    def points(self, body):
        return self.corners(body).reshape(-1, 3)

    # ---- wheels
    def wheels(self):
        """Front to back, left before right."""
        return sorted(self.by.get("WHEEL", []), key=lambda w: (-round(wheel_centre(w).x, 2), -wheel_centre(w).y))

    def axles(self):
        """[x], front to back; wheels within 25 cm count as one axle."""
        xs = []
        for w in self.wheels():
            x = wheel_centre(w).x
            if not xs or abs(xs[-1] - x) > .25:
                xs.append(x)
        return xs

    def front_back(self):
        """(mean x of the front group, mean x of the rear group), as the game's wheelbase wants it."""
        xs = self.axles()
        if not xs:
            return 0.0, 0.0
        if len(xs) == 1:
            return xs[0], xs[0]
        mid = (xs[0] + xs[-1]) / 2
        st = sorted({round(wheel_centre(w).x, 2) for w in self.wheels() if w.ddm.steer}, reverse=True)
        lead = []                                            # the steered axles in front of the first one that doesn't steer
        for x in xs:
            if not any(abs(x - y) < .3 for y in st):
                break
            lead.append(x)
        f = lead if lead and self.s.kind == "wheeled" and len(lead) < len(xs) and max(lead) > mid else [x for x in xs if x > mid]
        r = [x for x in xs if all(abs(x - y) > .25 for y in f)] or [xs[-1]]
        return sum(f) / len(f), sum(r) / len(r)

    def is_front(self, w):
        f, r = self.front_back()
        x = wheel_centre(w).x
        return self.s.kind == "wheeled" and abs(x - f) < abs(x - r)

    def axle_of(self, w):
        """The wheels that share an axle with this one, itself included."""
        x = wheel_centre(w).x
        return [q for q in self.wheels() if abs(wheel_centre(q).x - x) <= .25]

    def bends(self):
        """The upright hinge an articulated machine steers with, or None."""
        for h in self.role("HINGE"):
            t = h.ddm.target
            if h.ddm.axis == "z" and t is not None and self.parent_part(t) is self.frame and any(t in up(w) for w in self.role("WHEEL")):
                return h
        return None

    def steer_modes(self):
        """Front and rear wheels steer and nothing bends: the game offers all-wheel, front only and crab."""
        S = [self.is_front(w) for w in self.wheels() if w.ddm.steer]
        return self.s.kind == "wheeled" and True in S and False in S and self.bends() is None

    # ---- weights
    def mass(self):
        return sum(o.ddm.mass for o in self.parts() if self.physics(o))

    def com(self):
        c = self.one("COM")
        if c is not None:
            return c.matrix_world.translation.copy()
        f, r = self.front_back()
        rad = max([w.ddm.radius for w in self.wheels()] or [.5])
        if self.s.kind == "trailer":
            return Vector(((f + r) / 2 + .3, 0, rad + .15))
        return Vector((r + (f - r) * .62, 0, rad * 1.6))

    def com_all(self, extra=0.0, at=None):
        """Centre of weight of the whole vehicle, with an extra load if wanted."""
        m, p = 0.0, Vector()
        for o in self.parts():
            if self.physics(o):
                q = self.com() if o is self.frame else middle(o)
                m, p = m + o.ddm.mass, p + q * o.ddm.mass
        if extra and at is not None:
            m, p = m + extra, p + at * extra
        return p / m if m else Vector()

    def load_box(self):
        """(tail edge middle, length, width, height, its part) of the load box, or None."""
        b = self.one("LOAD")
        if b is None:
            return None
        s = b.matrix_world.to_scale()
        c = b.matrix_world.translation
        l, w, h = abs(s.x) * b.empty_display_size * 2, abs(s.y) * b.empty_display_size * 2, abs(s.z) * b.empty_display_size * 2
        return Vector((c.x - l / 2, c.y, c.z - h / 2)), l, w, h, owner(b)

    def load_point(self):
        b = self.load_box()
        if b:
            return b[0] + Vector((b[1] / 2, 0, b[3] * .5))
        f, r = self.front_back()
        return Vector((r + (f - r) * (.5 if self.s.kind == "trailer" else .2), 0, 1.5))

    def volume(self):
        b = self.load_box()
        return b[1] * b[2] * b[3] if b else 0.0

    # ---- ride
    def axle_loads(self, load=0.0):
        """(kg on one front wheel, kg on one rear wheel)"""
        f, r = self.front_back()
        ws = self.wheels()
        nf = sum(self.is_front(w) for w in ws)
        nr = len(ws) - nf
        c = self.com_all(load, self.load_point() if load else None)
        M = self.mass() + load
        if self.s.kind == "trailer" or not nf or not nr or abs(f - r) < .2:
            return M / max(1, len(ws)), M / max(1, len(ws))
        share = min(.95, max(.05, (c.x - r) / (f - r)))
        return M * share / nf, M * (1 - share) / nr

    def loads(self):
        """What the wheels carry empty and full."""
        return self.axle_loads(), self.axle_loads(self.s.payload)

    def springs(self, loads=None):
        """{wheel: (how far it can hang down, how far it can go up, how much the full load sinks it)} in metres, from where it is modelled."""
        s, (e, l) = self.s, loads or self.loads()
        sf, sr = self.ride((e, l))[:2]
        out = {}
        for w in self.wheels():
            i = 0 if self.is_front(w) else 1
            k = (sf, sr)[i]
            out[w] = (min(s.travel, k), s.travel, k * max(0, l[i] / max(e[i], 1.0) - 1))
        return out

    def ride(self, loads=None):
        s = self.s
        b = self.brakes()
        if not s.auto_ride:
            return s.static_front, s.static_rear, b[0], b[1]
        e, l = loads or self.loads()
        sag = s.sag
        # soft in front, where little of the load goes; the rear carries the load
        out = [max(.008, min(.16, sag * a / max(b_, 1.0))) for a, b_ in zip(e, l)]
        if s.kind == "trailer":
            out = [max(.008, sag * e[0] / max(l[0], 1.0))] * 2
        return round(out[0], 3), round(out[1], 3), b[0], b[1]

    def brakes(self, auto=None):
        """(front, rear) in Nm per axle: from the weight, or the numbers typed in. auto=True gives the worked out ones whatever the switch says."""
        s = self.s
        if not (s.auto_brake if auto is None else auto):
            return s.brake_front, s.brake_rear
        n = max(1, len(self.axles()))
        rad = max([w.ddm.radius for w in self.wheels()] or [.5])
        b = round(self.mass() * 9.3 * rad / n, -2)
        return b, b

    # ---- cylinders
    def ram(self, a):
        """Everything about one cylinder, worked out from its two ends and the hinge it turns. See Ram."""
        return Ram(self, a)

    def rams(self):
        return [Ram(self, a) for a in self.by.get("RAM_A", [])]


def wheel_centre(w):
    return w.matrix_world @ Vector(w.ddm.center)


def apply(m, pts):
    a = np.array(m, "f4")
    return pts @ a[:3, :3].T + a[:3, 3]


def middle(o):
    if o.type in GEOMETRY and len(o.bound_box):
        c = [Vector(v) for v in o.bound_box]
        return o.matrix_world @ (sum(c, Vector()) / 8)
    return o.matrix_world.translation.copy()


def axis_of(h):
    v = h.matrix_world.to_3x3() @ AX[h.ddm.axis]
    return v.normalized() if v.length > 1e-9 else AX[h.ddm.axis].copy()


def turn(h, deg):
    """World matrix that turns a part on its hinge by deg."""
    p = h.matrix_world.translation
    return Matrix.Translation(p) @ Matrix.Rotation(math.radians(deg), 4, axis_of(h)) @ Matrix.Translation(-p)


def labels(co, ed):
    """For every corner the number of the loose piece it belongs to."""
    lab = np.arange(len(co))
    for _ in range(400):                                     # every loose piece ends up with the number of its first corner
        low = np.minimum(lab[ed[:, 0]], lab[ed[:, 1]])
        new = lab.copy()
        np.minimum.at(new, ed[:, 0], low)
        np.minimum.at(new, ed[:, 1], low)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    return lab


def pieces(co, ed):
    """The points of every loose piece of a mesh."""
    lab = labels(co, ed)
    for k in np.unique(lab):
        yield co[lab == k]


def roundest(objs, crooked=False):
    """World points of the biggest round loose piece in some meshes: the tyre, whatever is joined to it. crooked: also one that faces another way."""
    best, size = None, 0
    for o in objs:
        if o.type != "MESH" or not len(o.data.vertices):
            continue
        n = len(o.data.vertices)
        co, ed = np.empty(n * 3, "f4"), np.empty(len(o.data.edges) * 2, "i4")
        o.data.vertices.foreach_get("co", co)
        o.data.edges.foreach_get("vertices", ed)
        for q in pieces(apply(o.matrix_world, co.reshape(-1, 3)), ed.reshape(-1, 2)):
            if len(q) < 12:
                continue
            if crooked:
                c = (q.min(0) + q.max(0)) / 2
                e, V = np.linalg.eigh(np.cov((q - c).T))
                i = 0 if e[1] - e[0] > e[2] - e[1] else 2
                s = q @ V[:, [k for k in range(3) if k != i]]
                a, b = np.ptp(s[:, 0]), np.ptp(s[:, 1])
                m = (s.min(0) + s.max(0)) / 2
                if a > size * 1.02 and abs(a - b) < .06 * a and np.hypot(*(s - m).T).max() < a * .53:
                    best, size = q, a
                continue
            a, b = np.ptp(q[:, 0]), np.ptp(q[:, 2])
            if a > size * 1.02 and abs(a - b) < .06 * a and np.hypot(q[:, 0] - (q[:, 0].min() + a / 2), q[:, 2] - (q[:, 2].min() + b / 2)).max() < a * .53:
                best, size = q, a                            # round: no corner lies outside the circle
    return best


def tyre(pts, best=None):
    """(centre, radius, width) of the tyre alone. Hub caps and bolts that stick out don't make it wider."""
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    r = float(max(hi[0] - lo[0], hi[2] - lo[2]) / 2)
    if best is not None and abs((hi[0] - lo[0]) - (hi[2] - lo[2])) > r * .06:
        pts = best                                           # something that isn't round hangs on it: an axle, a spring, a fender
        lo, hi = pts.min(0), pts.max(0)
        c = (lo + hi) / 2
        r = float(max(hi[0] - lo[0], hi[2] - lo[2]) / 2)
    out = pts[np.hypot(pts[:, 0] - c[0], pts[:, 2] - c[2]) > r * .85]
    y0, y1 = (float(out[:, 1].min()), float(out[:, 1].max())) if len(out) else (float(lo[1]), float(hi[1]))
    return Vector((float(c[0]), (y0 + y1) / 2, float(c[2]))), r, y1 - y0


def column_of(o):
    """(hub, the column's way towards the driver) of a steering wheel, both in the object's own space, measured from its rim."""
    fam = [o] + [c for c in o.children_recursive if c.ddm.role == "NONE"]
    best = None
    inv = o.matrix_world.inverted_safe()
    for q in fam:
        if q.type != "MESH" or not len(q.data.vertices):
            continue
        a = np.empty(len(q.data.vertices) * 3, "f4")
        q.data.vertices.foreach_get("co", a)
        ed = np.empty(len(q.data.edges) * 2, "i4")
        q.data.edges.foreach_get("vertices", ed)
        for P in pieces(apply(q.matrix_world, a.reshape(-1, 3)), ed.reshape(-1, 2)):
            if len(P) < 8:
                continue
            c = (P.min(0) + P.max(0)) / 2
            for _ in range(2):                               # the middle of a ring that stands at an angle
                w, V = np.linalg.eigh(np.cov((P - c).T))
                s = (P - c) @ V
                c = c + V @ ((s.min(0) + s.max(0)) / 2)
            e = np.ptp((P - c) @ V, axis=0)
            flat, round_ = e[0] < .4 * e[2], e[1] > .8 * e[2]
            k = (bool(flat and round_), float(e[2]))
            if best is None or k > best[0]:
                best = k, c, V[:, 0]
    if best is None:
        return Vector(), Vector((0, 0, 1))
    n = Vector(best[2].tolist())
    if n.dot(Vector((-.6, 0, 1))) < 0:
        n.negate()
    return inv @ Vector(best[1].tolist()), (inv.to_3x3() @ n).normalized()


def column(o):
    """(hub, the column's way towards the driver) in the world."""
    d = o.ddm
    c, n = (Vector(d.center), Vector(d.column)) if Vector(d.column).length > .5 else column_of(o)
    return o.matrix_world @ c, (o.matrix_world.to_3x3() @ n).normalized()


def wheel_box(o, pts):
    """(centre in world, radius, width) of a wheel from its points."""
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    return Vector([float(v) for v in c]), float(max(hi[0] - lo[0], hi[2] - lo[2]) / 2), float(hi[1] - lo[1])


class Ram:
    STEPS = 49

    def __init__(self, v, a):
        self.v, self.a = v, a
        self.b = a.ddm.partner
        self.bad = []
        self.hinge = self.moves = self.other = None
        d = a.ddm
        self.force = self.need = 0.0
        self.closed, self.stroke, self.bore, self.rod = d.closed, d.stroke, d.bore, d.rod
        self.reverse, self.pair, self.flow = d.flip, None, 0.0
        if self.b is None:
            self.bad.append("its rod end is missing")
            return
        self.A, self.B = a.matrix_world.translation.copy(), self.b.matrix_world.translation.copy()
        self.from_part, self.to_part = v_owner(v, a), v_owner(v, self.b)
        if self.from_part is None or self.to_part is None or self.from_part is self.to_part:
            self.bad.append("both ends sit on the same part, so it can't move anything")
            return
        self.hinge, self.moves = v.hinge(self.to_part), self.to_part
        if self.hinge is None:
            self.hinge, self.moves = v.hinge(self.from_part), self.from_part
        if self.hinge is None:
            self.bad.append("neither of its two parts has a hinge")
            return
        h = self.hinge.ddm
        self.angles = [h.lo + (h.hi - h.lo) * i / (self.STEPS - 1) for i in range(self.STEPS)]
        self.lengths = [self.length(q) for q in self.angles]
        self.rest = self.length(0)
        lo, hi = min(self.lengths), max(self.lengths)
        if d.closed <= 0 or d.auto_size:
            self.closed, self.stroke = round(max(.05, lo - .004), 4), round(hi - lo + .008, 4)
        d1 = [y - x for x, y in zip(self.lengths, self.lengths[1:])]
        if not (all(x > 0 for x in d1) or all(x < 0 for x in d1)):
            self.bad.append("DEAD")
        # which way is "up": away from the pose it was modelled in
        far = h.lo if abs(h.lo) > abs(h.hi) else h.hi
        self.far = far
        self.grows = self.length(far) > self.rest
        if d.auto_size:                                      # a tipping key lifts; on every other lever plus pushes the cylinder out (the game turns boom, bucket and steer)
            self.reverse = d.flip if (self.grows or not tipping(a)) else not d.flip
        self._size()

    def place(self, end, deg):
        """Where an end is when the part stands at deg."""
        p = self.A if end is self.a else self.B
        part = self.from_part if end is self.a else self.to_part
        return turn(self.hinge, deg) @ p if part is self.moves else p.copy()

    def length(self, deg):
        return (self.place(self.b, deg) - self.place(self.a, deg)).length

    def arm(self, deg):
        """Lever arm in metres: how far past the hinge the cylinder pushes."""
        e = .05
        return abs(self.length(deg + e) - self.length(deg - e)) / math.radians(2 * e)

    def _partners(self):
        n = 0
        for o in self.v.by.get("RAM_A", []):
            b = o.ddm.partner
            if b is None or keys.ram_lever(o) != keys.ram_lever(self.a):
                continue
            p, q = v_owner(self.v, o), v_owner(self.v, b)
            if {p, q} == {self.from_part, self.to_part}:
                n += 1
        return max(1, n)

    def lifted(self, load=True):
        """[(kg, point)] the cylinder has to hold up."""
        v, todo = self.v, [self.moves]
        out = [(self.moves.ddm.mass, middle(self.moves))]
        for o in v.parts():
            if o is not self.moves and v.physics(o) and self.moves in up(o):
                out.append((o.ddm.mass, middle(o)))
        b = v.load_box()
        if load and b and b[4] is not None and (b[4] is self.moves or self.moves in up(b[4])):
            out.append((v.volume() * 1.2 * v.s.dirt * 1000, b[0] + Vector((b[1] / 2, 0, b[3] / 2))))
        return out

    def _size(self):
        v, d = self.v, self.a.ddm
        n = self._partners()
        self.count = n
        self.pair = "parallel" if n == 2 else None
        ax, p0 = axis_of(self.hinge), self.hinge.matrix_world.translation
        need = 0.0
        self.min_arm = 9.0
        for q in [self.far * k / 12 for k in range(13)]:
            arm = self.arm(q)
            self.min_arm = min(self.min_arm, arm)
            m = 0.0
            T = turn(self.hinge, q)
            for kg, pt in self.lifted():
                m += (T @ pt - p0).cross(Vector((0, 0, -9.81 * kg))).dot(ax)
            need = max(need, abs(m) / max(arm, .02))
        self.need = need / n
        pa = v.s.pressure * 1e5
        if d.auto_size:
            self.bore = round(min(.6, max(.04, math.sqrt(self.need * 1.8 / pa / math.pi * 4))), 3)
            self.rod = round(self.bore * .72, 3)
        self.force = pa * math.pi / 4 * self.bore ** 2
        self.flow = round(math.pi / 4 * self.bore ** 2 * self.stroke / d.seconds, 9)

    @property
    def ok(self):
        return not [b for b in self.bad if b != "DEAD"]


def tipping(a):
    """Is this cylinder on a tipping lever (R lifts, however it has to move for that)?"""
    return keys.GROUP.get(keys.ram_lever(a)) == "tip"


def v_owner(v, o):
    for p in up(o.parent):
        if v.physics(p):
            return p
    return None


def extra(o):
    try:
        return json.loads(o.ddm.extra) if o.ddm.extra else {}
    except ValueError:
        return {}
