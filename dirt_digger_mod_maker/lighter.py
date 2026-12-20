# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes a vehicle lighter for the game: hidden pieces go, small and heavy ones get simpler."""
import math
import time

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import build, loose, moving, ops, rules, solid, tint
from .model import Vehicle, apply, owner, roundest, tyre
from .shapes import world_of

RATIOS = np.array([.15, .22, .3, .4, .5, .6, .7, .8, .9, 1.0])   # how much of a piece may stay: the steps
SEE = ("GLASS", "LENS")
SMALL = 12                                                   # pieces with this many triangles or fewer stay as they are
MIN_PART = 500                                               # parts with fewer triangles are left alone
SHRINK = .004                                                # a simpler piece may not get smaller than this (m); wheels: half of it
last = {}                                                    # timings of the last run


def forget():
    tint.forget()
    loose.forget()
    solid.forget()


def tri_count(me):
    return max(0, len(me.loops) - 2 * len(me.polygons))


def count(scene):
    """Triangles the way the check counts them: every object in every part, each instance."""
    return _count(Vehicle(scene))


def _count(v):
    dg, n = v.depsgraph(), 0
    for p in v.parts():
        for q in v.details(p):
            if q.type == "MESH":
                n += tri_count(q.evaluated_get(dg).data)
    return n


def see_through(mat):
    """Glass, lamp lenses and anything with some see-through in it is no cover."""
    if mat is None:
        return False
    if rules.finish(mat.name)[0] in SEE or mat.diffuse_color[3] < .9:
        return True
    b = build.bsdf(mat)
    return b is not None and not b.inputs["Alpha"].is_linked and b.inputs["Alpha"].default_value < .9


def usable(q):
    """An object whose model this feature may change."""
    d = q.data
    return q.type == "MESH" and d is not None and not q.modifiers and q.ddm.role != "RAMMESH" and not q.ddm.made and not d.shape_keys and len(d.polygons) > 0


def meshes(v):
    """[(mesh, [objects])]: every model of the vehicle once, with the objects that use it. Not those with modifiers, shape keys, generated ones."""
    out = {}
    for p in v.parts():
        for q in v.details(p):
            if usable(q) and q not in out.setdefault(q.data, []):
                out[q.data].append(q)
    return list(out.items())


# ---------------------------------------------------------------- what is hidden
def fibonacci(n):
    i = np.arange(n) + .5
    z = 1 - 2 * i / n
    r = np.sqrt(1 - z * z)
    a = i * math.pi * (3 - 5 ** .5)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


def directions():
    """60 even directions, the six main ones first so that open pieces are found quickly."""
    axes = [(0, 0, 1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, -1)]
    return [Vector(d) for d in axes] + [Vector(d.tolist()) for d in fibonacci(54)]


def eyes_of(v):
    """{part: [places the driver can look from]}: the camera, the seat and a few points around the camera."""
    out = {}
    for c in v.role("CAM"):
        p = owner(c)
        if p is not None:
            at = world_of(c).translation
            out.setdefault(p, []).insert(0, at.copy())
            out[p] += [at + Vector((x, y, z)) for x in (-.4, 0, .4) for y in (-.4, 0, .4) for z in (-.15, .15)]
    for c in v.role("SEAT"):
        p = owner(c)
        if p is not None:
            out.setdefault(p, []).insert(1 if out.get(p) else 0, world_of(c).translation + Vector((0, 0, .8)))
    return out


def geometry(m, mats):
    """(points, triangle corners, glass per triangle) of a mesh in its own space."""
    m.calc_loop_triangles()
    P, T = np.empty(len(m.vertices) * 3, "f4"), np.empty(len(m.loop_triangles) * 3, "i4")
    m.vertices.foreach_get("co", P)
    m.loop_triangles.foreach_get("vertices", T)
    mi = np.empty(len(m.loop_triangles), "i4")
    m.loop_triangles.foreach_get("material_index", mi)
    glass = np.array([see_through(x) for x in mats], bool)
    return P.reshape(-1, 3), T.reshape(-1, 3), (glass[np.clip(mi, 0, len(glass) - 1)] if len(glass) else np.zeros(len(mi), bool))


def looks_out(tree, W, T, at, n, todo, eyes, dirs):
    """Marks in todo (per piece) the pieces that can be seen. The rest stays True: no ray found a way out."""
    A, B, C = W[T[:, 0]], W[T[:, 1]], W[T[:, 2]]
    nor = np.cross(B - A, C - A)
    area = np.linalg.norm(nor, axis=1)
    good = np.flatnonzero(area > 1e-10)
    tp = at[T[good, 0]]
    o = np.argsort(tp, kind="stable")
    order, cut = good[o], np.searchsorted(tp[o], np.arange(n + 1))
    mid = (A + B + C) / 3
    nor = nor / np.maximum(area, 1e-12)[:, None]
    for i in np.flatnonzero(todo):
        ids = order[cut[i]:cut[i + 1]]
        if not len(ids):
            todo[i] = False                                  # nothing to measure with: it stays
            continue
        every = ids
        ids = ids[np.unique(np.linspace(0, len(ids) - 1, 12).astype(int))]
        Q, t = spread(W, T[every], 24, True)                 # and all over its surface: the rim of a door is covered, its middle is not
        Q, N = np.concatenate([Q, mid[ids]]), nor[np.concatenate([every[t], ids])] * .001
        pts = [Vector(x.tolist()) for x in np.concatenate([Q + N, Q - N])]
        if tree is None or _seen(tree, pts, eyes, dirs):
            todo[i] = False


