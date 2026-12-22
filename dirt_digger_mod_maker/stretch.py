# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes a vehicle or its bed longer or shorter. Wheels, cab, tanks and bolts keep their size: only long things grow and
everything behind the cut moves back.

The idea: every object gets a new place along x, new x = x - S(x). S is 0 in front and d behind the cut. The cut lies in a
"gap": a stretch of x that no short piece covers and no point of a long piece lies in, so long pieces run straight through."""
import numpy as np
import bpy
from bpy.props import FloatProperty
from mathutils import Matrix

from . import live, loose, moving, ops, solid, tint
from .make import FIT
from .model import GEOMETRY, Vehicle, labels, up
from .shapes import attach, world_of

MIN_GAP = .01                                                # narrower than this isn't a gap
KEEP = .04                                                   # a gap never gets narrower than this
LONG = 1.2                                                   # a piece longer than this runs through the gaps
BULKY = 2.6                                                  # shorter than this and not slim: a tank or a box
SMALL = .35                                                  # bolts, clips and joints move closer together when it gets shorter
EDGE = .15                                                   # the bed's ends are left alone
WHOLE = {"WHEEL", "MOVING", "GATE", "STEERWHEEL"}            # parts that move as a whole
LEAVE = {"RAMMESH", "RAMOWN"}                                # generated again by the add-on


# ---------------------------------------------------------------- the map
class Map:
    """Shift behind some cuts: S(x) = base + the sum of what every cut behind x adds. A cut can also be a stretch (from, to) that gives way evenly."""
    def __init__(self, mids=(), amounts=(), base=0.0):
        self.even = [(m, a) for m, a in zip(mids, amounts) if isinstance(m, tuple)]
        mids, amounts = [m for m in mids if not isinstance(m, tuple)], [a for m, a in zip(mids, amounts) if not isinstance(m, tuple)]
        m, a = np.asarray(mids, "f8"), np.asarray(amounts, "f8")
        o = np.argsort(m)
        self.m = m[o]
        self.suf = np.concatenate([np.cumsum(a[o][::-1])[::-1], [0.0]]) + base

    def __call__(self, x):
        s = self.suf[np.searchsorted(self.m, x, side="right")]
        for (lo, hi), a in self.even:
            s = s + a * np.clip((hi - x) / (hi - lo), 0, 1)
        return s


def free_gaps(lo, hi, long_x, z0, z1):
    """(low ends, high ends) of the stretches in the zone that no rigid piece covers and no point of a long piece lies in."""
    keep = (lo < z1) & (hi > z0)
    lo, hi = lo[keep], hi[keep]
    o = np.argsort(lo)
    lo, hi = lo[o], hi[o]
    top = np.maximum.accumulate(hi) if len(hi) else hi
    a = np.maximum(np.concatenate([[z0], top]), z0)
    b = np.minimum(np.concatenate([lo, [z1]]), z1)
    L = np.sort(long_x)
    out = []
    for p, q in zip(a[b - a > MIN_GAP], b[b - a > MIN_GAP]):
        inner = L[np.searchsorted(L, p, "right"):np.searchsorted(L, q, "left")]
        e = np.concatenate([[p], inner, [q]])
        for u, w in zip(e[:-1], e[1:]):
            if w - u > MIN_GAP:
                out.append((u, w))
    r = np.array(out, "f8").reshape(-1, 2)
    return r[:, 0], r[:, 1]


def thin_x(lo, hi, z0, z1):
    """Where to cut when no gap is left: (x, lowest end in front, highest end behind) at the place in the zone where the pieces in front
    and the pieces behind overlap least, or None."""
    if z1 - z0 < MIN_GAP:
        return None
    k = (lo < z1) & (hi > z0)
    lo, hi = lo[k], hi[k]
    o = np.argsort(-(lo + hi))
    lo, hi, mid = lo[o], hi[o], ((lo + hi) / 2)[o]
    n = len(lo)
    if n < 2:
        m = (z0 + z1) / 2
        return m, m, m
    front = np.minimum.accumulate(lo)[:-1]                   # lowest end of the first k pieces
    back = np.maximum.accumulate(hi[::-1])[::-1][1:]         # highest end of the rest
    x = (mid[:-1] + mid[1:]) / 2
    g = np.where((mid[:-1] - mid[1:] > 1e-6) & (x > z0) & (x < z1), front - back, -np.inf)
    if not np.isfinite(g.max()):
        m = (z0 + z1) / 2
        return m, m, m
    i = int(np.argmax(g))
    return float(x[i]), float(front[i]), float(back[i])


def take(w, want, spread, keep):
    """How much every gap gives when the vehicle gets shorter. spread: in proportion to the width (else the widest first). keep: what stays."""
    cap = np.maximum(w - keep, 0)
    if want >= cap.sum():
        return cap
    got = np.zeros(len(w))
    if not spread:
        for i in np.argsort(-w):
            got[i] = min(cap[i], want)
            want -= got[i]
        return got
    free = cap > 0
    for _ in range(len(w) + 1):
        s = want * w[free] / w[free].sum()
        full = s >= cap[free]
        if not full.any():
            got[free] = s
            break
        idx = np.flatnonzero(free)[full]
        got[idx] = cap[idx]
        want -= cap[idx].sum()
        free[idx] = False
    return got


# ---------------------------------------------------------------- the pieces of an object
class Item:
    """A mesh with its loose pieces told apart: where every point lies along x, and where every piece starts and ends."""
    def __init__(self, o, M, full=False):
        self.o, self.M = o, M
        self.anchor = self.isl = None                        # the bed: where every piece is taken to stand, and which pieces run through
        me = o.data if o.type == "MESH" else None
        self.whole = me is None or o.ddm.role == "CAB" or len(o.modifiers) > 0 or bool(me.shape_keys) or not len(me.vertices)
        if self.whole:
            c = np.array(o.bound_box, "f8").reshape(-1, 3) if len(o.bound_box) else np.zeros((1, 3))
            x = c @ M[0, :3] + M[0, 3]
            self.lo, self.hi, self.x, self.at = np.array([x.min()]), np.array([x.max()]), None, None
            if full:
                w = c @ M[:3, :3].T + M[:3, 3]
                self.lo3, self.hi3 = w.min(0)[None], w.max(0)[None]
            return
        P, _ = loose.read(me)
        self.x = P @ M[0, :3] + M[0, 3]
        self.at, n = loose.pieces(me)
        self.lo, self.hi = np.full(n, np.inf), np.full(n, -np.inf)
        np.minimum.at(self.lo, self.at, self.x)
        np.maximum.at(self.hi, self.at, self.x)
        if full:
            W = P @ M[:3, :3].T + M[:3, 3]
            self.lo3, self.hi3 = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
            np.minimum.at(self.lo3, self.at, W)
            np.maximum.at(self.hi3, self.at, W)

    def long(self, z):
        """Which pieces run through the gaps. z: length of the zone."""
        if self.whole:
            return np.zeros(1, bool)
        e = self.hi - self.lo
        L = (e > LONG) | (e > z / 2)
        if hasattr(self, "lo3"):                             # a tank or a box is bulky, it never gets stretched
            L &= ~((e < BULKY) & (e < 3 * (self.hi3 - self.lo3)[:, 1:].max(1)))
        return L

    def shifts(self, S, z):
        """What S says for every point (or for the whole object: one number)."""
        if self.anchor is not None:
            if self.whole:
                return S(self.anchor)
            s = S(self.anchor)[self.at]
            p = self.isl[self.at]
            s[p] = (S.points if hasattr(S, "points") else S)(self.x[p])
            return s
        if self.whole:
            return S((self.lo + self.hi) / 2)
        L = self.long(z)
        s = S((self.lo + self.hi) / 2)[self.at]
        if L.any():
            p = L[self.at]
            s[p] = S(self.x[p])
        return s


def reach(items, z):
    """(low, high) of all pieces that are rigid, and the x of every point of the long ones."""
    lo, hi, xs = [], [], []
    for it in items:
        L = it.long(z)
        lo.append(it.lo[~L])
        hi.append(it.hi[~L])
        if L.any():
            xs.append(it.x[L[it.at]])
    cat = lambda v: np.concatenate(v) if v else np.zeros(0)
    return cat(lo), cat(hi), cat(xs)


class Set:
    """The objects of one part with the gaps they leave in a zone."""
    def __init__(self, items, z0, z1, memo=None):
        self.items, self.z0, self.z1 = items, z0, z1
        lo, hi, xs = reach(items, z1 - z0)
        self.gaps, self.rigid = free_gaps(lo, hi, xs, z0, z1), (lo, hi)
        self.thin = thin_x(lo, hi, z0, z1) if not len(self.gaps[0]) else None
        self.keep = np.full(len(self.gaps[0]), KEEP)
        big = [(it.lo[k], it.hi[k]) for it in items if hasattr(it, "lo3") for k in [~it.long(z1 - z0) & (np.linalg.norm(it.hi3 - it.lo3, axis=1) >= SMALL)]]
        self.roomy = free_gaps(np.concatenate([b[0] for b in big]), np.concatenate([b[1] for b in big]), np.zeros(0), z0, z1) if big else (np.zeros(0), np.zeros(0))
        if memo is not None:                                 # a gap that was narrower than 4 cm, or a cut through overlapping pieces, may close up to where it was
            self.keep[(self.gaps[0] <= memo[0]) & (memo[0] <= self.gaps[1])] = memo[1]

    def only(self, x0, x1):
        """Keeps only the gaps between x0 and x1. If there are none, the cut goes there anyway."""
        k = (self.mid() >= x0) & (self.mid() <= x1)
        if k.any():
            self.gaps, self.keep = (self.gaps[0][k], self.gaps[1][k]), self.keep[k]
        else:
            self.gaps, self.keep = (np.zeros(0), np.zeros(0)), np.zeros(0)
            self.thin = thin_x(*self.rigid, max(self.z0, x0 + .3), min(self.z1, x1 - .3))

    def span(self):
        return min(float(i.lo.min()) for i in self.items), max(float(i.hi.max()) for i in self.items)

    def width(self):
        return self.gaps[1] - self.gaps[0]

    def mid(self):
        return (self.gaps[0] + self.gaps[1]) / 2



class RampMap:
    """The bed: nothing moves at its front end, everything behind its rear end moves by the whole amount, and in between it grows evenly."""
    def __init__(self, z0, z1, total, base=0.0, p0=None, p1=None):
        self.z0, self.z1, self.t, self.base = z0, z1, total, base
        self.p0, self.p1 = (z0 if p0 is None else p0), (z1 if p1 is None else p1)

    def __call__(self, x):
        return self.base + self.t * np.clip((self.z1 - np.asarray(x, "f8")) / (self.z1 - self.z0), 0, 1)

    def points(self, x):
        """The same for the points of long pieces, which keep what is fixed to the ends whole."""
        return self.base + self.t * np.clip((self.p1 - np.asarray(x, "f8")) / (self.p1 - self.p0), 0, 1)


def rib_spacing(items):
    """(how far apart the ribs of a bed stand, their size as three whole numbers of 5 mm): the biggest family of 3 or more standing pieces
    of one size, evenly apart. .6 m and None if there is none."""
    ext, mid = [], []
    for it in items:
        if not it.whole:
            ext.append(it.hi3 - it.lo3)
            mid.append((it.hi + it.lo) / 2)
    if not ext:
        return .6, None
    ext, mid = np.concatenate(ext), np.concatenate(mid)
    height = max(float(it.hi3[:, 2].max()) for it in items) - min(float(it.lo3[:, 2].min()) for it in items)
    for tall in (.35 * height, -1.0):                        # ribs stand up; if none does, any pieces of one size will do
        k = (ext[:, 0] < 1.5) & (ext[:, 2] > tall)
        key = np.round(ext[k] / .005).astype(int)
        if not len(key):
            continue
        u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        for g in np.argsort(-cnt):
            if cnt[g] < 3:
                break
            m = np.unique(np.round(mid[k][inv == g], 2))
            m = m[np.r_[True, np.diff(m) > .25]]             # twin ribs close together count as one place
            if len(m) >= 3:
                d = float(np.median(np.diff(m)))
                if .25 <= d <= 1.5:
                    return d, u[g]
    return .6, None


def clusters(lo, hi, spacing, prefer):
    """For every rigid piece (rows of lo, hi in x, y, z): the x it is taken to stand at, and the x range of what moves with it.
    Pieces within 2 cm of each other move together. A chain longer than .9 rib spacing is cut up: every piece follows the biggest piece it touches."""
    n = len(lo)
    mid = (lo[:, 0] + hi[:, 0]) / 2
    if n < 2:
        return mid, lo[:, 0].copy(), hi[:, 0].copy()
    a, b = lo - .02, hi + .02
    o = np.argsort(a[:, 0])
    a, b = a[o], b[o]
    ax = a[:, 0]
    ends = np.searchsorted(ax, b[:, 0], "right")
    E = []
    for i in range(n):
        if ends[i] > i + 1:
            j = np.arange(i + 1, ends[i])
            j = j[(a[j, 1:] <= b[i, 1:]).all(1) & (b[j, 1:] >= a[i, 1:]).all(1)]
            if len(j):
                E.append(np.stack([np.full(len(j), i), j], 1))
    E = np.concatenate(E) if E else np.zeros((0, 2), int)
    lab = labels(np.zeros(n), E) if len(E) else np.arange(n)
    cl_lo, cl_hi = np.full(n, np.inf), np.full(n, -np.inf)
    np.minimum.at(cl_lo, lab, lo[o, 0])
    np.maximum.at(cl_hi, lab, hi[o, 0])
    ulo, uhi = cl_lo[lab], cl_hi[lab]
    L, H = lo[o], hi[o]
    pm = (L[:, 0] + H[:, 0]) / 2
    vol = np.prod(H - L, axis=1)
    q = np.lexsort((vol, prefer[o], lab))
    last = q[np.r_[lab[q][1:] != lab[q][:-1], True]]         # the rib of every cluster, else its biggest piece: what the bolts sit on
    big = np.zeros(n)
    big[lab[last]] = pm[last]
    mid = big[lab]
    cut = (uhi - ulo) > .9 * spacing
    if cut.any():
        flo, fhi, fmid = L[:, 0].copy(), H[:, 0].copy(), pm.copy()
        if len(E):
            D = np.concatenate([E, E[:, ::-1]])
            D = D[vol[D[:, 1]] > vol[D[:, 0]]]
            if len(D):
                D = D[np.lexsort((vol[D[:, 1]], D[:, 0]))]
                D = D[np.r_[D[1:, 0] != D[:-1, 0], True]]
                flo[D[:, 0]], fhi[D[:, 0]], fmid[D[:, 0]] = L[D[:, 1], 0], H[D[:, 1], 0], pm[D[:, 1]]
        ulo, uhi, mid = np.where(cut, flo, ulo), np.where(cut, fhi, uhi), np.where(cut, fmid, mid)
    out = np.empty((3, n))
    out[0, o], out[1, o], out[2, o] = mid, ulo, uhi
    return out[0], out[1], out[2]


class BedSet:
    """The bed's pieces: the zone it grows in (all but the ends), which pieces run through it and where the rigid ones stand."""
    def __init__(self, items, memo=None):
        self.items = items
        self.lo, self.hi = min(float(i.lo.min()) for i in items), max(float(i.hi.max()) for i in items)
        if memo is not None and abs(memo[0] - (self.hi - self.lo)) < .003:
            sp, key = memo[1], (np.array(memo[2:5]).round().astype(int) if len(memo) >= 5 and memo[2] > 0 else None)
        else:
            sp, key = rib_spacing(items)
        self.spacing, self.key = sp, key
        rl, rh, who, pref = [], [], [], []
        for k, it in enumerate(items):
            it.isl = np.zeros(len(it.lo), bool) if it.whole else (it.hi - it.lo) > sp / 2
            r = np.flatnonzero(~it.isl)
            rl.append(it.lo3[r])
            rh.append(it.hi3[r])
            who.append(np.stack([np.full(len(r), k), r], 1))
            pref.append((np.round((it.hi3[r] - it.lo3[r]) / .005).astype(int) == key).all(1) if key is not None else np.zeros(len(r), bool))
        rl, rh, who, pref = np.concatenate(rl), np.concatenate(rh), np.concatenate(who), np.concatenate(pref)
        self.z0, self.z1, self.front = self.lo + EDGE, self.hi - EDGE, self.hi
        self.p0, self.p1 = self.z0, self.z1                  # where the long pieces start and stop growing
        for it in items:
            it.anchor = (it.lo + it.hi) / 2
        if len(rl):
            mid, ulo, uhi = clusters(rl, rh, sp, pref)
            rear, front = ulo <= self.lo + 1e-6, uhi >= self.hi - 1e-6      # what holds the very end moves with the end, so the length is exact
            m0 = mid
            mid = np.where(rear, -1e9, np.where(front, 1e9, mid))
            height = max(float(it.hi3[:, 2].max()) for it in items) - min(float(it.lo3[:, 2].min()) for it in items)
            stand = pref | ((rh[:, 2] - rl[:, 2]) > .35 * height)
            if stand.any():                                  # the ramp runs from the first rib or post to the last, so the bays at the ends stretch like all the others
                rx = np.sort(m0[stand])
                if len(rx) >= 2:
                    if rx[0] - self.lo < .3:
                        self.z0 = float(rx[0])
                    if self.hi - rx[-1] < .3:
                        self.z1 = float(rx[-1])
                    if self.z1 - self.z0 < .5:
                        self.z0, self.z1 = self.lo + EDGE, self.hi - EDGE
            small = (uhi - ulo) <= 1.0                       # what holds an end is not left half in the ramp
            if (rear & small).any():
                self.p0 = max(self.p0, float(uhi[rear & small].max()))
            if (front & small).any():
                self.p1 = min(self.p1, float(ulo[front & small].min()))
            if self.p1 - self.p0 < .5:
                self.p0, self.p1 = self.lo + EDGE, self.hi - EDGE
            for k, it in enumerate(items):
                m = who[:, 0] == k
                it.anchor = it.anchor.copy()
                it.anchor[who[m, 1]] = mid[m]

    def length(self):
        return self.hi - self.lo

    def limit(self, d):
        """The amount the bed may really change by: between 60 % and 250 % of its length."""
        if self.z1 - self.z0 < .05:
            return 0.0
        return float(np.clip(d, -.4 * self.length(), 1.5 * self.length()))


