# SPDX-License-Identifier: GPL-3.0-or-later
"""Which parts of a vehicle block each other. The rule was found by playing: two parts joined by a hinge may overlap, all others stop each other."""
import itertools
import math

import numpy as np

from . import keys

LEAST = .005                                                 # metres; less than this is only touching


def directions(a):
    """Unit vectors without doubles; a direction and its opposite count as one."""
    n = np.linalg.norm(a, axis=1)
    a = a[n > 1e-9] / n[n > 1e-9, None]
    a = np.where((a @ np.array([1, .37, .11]))[:, None] < 0, -a, a)
    return np.unique(np.round(a, 3), axis=0)


class Clash:
    """The collision blocks of one vehicle. shapes: {part: [(points where it was modelled, triangles)]}, parent: {part: part}"""
    def __init__(self, shapes, parent):
        from .solid import edges
        self.parent, self.keys, self.own, P, self.cut, self.N, self.E = parent, list(shapes), [], [], [0], [], []
        for i, k in enumerate(self.keys):
            for p, t in shapes[k]:
                p, t = np.asarray(p, float).reshape(-1, 3), np.asarray(t, int).reshape(-1, 3)
                if len(p) < 4 or not len(t):
                    continue
                self.own.append(i)
                P.append(p)
                self.cut.append(self.cut[-1] + len(p))
                self.N.append(directions(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])))
                e = np.array(edges(p, t), float).reshape(-1, 2, 3)
                self.E.append(directions(e[:, 1] - e[:, 0]))
        self.own = np.array(self.own, int)
        self.P = np.concatenate(P) if P else np.zeros((0, 3))
        self.of = np.repeat(self.own, np.diff(self.cut)) if P else np.zeros(0, int)
        free = [(a, b) for a, b in itertools.combinations(range(len(self.keys)), 2) if parent.get(self.keys[a]) != self.keys[b] and parent.get(self.keys[b]) != self.keys[a]]
        ok = np.zeros((len(self.keys),) * 2, bool)
        for a, b in free:
            ok[a, b] = ok[b, a] = True
        I, J = np.triu_indices(len(self.own), 1)
        m = ok[self.own[I], self.own[J]] if len(I) else np.zeros(0, bool)
        self.I, self.J = I[m], J[m]

    def under(self, part):
        """The part and everything that hangs on it."""
        out = set()
        for k in self.keys:
            q = k
            while q is not None:
                if q == part:
                    out.add(k)
                    break
                q = self.parent.get(q)
        return out

    def hits(self, D, moved=None):
        """{(part, part): (how deep, where)} for movements D since the model was made. moved: only what this part can have changed."""
        if not len(self.I):
            return {}
        M = np.array([np.array(D[k]) if k in D else np.eye(4) for k in self.keys])
        I, J = self.I, self.J
        if moved is not None:
            s = self.under(moved)
            s = np.array([k in s for k in self.keys])
            m = s[self.own[I]] != s[self.own[J]]
            I, J = I[m], J[m]
            if not len(I):
                return {}
        W = np.einsum("nij,nj->ni", M[self.of][:, :3, :3], self.P) + M[self.of][:, :3, 3]
        lo, hi = np.minimum.reduceat(W, self.cut[:-1]), np.maximum.reduceat(W, self.cut[:-1])
        m = ((np.minimum(hi[I], hi[J]) - np.maximum(lo[I], lo[J])) > LEAST).all(1)
        out = {}
        for i, j in zip(I[m], J[m]):
            a, b = W[self.cut[i]:self.cut[i + 1]], W[self.cut[j]:self.cut[j + 1]]
            Ri, Rj = M[self.own[i]][:3, :3].T, M[self.own[j]][:3, :3].T
            A = np.concatenate([self.N[i] @ Ri, self.N[j] @ Rj])
            d = self.gap(a, b, A)
            if d <= LEAST:
                continue
            c = np.cross((self.E[i] @ Ri)[:, None], (self.E[j] @ Rj)[None]).reshape(-1, 3)
            n = np.linalg.norm(c, axis=1)
            c = c[n > .02] / n[n > .02, None]
            if len(c):
                d = min(d, self.gap(a, b, c))
            k = self.keys[self.own[i]], self.keys[self.own[j]]
            if d > LEAST and d > out.get(k, (0,))[0]:
                out[k] = d, (np.maximum(lo[i], lo[j]) + np.minimum(hi[i], hi[j])) / 2
        return out

    @staticmethod
    def gap(a, b, axes):
        p, q = a @ axes.T, b @ axes.T
        return float(np.minimum(p.max(0) - q.min(0), q.max(0) - p.min(0)).min())


def worse(new, old):
    """The first pair that runs into each other: deeper than before, so a part can always get out again."""
    for k, (d, at) in new.items():
        if d > old.get(k, (0,))[0] + 2e-4:
            return k, at
    return None


def other(pair, clash, part):
    """The one of a pair that doesn't hang on the part."""
    s = clash.under(part)
    return pair[1] if pair[0] in s else pair[0]