def _seen(tree, pts, eyes, dirs):
    cast = tree.ray_cast
    for d in dirs[:6]:
        for p in pts:
            if cast(p, d, 30.0)[0] is None:
                return True
    for e in eyes:
        for p in pts:
            d = e - p
            L = d.length
            if L > 1e-6 and cast(p, d / L, L)[0] is None:
                return True
    for d in dirs[6:]:
        for p in pts:
            if cast(p, d, 30.0)[0] is None:
                return True
    return False


# ---------------------------------------------------------------- simpler
def borders(me):
    """For every point: it lies where two colours meet."""
    nl = len(me.loops)
    e, mi, lt = np.empty(nl, "i4"), np.empty(len(me.polygons), "i4"), np.empty(len(me.polygons), "i4")
    me.loops.foreach_get("edge_index", e)
    me.polygons.foreach_get("material_index", mi)
    me.polygons.foreach_get("loop_total", lt)
    m = np.repeat(mi, lt)
    lo, hi = np.full(len(me.edges), 1 << 20), np.full(len(me.edges), -1)
    np.minimum.at(lo, e, m)
    np.maximum.at(hi, e, m)
    out = np.zeros(len(me.vertices), bool)
    out[loose.read(me)[1][(hi >= 0) & (lo != hi)].ravel()] = True
    return out


def decimate(scene, jobs):
    """[mesh] one simpler copy for every (mesh, which points, ratio). The caller removes them. Pieces keep their number in the point attribute ddm_piece."""
    tmp, objs, res = [], [], []
    base = {}                                                # only the pieces that are asked for, so the small jobs don't carry the whole model along
    try:
        for me in dict.fromkeys(j[0] for j in jobs):
            some = np.any([j[1] for j in jobs if j[0] is me], axis=0)
            at = next(j[3] for j in jobs if j[0] is me)
            m = me.copy()
            tmp.append(m)
            m.attributes.new("ddm_point", "INT", "POINT").data.foreach_set("value", np.arange(len(some), dtype="i4"))
            if not some.all():
                b = bmesh.new()
                b.from_mesh(m)
                vs = list(b.verts)
                bmesh.ops.delete(b, geom=[vs[i] for i in np.flatnonzero(~some)], context="VERTS")
                b.to_mesh(m)
                b.free()
            for k in (0, 1):
                some = np.empty(len(m.vertices), "i4")
                m.attributes["ddm_point"].data.foreach_get("value", some)
                if not k:
                    loose.weld(m, at[some])                  # a split skin would tear open when its points move
            m.attributes.remove(m.attributes["ddm_point"])
            base[me] = m, some, borders(m)
        for me, keep, ratio, at in jobs:
            me, some, edge = base[me]
            keep, at = keep[some], at[some]
            m = me.copy()
            m.attributes.new("ddm_piece", "INT", "POINT").data.foreach_set("value", at.astype("i4"))
            b = bmesh.new()
            b.from_mesh(m)
            vs = list(b.verts)
            bmesh.ops.delete(b, geom=[vs[i] for i in np.flatnonzero(~keep)], context="VERTS")
            b.to_mesh(m)
            b.free()
            if "custom_normal" in m.attributes:
                m.attributes.remove(m.attributes["custom_normal"])
            o = bpy.data.objects.new("ddm_tmp", m)
            g = o.vertex_groups.new(name="inside")             # where the colour changes the points stay put
            g.add(np.flatnonzero(~edge[keep]).tolist(), 1.0, "REPLACE")
            d = o.modifiers.new("simpler", "DECIMATE")
            d.vertex_group = "inside"
            d.decimate_type, d.ratio, d.use_collapse_triangulate = "COLLAPSE", float(ratio), False
            scene.collection.objects.link(o)
            tmp.append(m)
            objs.append(o)
        if objs:
            vl = scene.view_layers[0]
            vl.update()
            for o in objs:
                res.append(bpy.data.meshes.new_from_object(o.evaluated_get(vl.depsgraph)))
    finally:
        for o in objs:
            bpy.data.objects.remove(o)
        for m in tmp:
            bpy.data.meshes.remove(m)
    return res


def sharpen(m):
    """No custom normals here: edges sharper than 35 degrees are sharp, the rest smooth."""
    b = bmesh.new()
    b.from_mesh(m)
    for f in b.faces:
        f.smooth = True
    for e in b.edges:
        e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(35))
    b.to_mesh(m)
    b.free()


