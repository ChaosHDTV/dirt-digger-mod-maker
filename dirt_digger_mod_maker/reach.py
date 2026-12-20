# SPDX-License-Identifier: GPL-3.0-or-later
"""What a cylinder can reach. The game draws one tube and one rod, so its inner stages are modelled onto the rod, and a long one runs on
below its lower pin, like the hoist of a real tipper. Says which spots can't work and finds the nearest one that does."""
import math

import numpy as np
from mathutils import Matrix, Vector

from . import rules
from .model import axis_of, turn, wheel_centre
from .shapes import attach, world_of

STEEP = 1.1                                                  # the kit's own limit: stroke against the length pushed in
LOW = .25                                                    # the tube's lower end stays this far above the ground


_stop = {}                                                   # {end: where the mouse was held back}, so the reason stays readable


class Probe:
    """One cylinder in numbers, so thousands of places for its ends can be tried at once."""
    def __init__(self, r):
        d = r.a.ddm
        self.A, self.B = np.array(r.A, "f8"), np.array(r.B, "f8")
        self.T = np.array([turn(r.hinge, q) for q in r.angles], "f8")
        self.q = np.radians(r.angles)
        self.n = Vector(axis_of(r.hinge)).normalized()
        self.hinge = np.array(world_of(r.hinge).translation, "f8")
        self.tube_turns = r.moves is r.from_part
        self.t = d.tube_r
        self.drawn = bool(d.draw_ram and not d.own_tube and not d.own_rod)
        self.seen = bool(self.drawn or d.own_tube or d.own_rod)
        self.tail_ok = not self.tube_turns and d.mount in ("PIN", "NONE")
        z = [wheel_centre(w).z - w.ddm.radius for w in r.v.wheels()]
        self.ground = min(z) if z else -1e3
        C, W = np.array([tuple(c) for _, c in r.lifted()], "f8"), np.array([kg for kg, _ in r.lifted()], "f8") * 9.81
        P = np.einsum("kij,nj->kni", self.T[:, :3, :3], C) + self.T[:, None, :3, 3] - self.hinge
        n = np.array(self.n)
        M = np.abs(((P[:, :, 0] * n[1] - P[:, :, 1] * n[0]) * W).sum(1)) / r.count         # what weighs on the hinge, in the middle of every step
        self.M = (M[1:] + M[:-1]) / 2
        self.push = r.v.s.pressure * 1e5 * math.pi / 4 * rules.BORE[1] ** 2 if d.auto_size else r.force
        self.arm = self.arms(self.lengths(self.A[None], self.B[None]))[0]
        self.weak = min(.03, .12 * max(.004, float(self.arm.mean())))                      # small latches have small levers

    def ends(self, A, B):
        """Both ends on the whole way, (places, steps, 3)"""
        go = lambda P: np.einsum("kij,nj->nki", self.T[:, :3, :3], P) + self.T[None, :, :3, 3]
        stay = lambda P: np.repeat(P[:, None], len(self.T), 1)
        return (go(A), stay(B)) if self.tube_turns else (stay(A), go(B))

    def lengths(self, A, B):
        P, Q = self.ends(A, B)
        return np.linalg.norm(Q - P, axis=2)

    def arms(self, L):
        """Signed the way the cylinder moves, so a place where it turns back comes out below zero."""
        g = np.diff(L, axis=1) / np.maximum(np.abs(np.diff(self.q)), 1e-6)
        s = np.sign(g.sum(1, keepdims=True))
        return g * np.where(s == 0, 1, s)

    def needs(self, arms):
        """The force it has to push with, for every place."""
        return (self.M / np.maximum(arms, .02)).max(1)

    def sizes(self, A, B, tail=None):
        """closed, stroke, tube, rod, tail, gap of every place"""
        P, Q = self.ends(A, B)
        D = Q - P
        L = np.linalg.norm(D, axis=2)
        lo, hi = L.min(1), L.max(1)
        closed, stroke = np.maximum(.05, lo - .004), hi - lo + .008
        rest = np.linalg.norm(B - A, axis=1)
        tube = np.maximum(rest * .5, np.minimum(rest * .94, closed - .06))
        want = np.maximum(0, hi + np.minimum(.1, .08 * closed) - 2 * tube)
        room = np.zeros(len(A))
        if self.tail_ok if tail is None else tail:
            down = D[:, :, 2] / np.maximum(L, 1e-6)          # how much of the tail goes down
            with np.errstate(divide="ignore"):
                r = np.where(down > .02, (P[:, :, 2] - self.ground - LOW) / np.maximum(down, .02), 99)
            room = np.clip(r.min(1), 0, .6 * closed)
        tail = np.minimum(want, room)
        return closed, stroke, tube, tube + tail, tail, want - tail, L

    def good(self, A, B):
        closed, stroke, _, _, _, gap, L = self.sizes(A, B)
        g = self.arms(L)
        return (g.min(1) > self.weak) & (self.needs(g) <= self.push) & (stroke <= closed * STEEP) & (stroke >= rules.STROKE[0]) & (stroke <= rules.STROKE[1]) & (closed <= rules.CLOSED[1]) & ((gap < .002) | (not self.seen))

    def why(self, A=None, B=None):
        """Why it would physically not work here, or ''."""
        A = self.A if A is None else np.array(A, "f8")
        B = self.B if B is None else np.array(B, "f8")
        closed, stroke, _, _, _, gap, L = [x[0] for x in self.sizes(A[None], B[None])]
        if self.arms(L[None]).min() <= self.weak:
            return "it points at its own hinge on the way and gets stuck there"
        need = self.needs(self.arms(L[None]))[0]
        if need > self.push:
            return "it would have to push with %.0f t here and manages %.0f t" % (need / 9810, self.push / 9810)
        if closed > rules.CLOSED[1] or stroke > rules.STROKE[1]:
            return "it is longer than the game allows"
        if stroke < rules.STROKE[0]:
            return "it hardly moves here"
        if stroke > closed * STEEP:
            return "it would slide out %.2f m, but pushed in it is only %.2f m long" % (stroke, closed)
        if gap >= .002 and self.seen:
            return "%.2f m is missing between tube and rod when it is out" % gap
        return ""

    def nearest(self, A, B, first):
        """The place nearest to the wanted one where it works, for the tube's end (first) or the rod's. None: nowhere near."""
        A, B = np.array(A, "f8"), np.array(B, "f8")
        if self.good(A[None], B[None])[0]:
            return Vector(A if first else B)
        x = np.array(self.n.orthogonal().normalized())
        y = np.cross(np.array(self.n), x)
        at = A if first else B
        R, a = np.meshgrid(np.arange(1, 31) * .1, np.arange(36) * math.pi / 18, indexing="ij")
        off = (R * np.cos(a)).ravel()[:, None] * x + (R * np.sin(a)).ravel()[:, None] * y
        P, O = at + off, np.repeat((B if first else A)[None], len(off), 0)
        ok = self.good(P, O) if first else self.good(O, P)
        ok &= P[:, 2] > self.ground + LOW
        if not ok.any():
            return None
        best = off[np.flatnonzero(ok)[0]]                    # the rings are in order, so the first one is nearest
        s = np.linspace(0, 1, 65)[1:]                        # and from there back towards the wanted place
        P, O = at + s[:, None] * best, np.repeat((B if first else A)[None], 64, 0)
        ok = self.good(P, O) if first else self.good(O, P)
        k = 63
        while k > 0 and ok[k - 1]:
            k -= 1
        return Vector(P[k])