def plan(g, a, spread, prefer=None):
    """(places of the cuts, how much each adds, the total, what to remember) for a change of a metres, as far as the gaps allow."""
    w = g.width()
    if a < 0 and not spread:                                 # only bolts and clips in the way: they and the rails between them move closer together
        lo, hi = g.roomy
        e = take(hi - lo, -a, False, np.maximum(KEEP, .4 * (hi - lo)))
        if e.sum() > (take(w, -a, False, g.keep).sum() if len(w) else 0) + .005:
            k = e > 1e-9
            return [(float(p), float(q)) for p, q in zip(lo[k], hi[k])], list(-e[k]), -float(e.sum()), None
    if not len(w):
        if a > 0 and g.thin is not None:
            x, f, b = g.thin
            return [x], [a], a, ((b - a + f) / 2, f - b) if f - b < KEEP else None
        return [], [], 0.0, None
    if a > 0:
        if spread:
            return list(g.mid()), list(a * w / w.sum()), a, None
        ok = np.arange(len(w))
        if prefer is not None and (g.mid() < prefer).any():
            ok = np.flatnonzero(g.mid() < prefer)
        i = ok[np.argmax(w[ok])]
        return [g.mid()[i]], [a], a, ((g.gaps[0][i] - a + g.gaps[1][i]) / 2, float(w[i])) if w[i] < KEEP else None
    got = take(w, -a, spread, g.keep)
    k = got > 1e-9
    return list(g.mid()[k]), list(-got[k]), -float(got.sum()), None