def levels(info, k, forced):
    """Per piece: the step (ratio) it may keep for this k."""
    r = np.clip(np.maximum(SMALL, k * info["diag"] * 100) / np.maximum(info["tris"], 1), info["floor"], 1)
    s = RATIOS[np.clip(np.searchsorted(RATIOS, r + 1e-9, side="right") - 1, 0, len(RATIOS) - 1)]
    s = np.maximum(s, forced)
    return np.where(info["free"], s, 1.0)


def plan(all_, base, aim, forced):
    """The ratios (one array per mesh) that bring the vehicle just under aim triangles. Returns (ratios, expected)."""
    def total(k):
        return base + sum(i["inst"] * float((i["tris"] * np.where(i["gone"], 0, levels(i, k, f))).sum()) for i, f in zip(all_, forced))
    lo, hi = 0.0, 1e6
    if total(0) > aim:
        hi = 0.0
    elif total(hi) <= aim:
        lo = hi
    else:
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if total(mid) <= aim else (lo, mid)
    k = lo
    return [levels(i, k, f) for i, f in zip(all_, forced)], total(k)


def limit_of(info):
    """How far the old surface may lie from the simpler one, per piece (m): 3 mm and 0.4 % of the piece's size, 8 mm at most.
    Small things 1.5 % of their size, and wheels half of it all: they are looked at from close by."""
    a = np.minimum(np.minimum(.008, .003 + .004 * info["diag"]), np.maximum(.0004, .015 * info["diag"]))
    return a / 2 if info["wheel"] else a


def spread(P, T, n, which=False):
    """n points spread evenly over the surface of these triangles, always the same ones. which: also the triangle of each."""
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    s = np.cumsum(np.linalg.norm(np.cross(B - A, C - A), axis=1))
    if not len(s) or s[-1] <= 0:
        return (np.zeros((0, 3)), np.zeros(0, int)) if which else np.zeros((0, 3))
    t = np.minimum(np.searchsorted(s, (np.arange(n) + .5) / n * s[-1]), len(T) - 1)
    u, w = (np.arange(n) * .754877666) % 1, (np.arange(n) * .569840291) % 1
    k = u + w > 1
    u[k], w[k] = 1 - u[k], 1 - w[k]
    Q = A[t] + u[:, None] * (B[t] - A[t]) + w[:, None] * (C[t] - A[t])
    return (Q, t) if which else Q


def grow(scene, work):
    """Makes the simpler pieces asked for: work is [(info, step number, which pieces)]. Writes what it found (points, triangles, how far off) into the info."""
    res = decimate(scene, [(i["me"], miss[i["at"]], RATIOS[j], i["at"]) for i, j, miss in work])
    for (i, j, miss), m in zip(work, res):
        n = i["n"]
        k = np.empty(len(m.vertices), "i4")
        m.attributes["ddm_piece"].data.foreach_get("value", k)
        if not i["cn"]:
            sharpen(m)
        P = loose.read(m)[0]
        m.calc_loop_triangles()
        T = np.empty(len(m.loop_triangles) * 3, "i4")
        m.loop_triangles.foreach_get("vertices", T)
        T = T.reshape(-1, 3)
        tp = k[T[:, 0]] if len(T) else np.zeros(0, int)
        cnt = np.bincount(tp, minlength=n)
        lo, hi = loose.bounds(P, k, n) if len(k) else (np.full((n, 3), np.inf), np.full((n, 3), -np.inf))
        order = np.argsort(tp, kind="stable")
        cut = np.searchsorted(tp[order], np.arange(n + 1))
        e = len(i["ent"])
        i["ent"].append(m)
        lim = limit_of(i)
        for p in np.flatnonzero(miss):
            ids = order[cut[p]:cut[p + 1]]
            d = np.inf
            if len(ids) and np.isfinite(lo[p]).all():
                tol = SHRINK / 2 if i["wheel"] else SHRINK
                d = max(0.0, float((lo[p] - i["lo"][p]).max()) / tol, float((i["hi"][p] - hi[p]).max()) / tol)
                if i["tyre"][p]:                             # a tyre must keep its size
                    was, now = tyre(apply(i["tmat"], i["P"][i["at"] == p])), tyre(apply(i["tmat"], P[k == p]))
                    d = max(d, abs(was[1] - now[1]) / .0025, abs(was[2] - now[2]) / .0025)
                Tp = T[ids]
                vi = np.unique(Tp)
                tree = BVHTree.FromPolygons(P[vi].tolist(), np.searchsorted(vi, Tp).tolist(), all_triangles=True)
                vs = i["vsort"][i["vcut"][p]:i["vcut"][p + 1]]
                if len(vs) > 120:
                    vs = vs[np.linspace(0, len(vs) - 1, 120).astype(int)]
                if p not in i["trees"]:                      # the old piece: points all over it, not only at its rim, and the way back
                    To = i["T"][i["tsort"][i["tcut"][p]:i["tcut"][p + 1]]]
                    vo = np.unique(To)
                    i["trees"][p] = spread(i["P"], To, int(np.clip(len(To), 24, 120))).tolist(), BVHTree.FromPolygons(i["P"][vo].tolist(), np.searchsorted(vo, To).tolist(), all_triangles=True)
                pts, old = i["trees"][p]
                far = max((tree.find_nearest(Vector(x))[3] or 0.0) for x in i["P"][vs].tolist() + pts)
                far = max([far] + [old.find_nearest(Vector(x))[3] or 0.0 for x in spread(P, Tp, int(np.clip(len(Tp), 16, 60))).tolist()])
                d = max(d, far * i["scale"] / lim[p])
                i["mm"][j][p] = far * i["scale"] * 1000
            i["dev"][j][p], i["cnt"][j][p], i["src"][j][p] = d, cnt[p], e


