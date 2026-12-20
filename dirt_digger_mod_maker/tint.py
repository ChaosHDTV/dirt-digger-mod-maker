# SPDX-License-Identifier: GPL-3.0-or-later
"""Colours the model itself where it counts as a wheel, as the tube or as the rod of a cylinder."""
import bpy
import numpy as np
from mathutils import Matrix, Vector

from .model import Vehicle, apply, labels

WHEEL, TUBE, ROD = (.30, .95, .40), (.25, .65, 1), (1, .62, .13)
PART = (1, .85, .15)
_kept = {}                                                   # {what: triangles in the object's own space, (n, 3, 3)}
_made = {}                                                   # the same, ready for the graphics card


def forget():
    from . import loose
    _kept.clear()
    _made.clear()
    loose.forget()


def mesh(v, o):
    """(points, corners of the triangles, edges) as it is seen, modifiers included."""
    m = o.evaluated_get(v.depsgraph()).data
    m.calc_loop_triangles()
    P, T, E = np.empty(len(m.vertices) * 3, "f4"), np.empty(len(m.loop_triangles) * 3, "i4"), np.empty(len(m.edges) * 2, "i4")
    m.vertices.foreach_get("co", P)
    m.loop_triangles.foreach_get("vertices", T)
    m.edges.foreach_get("vertices", E)
    return P.reshape(-1, 3), T.reshape(-1, 3), E.reshape(-1, 2)


def counts(P, E, c, r, b):
    """For every point: its loose piece lies inside the tyre's cylinder (middle c, radius r, width b), so it is part of the wheel. An axle, a spring or a fender that hangs on it is not."""
    lab = labels(P, E)
    _, at = np.unique(lab, return_inverse=True)
    at = at.ravel()
    n = at.max() + 1
    far, lo, hi = np.zeros(n), np.full(n, np.inf), np.full(n, -np.inf)
    np.maximum.at(far, at, np.hypot(P[:, 0] - c.x, P[:, 2] - c.z))
    np.minimum.at(lo, at, P[:, 1] - c.y)
    np.maximum.at(hi, at, P[:, 1] - c.y)
    inside = np.minimum(hi, b / 2 + .01) - np.maximum(lo, -b / 2 - .01)
    return ((far <= r * 1.04) & (inside >= .5 * (hi - lo)) & (inside >= 0))[at]


def wheel(v, w):
    """[(object, key)] of what counts as this wheel, worked out where it stands at rest."""
    from . import moving
    d, out = w.ddm, []
    for o in v.details(w):
        if o.type != "MESH" or not len(o.data.polygons):
            continue
        k = (o.name, "WHEEL", len(o.data.vertices), round(d.radius, 3), round(d.width, 3), tuple(round(x, 3) for x in d.center))
        if k not in _kept:
            A, B = moving.rest_place(v, o), moving.rest_place(v, w)
            if A is None or B is None:
                continue
            P, T, E = mesh(v, o)
            ok = counts(apply(A, P), E, B @ Vector(d.center), d.radius, d.width) if len(P) else np.zeros(0, bool)
            _kept[k] = P[T[ok[T].all(1)]] if len(T) else np.empty((0, 3, 3), "f4")
        if len(_kept[k]):
            out.append((o, k))
    return out


def whole(v, top):
    """[(object, key)] of a tube or a rod, with all that moves along with it."""
    out = []
    for o in [top] + [c for c in top.children_recursive if c.ddm.role == "NONE"]:
        if o.type != "MESH" or not len(o.data.polygons) or o.hide_get():
            continue
        k = (o.name, "ALL", len(o.data.vertices), o.data.get("ddm_key", ""))
        if k not in _kept:
            P, T, _ = mesh(v, o)
            _kept[k] = P[T]
        out.append((o, k))
    return out


def ends(v, a):
    """(tube, rod) of a cylinder, its own ones or the ones the add-on makes."""
    made = {o.ddm.made: o for o in v.role("RAMMESH") if o.ddm.partner is a}
    return a.ddm.own_tube or made.get("Tube"), a.ddm.own_rod or made.get("Rod")


def things(scene):
    """[(object, key, colour with its strength)]: what the step needs, and what is selected."""
    from . import overlay, view
    if scene.ddm.mod != "VEHICLE":
        return []
    from . import cut
    L = cut.colours(scene)
    if cut.active:                                           # pieces are being clicked: only they are coloured
        return L
    v, on, out = Vehicle(scene), view.layers(scene), []
    focus = overlay.focus_of(v)
    for w in v.wheels():
        if "WHEEL" in on or w in focus:
            out += [(o, k, WHEEL + (.24 if w in focus else .10,)) for o, k in wheel(v, w)]
    if focus and scene.ddm.step == "WHEELS":                 # what moves along with the open axle
        from . import axles
        for o in axles.members(v, list(focus)):
            out += [(q, k, PART + (.20,)) for q, k in whole(v, o)]
    for a in v.role("RAM_A"):
        b = a.ddm.partner
        T = ends(v, a)
        near = any(o is not None and o.select_get() for o in (a, b) + T)
        if b is None or "RAM" not in on and not near:
            continue
        for top, col in zip(T, (TUBE, ROD)):
            if top is not None:
                out += [(o, k, col + (.36 if near else .20,)) for o, k in whole(v, top)]
    return [q for q in out if not q[0].hide_get()]


def nearer(by=.0006):
    """The view's matrix with everything a hair closer to the eye, so a tint lies on the surface and never flickers in it."""
    import gpu
    A = gpu.matrix.get_model_view_matrix()
    flat = abs(gpu.matrix.get_projection_matrix()[3][3]) > .5                    # no perspective
    return (Matrix.Translation((0, 0, .004)) if flat else Matrix.Diagonal((1 - by, 1 - by, 1 - by, 1))) @ A


def draw(scene):
    """One even coat of colour. Through other parts too, or only where the surface is really in sight."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    L = things(scene)
    if not L:
        return
    sh, through, P = gpu.shader.from_builtin("UNIFORM_COLOR"), scene.ddm.through, gpu.matrix.get_projection_matrix()
    for _, k, _ in L:
        if k not in _made:
            _made[k] = batch_for_shader(sh, "TRIS", {"pos": _kept[k].reshape(-1, 3)})
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("LESS_EQUAL")
    sh.bind()
    with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
        if through:                                          # in front of everything else, but still in the right order among themselves
            s = .3
            Z = Matrix.Identity(4)
            Z[2][2], Z[2][3] = s, s - 1
            gpu.matrix.load_projection_matrix(Z @ P)
        else:
            gpu.matrix.load_matrix(nearer())
        for paint in (False, True) if through else (True,):  # first only the depth, so nothing is coloured twice
            gpu.state.color_mask_set(paint, paint, paint, paint)
            gpu.state.depth_mask_set(not paint)
            for o, k, col in L:
                sh.uniform_float("color", col)
                with gpu.matrix.push_pop():
                    gpu.matrix.multiply_matrix(o.matrix_world)
                    _made[k].draw(sh)
    gpu.state.depth_mask_set(False)
    gpu.state.depth_test_set("NONE")
