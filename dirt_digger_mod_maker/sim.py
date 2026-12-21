# SPDX-License-Identifier: GPL-3.0-or-later
"""The playtest's physics: an approximation of how the game drives a mod vehicle, fed with the numbers of the finished spec sheet.
Springs, tyres with grip limits, engine, gearbox, brakes, trailer, hydraulics with real force limits, and dirt that slides.
Only maths here, nothing is drawn, so it also runs in tests without a window. x forward, y left, z up, metres, kg, seconds."""
import math

import numpy as np
from mathutils import Matrix, Quaternion, Vector

from . import land, rules

G = 9.81
STEP = 1 / 240
GRIP = .80
REPOSE = math.radians(34)
SLIDE = math.radians(27)                                     # dirt on the steel floor
AX = {"x": Vector((1, 0, 0)), "y": Vector((0, 1, 0)), "z": Vector((0, 0, 1))}


def clamp(x, a, b):
    return a if x < a else b if x > b else x


def smooth(x):
    x = clamp(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


# ---------------------------------------------------------------- the ground
class Pile:
    """A patch of dirt on the ground."""
    N, C = 56, .25

    def __init__(self, world, x, y):
        self.x0, self.y0 = x - self.N * self.C / 2, y - self.N * self.C / 2
        self.h = np.zeros((self.N, self.N))
        c = (np.arange(self.N) + .5) * self.C
        self.base = np.array([[world.bare(self.x0 + a, self.y0 + b) for b in c] for a in c])
        self.awake, self.version = 0, 0

    def holds(self, x, y, edge=1.0):
        s = self.N * self.C
        return edge < x - self.x0 < s - edge and edge < y - self.y0 < s - edge

    def at(self, x, y):
        i, j = int((x - self.x0) / self.C), int((y - self.y0) / self.C)
        return float(self.h[i, j]) if 0 <= i < self.N and 0 <= j < self.N else 0.0

    def add(self, x, y, vol):
        i, j = clamp(int((x - self.x0) / self.C), 1, self.N - 2), clamp(int((y - self.y0) / self.C), 1, self.N - 2)
        self.h[i, j] += vol * .5 / self.C ** 2
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            self.h[i + a, j + b] += vol * .125 / self.C ** 2
        self.awake = 90

    def settle(self, n=3):
        if self.awake <= 0:
            return
        self.awake -= 1
        self.version += 1
        lim = math.tan(REPOSE) * self.C
        for _ in range(n):
            for ax in (0, 1):
                S = self.base + self.h
                a, b = (slice(None, -1), slice(None)) if ax == 0 else (slice(None), slice(None, -1)), (slice(1, None), slice(None)) if ax == 0 else (slice(None), slice(1, None))
                d = S[a] - S[b]
                f = np.where(d > lim, np.minimum((d - lim) * .25, self.h[a] * .5), np.where(d < -lim, -np.minimum((-d - lim) * .25, self.h[b] * .5), 0))
                self.h[a] -= f
                self.h[b] += f


class World:
    """The work site (land.py) and the test track (track.py) with the dirt that lies on it."""
    def __init__(self, flat=False):
        self.flat, self.piles = flat, []
        self.delivered = 0.0                                 # m3 that went into the crusher

    def bare(self, x, y):
        return 0.0 if self.flat else land.ground(x, y)

    def surface(self, x, y):
        return (GRIP, .014) if self.flat else land.surface(x, y)

    def height(self, x, y):
        h = self.bare(x, y)
        for p in self.piles:
            h += p.at(x, y)
        return h

    def normal(self, x, y):
        e = .15
        if self.flat and not self.piles:
            return Vector((0, 0, 1))
        return Vector((self.height(x - e, y) - self.height(x + e, y), self.height(x, y - e) - self.height(x, y + e), 2 * e)).normalized()

    def pour(self, x, y, vol):
        a, b, c, d = land.HOPPER
        if not self.flat and a < x < b and c < y < d:
            self.delivered += vol
            return None
        for p in self.piles:
            if p.holds(x, y):
                p.add(x, y, vol)
                return p
        if len(self.piles) > 11:
            self.piles.pop(0)
        p = Pile(self, x, y)
        self.piles.append(p)
        p.add(x, y, vol)
        return p


# ---------------------------------------------------------------- dirt in a bed
class Bed:
    def __init__(self, car, b):
        self.L, self.W, self.H, self.lip = b["length"], b["width"], b["height"], b.get("tail_lip", .05)
        self.part = b.get("body") or car.root
        M = car.places[b["node"]]
        self.o = M.translation.copy()
        t = b.get("tip") or {}
        self.tipped, self.pin = bool(t), t.get("pin")
        self.open_at, self.max = t.get("tail_open_deg", 6), t.get("max_deg", 45)
        self.control, self.lever = t.get("control", "hold"), t.get("lever", "tip")       # how a trailer's keys tip it: "hold" or "press"
        g = b.get("tailgate") or {}
        self.gate = g.get("body")
        self.gate_max = g.get("max_deg", 100)
        self.swing = g.get("swing", "free")                  # "free": hangs free from the first degree; "tail": held shut until the bed tips past open_at
        self.nx, self.ny = max(6, int(round(self.L / .22))), max(4, int(round(self.W / .22)))
        self.dx, self.dy = self.L / self.nx, self.W / self.ny
        self.h = np.zeros((self.nx, self.ny))
        self.locked = bool(g.get("locked")) and bool(self.gate)      # the tailgate lock, key Z; the sheet may start it locked
        self.version = 0
        self.out = []                                        # [(x, y in the bed, volume)] that fell out in the last frame
        self.X, self.Y = np.meshgrid((np.arange(self.nx) + .5) * self.dx, (np.arange(self.ny) + .5) * self.dy - self.W / 2, indexing="ij")

    @property
    def volume(self):
        return float(self.h.sum()) * self.dx * self.dy

    def middle(self):
        """Centre of the load in the vehicle's own space (bed down)."""
        s = float(self.h.sum())
        if s < 1e-9:
            return self.o + Vector((self.L / 2, 0, 0))
        return self.o + Vector((float((self.h * self.X).sum()) / s, float((self.h * self.Y).sum()) / s, float((self.h ** 2).sum()) / s / 2))

    def fill(self, vol, along):
        """A bucket's worth falls in at a place along the bed (0 tail, 1 front)."""
        w = np.exp(-((self.X - along * self.L) / .45) ** 2 - (self.Y / (self.W * .28)) ** 2)
        self.h += w / w.sum() * vol / (self.dx * self.dy)
        self.version += 1

    def settle(self, up, dt, gate_open):
        """Moves the dirt. up: the world's up, seen from the bed."""
        self.out = []
        if float(self.h.max()) < 1e-4:
            return
        k = min(1.0, dt * 60)
        before = self.h.copy()
        z = max(.15, up.z)
        tx, ty = up.x / z, up.y / z                          # how the surface has to tilt in the bed to be level in the world
        for _ in range(3):
            for ax, d, t in ((0, self.dx, tx), (1, self.dy, ty)):
                a, b = ((slice(None, -1), slice(None)), (slice(1, None), slice(None))) if ax == 0 else ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))
                thin, e = np.minimum(self.h[a], self.h[b]) < .05, math.atan(t)
                (d1, d2), (s1, s2) = ([(math.tan(clamp(g - e, -1.3, 1.3)) + t) * d, (math.tan(clamp(g + e, -1.3, 1.3)) - t) * d] for g in (REPOSE, SLIDE))
                down, back = np.where(thin, s1, d1), np.where(thin, s2, d2)
                q = self.h[b] - self.h[a] + t * d             # more than the limit: it runs from b to a
                f = np.where(q > down, np.minimum((q - down) * .30 * k, self.h[b] * .35), np.where(q < -back, -np.minimum((-q - back) * .30 * k, self.h[a] * .35), 0))
                self.h[b] -= f
                self.h[a] += f
            # over the edges
            sill = self.lip if gate_open else self.H
            for idx, edge, t, d in (((0, slice(None)), sill, tx, self.dx), ((-1, slice(None)), self.H + .10, -tx, self.dx), ((slice(None), 0), self.H, ty, self.dy), ((slice(None), -1), self.H, -ty, self.dy)):
                row = self.h[idx]
                over = row + t * d * .5 - edge
                lim = 0.0 if gate_open and idx[0] == 0 and t > math.tan(SLIDE) * .9 else math.tan(REPOSE) * d * .5
                f = np.where(over > lim, np.minimum((over - lim) * .5 * k, row * .5), 0)
                if f.any():
                    self.h[idx] = row - f
                    xs, ys = self.X[idx], self.Y[idx]
                    for x, y, v in zip(xs, ys, f):
                        if v > 1e-6:
                            out = Vector((x, y, edge))
                            if idx[0] == 0 and isinstance(idx[1], slice):
                                out.x = -.12
                            elif idx[0] == -1:
                                out.x = self.L + .2
                            else:
                                out.y = (self.W / 2 + .2) * (1 if y > 0 else -1)
                            self.out.append((out, float(v) * self.dx * self.dy))
        if np.abs(self.h - before).max() > 2e-4:
            self.version += 1