def stepnumber(steps):
    return np.searchsorted(RATIOS, steps - 1e-9)


def looked(i, steps):
    """(how far off, triangles) of every piece at its step. Pieces that stay as they are: 0 and their own triangles."""
    j = stepnumber(steps)
    c = np.minimum(j, len(RATIOS) - 2)
    a = np.arange(i["n"])
    D, C = np.stack([i["dev"][x] for x in range(len(RATIOS) - 1)]), np.stack([i["cnt"][x] for x in range(len(RATIOS) - 1)])
    full = j >= len(RATIOS) - 1
    return np.where(full, 0, D[c, a]), np.where(full, i["tris"], C[c, a])


def settle(scene, all_, base, aim):
    """The step of every piece: the saving that fits, while no piece gets further from its old shape than allowed. Returns (steps, triangles, aim was missed because of the shape limit)."""
    loosen, steps = 1.0, []
    for _ in range(8):
        forced, target, last_ = [np.zeros(i["n"]) for i in all_], aim, None
        for turn in range(10):
            ratios, _ = plan(all_, base, target, forced)
            steps = [np.where(i["gone"], 1.0, r) for i, r in zip(all_, ratios)]
            work = []
            for i, st in zip(all_, steps):
                j = stepnumber(st)
                for x in range(len(RATIOS) - 1):
                    miss = (j == x) & (i["src"][x] < 0)
                    if miss.any():
                        work.append((i, x, miss))
            if work:
                grow(scene, work)
            bad = False
            total = base
            for n_, (i, st) in enumerate(zip(all_, steps)):
                d, c = looked(i, st)
                off = d > loosen
                if off.any():
                    bad = True
                    forced[n_][off] = RATIOS[np.minimum(stepnumber(st[off]) + np.where(d[off] > 2.5 * loosen, 2, 1), len(RATIOS) - 1)]
                total += i["inst"] * float(np.where(i["gone"], 0, c).sum())
            if bad and turn < 9:
                continue
            if bad:                                          # no time to settle: what is off stays as it was
                for i, st in zip(all_, steps):
                    st[looked(i, st)[0] > loosen] = 1.0
                total = base + sum(i["inst"] * float(np.where(i["gone"], 0, looked(i, st)[1]).sum()) for i, st in zip(all_, steps))
                break
            if total <= aim * 1.015 or (last_ is not None and total >= last_ - 1):
                break
            last_ = total
            target -= total - aim
        if total <= rules.MAX_TRIS or loosen > 20:
            return steps, int(total), total > aim * 1.03
        loosen *= 1.5                                        # still too heavy for the game: the limit gives way, a step at a time
    return steps, int(total), True


def light(me, N):
    """Sets the normal of every corner. Blender evens them out across an edge that isn't sharp, so an edge where the light jumps is made sharp first."""
    nl = len(me.loops)
    v, e, lt = np.empty(nl, "i4"), np.empty(nl, "i4"), np.empty(len(me.polygons), "i4")
    me.loops.foreach_get("vertex_index", v)
    me.loops.foreach_get("edge_index", e)
    me.polygons.foreach_get("loop_total", lt)
    end = np.repeat(np.cumsum(lt), lt) - 1
    nxt = np.where(np.arange(nl) == end, end - np.repeat(lt, lt) + 1, np.arange(nl) + 1)
    low = v < v[nxt]
    a, b = np.where(low, np.arange(nl), nxt), np.where(low, nxt, np.arange(nl))     # the two corners at the edge, the point with the lower number first
    o = np.argsort(e, kind="stable")
    n = np.bincount(e, minlength=len(me.edges))
    first = np.cumsum(n) - n
    two = np.flatnonzero(n == 2)
    p, q = o[first[two]], o[first[two] + 1]
    sharp = n != 2
    sharp[two] = np.minimum((N[a[p]] * N[a[q]]).sum(1), (N[b[p]] * N[b[q]]).sum(1)) < math.cos(math.radians(.5))
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
    me.edges.foreach_set("use_edge_sharp", sharp)
    me.update()
    me.normals_split_custom_set(N.tolist())