# ---------------------------------------------------------------- the job
def scene_memo(scene):
    """{"f": (x, what stays), "sp": (bed length, rib spacing)}: where a cut went into a gap narrower than 4 cm or through overlapping pieces,
    so that it can close up again; and how far apart the ribs of the bed stood when it was last changed."""
    m = scene.get("ddm_stretch")
    try:
        return {k: tuple(float(y) for y in x) for k, x in m.items()} if m else {}
    except (AttributeError, TypeError, ValueError, IndexError):
        return {}


def skipped(o):
    return o.ddm.role in LEAVE or o.ddm.made in FIT


class Job:
    def __init__(self, v, what):
        self.v, self.what = v, what
        self.base = v.deck() if v.deck() is not v.frame else None
        self.ok = v.frame is not None and (what == "ALL" or self.base is not None)
        if not self.ok:
            return
        memo = scene_memo(v.scene)
        self.W = {}
        for o in v.objects:
            self.world(o)
        gate = {o for o in v.objects if o.ddm.fixed == "GATE" and o is not self.base}
        self.gate = gate
        ok = lambda o: o not in gate and not skipped(o)
        self.bed = None
        if self.base is not None:
            its = [Item(o, self.W[o], True) for o in v.details(self.base) if ok(o)]
            if its:
                self.bed = BedSet(its, memo.get("sp"))
        self.near = {}                                       # flaps, latches and what moves them at an end of the bed: {object: far behind or far in front}
        if self.bed is not None:
            self.ends()
        self.frame = None
        if what == "ALL":
            its = [Item(o, self.W[o], True) for o in v.details(v.frame) if ok(o) and (self.base is None or self.base not in up(o))]
            z = self.zone(its)
            if z is not None:
                self.frame = Set(its, *z, memo.get("f"))
                self.frame.front = max(float(i.hi.max()) for i in its)

    def ends(self):
        """What turns close to an end of the bed moves with that end, with the points of its cylinders and the small lugs they sit on. So a latch still meets its flap."""
        v, b = self.v, self.bed
        for h in v.role("HINGE"):
            p = h.ddm.target
            if p is None or p is self.base or self.base not in up(p) or p.ddm.role not in WHOLE:
                continue
            x = self.world(h)[0, 3]
            if min(x - b.z0, b.z1 - x) > .8:
                continue
            end = -1e9 if x - b.z0 < b.z1 - x else 1e9
            pts = [h] + [r.a for r in v.rams() if r.ok and r.to_part is p and r.from_part is self.base and abs(self.world(r.a)[0, 3] - x) < .8]
            self.near.update({o: end for o in pts + [p]})
            for q in pts:
                c = self.world(q)[:3, 3]
                for it in b.items:
                    if it.whole:
                        continue
                    far = np.linalg.norm(np.maximum(np.maximum(it.lo3 - c, c - it.hi3), 0), axis=1)
                    k = ~it.isl & (far < .12) & (np.linalg.norm(it.hi3 - it.lo3, axis=1) < SMALL)
                    it.anchor = np.where(k, end, it.anchor)

    def world(self, o):
        if o not in self.W:
            m = np.array(o.matrix_basis, "f8")
            if o.parent is not None:
                m = self.world(o.parent) @ np.array(o.matrix_parent_inverse, "f8") @ m
            self.W[o] = m
        return self.W[o]

    def zone(self, its):
        """(low x, high x) where the frame may be cut."""
        v = self.v
        ax = v.axles()
        rad = {x: max([w.ddm.radius for w in v.wheels() if abs(self.wx(w) - x) <= .25] or [.5]) for x in ax}
        front = max(float(i.hi.max()) for i in its)
        if len(ax) >= 2 and v.s.kind != "trailer":
            gaps = [ax[i] - ax[i + 1] for i in range(len(ax) - 1)]
            i = int(np.argmax(gaps))
            z0, z1 = ax[i + 1] + rad[ax[i + 1]], ax[i] - rad[ax[i]]
        elif ax:
            z0, z1 = ax[0] + rad[ax[0]], front - .3
        else:
            lo = min(float(i.lo.min()) for i in its)
            z0, z1 = lo + .3, front - .3
        return (z0, z1) if z1 - z0 > .05 else None

    def wx(self, w):
        M = self.world(w)
        return float(M[0, :3] @ np.array(w.ddm.center) + M[0, 3])

    # ---- how much, and where
    def make(self, d):
        """(map of the frame, map of the bed, what was really done, what to remember about cuts in the frame). Nothing is changed."""
        none = Map()
        fr, bd = self.frame, self.bed
        ramp = lambda t, f0=0.0: RampMap(bd.z0, bd.z1, t, f0, bd.p0, bd.p1)
        if self.what == "BED":
            if bd is None:
                return none, none, 0.0, {}
            got = bd.limit(d)
            return none, ramp(got), got, {}
        if fr is None:
            return none, none, 0.0, {}
        front = bd.front if bd is not None else None
        a = d
        for _ in range(6):
            fm, fa, done, fmem = plan(fr, a, False, front)
            SF = Map(fm, fa)
            mem = {"f": fmem} if fmem else {}
            if bd is None or abs(done) < 1e-9:
                return SF, none, done, mem
            f0 = float(SF(front))
            dd = done - f0
            got = bd.limit(dd)
            if abs(got - dd) < 1e-6:
                return SF, ramp(got, f0), done, mem
            a = f0 + got
            if abs(a) < 1e-9:
                return none, none, 0.0, {}
        return SF, ramp(got, f0), done, mem

    # ---- doing it
    def go(self, scene, d):
        v = self.v
        SF, SB, done, mem = self.make(d)
        if abs(done) < 1e-9:
            return 0.0
        m = scene_memo(scene)
        m.update(mem)
        b = self.bed
        if b is not None and isinstance(SB, RampMap) and abs(SB.t) > 1e-9:       # the ribs' spacing, so that going back is exact
            m["sp"] = (b.length() + SB.t, b.spacing * (b.z1 - b.z0 + SB.t) / (b.z1 - b.z0), *(b.key if b.key is not None else (0, 0, 0)))
        if m:
            scene["ddm_stretch"] = {k: list(map(float, x)) for k, x in m.items()}
        box = v.load_box()
        mapof = lambda o: SB if self.base is not None and self.base in up(o) else SF
        dx, points = {}, {}                                   # world shift of every object / new points of the meshes
        root = lambda o: next((p for p in reversed(list(up(o))) if p.ddm.role in WHOLE), None)
        leave = lambda o: o.ddm.role in LEAVE or o.ddm.made in FIT
        for grp, S in ((self.frame, SF), (self.bed, SB)):
            if grp is None or (S is SF and self.what == "BED"):
                continue
            for it in grp.items:
                s = it.shifts(S, grp.z1 - grp.z0)
                if np.ptp(s) < 1e-9 or it.whole:
                    dx[it.o] = -float(s[0]) if np.ndim(s) else -float(s)
                else:
                    dx[it.o] = 0.0
                    points[it.o] = (it, -s)
        shift = {}

        def whole(r):
            if r not in shift:
                h = v.hinge(r)
                x = self.world(h)[0, 3] if h is not None else self.place(r)
                m = mapof(r)
                shift[r] = -float(m(self.near.get(r, x)))
            return shift[r]
        for o in v.objects:
            if o in dx or leave(o):
                continue
            r = root(o)
            if r is not None:
                dx[o] = whole(r)
                continue
            d_ = o.ddm.role
            if d_ == "HINGE" and o.ddm.target is not None and (root(o.ddm.target) is not None):
                dx[o] = whole(root(o.ddm.target))
            elif o in self.near:
                dx[o] = -float(SB(self.near[o]))
            elif self.what == "BED" and (d_ in ("RAM_A", "RAM_B") or (d_ == "HINGE" and o.ddm.target is self.base)):
                dx[o] = 0.0
            elif o in self.gate:
                dx[o] = -float(SB(self.place(o))) if self.base is not None else 0.0
            elif d_ == "LOAD":
                dx[o] = 0.0
            elif d_ == "SHAPE" and o.type == "MESH" and len(o.data.vertices):
                M = self.world(o)
                P, _ = loose.read(o.data)
                s = mapof(o)(P @ M[0, :3] + M[0, 3])
                dx[o] = 0.0
                points[o] = (None, -s)
            else:
                m = mapof(o)
                if d_ == "TIE" and self.base is not None and self.bed is not None:
                    lo, hi = self.bed.lo, self.bed.hi
                    if lo - .05 < self.place(o) < hi + .05:
                        m = SB
                dx[o] = -float(m(self.place(o)))
        # points
        for o, (it, s) in points.items():
            if o.data.users > 1:
                o.data = o.data.copy()
            me = o.data
            P, _ = loose.read(me)
            c0 = np.linalg.inv(self.world(o)[:3, :3])[:, 0]
            me.vertices.foreach_set("co", (P + np.outer(s, c0)).astype("f4").ravel())
            me.update()
            o.ddm.heavy = None
        # places
        act, order = {}, sorted(v.objects, key=lambda o: sum(1 for _ in up(o)))
        W0 = {o: self.world(o).copy() for o in v.objects}
        for o in order:
            p = o.parent
            ap = act.get(p, 0.0) if p is not None else 0.0
            a = dx.get(o, ap)
            act[o] = a
            if abs(a - ap) > 1e-9:
                Wp = W0[p].copy() if p is not None else np.eye(4)
                Wp[0, 3] += ap
                Wn = W0[o].copy()
                Wn[0, 3] += a
                o.matrix_basis = Matrix((np.linalg.inv(Wp @ np.array(o.matrix_parent_inverse, "f8")) @ Wn).tolist())
        if box is not None and v.one("LOAD") is not None:
            m = SB if self.base is not None else SF
            c, l, w, h, _ = box
            x0, x1 = c.x - float(m(c.x)), c.x + l - float(m(c.x + l))
            b = v.one("LOAD")
            k = b.empty_display_size * 2
            if abs(x0 - c.x) + abs(x1 - c.x - l) > 1e-9:
                bpy.context.view_layer.update()
                attach(b, b.parent, Matrix.Translation(((x0 + x1) / 2, c.y, c.z + h / 2)) @ Matrix.Diagonal(((x1 - x0) / k, w / k, h / k, 1)))
        return done

    def place(self, o):
        """Where an object is along x: a wheel at its centre, a mesh at its middle, anything else at its origin."""
        M = self.world(o)
        if o.ddm.role == "WHEEL":
            return float(M[0, :3] @ np.array(o.ddm.center) + M[0, 3])
        if o.type in GEOMETRY and len(o.bound_box):
            c = np.array(o.bound_box, "f8").reshape(-1, 3)
            x = c @ M[0, :3] + M[0, 3]
            return float((x.min() + x.max()) / 2)
        return float(M[0, 3])