def plan(r):
    """(tube, rod, tail, how far it shows when it is out) of a drawn cylinder."""
    p = Probe(r)
    closed, stroke, tube, rod, tail, gap, L = [x[0] for x in p.sizes(p.A[None], p.B[None])]
    return float(tube), float(rod), float(tail), float(max(.02, L.max() - tube))


def stages(d, closed, stroke):
    """How many sections slide out."""
    if d.stages:
        return d.stages
    k = stroke / max(closed, .01)
    return 1 if k < .6 else 2 if k < .85 else 3


def why(r):
    return Probe(r).why() if r.ok else ""


def look(scene, v=None):
    """Writes down for every cylinder what is wrong with it, for the drawing in the view. Returns whether that changed."""
    from .model import Vehicle
    v, changed = v or Vehicle(scene), False
    for a in v.role("RAM_A"):
        w = why(v.ram(a))
        if a.ddm.why != w:
            a.ddm.why = w
            changed = True
    return changed


def block(scene, v):
    """Ends that were moved to where the cylinder can't work go to the nearest place where it does. Returns whether anything was moved."""
    from .follow import differs, state
    moved = False
    for a in v.role("RAM_A"):
        r, d = v.ram(a), a.ddm
        if not r.ok or not d.known[0]:
            continue
        old, new = list(d.known), state(r)
        if not differs(old, new, 1, 13):
            continue
        if not any(h.name in _stop and (h.matrix_basis.translation - _stop[h.name]).length < .002 for h in (a, d.partner)):
            d.held = ""
        p = Probe(r)
        w = p.why()
        if not w:
            continue
        first = differs(old, new, 1, 4) or not differs(old, new, 10, 13)
        q = p.nearest(r.A, r.B, first)
        if q is None:
            continue
        h = a if first else d.partner
        M = world_of(h)
        M.translation = q
        attach(h, h.parent, M)
        d.held = w
        moved = True
    return moved


