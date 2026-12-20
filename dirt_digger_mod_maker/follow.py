# SPDX-License-Identifier: GPL-3.0-or-later
"""The model of a cylinder goes along when one of its points is moved: your own tube and rod turn, move and get longer or shorter,
the stroke is worked out again, and the twin on the other side of the vehicle moves too.
Every cylinder remembers where its points were when its model last fitted (ddm.known)."""
import numpy as np
from mathutils import Matrix, Vector

from .model import Vehicle, axis_of
from .shapes import attach, world_of

# known: 1 known, 12 both ends seen from both parts, 5 hinge, 2 fitted lengths, 1 grows, 6 how far both ends went in the drag that is going on
MOVED = 2e-4


def short(r):
    return min(r.lengths) - .004


def state(r):
    """Where everything of a cylinder is, seen from the two parts it joins, so moving the whole vehicle changes nothing."""
    out = [1.0]
    for part in (r.from_part, r.to_part):
        M = world_of(part).inverted()
        out += [*(M @ r.A), *(M @ r.B)]
    h = r.hinge
    out += [*(world_of(r.from_part).inverted() @ world_of(h).translation), h.ddm.lo, h.ddm.hi]
    return out + [short(r), short(r), float(r.grows)] + [0] * 6


def differs(a, b, i, j):
    return any(abs(x - y) > MOVED for x, y in zip(a[i:j], b[i:j]))


def remember(r):
    r.a.ddm.known = state(r)


def pending(r):
    """The points were moved and the model was left where it was."""
    k = r.a.ddm.known
    return bool(r.ok and k[0] and differs(k, state(r), 1, 13))


def stretch(o, at, u, by):
    """Makes a tube or rod longer by some metres. Its two ends keep their shape. Returns how much was possible."""
    me = o.data
    n = len(me.vertices)
    if o.type != "MESH" or not n or abs(by) < 1e-5:
        return by
    if me.users > 1:
        me = o.data = me.copy()
    M = np.array(world_of(o), "f8")
    c = np.empty(n * 3, "f4")
    me.vertices.foreach_get("co", c)
    P = c.reshape(-1, 3).astype("f8") @ M[:3, :3].T + M[:3, 3] - np.array(at)
    u = np.array(u, "f8")
    s = P @ u
    thick = float(np.linalg.norm(P - s[:, None] * u, axis=1).max())
    a, b = float(s.min()), float(s.max())
    lo, hi = min(max(a, 0) + thick * 1.1, a + (b - a) * .3), max(b - thick * 2.1, a + (b - a) * .6)
    by = max(by, -(hi - lo) * .92)
    P += u * (by * np.clip((s - lo) / (hi - lo), 0, 1))[:, None] + np.array(at)
    I = np.array(world_of(o).inverted(), "f8")
    me.vertices.foreach_set("co", (P @ I[:3, :3].T + I[:3, 3]).astype("f4").ravel())
    me.update()
    return by


def fit(r, old, first):
    """Own tube (first) or rod to its points. old: the points when it last fitted, seen from its part. Returns the length it fits now."""
    d = r.a.ddm
    o, part = (d.own_tube, r.from_part) if first else (d.own_rod, r.to_part)
    i = 1 if first else 7
    was, want = old[18 if first else 19], short(r)
    if o is None or o.name not in r.v.scene.objects:
        return want
    M = world_of(part)
    A0, B0 = M @ Vector(old[i:i + 3]), M @ Vector(old[i + 3:i + 6])
    if (B0 - A0).length < .01 or (r.B - r.A).length < .01:
        return was
    p0, p1 = (A0, r.A) if first else (B0, r.B)
    u = (B0 - A0).normalized()
    got = stretch(o, p0, u if first else -u, want - was)
    Q = u.rotation_difference((r.B - r.A).normalized()).to_matrix().to_4x4()
    attach(o, part, Matrix.Translation(p1) @ Q @ Matrix.Translation(-p0) @ world_of(o))
    return was + got


def falls_short(r):
    """Its own tube and rod come apart when it is right out."""
    d = r.a.ddm
    if not d.own_tube or not d.own_rod or d.own_tube.type != "MESH" or d.own_rod.type != "MESH":
        return False
    u, far = (r.B - r.A).normalized(), []
    for o, p, w in ((d.own_tube, r.A, u), (d.own_rod, r.B, -u)):
        if not len(o.data.vertices):
            return False
        c = np.empty(len(o.data.vertices) * 3, "f4")
        o.data.vertices.foreach_get("co", c)
        M = np.array(world_of(o))
        far.append(float(((c.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3] - np.array(p)) @ np.array(w)).max()))
    return sum(far) < max(r.lengths) + .01