# ---------------------------------------------------------------- the outside
def why(scene):
    """What keeps this vehicle from being stretched, in a sentence for the menu. Empty if nothing."""
    v = Vehicle(scene)
    if scene.ddm.kind not in ("wheeled", "trailer"):
        return "Only trucks, tractors and trailers can be made longer here. Change the model yourself, then measure it again on its own page."
    if v.frame is None:
        return "There is no frame yet"
    if v.bends() is not None:
        return "A vehicle that bends in the middle can't be stretched"
    return ""


def has_bed(scene):
    v = Vehicle(scene)
    return v.frame is not None and v.deck() is not v.frame


def length(scene, what="ALL"):
    """How long the vehicle is (what = ALL), or its bed (BED), in metres. 0 if there is none."""
    v = Vehicle(scene)
    if v.frame is None:
        return 0.0
    if what == "BED":
        if v.deck() is v.frame:
            return 0.0
        objs = v.details(v.deck())
    else:
        objs = v.details(v.frame)
    lo, hi = np.inf, -np.inf
    for o in objs:
        if o.ddm.made in FIT or not len(o.bound_box):
            continue
        c = np.array(o.bound_box, "f8").reshape(-1, 3)
        M = np.array(o.matrix_world, "f8")
        x = c @ M[0, :3] + M[0, 3]
        lo, hi = min(lo, x.min()), max(hi, x.max())
    return float(hi - lo) if hi > lo else 0.0