def carry(i, new, rad):
    """Gives the corners of the simpler pieces the normals of the old model. rad: per piece how far to look (in the model's own units).
    Every corner looks at the old surface under it. Where that was a rounded edge of something flat, it looks a little further inside its face, or the light of the edge
    would spread over the whole face."""
    me, at, T, P = i["me"], i["at"], i["T"], i["P"]
    nl = len(new.loops)
    L = np.empty(nl, "i4")
    new.loops.foreach_get("vertex_index", L)
    pv = np.empty(len(new.vertices), "i4")
    new.attributes["ddm_piece"].data.foreach_get("value", pv)
    cur = np.empty(nl * 3, "f4")
    new.corner_normals.foreach_get("vector", cur)
    cur = cur.reshape(-1, 3)
    npoly = len(new.polygons)
    pn, lt = np.empty(npoly * 3, "f4"), np.empty(npoly, "i4")
    new.polygons.foreach_get("normal", pn)
    new.polygons.foreach_get("loop_total", lt)
    fn = pn.reshape(-1, 3)[np.repeat(np.arange(npoly), lt)]
    co = np.empty(len(new.vertices) * 3, "f4")
    new.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    me.calc_loop_triangles()
    TL = np.empty(len(me.loop_triangles) * 3, "i4")
    me.loop_triangles.foreach_get("loops", TL)
    TL = TL.reshape(-1, 3)
    CN = np.empty(len(me.loops) * 3, "f4")
    me.corner_normals.foreach_get("vector", CN)
    CN = CN.reshape(-1, 3).astype("f8")
    P8 = P.astype("f8")
    FN = np.cross(P8[T[:, 1]] - P8[T[:, 0]], P8[T[:, 2]] - P8[T[:, 0]])
    FN /= np.maximum(np.linalg.norm(FN, axis=1), 1e-12)[:, None]
    flat = np.ones(len(T), bool)                             # an old triangle whose corner normals all stand within 3 degrees of its face
    for k in range(3):
        flat &= (CN[TL[:, k]] * FN).sum(1) >= math.cos(math.radians(3))
    tpo = at[T[:, 0]]
    o = np.argsort(tpo, kind="stable")
    cut = np.searchsorted(tpo[o], np.arange(i["n"] + 1))
    was = np.empty(nl, "i4")
    new.attributes["ddm_corner"].data.foreach_get("value", was)
    dl = np.flatnonzero(was == 0)                            # new pieces take any free place in the list, so only this mark tells them apart
    cur[was > 0] = CN[was[was > 0] - 1]                      # what stayed as it was keeps its light to the dot
    pl = pv[L[dl]]
    want = fn[dl].astype("f8")
    mid = np.zeros((npoly, 3))
    lp = np.repeat(np.arange(npoly), lt)
    np.add.at(mid, lp, co[L])
    mid = (mid / lt[:, None])[lp[dl]]
    at0 = co[L[dl]].astype("f8")
    at1 = at0 + .3 * (mid - at0)                             # a little inside the face: past the old rounded edge
    hit, loc = np.full((2, len(dl)), -1), np.zeros((2, len(dl), 3))
    order = np.argsort(pl, kind="stable")
    first = np.searchsorted(pl[order], np.arange(i["n"] + 1))
    for p in np.unique(pl):
        ids = o[cut[p]:cut[p + 1]]
        if not len(ids):
            continue
        vi = np.unique(T[ids])
        tree = BVHTree.FromPolygons(P[vi].tolist(), np.searchsorted(vi, T[ids]).tolist(), all_triangles=True)
        F, r = FN[ids].tolist(), 2 * max(rad[p], 1e-3)
        near, around = tree.find_nearest, tree.find_nearest_range
        for c in order[first[p]:first[p + 1]].tolist():
            a, b, d = want[c].tolist()
            for k, x in ((0, at0[c]), (1, at1[c])):
                x = Vector(x.tolist())
                h = near(x)
                if h[2] is None:
                    continue
                g = F[h[2]]
                if g[0] * a + g[1] * b + g[2] * d < .5:      # more than 60 degrees off: the side of a bolt, the back of a sheet
                    h = min((q for q in around(x, r) if F[q[2]][0] * a + F[q[2]][1] * b + F[q[2]][2] * d >= .5), key=lambda q: q[3], default=None)
                    if h is None:
                        continue
                hit[k, c], loc[k, c] = ids[h[2]], h[0][:]

    def normal(k):
        ok = hit[k] >= 0
        t = np.where(ok, hit[k], 0)
        A, B, C = P8[T[t, 0]], P8[T[t, 1]], P8[T[t, 2]]
        v0, v1, v2 = B - A, C - A, loc[k] - A
        d00, d01, d11, d20, d21 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1), (v2 * v0).sum(1), (v2 * v1).sum(1)
        den = np.where(np.abs(d00 * d11 - d01 * d01) < 1e-18, 1, d00 * d11 - d01 * d01)
        w1, w2 = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
        W = np.clip(np.stack([1 - w1 - w2, w1, w2], 1), 0, None)
        W /= np.maximum(W.sum(1), 1e-9)[:, None]
        N = W[:, :1] * CN[TL[t, 0]] + W[:, 1:2] * CN[TL[t, 1]] + W[:, 2:] * CN[TL[t, 2]]
        ln = np.linalg.norm(N, axis=1)
        good = ok & (ln > 1e-6)
        return np.where(good[:, None], N / np.maximum(ln, 1e-12)[:, None], want), good & flat[t]
    N0, _ = normal(0)
    N1, even = normal(1)
    way = lambda a, b, deg: (a * b).sum(1) >= math.cos(math.radians(deg))
    inner = even & way(N1, want, 6) | ~way(N0, N1, 25)       # flat there, or the corner lies on an old rounded edge
    out = np.where(inner[:, None], N1, N0)
    off = ~way(out, want, 60)
    out[off] = want[off]
    cur[dl] = out
    cur[dl] = out
    light(new, cur)


