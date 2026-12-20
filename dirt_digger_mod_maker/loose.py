# SPDX-License-Identifier: GPL-3.0-or-later
"""The loose pieces of a mesh: finding them, and taking some out into an object of their own."""
import bmesh
import bpy
import numpy as np

from .model import apply, labels
from .shapes import attach, world_of

_kept = {}                                                   # {(mesh, points, edges): (piece of every point, how many)}


def forget():
    _kept.clear()


def read(me):
    """(points, edges) of a mesh in its own space."""
    P, E = np.empty(len(me.vertices) * 3, "f4"), np.empty(len(me.edges) * 2, "i4")
    me.vertices.foreach_get("co", P)
    me.edges.foreach_get("vertices", E)
    return P.reshape(-1, 3), E.reshape(-1, 2)


def places(P):
    """A number for every point, the same one for points in the same place."""
    return np.unique(P.round(4), axis=0, return_inverse=True)[1].ravel()


def seams(me, P, E):
    """Edges of one face only that lie on another such edge: there a skin was only split, as many converters do it. [(point, point)] to join."""
    use = np.empty(len(me.loops), "i4")
    me.loops.foreach_get("edge_index", use)
    rim = np.flatnonzero(np.bincount(use, minlength=len(E)) == 1)
    if len(rim) < 2:
        return np.zeros((0, 2), "i4")
    R = E[rim]
    pts, back = np.unique(R, return_inverse=True)
    k = places(P[pts])[back.reshape(-1, 2)]
    R = np.where((k[:, 0] <= k[:, 1])[:, None], R, R[:, ::-1])
    k = np.sort(k, axis=1)
    o = np.lexsort((k[:, 1], k[:, 0]))
    R, k = R[o], k[o]
    same = (k[1:] == k[:-1]).all(1) & (k[1:, 0] != k[1:, 1])
    return np.concatenate([np.stack([R[1:][same, s], R[:-1][same, s]], 1) for s in (0, 1)])


def weld(me, at):
    """Joins the points of a skin that was split, within one piece. Faces that lie there twice (both sides of a pane) stay two."""
    P, _ = read(me)
    key = np.unique(np.stack([places(P), at], 1), axis=0, return_inverse=True)[1].ravel()
    if key.max(initial=-1) + 1 == len(P):
        return
    nl = len(me.loops)
    v, s, n = np.empty(nl, "i4"), np.empty(len(me.polygons), "i4"), np.empty(len(me.polygons), "i4")
    me.loops.foreach_get("vertex_index", v)
    me.polygons.foreach_get("loop_start", s)
    me.polygons.foreach_get("loop_total", n)
    h = np.add.reduceat(np.random.default_rng(1).integers(1, 1 << 40, key.max() + 1)[key[v]], s)
    _, q, c = np.unique(h, return_inverse=True, return_counts=True)
    twice = np.zeros(len(P), bool)
    twice[v[np.repeat(c[q.ravel()] > 1, n)]] = True
    first = np.full(key.max() + 1, -1)
    free = np.flatnonzero(~twice)
    first[key[free[::-1]]] = free[::-1]
    b = bmesh.new()
    b.from_mesh(me)
    vs = list(b.verts)
    bmesh.ops.weld_verts(b, targetmap={vs[i]: vs[first[key[i]]] for i in free.tolist() if first[key[i]] != i})
    b.to_mesh(me)
    b.free()


def pieces(me):
    """(number of its loose piece for every point, how many pieces). Skins that were only split count as one."""
    k = (me.name, len(me.vertices), len(me.edges))
    if k not in _kept:
        P, E = read(me)
        if not len(P):
            return np.zeros(0, int), 0
        _, at = np.unique(labels(P, np.concatenate([E, seams(me, P, E)])) if len(E) else np.arange(len(P)), return_inverse=True)
        at = at.ravel()
        _kept[k] = at, int(at.max()) + 1
    return _kept[k]


def bounds(W, at, n):
    """(low corners, high corners) of the pieces, one row each. W: the points, in whatever space is asked for."""
    lo, hi = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
    np.minimum.at(lo, at, W)
    np.maximum.at(hi, at, W)
    return lo, hi


def world(o):
    """Points of an object in the world, as modelled."""
    return apply(world_of(o), read(o.data)[0])


def cut(scene, o, out, name, parent=None):
    """Takes the points marked in out (with their faces) from an object into a new one that stands in the same place. Nothing looks different.
    Returns the new object, the object itself if that is everything, or None."""
    from . import solid, tint
    if o.type != "MESH" or len(o.modifiers) or o.data.shape_keys or not out.any():
        return None
    if out.all():
        return o
    if o.data.users > 1:
        o.data = o.data.copy()
    o.ddm.heavy = None                                       # the model from before it was made lighter still has these pieces
    new = o.data.copy()
    for me, away in ((o.data, out), (new, ~out)):
        b = bmesh.new()
        b.from_mesh(me)
        b.verts.ensure_lookup_table()
        bmesh.ops.delete(b, geom=[b.verts[i] for i in np.flatnonzero(away)], context="VERTS")
        b.to_mesh(me)
        b.free()
        me.update()
    new.name = name
    n = bpy.data.objects.new(name, new)
    for c in o.users_collection[:1] or [scene.collection]:
        c.objects.link(n)
    attach(n, parent or o, world_of(o))
    bpy.context.view_layer.update()
    forget()
    solid.forget()
    tint.forget()
    return n