# ---------------------------------------------------------------- one vehicle
class Ram:
    def __init__(self, car, name, c, sheet):
        self.name, self.lever = name, c.get("lever", "tip")
        self.A, self.B = car.places[c["from"]].translation.copy(), car.places[c["to"]].translation.copy()
        self.pa, self.pb = c.get("from_body") or car.place_part[c["from"]], c.get("to_body") or car.place_part[c["to"]]
        self.reverse = bool(c.get("reverse"))
        self.area = math.pi / 4 * c["bore"] ** 2
        self.ring = self.area - math.pi / 4 * c.get("rod", 0) ** 2
        self.push = self.area * sheet.get("system_pressure", 2e7)
        self.pull = self.ring * sheet.get("system_pressure", 2e7)
        self.closed, self.stroke = c["closed"], c["stroke"]
        self.flow = c.get("spool_flow") or sheet.get("pump_flow", .002) / 3
        j = car.joint.get(self.pb) or car.joint.get(self.pa)
        self.joint, self.child_b = j, j is not None and j is car.joint.get(self.pb)
        self.tube, self.rod = c.get("barrel"), c.get("rod_mesh")
        self.heavy, self.load = False, 0.0                   # force it holds now / what it can

    def length(self, th):
        j = self.joint
        R = Matrix.Rotation(th, 3, j.axis)
        a, b = self.A, self.B
        if self.child_b:
            b = j.p + R @ (b - j.p)
        else:
            a = j.p + R @ (a - j.p)
        return (b - a).length

    def slope(self, th):
        return (self.length(th + .002) - self.length(th - .002)) / .004


class Joint:
    def __init__(self, name, part, parent, axis, p, lo, hi, start):
        self.name, self.part, self.parent, self.axis, self.p = name, part, parent, axis.normalized(), p
        self.lo, self.hi = math.radians(lo), math.radians(hi)
        self.th, self.om = math.radians(start), 0.0
        self.rams, self.game_gate = [], False
        self.roll, self.roll_max = 0.0, 0.0                  # an articulated machine's frames roll against each other (rad)
        self.motor, self.goal, self.down = None, None, False


class Wheel:
    __slots__ = ("p", "r", "w", "part", "steer", "driven", "front", "mesh", "spin", "angle", "x", "xlast", "bx", "by", "N", "load0", "k", "c", "kt", "brake", "park", "delta", "air", "slip", "mate", "most", "raw", "rock", "torque", "dirt", "static")


def outline(Q, lo, hi):
    """The real points of a model that stick out most: its corners, its sides, and the lowest ones along its length.
    A box round everything would pull one low foot over the whole length."""
    size = np.maximum(hi - lo, .01)
    S = (Q - (lo + hi) / 2) / size
    pick = {int((S @ np.array((x, y, z))).argmax()) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if x or y or z}
    part = np.minimum(((Q[:, 0] - lo[0]) / size[0] * 6).astype(int), 5)
    for i in range(6):
        for side in (Q[:, 1] >= 0, Q[:, 1] < 0):
            J = np.flatnonzero((part == i) & side)
            if len(J):
                pick.add(int(J[Q[J, 2].argmin()]))
    return [Vector(Q[i].tolist()) for i in sorted(pick)]


