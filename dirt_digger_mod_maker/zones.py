# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Use works on foot, and what each place reaches: worked out as plain data, the view draws it (overlay.py).

Sizes come from the modding kit text (winch rope, 1.5 m stop, jack heights, 4 to 16 rings, ramp limits) and from distances seen in the
game (points.crowded). The game does not publish how far Use reaches on foot, so the discs are "about" sizes."""
import math

import numpy as np
from mathutils import Vector

from . import points, rig
from .model import Vehicle, apply, extra, turn

STOP = 1.5                                                   # the winch pulls a machine in until it is this far from the drum (modding kit)
RINGS = (4, 16)                                              # the game takes 4 to 16 tie-down rings (modding kit)
NEAR = .525                                                  # half of the usual 1.05 m between two Use places
GROUND = .015                                                # where check.py counts a ramp tip as lying on the ground
NAME = {"coupling": "Coupling", "support leg": "Support leg", "winch": "Winch", "tow point": "Tow point", "door": "Door", "ramps": "Use behind the ramps"}
_ramp = {}                                                   # worked out ramp landings, so a redraw costs nothing


def want(kind, a, b):
    """The distance the game needs between two Use places (seen in the game, the same rules as points.crowded)."""
    if {a, b} == {"coupling", "support leg"}:
        return .7
    if {a, b} == {"ramps", "tow point"}:
        return .6 if kind == "trailer" else .95
    if {a, b} == {"support leg", "winch"}:
        return 1.15
    return 1.05


def item(kind, label, centre, shape, colour, objects, radius=0.0, pts=(), at=None):
    return {"kind": kind, "label": label, "centre": Vector(centre), "shape": shape, "radius": radius, "points": [Vector(p) for p in pts],
            "colour": colour, "objects": [o for o in objects if o is not None], "at": [Vector(p) for p in (at if at is not None else [centre])]}


def far(p, q):
    return math.hypot(p.x - q.x, p.y - q.y)


def cm(x):
    return "%.0f cm" % (x * 100) if abs(x) < 1 else "%.2f m" % x


def ramp(v, o):
    """(angle it lies at, tip, length, slope, free height at its limit, arc of the tip) for a loading ramp, cached."""
    h = v.hinge(o)
    key = (o.name, tuple(round(x, 4) for r in o.matrix_world for x in r), tuple(round(x, 4) for r in h.matrix_world for x in r), h.ddm.lo, h.ddm.hi, len(o.data.vertices) if o.type == "MESH" else 0)
    if _ramp.get(o.name, (None,))[0] == key:
        return _ramp[o.name][1]
    P = v.points(o)
    if not len(P):
        return None
    p0 = h.matrix_world.translation
    d = np.linalg.norm(P - np.array(p0, "f4"), axis=1)
    keep = np.unique(np.concatenate([np.argsort(-d)[:400], np.argsort(P[:, 2])[:300], np.arange(0, len(P), max(1, len(P) // 1500))]))
    P, d = P[keep], d[keep]
    tip = P[int(d.argmax())]
    k = -1 if abs(h.ddm.lo) >= abs(h.ddm.hi) else 1          # the game drives it to the limit that is further from where it rides on the road
    limit = (h.ddm.lo if k < 0 else h.ddm.hi)
    n = max(1, int(abs(limit)))
    low = lambda deg: float(apply(turn(h, deg), P)[:, 2].min())
    free, lands = low(limit), None
    if free <= GROUND:
        lands = next((i * k for i in range(1, n + 1) if low(i * k) <= GROUND), limit)
    else:
        lands = limit
    at = apply(turn(h, lands), P)
    t = at[int(at[:, 2].argmin())]
    arc = [Vector(apply(turn(h, limit * j / 16), tip[None])[0].tolist()) for j in range(17)]
    length = float(d.max())
    slope = math.degrees(math.asin(max(-1, min(1, (p0.z - t[2]) / max(.01, length))))) if length > .01 else 0
    out = (lands, Vector(t.tolist()), length, slope, free, arc)
    _ramp[o.name] = (key, out)
    return out


def zones(scene, v=None):
    """Every drawable item: dicts {kind, label, centre, shape ("disc", "ring", "arc", "line", "box"), radius, points, colour ("ok", "warn", "info"), objects, at}."""
    v = v or Vehicle(scene)
    out, S, C = [], points.spots(v), points.crowded(v)
    bad = {id(x) for c in C for x in c[4:] if x is not None}
    bad_names = {n for c in C for n in c[:2]}
    for i, (n, p, o) in enumerate(S):
        w = [want(v.s.kind, n, m) for j, (m, _, _) in enumerate(S) if j != i]
        r = min(w) / 2 if w else NEAR
        hot = n in bad_names or (o is not None and id(o) in bad)
        t = {"coupling": "Coupling: Use on foot here", "support leg": "Support leg: Use on foot here", "winch": "Winch: Use on foot here", "tow point": "Tow point: Use on foot here",
             "door": "Door: Use on foot here", "ramps": "Ramps: Use on foot behind them folds them down and up"}[n]
        h = o.matrix_world.translation.z if o is not None else p.z
        if n in ("coupling", "tow point"):
            t += ", %.2f m above the ground" % h
        if n == "support leg":
            t += ", foot %.2f m below it" % jack(o)[0]
        if n == "winch":
            t = "Winch: reaches %.0f m, stops %.1f m from the drum" % (o.ddm.winch_rope, STOP)
        out.append(item("use", t + (" (too close to its neighbour)" if hot else ""), p, "disc", "warn" if hot else "ok", [o or v.frame], r))
        if n in ("coupling", "tow point") and h > .01:
            out.append(item("height", "%s %.2f m high" % (NAME[n], h), p, "line", "info", [o], pts=[Vector((p.x, p.y, 0)), p]))
    pos = {n: p for n, p, _ in S}
    for i, (a, p, oa) in enumerate(S):                       # how far apart each pair is, and what the game needs
        for b, q, _ in S[i + 1:]:
            d, need = far(p, q), want(v.s.kind, a, b)
            if d < need * 1.8:
                red = d < need
                out.append(item("gap", "%s and %s: %.2f m apart, the game needs %.2f m" % (a, b, d, need), (p + q) / 2, "line", "warn" if red else "info", [oa or v.frame], pts=[Vector((p.x, p.y, p.z)), Vector((q.x, q.y, p.z))]))
    for a, b, d, need, o, w in C:                            # rings too near something
        if a == "tie-down ring":
            q = w.matrix_world.translation if w is not None else pos.get(b)
            p = o.matrix_world.translation
            out.append(item("gap", "Tie-down ring and %s: %.2f m apart, the game needs %.2f m" % (b, d, need), (p + q) / 2, "line", "warn", [o], pts=[p.copy(), q.copy()]))
            out.append(item("use", "Tie-down ring: too close to %s" % b, p, "disc", "warn", [o], need / 2))
    w = v.one("WINCH")
    if w is not None:
        p, rope = w.matrix_world.translation, w.ddm.winch_rope
        for r, t in ((rope, "Reaches %.0f m" % rope), (STOP, "Stops %.1f m from the drum" % STOP)):
            ring = [Vector((p.x + r * math.cos(k * math.pi / 32), p.y + r * math.sin(k * math.pi / 32), .02)) for k in range(65)]
            out.append(item("winch", t, Vector((p.x, p.y, .02)), "ring", "ok" if r == rope else "info", [w], r, ring, [ring[16 if r == rope else 0]]))
    if v.one("JACK") is not None:
        o = v.one("JACK")
        m, p = jack(o), o.matrix_world.translation
        foot = p.z - m[0]
        stops = [("at rest", foot, "ok")] + ([("wound down %s" % cm(m[1]), foot - m[1], "info")] if m[1] else []) + ([("wound up %s" % cm(m[2]), foot + m[2], "info")] if m[2] else [])
        for t, z, c in stops:
            out.append(item("jack", "Support leg foot %s" % t, (p.x, p.y, z), "line", c, [o], pts=[(p.x - .12, p.y, z), (p.x + .12, p.y, z)]))
        out.append(item("jack", "Support leg: foot %.2f m below its marker%s" % (m[0], ", winds down %s" % cm(m[1]) if m[1] else ""), p, "line", "info", [o],
                        pts=[p, (p.x, p.y, min(z for _, z, _ in stops)), (p.x, p.y, foot + (m[2] if m[2] else 0))], at=[(p.x, p.y, foot)]))
    for r in v.role("MOVING"):
        h = v.hinge(r)
        if not r.ddm.ramp or h is None or v.s.posing:
            continue
        got = ramp(v, r)
        if got is None:
            continue
        lands, tip, length, slope, free, arc = got
        p = h.matrix_world.translation
        if free > GROUND:
            t, c = "Ramp %s: %.1f m long, its tip stays %s above the ground" % (r.name, length, cm(free)), "warn"
        else:
            t, c = "Ramp %s: %.1f m long, lies on the ground at %.0f°" % (r.name, length, abs(slope)), "ok"
        out.append(item("ramp", t, p, "arc", c, [r, h], pts=arc, at=[arc[-1]]))
        out.append(item("ramp", "Ramp %s lands here" % r.name, tip, "line", c, [r, h], pts=[p, tip], at=[tip]))
    T = v.role("TIE")
    if T:
        n = len(T)
        ok = RINGS[0] <= n <= RINGS[1]
        deck = v.deck() or v.frame
        out.append(item("tie", "Tie-down rings (%d): the game takes %d to %d" % (n, *RINGS), T[0].matrix_world.translation, "line", "ok" if ok else "warn", T,
                        pts=[], at=[o.matrix_world.translation.copy() for o in T]))
        lo, hi = rig.box_of(deck) if deck is not None else (None, None)
        P = [o.matrix_world.translation for o in T]
        wide = max((p.y for p in P), default=0) - min((p.y for p in P), default=0)
        if lo is not None and wide > .3 and hi.x - lo.x > .5:
            cx, cy, z = (lo.x + hi.x) / 2, (max(p.y for p in P) + min(p.y for p in P)) / 2, sum(p.z for p in P) / len(P)
            hl, hw = (hi.x - lo.x) * .2, wide * .3
            K = [(cx + sx * hl, cy + sy * hw) for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
            out.append(item("tie", "Example load: %.1f x %.1f m (a part of the deck, to show the chains)" % (2 * hl, 2 * hw), Vector((cx, cy, z)), "box", "info", T,
                            pts=[Vector((x, y, z)) for x, y in K + K[:1]]))
            for x, y in K:
                side = [p for p in P if (p.y > cy) == (y > cy) and (p.x - x) * (1 if x > cx else -1) > .0]
                if side:
                    q = min(side, key=lambda p: math.hypot(p.x - x, p.y - y))
                    out.append(item("chain", "Chain from the load's corner to the nearest ring beyond it: %.1f m" % math.hypot(q.x - x, q.y - y), Vector((x, y, z)), "line", "ok", T, pts=[Vector((x, y, z)), q.copy()], at=[(Vector((x, y, z)) + q) / 2]))
                else:
                    out.append(item("chain", "No ring beyond this corner on its side: the game finds no chain here", Vector((x, y, z)), "disc", "warn", T, .15))
    return out


def jack(o):
    """(foot below the marker, winds down, winds up) of a support leg, as the modding kit sheet has them."""
    z = o.matrix_world.translation.z
    return (float(extra(o).get("jack_m", round(min(1.5, max(0, z)), 2))), float(o.ddm.jack_travel), float(getattr(o.ddm, "jack_stow", 0) or 0))