def mounts(v):
    """A fixed end that would have to swing, or a mount that leaves no room for a long tube, becomes a turning pin again."""
    from . import follow
    changed = False
    for a in v.role("RAM_A"):
        r, b = v.ram(a), a.ddm.partner
        if not r.ok or a.ddm.mount not in ("FIXED", "BALL") and b.ddm.mount != "FIXED":
            continue
        if a.ddm.mount == b.ddm.mount == "FIXED":
            h, w = b, "fixed at both ends it can't move"
        elif "FIXED" in (a.ddm.mount, b.ddm.mount) and follow.swing(r)[0 if a.ddm.mount == "FIXED" else 1] > 2.5:
            h, w = a if a.ddm.mount == "FIXED" else b, "a fixed end can't swing, and it has to swing %.0f degrees here" % follow.swing(r)[0 if a.ddm.mount == "FIXED" else 1]
        else:
            p = Probe(r)
            tail, gap = [x[0] for x in p.sizes(p.A[None], p.B[None], True)[4:6]]
            if p.tube_turns or a.ddm.mount not in ("FIXED", "BALL") or tail < .002 or gap >= .002:
                continue
            h, w = a, "the long tube runs on below this end, so it needs a turning pin"
        h.ddm.mount = "PIN"
        a.ddm.held = w
        changed = True
    return changed


class Pull:
    """Holds an end back while it is pulled with the mouse, also when the vehicle is shown tipped."""
    def __init__(self, scene, o):
        import bpy
        from . import moving
        from .model import Vehicle
        self.o, self.first = o, o.ddm.role == "RAM_A"
        self.a = o if self.first else o.ddm.partner
        layer = bpy.context.view_layer
        tipped = world_of(o.parent) if o.parent else Matrix()

        def look():
            r = Vehicle(scene).ram(self.a)
            return Probe(r) if r.ok else None
        self.p, rest = moving.at_rest(scene, layer, lambda: (look(), world_of(o.parent) if o.parent else Matrix()))
        self.to, self.back = rest @ tipped.inverted(), tipped @ rest.inverted()
        self.free = self.p is None

    def at(self, place):
        """The place it may go to."""
        if self.free:
            return place
        w = self.to @ place
        A, B = (w, self.p.B) if self.first else (self.p.A, w)
        self.a.ddm.held = self.p.why(A, B)
        if not self.a.ddm.held:
            return place
        q = self.p.nearest(A, B, self.first)
        return place if q is None else self.back @ q

    def put(self):
        """The end has its new place."""
        _stop.pop(self.o.name, None)
        if self.a.ddm.held:
            _stop[self.o.name] = self.o.matrix_basis.translation.copy()