def rebuilt(i, steps):
    """The new mesh of one model: hidden pieces left out, the simpler pieces put in, the rest as it was."""
    me, at, n = i["me"], i["at"], i["n"]
    new = me.copy()
    new.attributes.new("ddm_corner", "INT", "CORNER").data.foreach_set("value", np.arange(1, len(me.loops) + 1, dtype="i4"))   # faces that lie there twice get lost on the way
    b = bmesh.new()
    b.from_mesh(new)
    b.verts.ensure_lookup_table()
    bmesh.ops.delete(b, geom=[b.verts[x] for x in np.flatnonzero((i["gone"] | (steps < 1))[at])], context="VERTS")
    nrest, j = len(b.verts), stepnumber(steps)
    for x in range(len(RATIOS) - 1):
        use = (j == x) & ~i["gone"]
        for e in np.unique(i["src"][x][use]):
            want = use & (i["src"][x] == e)
            cut = bmesh.new()
            cut.from_mesh(i["ent"][e])
            cut.verts.ensure_lookup_table()
            lay = cut.verts.layers.int["ddm_piece"]
            bmesh.ops.delete(cut, geom=[v for v in cut.verts if not want[v[lay]]], context="VERTS")
            t = bpy.data.meshes.new("ddm_tmp")
            cut.to_mesh(t)
            cut.free()
            b.from_mesh(t)
            bpy.data.meshes.remove(t)
    b.to_mesh(new)
    b.free()
    new.update()
    if "ddm_piece" in new.attributes:
        if i["cn"] and nrest < len(new.vertices):
            jj = np.minimum(stepnumber(steps), len(RATIOS) - 1)
            mm = np.stack(i["mm"] + [np.zeros(n)])[jj, np.arange(n)] / 1000
            carry(i, new, np.clip(.015 * i["diag"] + mm, .003, .04) / i["scale"])
        new.attributes.remove(new.attributes["ddm_piece"])
    new.attributes.remove(new.attributes["ddm_corner"])
    return new