def mirror(scene, v):
    """A pair stays a pair: if only one side was moved, the same point on the other side goes along."""
    R = [r for r in (v.ram(a) for a in v.role("RAM_A")) if r.ok and r.a.ddm.known[0]]
    new = {r.a: state(r) for r in R}
    moved = {r.a for r in R if differs(r.a.ddm.known, new[r.a], 1, 13)}
    flip, went = Vector((1, -1, 1)), False
    for r in R:
        if r.a not in moved:
            continue
        F, T = world_of(r.from_part), world_of(r.to_part)
        was = F @ Vector(r.a.ddm.known[1:4]), T @ Vector(r.a.ddm.known[10:13])
        for q in R:
            if q.a in moved or q.from_part is not r.from_part or q.to_part is not r.to_part or abs(was[0].y) < .02:
                continue
            if (q.A - was[0] * flip).length < .004 and (q.B - was[1] * flip).length < .004:
                for h, p in ((q.a, r.A), (q.b, r.B)):
                    M = world_of(h)
                    M.translation = p * flip
                    attach(h, h.parent, M)
                moved.add(q.a)
                went = True
    return went


def brackets(a, went):
    """An end of a cylinder with a model of its own left the bracket that was modelled for it: it gets a new one."""
    b = a.ddm.partner
    for h, i, own in ((a, 0, a.ddm.own_tube), (b, 3, a.ddm.own_rod)):
        if own and h.ddm.mount == "NONE" and Vector(went[i:i + 3]).length > .03:
            h.ddm.mount = "PIN"


def run(scene, force=False, live=False):
    """Looks for moved points and fits everything to them. live: a point is being dragged right now. Returns whether anything changed."""
    import bpy
    from . import reach
    v, changed, on = Vehicle(scene), False, scene.ddm.ram_follow or force
    fresh = lambda: (bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]).update()
    if scene.ddm.ram_stop and not live:
        if reach.block(scene, v):
            fresh()
            v, changed = Vehicle(scene), True
        changed = reach.mounts(v) or changed
    if on and mirror(scene, v):
        fresh()
        v = Vehicle(scene)
        changed = True
    for a in v.role("RAM_A"):
        d = a.ddm
        if d.brackets and d.partner:                         # files from before 1.7
            d.brackets = False
            for h in (a, d.partner):
                if h.ddm.mount == "NONE":
                    h.ddm.mount = "PIN"
        if d.rod_r <= 0:
            d.rod_r = d.tube_r * .7
        r = v.ram(a)
        if not r.ok:
            continue
        old, new = list(d.known), state(r)
        if not old[0]:
            d.known = new
            continue
        ends, hinge = differs(old, new, 1, 13), differs(old, new, 13, 18)
        if not ends and not hinge:
            if not live and any(old[21:]):                   # a drag is over: what left its bracket gets a new one
                brackets(a, old[21:])
                d.known = new[:18] + old[18:20] + new[20:]
                changed = True
            continue
        if not d.auto_size:                                  # its numbers were typed or came with the mod: they follow the points too
            lo, hi = min(r.lengths), max(r.lengths)
            c, s = round(max(.05, lo - .004), 4), round(hi - lo + .008, 4)
            if abs(c - d.closed) > 1e-4 or abs(s - d.stroke) > 1e-4:
                d.closed, d.stroke = c, s
            if bool(old[20]) != r.grows and d.lever not in ("boom", "bucket"):
                d.flip = not d.flip                          # the same key still lifts
        new[18:20] = old[18:20]
        if on:
            went = [q + y - x for q, x, y in zip(old[21:], old[1:4] + old[10:13], new[1:4] + new[10:13])]
            if live:
                new[21:] = went
            else:
                brackets(a, went)
            new[18], new[19] = fit(r, old, True), fit(r, old, False)
            if not live and falls_short(r):                  # one tube and one rod can't reach that far: it gets a telescope
                from . import make
                make.remodel(a)
                v = Vehicle(scene)
                r = v.ram(a)
                new[18] = new[19] = short(r)
            d.known = new
        else:                                                # the model still stands at the old points
            new = old[:13] + new[13:18] + old[18:20] + new[20:]
            if not differs(old, new, 13, 21):
                continue
            d.known = new
        changed = True
    return changed


def renew(scene):
    """From now on the model goes along, from where it is now."""
    for a in (o for o in scene.objects if o.ddm.role == "RAM_A"):
        a.ddm.known[0] = 0


def swing(r):
    """(degrees the rod end swings seen from the tube, degrees the tube end swings seen from the rod's part) on the whole way."""
    import math
    from .model import turn
    out = []
    for me, other, part in ((r.a, r.b, r.from_part), (r.b, r.a, r.to_part)):
        d0 = r.place(other, 0) - r.place(me, 0)
        most = 0.0
        for q in r.angles[::4]:
            d = r.place(other, q) - r.place(me, q)
            if part is r.moves:
                d = turn(r.hinge, q).to_3x3().inverted() @ d
            most = max(most, math.degrees(d0.angle(d, 0)))
        out.append(most)
    return out


def axis(r):
    return axis_of(r.hinge).normalized()