class Car:
    """One vehicle built from a finished pack (build.compile_scene)."""
    def __init__(self, pack, world, x=0.0, y=0.0, yaw=0.0, dirt=1.9):
        s = self.sheet = pack.sheet
        self.pack, self.world, self.dirt = pack, world, dirt * 1000
        m = s["machine"]
        self.kind, self.name = s["kind"], s["name"]
        self.places = {k: M for k, (p, M) in pack.places.items()}
        self.place_part = {k: p for k, (p, M) in pack.places.items()}
        B = s["bodies"]
        self.root = next(k for k, b in B.items() if not b.get("parent"))
        self.parent = {k: b.get("parent") for k, b in B.items()}
        self.order = []
        left = list(B)
        while left:
            for k in list(left):
                if self.parent[k] is None or self.parent[k] in self.order or self.parent[k] not in B:
                    self.order.append(k)
                    left.remove(k)
        # joints
        self.joint = {}
        for n, p in s["pins"].items():
            M = self.places[n]
            lo, hi = p.get("limits_deg") or (-180, 180)
            self.joint[p["child"]] = Joint(n, p["child"], p["parent"], M.to_3x3() @ AX[p.get("axis", "y")], M.translation.copy(), lo, hi, p.get("start_deg", 0))
            self.joint[p["child"]].motor = p.get("motor")
            if abs(AX[p.get("axis", "y")].z) > .7:
                self.joint[p["child"]].roll_max = math.radians(clamp(p.get("roll_deg") or 0, 0, 30))
        self.ramps = [j for j in self.joint.values() if j.motor and j.name in (s.get("ramps") or {}).get("pins", ())]
        self.smode, self.wound = "ALL", 0.0                  # which wheels steer; how far the support leg is wound up
        sw = s.get("steering_wheel")
        self.hub = None
        if sw and sw["body"] in pack.matrix:
            M = pack.matrix[sw["body"]]
            n = (M.to_3x3() @ Vector((0, 0, 1))).normalized()
            self.hub = sw["body"], M.translation.copy(), n if n.dot(Vector((-.6, 0, 1))) > 0 else -n, sw.get("turns", 1.5)
        self.bed = Bed(self, s["bed"]) if s.get("bed") else None
        if self.bed and self.bed.gate in pack.matrix:
            g = self.bed.gate
            M = pack.matrix[g]
            j = self.joint[g] = Joint("tailgate", g, self.parent[g], Vector((0, 1, 0)), M.translation.copy(), 0, self.bed.gate_max, 0)
            j.game_gate = True
        # weights and sizes of the parts, as modelled
        self.mass0, self.com0, self.ext, self.feet = {}, {}, {}, {}
        for k, b in B.items():
            sh = pack.shapes.get(k)
            if sh is not None and len(sh.pos):
                a = np.array(pack.matrix[k], "f4")
                q = sh.pos @ a[:3, :3].T + a[:3, 3]
                lo, hi = q.min(0), q.max(0)
                self.feet[k] = outline(q, lo, hi)
            else:
                lo = hi = np.array(pack.matrix[k].translation)
            self.ext[k] = (Vector(lo.tolist()), Vector(hi.tolist()))
            if b.get("mass_kg"):
                self.mass0[k] = b["mass_kg"]
                self.com0[k] = (self.ext[k][0] + self.ext[k][1]) / 2
        if m.get("com"):
            self.com0[self.root] = Vector(m["com"])
        self.rams = []
        for n, c in s["cylinders"].items():
            r = Ram(self, n, c, s)
            if r.joint is not None:
                r.joint.rams.append(r)
                self.rams.append(r)
        h = s.get("hitch") or {}
        self.legbody, self.stow = h.get("jack_leg") if h.get("jack_leg") in B else None, clamp(h.get("jack_stow_m") or 0, 0, .6)
        self.has_low = bool(m.get("low_range"))
        self.D = {}
        self.pose()
        # wheels
        su, br = m.get("suspension") or {}, m.get("brake_nm") or 10000
        bf, bb = (br.get("front", 10000), br.get("rear", 10000)) if isinstance(br, dict) else (br, br)
        self.wheels = []
        for q in s["wheels"]:
            w = Wheel()
            w.p = self.places[q["node"]].translation.copy()
            w.part = q.get("frame") or self.place_part[q["node"]]
            w.r, w.w = q.get("radius") or m.get("wheel_radius", .5), q.get("width") or m.get("tyre_width", .3)
            w.steer, w.front = bool(q.get("steer")) and self.kind == "wheeled", q.get("axle") == "front"
            w.driven = {"4wd": 1, True: 2}.get(q.get("driven"), 0)
            w.mesh = q.get("mesh")
            w.spin = w.angle = w.x = w.xlast = w.bx = w.by = w.delta = w.slip = w.torque = w.dirt = 0.0
            w.N, w.air = 0.0, False
            w.mate, w.most, w.raw, w.rock = None, math.radians(q.get("oscillate_deg") or 0), 0.0, 0.0
            self.wheels.append(w)
        for w in self.wheels:                                # the two wheels of an axle that rocks
            if w.most:
                w.mate = next((q for q in self.wheels if q is not w and q.most and q.part == w.part and abs(q.p.x - w.p.x) < .3 and q.p.y * w.p.y < 0), None)
        for w in self.wheels:
            w.most = math.tan(w.most) * abs(w.p.y)
        self.refresh()
        self.M0 = self.M
        xs = sorted({round(w.p.x, 1) for w in self.wheels})
        self.xf, self.xr = max(xs), min(xs)
        self._share(su)
        for w in self.wheels:
            n = max(1, len({round(q.p.x, 1) for q in self.wheels if q.front == w.front}))
            each = 2.0
            w.brake = (bf if w.front else bb) / each
            w.park = 0.0 if w.front and any(not q.front for q in self.wheels) else (m.get("park_brake_nm") or bb) / each
        self.inertia_w = su.get("wheel_inertia", 20)
        self.travel = su.get("travel", .13)
        self.drag = .6 * (m.get("drag_area") or 3)
        # engine
        self.engine = None
        if self.kind == "wheeled":
            d = rules.DRIVES["PICKUP"]
            e = m.get("engine") or {}
            self.engine = dict(power=e.get("power_w") or e.get("power") or d["kw"] * 1000, peak=e.get("peak_torque_nm") or d["nm"], rpm=e.get("max_rpm") or d["rpm"], idle=e.get("idle_rpm") or d["idle"],
                               band=e.get("peak_rpm") or d["peak"], friction=e.get("friction_nm") or d["friction"], inertia=e.get("inertia") or d["inertia"])
            c = m.get("converter") or {}
            self.conv = (c.get("stall_rpm") or min(d["conv"][0], self.engine["rpm"] * .7), c.get("stall_ratio", 1.9), c.get("coupling_sr", .87), c.get("lockup_kmh", 15))
            self.gears, self.rev, self.final, self.low = m.get("gears") or d["gears"], m.get("reverse") or d["reverse"], m.get("final_drive") or d["final"], m.get("low_range") or d["low"]
            self.limit = (m.get("road_speed_limit_kmh") or 140) / 3.6
            self.max_steer, self.steer_ratio = math.radians(m.get("max_steer_deg") or 34), m.get("steer_ratio") or 15
        self.rpm, self.gear, self.mode, self.shift, self.steer, self.backing = (self.engine or {}).get("idle", 0), 1, "2WD", 0.0, 0.0, False
        self.throttle = self.brake = 0.0
        self.pump = s.get("pump_flow", .01)
        # where it is
        z = world.height(x, y)
        self.q = Quaternion((0, 0, 1), yaw)
        self.o = Vector((x, y, z))
        self.v, self.w = Vector(), Vector()
        self.points = self._points()
        P = [p for _, p in self.points] + [w.p for w in self.wheels]
        self.hull = (min(p.x for p in P), max(p.x for p in P), min(p.y for p in P), max(p.y for p in P), min(p.z for p in P))
        self.leg_down = False
        self.leg = None
        h = s.get("hitch")
        self.hitch_at = self.places[h["node"]].translation.copy() if h else None
        self.hitch_type = h.get("type", "ball") if h else None
        if h and h.get("jack"):
            p = self.places[h["jack"]].translation
            self.leg = Vector((p.x, p.y, 0.0))
        t = s.get("tow")
        self.tow_at = self.places[t["node"]].translation.copy() if t else None
        self.tow_type = t.get("type", "ball") if t else None
        self.say, self.say_t = "", 0.0
        self.pack, self.stopped, self.deep = pack, {}, {}
        self.parked = self.kind == "trailer"
        self.trailer_brake = 0.0
        self.x = self.o.copy()

    clash = None

    def turn(self, j, th):
        """Turns a part unless another one is in the way. False if it was stopped."""
        from . import clash
        if self.clash is None:
            S = {}
            for k in self.order:
                M = np.array(self.pack.matrix[k]) if k in self.pack.matrix else np.eye(4)
                S[k] = [(np.asarray(P, float).reshape(-1, 3) @ M[:3, :3].T + M[:3, 3], T) for P, T in self.pack.blocks.get(k, ())]
            self.clash = clash.Clash(S, self.parent)
            self.deep = self.clash.hits(self.D)
        a = j.th
        n = max(1, math.ceil(abs(th - a) / math.radians(1.2)))
        for i in range(1, n + 1):
            was = j.th
            j.th = a + (th - a) * i / n
            self.pose()
            h = self.clash.hits(self.D, j.part)
            w = clash.worse(h, self.deep)
            if w:
                j.th = was
                self.pose()
                o = clash.other(w[0], self.clash, j.part)
                self.stopped[j.part] = o
                return False
            s = self.clash.under(j.part)
            self.deep = {k: x for k, x in self.deep.items() if (k[0] in s) == (k[1] in s)} | h
        self.stopped.pop(j.part, None)
        return True

    # ---- weights
    def pose(self):
        """Where every part is, in the vehicle's own space, for the joint angles."""
        D = {}
        for k in self.order:
            U = D.get(self.parent[k]) or Matrix.Identity(4)
            j = self.joint.get(k)
            if j is not None and (abs(j.th) > 1e-7 or abs(j.roll) > 1e-7):
                U = U @ Matrix.Translation(j.p) @ Matrix.Rotation(j.th, 4, j.axis) @ (Matrix.Rotation(j.roll, 4, "X") if j.roll else Matrix.Identity(4)) @ Matrix.Translation(-j.p)
            if k == self.legbody and self.leg_z:
                U = U @ Matrix.Translation((0, 0, self.leg_z))
            D[k] = U
        self.D = D

    def refresh(self):
        """Weight, its middle and how hard the vehicle is to turn, after something moved."""
        items = [(m, self.D[k] @ self.com0[k], self.ext[k][1] - self.ext[k][0]) for k, m in self.mass0.items()]
        if self.bed:
            kg = self.bed.volume * self.dirt
            if kg > .5:
                items.append((kg, self.D[self.bed.part] @ self.bed.middle(), Vector((self.bed.L * .8, self.bed.W * .8, .5))))
            self.load = kg
        else:
            self.load = 0.0
        M = sum(i[0] for i in items)
        c = sum((i[1] * i[0] for i in items), Vector()) / M
        I = [[0.0] * 3 for _ in range(3)]
        for m, p, e in items:
            d = p - c
            for a, (b1, b2) in enumerate(((1, 2), (0, 2), (0, 1))):
                I[a][a] += m * (d[b1] ** 2 + d[b2] ** 2 + (e[b1] ** 2 + e[b2] ** 2) / 12)
            for a, b in ((0, 1), (0, 2), (1, 2)):
                I[a][b] -= m * d[a] * d[b]
                I[b][a] = I[a][b]
        self.M, self.c, self.Ib = M, c, Matrix(I)
        self.Ii = self.Ib.inverted()

    def _share(self, su):
        """Spring rates from the static sag of the empty vehicle, like the game does."""
        M, c = self.M, self.c
        f, r = [w for w in self.wheels if w.front], [w for w in self.wheels if not w.front]
        if f and r and self.kind == "wheeled":
            a, b = sum(w.p.x for w in f) / len(f), sum(w.p.x for w in r) / len(r)
            sh = clamp((c.x - b) / max(.2, a - b), .05, .95)
        else:
            sh = None
        for w in self.wheels:
            kg = M / len(self.wheels) if sh is None else M * sh / len(f) if w.front else M * (1 - sh) / len(r)
            w.load0 = kg * G
            w.static = max(.005, su.get("static_front" if w.front else "static_rear", .06))
            w.k = w.load0 / w.static
            w.c = 2 * su.get("damping", .38) * math.sqrt(w.k * kg)
            w.kt = max(w.load0, 3000) * 10 / .35

    def _points(self):
        """Corners that touch the ground when it rolls over or digs in."""
        out = []
        for k in self.mass0:
            if k in self.feet:
                out += [(k, p) for p in self.feet[k]]
                continue
            lo, hi = self.ext[k]
            for x in (lo.x, hi.x):
                for y in (lo.y, hi.y):
                    for z in (lo.z, hi.z):
                        out.append((k, Vector((x, y, z))))
        return out

    # ---- handy
    def rot(self):
        return self.q.to_matrix()

    def matrix(self):
        return Matrix.Translation(self.o) @ self.q.to_matrix().to_4x4()

    def at(self, p, part=None):
        if part is not None:
            p = self.D[part] @ p
        return self.o + self.q @ p

    @property
    def speed(self):
        return self.v.dot(self.q @ Vector((1, 0, 0)))

    @property
    def kmh(self):
        return self.speed * 3.6

    def bed_angle(self):
        j = self.joint.get(self.bed.part) if self.bed else None
        return math.degrees(abs(j.th)) if j else 0.0

    def tell(self, t, sec=3.0):
        self.say, self.say_t = t, sec

    # ---- hydraulics and loose flaps, once per frame
    def tilt(self, ws):
        """How steeply the ground slopes across these wheels, left up positive."""
        L, R = [w for w in ws if w.p.y > .05], [w for w in ws if w.p.y < -.05]
        if not L or not R:
            return 0.0
        g = lambda S: sum(self.world.bare(*self.at(self.D[w.part] @ w.p).xy) for w in S) / len(S)
        width = sum(w.p.y for w in L) / len(L) - sum(w.p.y for w in R) / len(R)
        return math.atan2(g(L) - g(R), max(.5, width))

    def roll_step(self, dt):
        """The hinge's roll: the rear frame leans to the slope its own wheels stand on, up to roll_deg, so each frame keeps its wheels down."""
        moved = False
        for k, j in self.joint.items():
            if j.roll_max <= 0:
                continue
            kids = [w for w in self.wheels if w.part == k or self._above(w.part, k)]
            rest = [w for w in self.wheels if w not in kids]
            if not kids or not rest:
                continue
            goal = clamp(self.tilt(kids) - self.tilt(rest), -j.roll_max, j.roll_max)
            new = j.roll + clamp(goal - j.roll, -.8 * dt, .8 * dt)
            if abs(new - j.roll) > 1e-6:
                j.roll, moved = new, True
        if moved:
            self.pose()
        return moved

    def leg_step(self, dt):
        """The support leg's moving body: wound up while hitched, down at its foot when it stands free."""
        if self.legbody is None:
            return
        goal = self.stow if getattr(self, "puller", None) is not None else -self.wound
        if abs(goal - self.leg_z) > 1e-6:
            self.leg_z += clamp(goal - self.leg_z, -.1 * dt, .1 * dt)
            self.pose()

    def frame(self, dt, levers):
        moved = self.roll_step(dt)
        self.leg_step(dt)
        # engine speed decides how much oil there is; a trailer has its own power pack
        turn_ = clamp(self.rpm / self.engine["rpm"], .25, 1) if self.engine else .8
        oil = self.pump * turn_
        want = []
        for part, j in self.joint.items():
            if not j.rams:
                continue
            r0 = j.rams[0]
            cmd = levers.get(r0.lever, 0.0)
            if not cmd:
                for r in j.rams:
                    r.heavy = False
                continue
            s = r0.slope(j.th)
            grow = 1 if s >= 0 else -1
            if r0.lever == "bucket" and abs(j.axis.y) > .7:
                d = 1                                        # plus dumps: tips forward
            elif r0.lever == "boom" and abs(j.axis.y) > .7:  # plus raises, whichever way it was drawn
                q = self.D[part] @ self.com0.get(part, j.p) - self.D[self.parent[part]] @ j.p
                d = -1 if q.x >= 0 else 1
            else:
                d = grow
            if r0.reverse:
                d = -d
            want.append((j, d * (1 if cmd > 0 else -1), abs(cmd)))
        need = sum(r.flow for j, d, c in want for r in j.rams)
        share = min(1.0, oil * 4 / need) if need else 1.0
        for j, d, c in want:
            # what it has to hold up, about its hinge
            up = self.q.inverted() @ Vector((0, 0, 1))
            U = self.D[self.parent[j.part]]
            ax, p = (U.to_3x3() @ j.axis).normalized(), U @ j.p
            mom = 0.0
            for k, m in self.mass0.items():
                if self._above(k, j.part):
                    mom += (self.D[k] @ self.com0[k] - p).cross(up * -m * G).dot(ax)
            if self.bed and self.load and self._above(self.bed.part, j.part):
                mom += (self.D[self.bed.part] @ self.bed.middle() - p).cross(up * -self.load * G).dot(ax)
            can, flow = 0.0, 0.0
            for r in j.rams:
                s = r.slope(j.th)
                out = s * d > 0
                can += abs(s) * (r.push if out else r.pull)
                flow += r.flow / (r.area if out else r.ring)
            s = abs(j.rams[0].slope(j.th))
            against = -mom * d
            for r in j.rams:
                r.load = against / can if can > 1 else 9.0
                r.heavy = against > can
            if against > can:
                self.tell("\"%s\" can't lift this. It is too heavy, or the cylinder is too weak" % j.rams[0].name)
                continue
            rate = min(.9, flow / len(j.rams) * share * c / max(s, .05))
            if against < 0:
                rate *= 1.15
            th = clamp(j.th + d * rate * dt, j.lo, j.hi)
            for r in j.rams:                                 # the cylinder's own ends
                L = r.length(th)
                if not r.closed - .012 <= L <= r.closed + r.stroke + .012 and abs(L - r.closed - r.stroke / 2) > abs(r.length(j.th) - r.closed - r.stroke / 2):
                    th = j.th
            if abs(th - j.th) > 1e-7:
                if self.turn(j, th):
                    moved = True
                else:
                    self.tell("\"%s\" can't go further: \"%s\" is in the way" % (j.part, self.stopped[j.part]))
        # parts with a motor of their own: ramps, and whatever an opened mod turns
        up = self.q.inverted() @ Vector((0, 0, 1))
        for part, j in self.joint.items():
            if not j.motor or j.rams:
                continue
            if j in self.ramps:
                if j.goal is None:
                    continue
                cmd = 1.0 if j.goal > j.th else -1.0
            else:
                cmd = levers.get(j.motor.get("lever"), 0.0)
                if not cmd:
                    continue
            U = self.D[self.parent[part]]
            ax, p = (U.to_3x3() @ j.axis).normalized(), U @ j.p
            mom = sum((self.D[k] @ self.com0[k] - p).cross(up * -m * G).dot(ax) for k, m in self.mass0.items() if self._above(k, part))
            if -mom * cmd > j.motor.get("torque_nm", 1e9):
                self.tell("\"%s\" is too heavy for its motor" % part)
                continue
            was, th = j.th, j.th + cmd * math.radians(j.motor.get("deg_per_s", 20)) * dt
            if j.goal is not None and (th - j.goal) * cmd >= 0:
                th, j.goal = j.goal, None
            th = clamp(th, j.lo, j.hi)
            if j in self.ramps and self.touches(j, th):
                j.goal = None                                # it lies on the ground
                continue
            if abs(th - was) < 1e-7:
                continue
            if self.turn(j, th):
                moved = True
            else:
                j.goal = None
                self.tell("\"%s\" can't go further: \"%s\" is in the way" % (part, self.stopped[part]))
        # flaps
        ang = self.bed_angle()
        up = self.q.inverted() @ Vector((0, 0, 1))
        for part, j in self.joint.items():
            if j.rams or j.motor:
                continue
            if abs(j.axis.z) > .7:
                continue
            U = self.D[self.parent[part]]
            ax = (U.to_3x3() @ j.axis).normalized()
            r = U.to_3x3() @ (self.com0.get(part) or (self.ext[part][0] + self.ext[part][1]) / 2) - U.to_3x3() @ j.p
            r -= ax * r.dot(ax)
            L = max(.1, r.length)
            locked = j.game_gate and (self.bed.locked or self.bed.swing == "tail" and ang <= self.bed.open_at)
            q = Matrix.Rotation(j.th, 3, ax) @ r
            acc = q.cross(up * -G).dot(ax) / (L * L * 1.33)
            if locked:
                acc = -j.th * 40
            j.om = (j.om + acc * dt) * math.exp(-dt * (5 if locked else 1.6))
            th = j.th + j.om * dt
            if th <= j.lo or th >= j.hi:
                th, j.om = clamp(th, j.lo, j.hi), -j.om * .15
            if abs(th - j.th) > 1e-5:
                if self.turn(j, th):
                    moved = True
                else:
                    j.om = 0.0
                    if self.bed and self.bed.tipped and self.bed_angle() > self.bed.open_at and self.parent[part] == self.bed.part:
                        self.tell("\"%s\" holds \"%s\" shut" % (self.stopped[part], part))
        if moved:
            self.pose()
        # dirt
        if self.bed and self.bed.volume > 1e-4:
            b = self.bed
            Rb = self.rot() @ self.D[b.part].to_3x3()
            up = Rb.transposed() @ Vector((0, 0, 1))
            b.settle(up, dt, self.gate_open())
            for p, vol in b.out:
                q = self.at(b.o + p, b.part)
                self.world.pour(q.x, q.y, vol)
            moved = True
        if moved:
            at = self.o.copy()
            c = self.c.copy()
            self.refresh()
            self.v += self.w.cross(self.q @ (self.c - c))
            self.o = at
        self.say_t -= dt
        if self.say_t <= 0:
            self.say = ""

    def touches(self, j, th):
        """The tip of a ramp that folds down would go into the ground at this angle."""
        if abs(th) < math.radians(45) or abs(th) <= abs(j.th):
            return False
        lo, hi = self.ext[j.part]
        T = self.D[self.parent[j.part]] @ Matrix.Translation(j.p) @ Matrix.Rotation(th, 4, j.axis) @ Matrix.Translation(-j.p)
        for x in (lo.x, hi.x):
            for y in (lo.y, hi.y):
                for z in (lo.z, hi.z):
                    q = self.at(T @ Vector((x, y, z)))
                    if q.z - self.world.height(q.x, q.y) < .005:
                        return True
        return False

    def fold(self):
        """Use at the ramps: down, or up again."""
        down = not any(j.down for j in self.ramps)
        for j in self.ramps:
            j.down = down
            far, near = (j.lo, j.hi) if abs(j.lo) > abs(j.hi) else (j.hi, j.lo)
            j.goal = far if down else near
        return down

    MODE = {"2WD": "2H", "4WD": "4H", "Low": "4L"}

    def drive_modes(self):
        """What G goes round: 2H; 4H when some wheels are driven only in four-wheel drive; 4L with a low range."""
        out = ["2WD"]
        if any(w.driven == 1 for w in self.wheels) and any(w.driven == 2 for w in self.wheels):
            out.append("4WD")
        if self.has_low and self.engine:
            out.append("Low")
        return out

    def mode_words(self, m=None):
        m = m or self.mode
        two = any(w.driven == 1 for w in self.wheels) and any(w.driven == 2 for w in self.wheels)
        return {"2WD": "2H: two-wheel drive" if two else "2H: high range", "4WD": "4H: four-wheel drive", "Low": "4L: low range"}[m]

    def cycle_mode(self):
        """Key G: the next drive mode. Returns what to say. 4L only below 5 km/h."""
        M = self.drive_modes()
        if len(M) < 2:
            return "This machine has one drive mode"
        i = M.index(self.mode) if self.mode in M else 0
        n = M[(i + 1) % len(M)]
        if n == "Low" and abs(self.kmh) > 5:
            n = M[(i + 2) % len(M)]
            if n == self.mode:
                return "4L only works below 5 km/h. Slow down first"
            self.mode = n
            return "4L only works below 5 km/h, so: " + self.mode_words()
        self.mode = n
        return self.mode_words()

    LIGHTS = ("off", "head and tail", "head, tail and work", "work only")

    def lamp_kinds(self):
        return {q.get("kind") for q in self.sheet.get("lamps") or ()}

    def cycle_lights(self):
        """Key F7: off, head (with the tail), head and work, work only. Without work lamps it just goes off and on."""
        k = self.lamp_kinds()
        if not k & {"head", "tail", "work"}:
            return "This machine has no lamps to switch"
        steps = [0, 1, 2, 3] if "work" in k else [0, 1]
        self.lights = steps[(steps.index(self.lights) + 1) % len(steps)] if self.lights in steps else 0
        return "Lights: " + self.LIGHTS[self.lights]

    def modes(self):
        """Front and rear axles steer, and nothing bends."""
        S = [w.front for w in self.wheels if w.steer]
        return True in S and False in S

    def gate_open(self):
        b = self.bed
        if not b.tipped or b.locked:
            return False
        if b.gate:                                           # the load only leaves while the gate stands open, 6 degrees or more off the tail
            return self.joint[b.gate].th >= math.radians(6) and (b.swing == "free" or self.bed_angle() > b.open_at)
        free = next((j for k, j in self.joint.items() if self.parent[k] == b.part and not j.rams and abs(j.axis.y) > .7), None)
        if self.bed_angle() <= b.open_at:
            return False
        return free is None or free.th > math.radians(3)

    def _above(self, k, part):
        while k is not None:
            if k == part:
                return True
            k = self.parent[k]
        return False

    # ---- driving, once per frame
    def drive(self, dt, throttle, steer, hand):
        """throttle -1..1 like the keys W and S, steer -1 right .. 1 left, hand brake."""
        e, v = self.engine, self.speed
        if abs(v) < .6:
            if throttle < -.05:
                self.backing = True
            elif throttle > .05:
                self.backing = False
        fwd = throttle > 0
        if throttle and fwd == self.backing and abs(v) > .4:
            self.throttle, self.brake = 0.0, abs(throttle)
        elif throttle:
            self.throttle, self.brake = abs(throttle), 0.0
        else:
            self.throttle, self.brake = 0.0, 1.0 if abs(v) < .35 else 0.0         # holds by itself when it stands
        self.hand = hand
        # steering: slower and less with speed
        most = self.max_steer / (1 + max(0, abs(v) - 4) * .045)
        rate = math.radians(540) / self.steer_ratio
        target = steer * most
        self.steer += clamp(target - self.steer, -rate * dt, rate * dt)
        S = [w for w in self.wheels if w.steer]
        F = [w for w in self.wheels if not w.steer]
        if self.smode == "FRONT" and self.modes():
            F = [w for w in self.wheels if not w.front]
            S = [w for w in S if w.front]
            for w in F:
                w.delta -= clamp(w.delta, -rate * dt, rate * dt)
        back = sum(w.p.x for w in F) / len(F) if F else (self.xf + self.xr) / 2
        if self.smode == "CRAB" and self.modes():
            for w in S:
                w.delta += clamp(self.steer - w.delta, -rate * dt, rate * dt)
        elif S:
            lead = max(S, key=lambda w: abs(w.p.x - back)).p.x - back
            t = math.tan(self.steer)
            for w in S:
                R = lead / t if abs(t) > 1e-4 else 1e9
                w.delta = math.atan((w.p.x - back) / (R - w.p.y)) if abs(R - w.p.y) > .3 else w.delta
                w.delta = clamp(w.delta, -1.0, 1.0)
        else:                                                # an articulated machine bends instead
            for k, j in self.joint.items():
                if abs(j.axis.z) > .7 and j.parent == self.root and any(w.part == k or self._above(w.part, k) for w in self.wheels):
                    j.th += clamp(clamp(-steer, -1, 1) * (j.hi if steer < 0 else -j.lo) * (1 if steer else 0) - j.th, -.3 * dt, .3 * dt)
                    self.pose()
                    self.refresh()                           # its weight goes along to the side
        # gears
        self.shift -= dt
        if self.backing:
            self.gear = -1
        elif self.gear < 1:
            self.gear = 1
        elif self.shift <= 0:
            on = self._turbine()
            rpm = max(on, self.rpm if self.locked() else on)
            hi = e["rpm"] * (.62 + .28 * self.throttle)
            if rpm > hi and self.gear < len(self.gears) and abs(v) > .5 * max([abs(w.spin) * w.r for w in self.driven()] or [0]):
                self.gear, self.shift = self.gear + 1, .7
            elif self.gear > 1 and rpm * self.gears[self.gear - 2] / self.gears[self.gear - 1] < e["rpm"] * (.40 + .30 * self.throttle):
                self.gear, self.shift = self.gear - 1, .5

    def touching(self):
        """Which end scrapes over the ground: nose, belly, tail or nothing."""
        if not self._deep:
            return ""
        xs = [w.p.x for w in self.wheels]
        for part, p in self.points:
            q = self.at(p, part)
            if self.world.bare(q.x, q.y) > q.z + .005:
                return "nose" if p.x > max(xs) else "tail" if p.x < min(xs) else "belly"
        return ""

    def ratio(self):
        g = -self.rev if self.gear < 0 else self.gears[self.gear - 1]
        return g * self.final * (self.low if self.mode == "Low" else 1)

    def driven(self):
        n = 1 if self.mode != "2WD" or not any(w.driven == 2 for w in self.wheels) else 2
        return [w for w in self.wheels if w.driven >= n]

    def _turbine(self):
        d = self.driven()
        return abs(sum(w.spin for w in d) / max(1, len(d)) * self.ratio()) * 30 / math.pi

    def locked(self):
        return abs(self.kmh) > self.conv[3] and self.gear > 0

    def torque_curve(self, rpm):
        e = self.engine
        a, b = e["band"]
        t = e["peak"] * (.55 + .45 * smooth((rpm - e["idle"] * .6) / max(1, a - e["idle"] * .6))) if rpm < a else e["peak"] * (1 - .25 * max(0, rpm - b) / max(1, e["rpm"] - b))
        t = min(t, e["power"] / max(1, rpm * math.pi / 30))
        return t * clamp((e["rpm"] * 1.04 - rpm) / (e["rpm"] * .06), 0, 1)

    def shafts(self):
        """What gearbox and shafts add to the inertia of each driven wheel: a lot in a low gear. Without it a strong engine flips light wheels to and fro."""
        return .12 * self.engine["inertia"] * self.ratio() ** 2 / max(1, len(self.driven()))

    def engine_step(self, h):
        """Turns the engine and returns the torque on each driven wheel."""
        e, D = self.engine, self.driven()
        if not D:
            return D, 0.0
        n, i = len(D), self.ratio()
        we, wt = self.rpm * math.pi / 30, sum(w.spin for w in D) / n * i
        gas = self.throttle if self.shift <= 0 or self.gear <= 1 else self.throttle * .25
        if abs(self.speed) > self.limit:
            gas = 0.0
        gas = min(gas, self.pedal + h * 3)                   # the foot and the engine need a moment
        self.pedal = max(0.0, gas)
        te = self.torque_curve(self.rpm) * gas - e["friction"] * (self.rpm / e["rpm"]) ** .7 * (1 - gas)
        if self.rpm > e["rpm"]:
            te -= e["friction"] * 4 * (self.rpm / e["rpm"] - 1) * 10
        if self.rpm < e["idle"]:
            te += (e["idle"] - self.rpm) * e["peak"] / 120
        stiff = h * (1 / e["inertia"] + i * i / ((self.inertia_w + self.shafts()) * n))         # how strongly one step answers to a clutch torque
        sr = wt / max(we, 1)
        tr = 1.0
        if self.locked():
            kc = e["peak"] / 4.0
            tc = clamp(kc * (we - wt) / (1 + kc * stiff), -e["peak"] * 1.6, e["peak"] * 1.6)
        else:
            stall, ratio, coup, _ = self.conv
            kt = self.torque_curve(stall) / (stall * math.pi / 30) ** 2
            if sr < coup:
                tc, tr = kt * we * we, max(1.0, ratio - (ratio - 1) * max(sr, 0) / coup)
                tc /= 1 + 2 * kt * we * h / e["inertia"]
            else:                                            # near equal speeds it works like a soft clutch
                k = kt * max(we, 20) / (1 - coup)
                tc = clamp(k * (we - wt) / (1 + k * stiff), -.5 * kt * wt * wt, kt * we * we)
        out = tc * tr
        we = max(0.0, we + (te - tc) / e["inertia"] * h)
        self.rpm = clamp(we * 30 / math.pi, e["idle"] * .55, e["rpm"] * 1.15)
        return D, out * i * .93 / n

    # ---- one small step
    def forces(self, h):
        """Adds up everything that pushes, moves the wheels, changes the speed. The place follows in move()."""
        R = self.rot()
        com = self.o + R @ self.c
        F, T = Vector((0, 0, -self.M * G)), Vector()
        v, w0 = self.v, self.w
        F -= v * (self.drag * v.length)
        if self.engine:
            D, td = self.engine_step(h)
        else:
            D, td = (), 0.0
        shafts = self.shafts() if D else 0.0
        tr = self.kind == "trailer"
        pedal = self.trailer_brake if tr else self.brake
        hand = self.parked if tr else self.hand
        world = self.world
        axle = {}
        for w in D:
            axle.setdefault(round(w.p.x, 1), []).append(w)
        for w in self.wheels:
            Dp = self.D[w.part]
            hub0 = self.o + R @ (Dp @ w.p)
            Rp = R @ Dp.to_3x3() if w.part != self.root else R
            up = Rp @ Vector((0, 0, 1))
            f = Rp @ Vector((math.cos(w.delta), math.sin(w.delta), 0))
            if world.piles or w.dirt:                        # a tyre sinks into loose dirt and only climbs it while it rolls
                deep = .45 * sum(p.at(hub0.x, hub0.y) for p in world.piles)
                w.dirt += clamp(deep - w.dirt, -.8 * h, (abs(w.spin) * w.r * .5) * h)
            # highest ground under the tyre
            g, gx, gy = -1e9, hub0.x, hub0.y
            flat = Vector((f.x, f.y, 0))
            for s, drop in ((0, 0.0), (-.35, .0633), (.35, .0633), (-.68, .2668), (.68, .2668)):
                x, y = hub0.x + flat.x * s * w.r, hub0.y + flat.y * s * w.r
                z = world.bare(x, y) + w.dirt - drop * w.r
                if z > g:
                    g, gx, gy = z, x, y
            x = (g - (hub0.z - w.r)) / max(.3, up.z)
            if w.mate is not None:                           # one side goes up, the other down: both carry the same until the stop
                w.raw = x
                w.rock = clamp((x - w.mate.raw) / 2, -w.most, w.most)
                x -= w.rock
            xd = clamp((x - w.xlast) / h, -4, 4)
            w.xlast = x
            if x < -w.static or up.z < .2:
                w.x, w.N, w.air = max(-self.travel, -w.static), 0.0, True
                w.bx = w.by = 0.0
                n = None
            else:
                w.air = False
                w.x = min(x, self.travel)
                N = w.load0 + w.k * w.x + w.c * xd * (1.0 if xd < 0 else .7)
                if x > self.travel:
                    N += w.load0 * 22 * (x - self.travel) / max(.02, w.r * .04) + w.c * max(0, xd)
                w.N = N = clamp(N, 0, w.load0 * 14)
                n = world.normal(gx, gy)
            I = self.inertia_w + (shafts if w in D else 0.0)
            tq = td if w in D else 0.0
            if n is not None and w.N > 1:
                fw = (f - n * f.dot(n)).normalized()
                la = n.cross(fw)
                pc = hub0 + up * (w.x + w.rock) - n * w.r
                arm = pc - com
                vc = v + w0.cross(arm)
                vx, vy = vc.dot(fw), vc.dot(la)
                sx, sy = w.spin * w.r - vx, -vy
                roll = min(.9, abs(vx) / .35 * h)
                w.bx += sx * h - w.bx * roll
                w.by += sy * h - w.by * roll
                kt = w.kt
                ct = math.sqrt(kt * I) / w.r * .55
                cy = math.sqrt(kt * w.load0 / G) * .7
                fx, fy = kt * 1.3 * w.bx + ct * sx, kt * w.by + cy * sy * max(.08, 1 - abs(vx) * .5)
                mu, hold = world.surface(gx, gy)
                m = mu * w.N
                q = math.hypot(fx, fy)
                w.slip = q / m
                if q > m:
                    fx, fy = fx * m / q, fy * m / q
                    w.bx, w.by = clamp(w.bx, -m / kt, m / kt), clamp(w.by, -m / kt, m / kt)
                P = n * w.N + fw * fx + la * fy
                F += P
                T += arm.cross(P)
                tq -= fx * w.r
                res = hold * w.N * w.r
            else:
                res, w.slip = .5, 0.0
            w.spin += tq / I * h
            stop = pedal * w.brake + (w.park if hand else 0) + res
            ds = stop / I * h
            w.spin = 0.0 if abs(w.spin) <= ds else w.spin - math.copysign(ds, w.spin)
            w.angle += w.spin * h
        for ws in axle.values():                             # the differential only lets a wheel run away so far
            if len(ws) == 2:
                a = (ws[0].spin + ws[1].spin) / 2
                k = 1.0 if self.lock else .02 if self.mode != "Low" else .5
                for w in ws:
                    w.spin += (a - w.spin) * k
        if self.mode != "Low" and len(axle) > 1:             # between the axles it is the same
            A = [(ws, sum(w.spin for w in ws) / len(ws)) for ws in axle.values()]
            a = sum(q for _, q in A) / len(A)
            for ws, q in A:
                for w in ws:
                    w.spin += (a - q) * (.5 if self.lock else .06)
        if self.mode == "Low":                               # the transfer case ties the axles together: one in the air takes nothing from the others
            D = self.driven()
            a = sum(w.spin for w in D) / max(1, len(D))
            for w in D:
                w.spin += (a - w.spin) * .5
        if self.lock and len(D) > 1:                         # locked: every driven wheel at one speed, both sides, every axle, the front frame's with the rear frame's
            a = sum(w.spin for w in D) / len(D)
            for w in D:
                w.spin = a
        # corners on the ground, support leg
        k0 = self.M * G / .06
        pts = [(self.at(p, part), k0 / 4) for part, p in self.points] if (R[2][2] < .86 or self._deep) else ()
        if self.leg_down and self.leg is not None:
            p = self.at(Vector((self.leg.x, self.leg.y, -self.wound)))
            pts = list(pts) + [(p, k0 / 4)]
        for p, k in pts:
            d = world.bare(p.x, p.y) - p.z
            if d > 0:
                arm = p - com
                vc = v + w0.cross(arm)
                N = clamp(k * d - math.sqrt(k * self.M) * .5 * vc.z, 0, self.M * G * 3)
                side = Vector((vc.x, vc.y, 0))
                P = Vector((0, 0, N)) - side * min(.6 * N / max(side.length, .05), self.M / h * .05)
                F += P
                T += arm.cross(P)
        for x, y, r, top in self.near:                       # trees, walls and pillars push back
            x0, x1, y0, y1, z0 = self.hull
            q = Vector((x - self.o.x, y - self.o.y, 0))
            q = R.transposed() @ q
            D4 = (x1 + r - q.x, q.x - x0 + r, y1 + r - q.y, q.y - y0 + r)
            d = min(D4)
            if d <= 0 or self.o.z + z0 > top:
                continue
            away = R @ ((Vector((-1, 0, 0)), Vector((1, 0, 0)), Vector((0, -1, 0)), Vector((0, 1, 0)))[D4.index(d)])
            away.z = 0
            arm = Vector((x - com.x, y - com.y, 0))
            vc = v + w0.cross(arm)
            N = clamp(self.M * (90 * min(d, .5) - 14 * vc.dot(away)), 0, self.M * 60)
            P = away * N - Vector((vc.x, vc.y, 0)) * (self.M * .6)
            F += P
            T += arm.cross(P)
        Iw = R @ self.Ib @ R.transposed()
        self.Iinv = R @ self.Ii @ R.transposed()
        self.v = v + F / self.M * h
        self.w = w0 + self.Iinv @ (T - w0.cross(Iw @ w0)) * h
        if self.w.length > 6:
            self.w *= 6 / self.w.length
        self.com_w = com

    _deep = False
    near = ()                                                # what stands close by: (x, y, radius, top)
    lock = False                                             # differential lock: every driven wheel turns at one speed
    lights, leg_z, run, run_th, run_still = 0, 0.0, 0, 0.0, 0.0   # lamps (F7); the leg body's height; a trailer bed running on one press
    pedal = 0.0
    hand = False

    def move(self, h):
        com = self.com_w + self.v * h
        a = self.w.length
        if a > 1e-9:
            self.q = Quaternion(self.w / a, a * h) @ self.q
            self.q.normalize()
        self.o = com - self.q @ self.c