# ---------------------------------------------------------------- the run
def lighten(scene, keep):
    """One go. Hidden pieces go, then pieces get simpler until keep percent of the triangles are left. Returns dict(before, after, hidden, simpler)."""
    t0 = time.perf_counter()
    moving.rest(scene)
    if any(o.ddm.heavy for o in scene.objects):              # always start again from the old models
        show(scene, True)
    bpy.context.view_layer.update()
    v = Vehicle(scene)
    dg = v.depsgraph()
    parts = v.parts()
    before = _count(v)
    ptris = {p: sum(tri_count(q.evaluated_get(dg).data) for q in v.details(p) if q.type == "MESH") for p in parts}
    infos = {}
    for p in parts:
        if ptris[p] >= MIN_PART:
            for q in v.details(p):
                if usable(q):
                    i = infos.setdefault(q.data, dict(me=q.data, objs=[], pairs=[]))
                    i["pairs"].append((q, p))
                    if q not in i["objs"]:
                        i["objs"].append(q)
    all_ = []
    for me, i in infos.items():
        at, n = loose.pieces(me)
        if not n:
            continue
        q = i["objs"][0]
        P, T, glass = geometry(me, [s.material for s in q.material_slots])
        tp = at[T[:, 0]]
        i.update(at=at, n=n, T=T, P=P, tris=np.bincount(tp, minlength=n).astype(float), inst=len(i["pairs"]),
                 glassy=np.bincount(tp, weights=glass, minlength=n) > 0, protect=np.zeros(n, bool), wheel=any(p.ddm.role == "WHEEL" for _, p in i["pairs"]))
        i["lo"], i["hi"] = loose.bounds(P, at, n)
        s = sum(abs(x) for x in world_of(q).to_scale()) / 3
        i["diag"] = np.linalg.norm(i["hi"] - i["lo"], axis=1) * s
        i["gone"] = np.zeros(n, bool)
        o = np.argsort(at, kind="stable")
        i.update(tsort=np.argsort(tp, kind="stable"), tcut=np.searchsorted(np.sort(tp), np.arange(n + 1)), trees={}, vsort=o, vcut=np.searchsorted(at[o], np.arange(n + 1)), scale=s, cn="custom_normal" in me.attributes, ent=[], tyre=np.zeros(n, bool),
                 src=[np.full(n, -1) for _ in RATIOS], dev=[np.full(n, np.inf) for _ in RATIOS], cnt=[np.zeros(n) for _ in RATIOS], mm=[np.zeros(n) for _ in RATIOS])
        all_.append(i)
    base = before - sum(i["inst"] * tri_count(i["me"]) for i in all_)

    # ---- hidden pieces
    t1 = time.perf_counter()
    dirs, eyes = directions(), eyes_of(v)
    for p in parts:
        mine = [i for i in all_ if any(pp is p for _, pp in i["pairs"])]
        if not mine:
            continue
        cover, off, W = [], 0, {}
        for q in v.details(p):
            if q.type != "MESH":
                continue
            P, T, glass = geometry(q.evaluated_get(dg).data if q.modifiers else q.data, [s.material for s in q.material_slots])
            W[q] = apply(world_of(q), P)
            cover.append((W[q], T, ~glass))
        pts = np.concatenate([c[0] for c in cover])
        tri = np.concatenate([c[1][c[2]] + o for c, o in zip(cover, np.cumsum([0] + [len(c[0]) for c in cover[:-1]]))])
        tree = BVHTree.FromPolygons(pts.tolist(), tri.tolist(), all_triangles=True) if len(tri) else None
        tyre = roundest(v.details(p)) if p.ddm.role == "WHEEL" else None
        for i in mine:
            for q, pp in i["pairs"]:
                if pp is not p:
                    continue
                first = "mark" not in i
                if first:
                    i["mark"] = (~i["glassy"]) & (i["tris"] > 0)
                if tyre is not None:                         # the piece that gives the wheel its size stays
                    a, b = loose.bounds(W[q], i["at"], i["n"])
                    e = tyre.max(0) - tyre.min(0)
                    like = ((b - a)[:, 0] >= .94 * e[0]) & ((b - a)[:, 2] >= .94 * e[2])   # all tyres of a twin wheel
                    i["mark"][like] = False
                    i["tyre"], i["tmat"] = like | i.get("tyre", False), world_of(q)
                looks_out(tree, W[q], i["T"], i["at"], i["n"], i["mark"], eyes.get(p, []), dirs)
    for i in all_:
        i["gone"] = i.pop("mark", np.zeros(i["n"], bool))
    hidden = int(sum(i["gone"].sum() for i in all_))
    last["hidden"] = time.perf_counter() - t1

    # ---- simpler
    aim = min(before * keep / 100.0, 285000)
    after_hidden = base + sum(i["inst"] * float((i["tris"] * ~i["gone"]).sum()) for i in all_)
    for i in all_:
        i["free"] = ~i["gone"] & (i["tris"] > SMALL)
        i["floor"] = np.full(i["n"], .4 if i["wheel"] else .15)
    t2 = time.perf_counter()
    new, simpler, limited = {}, 0, False
    try:
        if after_hidden > aim:
            steps, after, limited = settle(scene, all_, base, aim)
        else:
            steps = [np.ones(i["n"]) for i in all_]
        last["worst_mm"] = max([float(np.where(st < 1, np.stack(i["mm"])[np.minimum(stepnumber(st), len(RATIOS) - 1), np.arange(i["n"])], 0).max()) for i, st in zip(all_, steps)] + [0.0])
        t3 = time.perf_counter()
        for i, st in zip(all_, steps):
            if i["gone"].any() or (st < 1).any():
                new[i["me"]] = (rebuilt(i, st),)
                simpler += int((st < 1).sum())
    finally:
        for i in all_:
            for m in i["ent"]:
                bpy.data.meshes.remove(m)
    last["simpler"] = time.perf_counter() - t2
    last["build"] = time.perf_counter() - t3 if "t3" in dir() else 0

    # ---- put them in
    prior = {o: o.ddm.heavy for i in all_ for o in i["objs"] if o.ddm.heavy}
    for i in all_:
        me, n = i["me"], new.get(i["me"])
        if n is None:
            continue
        me["ddm_light_name"] = me.get("ddm_light_name") or me.name
        for o in i["objs"]:
            o.ddm.heavy, o.data = me, n[0]
    for i in all_:                                           # nothing left to change: the old model is the model again
        me = i["me"]
        if me not in new and "ddm_light_name" in me:
            for o in i["objs"]:
                o.ddm.heavy = None
            me.name = me.pop("ddm_light_name")
    for o, L in prior.items():
        if o.ddm.heavy is L:                                 # left alone this time: the lighter one it had stays
            o.data, o.ddm.heavy = L, o.data
    for L in set(prior.values()):
        if L.users == 0:
            bpy.data.meshes.remove(L)
    for me, n in new.items():
        me.name = me["ddm_light_name"] + ".before"
        n[0].name = me["ddm_light_name"]
    scene.ddm.light_before = False
    forget()
    bpy.context.view_layer.update()
    after = _count(Vehicle(scene))
    scene["ddm_light"] = [before, after]
    last["all"] = time.perf_counter() - t0
    return dict(before=before, after=after, hidden=hidden, simpler=simpler, limited=limited, changed=[o for i in all_ if i["me"] in new for o in i["objs"]])