def of_vehicle(v, stood=None):
    """stood: {object: where it was modelled}, needed while the vehicle is shown moved."""
    from . import solid
    S, parent = {}, {}
    for p, o, M, shapes, _ in solid.blocks(v, True):
        M = np.array((stood or {}).get(o, M))
        for P, T in shapes:
            S.setdefault(p, []).append((np.asarray(P, float).reshape(-1, 3) @ M[:3, :3].T + M[:3, 3], T))
        parent[p] = v.parent_part(p)
    return Clash(S, parent)


# ---------------------------------------------------------------- the check before the export
_told = {}


def report(v):
    """[(WARN or TIP, text, part)]. The answer is kept until a block, a hinge or a limit changes."""
    hinges = {p: v.hinge(p) for p in v.role("BED", "MOVING", "GATE") if v.physics(p) and v.hinge(p)}
    if not hinges:
        return []
    c = of_vehicle(v)
    key = (hash(np.round(c.P, 4).tobytes()), tuple(c.own), tuple(p.name for p in c.keys),
           tuple((p.name, h.ddm.lo, h.ddm.hi, h.ddm.axis) + tuple(round(x, 4) for r in h.matrix_world for x in r) for p, h in hinges.items()),
           tuple((keys.ram_lever(a), a.ddm.seconds, a.ddm.partner.name if a.ddm.partner else "") for a in v.role("RAM_A")))
    if _told.get("key") != key:
        _told["key"], _told["said"] = key, work_out(v, c, hinges)
    byname = {p.name: p for p in v.parts()}
    return [(a, t, byname.get(n)) for a, t, n in _told["said"]]


def work_out(v, c, hinges):
    from . import moving
    from .model import owner
    pos = moving.Posing(v.scene)
    lever, sec = {}, {}
    for a in v.role("RAM_A"):
        for e in (a, a.ddm.partner):
            p = owner(e) if e else None
            if p in hinges:                                  # the cylinder moves the part that hangs on the other one
                q = owner(a.ddm.partner if e is a else a) if a.ddm.partner else None
                if q is v.parent_part(p) or q is v.frame:
                    lever[p], sec[p] = keys.ram_lever(a), max(.2, a.ddm.seconds)
    flaps = [p for p in hinges if p not in lever]
    rest = c.hits(pos.matrices({}))
    out, seen = [], set()
    for a, b in rest:
        out.append(("WARN", "\"%s\" and \"%s\" stand in each other by %.0f mm. In the game they push each other apart." % (a.name, b.name, rest[a, b][0] * 1000), a.name))
        seen.add(frozenset((a, b)))
    groups = sorted(set(lever.values()))
    far = {p: moving.ends(h) for p, h in hinges.items()}

    def at(g, end, t):
        """Angles of the parts on one lever: all start together, each takes its own time."""
        return {p: far[p][end] * min(1, t * max(sec[q] for q in lever if lever[q] == g) / sec[p]) for p in lever if lever[p] == g}
    for g in groups:
        rest_of = [q for q in groups if q != g][:3]
        big = max(abs(far[p][0]) for p in lever if lever[p] == g)
        n = max(2, math.ceil(big / 2))
        for up in itertools.product((0, 1), repeat=len(rest_of)):
            base = {}
            for q, u in zip(rest_of, up):
                base.update(at(q, 0, 1) if u else {})
            for end in (0, 1):
                if not any(abs(far[p][end]) > .5 for p in lever if lever[p] == g):
                    continue
                for k in range(1, n + 1):
                    A = dict(base, **{})
                    A.update(at(g, end, k / n))
                    for (a, b), (d, _) in c.hits(pos.matrices(A)).items():
                        if frozenset((a, b)) in seen or a in flaps or b in flaps or d < .01:
                            continue
                        seen.add(frozenset((a, b)))
                        m = max((p for p in A if abs(A[p]) > .01), key=lambda p: abs(A[p]))
                        out.append(("WARN", "\"%s\" runs into \"%s\" when \"%s\" is at %.0f°. It stops there in the game." % (a.name, b.name, m.name, abs(A[m])), a.name))
    for p in flaps:                                          # tailgates and others that only hang
        f = far[p][0]
        if abs(f) < 2:
            continue
        tries = []
        for up in itertools.product((0, 1), repeat=len(groups)):
            A = {}
            for q, u in zip(groups, up):
                A.update(at(q, 0, 1) if u else {})
            got, who, old = 0.0, None, c.hits(pos.matrices(A), p)
            n = max(2, math.ceil(abs(f) / 1.5))
            for k in range(1, n + 1):
                h = c.hits(pos.matrices(dict(A, **{}) | {p: f * k / n}), p)
                w = worse(h, old)
                if w:
                    who = other(w[0], c, p)
                    break
                got, old = abs(f) * k / n, h
            tries.append((got, who, sum(up)))
        best, first = max(tries, key=lambda t: t[0]), tries[0]
        if best[0] < min(10, abs(f) * .5):
            out.append(("WARN", "\"%s\" can't open: \"%s\" is in its way, whatever you move. Change the collision blocks (Collision step) or let \"%s\" turn away further." % (p.name, best[1].name, best[1].name), p.name))
        elif first[0] < min(10, abs(f) * .5):
            out.append(("TIP", "\"%s\" holds \"%s\" shut until it has turned away. Fine if that is your latch." % (first[1].name, p.name), p.name))
    return out