def change(scene, what, d):
    """Makes the vehicle (what = ALL) or only its bed (BED) longer (d > 0) or shorter. Returns how much was really done."""
    if abs(d) < 1e-6 or why(scene):
        return 0.0
    moving.rest(scene)
    scene.view_layers[0].update()
    job = Job(Vehicle(scene), what)
    if not job.ok:
        return 0.0
    done = job.go(scene, d)
    if abs(done) > 1e-9:
        tint.forget()
        loose.forget()
        solid.forget()
        ops.refresh(scene)
    return done


class DDM_OT_stretch(ops.Vehicled, bpy.types.Operator):
    """Makes the vehicle, or only its bed, longer or shorter. Wheels, cab and tanks keep their size"""
    bl_idname = "ddm.stretch"
    bl_label = "Longer or shorter"
    by: FloatProperty(name="By (m)", description="Plus: longer. Minus: shorter", default=.25, unit="LENGTH")

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        if why(sc):
            self.report({"ERROR"}, why(sc))
            return {"CANCELLED"}
        what = sc.ddm.stretch_what if has_bed(sc) else "ALL"
        got = change(sc, what, self.by)
        if abs(got) < 1e-4:
            self.report({"WARNING"}, "Nothing moved: %s are in the way" % ("the ribs" if what == "BED" else "tanks and boxes"))
            return {"CANCELLED"}
        live.mark()
        if abs(got - self.by) > .005:
            self.report({"INFO"}, "Only %.2f m: %s are in the way" % (abs(got), "the ribs" if what == "BED" else "tanks and boxes"))
        return {"FINISHED"}


def panel(l, context):
    """Its place in the menu."""
    from .ui import wrap
    sc = context.scene
    no = why(sc)
    if no:
        wrap(l, no, context)
        return
    if has_bed(sc):
        l.prop(sc.ddm, "stretch_what", expand=True)
    l.prop(sc.ddm, "long")
    r = l.row(align=True)
    r.operator("ddm.stretch", text="-25 cm").by = -.25
    r.operator("ddm.stretch", text="+25 cm").by = .25


classes = (DDM_OT_stretch,)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