# ---------------------------------------------------------------- compare, undo, keep
def with_old(scene):
    return [o for o in scene.objects if o.type == "MESH" and o.ddm.heavy]


def show(scene, before):
    """Shows the old models (before) or the lighter ones. The other one waits in ddm.heavy."""
    before = bool(before)
    s = scene.ddm
    if before == s.light_before or not with_old(scene):
        s.light_before = before if with_old(scene) else False
        return
    for o in with_old(scene):
        o.data, o.ddm.heavy = o.ddm.heavy, o.data
    s.light_before = before
    forget()


def undo(scene):
    """The old models come back for good."""
    show(scene, True)
    gone = set()
    for o in with_old(scene):
        gone.add(o.ddm.heavy)
        o.ddm.heavy = None
    for L in gone:
        if L.users == 0:
            bpy.data.meshes.remove(L)
    for o in scene.objects:
        if o.type == "MESH" and o.data and "ddm_light_name" in o.data:
            o.data.name = o.data.pop("ddm_light_name")
    scene.ddm.light_before = False
    scene.pop("ddm_light", None)
    forget()


def keep(scene):
    """The lighter models stay, the old ones are forgotten."""
    show(scene, False)
    gone = set()
    for o in with_old(scene):
        gone.add(o.ddm.heavy)
        o.ddm.heavy = None
    for M in gone:
        if M.users == 0:
            bpy.data.meshes.remove(M)
    scene.ddm.light_before = False
    scene.pop("ddm_light", None)
    forget()


# ---------------------------------------------------------------- buttons
class DDM_OT_lighter(ops.Vehicled, bpy.types.Operator):
    """Takes pieces nobody can see out of the vehicle and makes small, heavy ones simpler, so it fits into the game"""
    bl_idname = "ddm.lighter"
    bl_label = "Make it lighter"

    def execute(self, context):
        sc = context.scene
        win = context.window
        if win:
            win.cursor_set("WAIT")
        try:
            moving.rest(sc)
            r = lighten(sc, sc.ddm.light_keep)
        finally:
            if win:
                win.cursor_set("DEFAULT")
        ops.refresh(sc)
        if r["after"] >= r["before"]:
            self.report({"INFO"}, "Nothing to take out: every piece can be seen and none can get simpler")
            return {"FINISHED"}
        self.report({"INFO"}, "{:,} is now {:,} triangles: {} hidden pieces gone, {} pieces simpler{}".format(r["before"], r["after"], r["hidden"], r["simpler"], ". More would show" if r["limited"] else ""))
        return {"FINISHED"}


class DDM_OT_light_show(ops.Vehicled, bpy.types.Operator):
    """Swaps between the old models and the lighter ones, to compare. What is shown is what the check and the export use"""
    bl_idname = "ddm.light_show"
    bl_label = "Compare"
    before: BoolProperty(options={"HIDDEN"})

    def execute(self, context):
        sc = context.scene
        moving.rest(sc)
        show(sc, self.before)
        ops.refresh(sc)
        return {"FINISHED"}


class DDM_OT_light_undo(ops.Vehicled, bpy.types.Operator):
    """Puts the old models back and drops the lighter ones"""
    bl_idname = "ddm.light_undo"
    bl_label = "Put the old model back"

    def execute(self, context):
        moving.rest(context.scene)
        undo(context.scene)
        ops.refresh(context.scene)
        return {"FINISHED"}


class DDM_OT_light_keep(ops.Vehicled, bpy.types.Operator):
    """Keeps the lighter models and forgets the old ones for good"""
    bl_idname = "ddm.light_keep"
    bl_label = "Keep it, forget the old one"

    def execute(self, context):
        moving.rest(context.scene)
        keep(context.scene)
        ops.refresh(context.scene)
        return {"FINISHED"}


def panel(l, context):
    """Its place in the menu."""
    sc = context.scene
    s = sc.ddm
    l.label(text="{:,} of {:,} triangles".format(s.tris, rules.MAX_TRIS))
    l.prop(s, "light_keep")
    l.operator("ddm.lighter")
    if not with_old(sc):
        return
    a = sc.get("ddm_light") or (0, 0)
    c = l.column(align=True)
    r = c.row(align=True)
    r.operator("ddm.light_show", text="Before", depress=s.light_before).before = True
    r.operator("ddm.light_show", text="After", depress=not s.light_before).before = False
    c.label(text="Before: {:,} triangles. After: {:,}.".format(a[0], a[1]))
    c.label(text="The game gets the one you see")
    l.operator("ddm.light_undo")
    l.operator("ddm.light_keep")


classes = (DDM_OT_lighter, DDM_OT_light_show, DDM_OT_light_undo, DDM_OT_light_keep)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