# ---------------------------------------------------------------- all together
class Sim:
    """Every vehicle on the track. One is driven. Trailers hang on it, or on the trailer in front of them."""
    def __init__(self, world, car, trailers=()):
        self.world, self.car, self.t, self.rest, self.pull = world, car, 0.0, 0.0, 0.0
        self.all = [car] + (list(trailers) if isinstance(trailers, (list, tuple)) else [trailers] if trailers is not None else [])
        for c in self.all:
            c.puller, c.pullin, c.still, c.asleep = None, 0.0, 0.0, False

    def cars(self):
        return self.all

    def powered(self):
        return [c for c in self.all if c.engine]

    def train(self, first=None):
        """A vehicle and everything that hangs behind it, front to back."""
        out = [first or self.car]
        while True:
            n = next((c for c in self.all if c.puller is out[-1]), None)
            if n is None:
                return out
            out.append(n)

    def head(self, c):
        while c.puller is not None:
            c = c.puller
        return c

    @property
    def hitched(self):
        return len(self.train()) > 1

    @property
    def trailer(self):
        """The one right behind the vehicle, or the next free one."""
        t = self.train()
        return t[1] if len(t) > 1 else next(iter(self.free()), None)

    def free(self):
        """Trailers nobody pulls, the nearest to the end of the train first."""
        end = self.train()[-1]
        p = end.at(end.tow_at) if end.tow_at is not None else end.o
        return sorted((c for c in self.all if not c.engine and c.puller is None), key=lambda c: ((c.at(c.hitch_at) if c.hitch_at is not None else c.o) - p).length)

    def wake(self, c):
        for q in self.train(self.head(c)):
            q.asleep, q.still = False, 0.0

    # ---- coupling
    def gap(self, t=None):
        t = t or self.trailer
        if t is None or t.hitch_at is None:
            return None
        a = t.puller or self.train()[-1]
        return a.at(a.tow_at) - t.at(t.hitch_at) if a.tow_at is not None else None

    def refuses(self, a, t):
        """Why a trailer can't go behind a vehicle at all, or nothing."""
        if a.tow_at is None:
            return "This vehicle has no tow point (step 5)" if a.engine else "\"%s\" has no tow point at its tail (step 5), so nothing can be hooked behind it" % a.name
        if t.hitch_at is None:
            return "This trailer has no coupling"
        if (a.tow_type == "ball") != (t.hitch_type == "ball"):
            return "The coupling doesn't fit: the tow point takes a %s, the trailer has a %s. The game refuses that too" % ("ball cup" if a.tow_type == "ball" else "ring", "ball cup" if t.hitch_type == "ball" else "ring")
        return ""

    def join(self, a, t):
        """Hooks one trailer behind a vehicle or another trailer. Returns what happened, in words."""
        why = self.refuses(a, t)
        if why:
            return why
        d = a.at(a.tow_at) - t.at(t.hitch_at)
        if math.hypot(d.x, d.y) > 1.2:
            return "Back up closer, %.1f m to go" % math.hypot(d.x, d.y)
        if abs(d.z) > .6:
            return "The heights don't match, %.2f m apart" % abs(d.z)
        t.puller, t.parked, t.leg_down, t.pullin = a, False, False, 1.0
        self.wake(t)
        return "Trailer hooked on" if a.engine else "Trailer hooked on behind \"%s\"" % a.name

    def drop(self, t):
        self.wake(t)
        t.puller, t.parked, t.leg_down, t.wound = None, True, t.leg is not None, 0.0
        return "Trailer unhooked" + ("" if t.leg_down else ". It has no support leg, so the drawbar drops")

    def hitch(self):
        """Hooks the nearest free trailer behind the last one. If none is close, the last one comes off."""
        T, F = self.train(), self.free()
        d = self.gap(F[0]) if F else None
        if len(T) > 1 and (d is None or math.hypot(d.x, d.y) > 1.2):
            return self.drop(T[-1])
        if not F:
            return "There is no trailer on the track"
        return self.join(T[-1], F[0])

    def put(self, a, t):
        """Stands a trailer right behind a vehicle or another trailer and hooks it on."""
        why = self.refuses(a, t)
        if why:
            return why
        t.q = a.q.copy()
        t.o = a.at(a.tow_at) - t.q @ t.hitch_at
        t.o.z = self.world.height(t.o.x, t.o.y)
        t.v, t.w = a.v.copy(), a.w.copy()
        for w in t.wheels:
            w.xlast = 0.0
        return self.join(a, t)

    def put_trailer(self):
        return self.put(self.train()[-1], self.free()[0]) if self.free() else "There is no trailer on the track"

    def line_up(self):
        """Stands the whole train straight behind its vehicle again."""
        T = self.train()
        for a, t in zip(T, T[1:]):
            self.put(a, t)

    def tip_press(self, d):
        """Page Up (1) or Page Down (-1) for a trailer bed that runs on one press: it runs that way, the same key again stops it."""
        n = 0
        for q in self.train()[1:] or self.free()[:1]:
            if q.bed is not None and q.bed.control == "press":
                q.run, q.run_still = (0 if q.run == d else d), 0.0
                j = q.joint.get(q.bed.part)
                q.run_th = j.th if j else 0.0
                self.wake(q)
                n += 1
        return n

    def select(self, c):
        """Another vehicle gets the driver. The old one stays where it is, with its hand brake on."""
        for q in (self.car, c):
            self.wake(q)
        self.car.throttle, self.car.brake, self.car.hand = 0.0, 0.0, True
        self.car = c

    def joint(self, h, t):
        a, b = t.puller, t
        pa, pb = a.at(a.tow_at), b.at(b.hitch_at)
        ra, rb = pa - a.com_w, pb - b.com_w

        def skew(r):
            return Matrix(((0, -r.z, r.y), (r.z, 0, -r.x), (-r.y, r.x, 0)))
        K = Matrix.Identity(3) * (1 / a.M + 1 / b.M)
        for c, r in ((a, ra), (b, rb)):
            S = skew(r)
            K -= S @ c.Iinv @ S
        err = pa - pb
        most = .15 if t.pullin > 0 else 2.0
        corr = err * (.12 / h)
        if corr.length > most:
            corr *= most / corr.length
        dv = a.v + a.w.cross(ra) - b.v - b.w.cross(rb) + corr
        J = K.inverted_safe() @ -dv
        a.v += J / a.M
        a.w += a.Iinv @ ra.cross(J)
        b.v -= J / b.M
        b.w -= b.Iinv @ rb.cross(J)
        if a is self.car:
            self.pull += J.length / h

    # ---- one picture
    def step(self, dt, throttle=0.0, steer=0.0, hand=False, levers=None, trailer_tip=0.0):
        """Moves everything on by dt seconds."""
        self.rest += min(dt, .06)
        n = int(self.rest / STEP)
        if n < 1:
            return
        self.rest -= n * STEP
        dt = n * STEP
        train = self.train()
        tips = train[1:] or self.free()[:1]                  # without a train the nearest trailer listens
        if trailer_tip or any(q.run for q in tips):
            for q in tips:
                self.wake(q)
        live = []
        for c in self.all:
            if c.asleep:
                continue
            live.append(c)
            c.pullin -= dt
            if c.engine:
                mine = c is self.car
                c.drive(dt, throttle if mine else 0.0, steer if mine else 0.0, hand if mine else True)
        for c in live:
            if c.engine:
                c.frame(dt, (levers or {}) if c is self.car else {})
            else:
                h = self.head(c)
                c.trailer_brake = max(h.brake, 1.0 if h.hand else 0.0) if h is not c and h.engine else 0.0
                cmd = (trailer_tip if c.bed.control == "hold" else c.run) if c.bed is not None and c in tips else 0
                c.frame(dt, {c.bed.lever: cmd} if cmd else {})
        for p in self.world.piles:
            p.settle()
        for q in live:                                       # low parts are only looked at when they could touch
            q._deep = any(q.at(p, part).z < self.world.bare(*q.at(p, part).xy) + .12 for part, p in q.points)
        links = [t for t in live if t.puller is not None]
        for _ in range(n):
            for c in live:
                c.forces(STEP)
            self.pull = 0.0
            for _ in range(2 if len(links) < 2 else 3):
                for t in links:
                    self.joint(STEP, t)
            for c in live:
                c.move(STEP)
        self.t += dt
        for q in live:
            if not math.isfinite(q.o.length) or q.o.length > 5000:
                raise ArithmeticError("the simulation ran away")
            quiet = q.v.length < .02 and q.w.length < .01 and q not in train and not (trailer_tip and q in tips) and not q.run and abs(q.leg_z - (q.stow if q.puller is not None else -q.wound)) < 1e-4
            if q.run:                                        # one press ran the bed: it stops by itself at the end of its stroke
                j = q.joint.get(q.bed.part) if q.bed else None
                q.run_still = q.run_still + dt if j is None or abs(j.th - q.run_th) < 1e-6 else 0.0
                q.run_th = j.th if j else 0.0
                if q.run_still > .3:
                    q.run = 0
            q.still = q.still + dt if quiet else 0.0
        for q in live:                                       # what stands still somewhere else costs no time
            if q.still > 2 and all(x.still > 2 for x in self.train(self.head(q))):
                q.asleep, q.v, q.w = True, Vector(), Vector()
