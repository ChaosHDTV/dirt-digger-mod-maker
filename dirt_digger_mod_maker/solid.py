# SPDX-License-Identifier: GPL-3.0-or-later
"""Shows the collision blocks as see-through boxes: exactly the ones that go into the mod, the automatic ones too. The dump area looks the same, in green."""
import bpy
import numpy as np
from mathutils import Matrix, Vector

from .model import Vehicle

COLOURS = ((.20, .75, 1), (1, .55, .15), (.45, .95, .35), (.95, .40, .85), (1, .88, .25), (.35, .95, .85), (.65, .55, 1), (1, .42, .38))
LIGHT = Vector((.45, -.35, .82)).normalized()
_made = {}                                                   # the same, ready for the graphics card
_kept = {}                                                   # {(scene, part or block): [(points, triangles)]} in its own space


DUMP = (.30, .95, .42)                                       # the room for the dirt
_c = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
CUBE = [(np.array(_c, "f4"), [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])]


def tubs(scene, all_of_them=True):
    """The dump areas, or only the selected ones."""
    return [o for o in scene.objects if o.ddm.role == "LOAD" and (all_of_them or o.select_get())]


def tub_picked(scene):
    return bool(tubs(scene, False))


def forget(posed=False):
    """posed: the vehicle is shown moved, so the automatic blocks stay: they can't be worked out now."""
    if posed:
        for k in [k for k in _kept if k[2] >= 0]:
            del _kept[k]
    else:
        _kept.clear()
    _made.clear()


def drop(scene, name):
    """The shape of one block changed."""
    for k in [k for k in _kept if k[0] == scene and k[1] == name]:
        del _kept[k]
    _made.clear()


def warm(scene):
    """Works out the automatic blocks while the vehicle stands at rest, so they show when it is moved."""
    from . import build
    v = Vehicle(scene)
    if v.s.mod != "VEHICLE":
        return
    for p in v.parts():
        k = (scene.name, p.name, -1)
        if k not in _kept and v.physics(p) and p.ddm.role in ("FRAME", "BED", "GATE", "MOVING") and (p.ddm.collision != "MANUAL" or not build.own_shapes(v, p)):
            _kept[k] = build.shapes_for(v, p, p.matrix_world.inverted())


def blocks(v, rest=False):
    """[(part, object it moves with, its matrix, [(points, triangles)], own?)]. While the vehicle is shown moved, only what is known already.
    rest: it stands as it was modelled right now."""
    from . import build
    if v.s.mod != "VEHICLE":
        from . import blocks as bricks
        return bricks.solids(v.scene) if v.s.mod == "BLOCKS" else []
    out = []
    for p in v.parts():
        if not v.physics(p) or p.ddm.role not in ("FRAME", "BED", "GATE", "MOVING"):
            continue
        own = build.own_shapes(v, p) if p.ddm.collision == "MANUAL" else []
        for o in own or [p]:
            k = (v.scene.name, o.name, len(o.data.vertices) if own else -1)
            if k not in _kept:
                if own:
                    a = np.empty(len(o.data.vertices) * 3, "f4")
                    o.data.vertices.foreach_get("co", a)
                    _kept[k] = [build.hull(a.reshape(-1, 3), 64)]
                elif v.s.posing and not rest:                             # automatic blocks are worked out on the vehicle at rest
                    continue
                else:
                    _kept[k] = build.shapes_for(v, p, p.matrix_world.inverted())
            out.append((p, o, o.matrix_world, _kept[k], bool(own)))
    return out


def edges(P, T):
    """Corners of the edges where the surface bends, two per edge."""
    N, seen, out = {}, {}, []
    for i, t in enumerate(T):
        n = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])
        N[i] = n / max(1e-12, np.linalg.norm(n))
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            seen.setdefault((min(a, b), max(a, b)), []).append(i)
    for (a, b), f in seen.items():
        if len(f) != 2 or abs(np.dot(N[f[0]], N[f[1]])) < .94:
            out += [tuple(map(float, P[a])), tuple(map(float, P[b]))]
    return out


def draw(scene, size, fill=True, walls=True, load=False):
    """Filled, a little lighter on top than at the sides, with clear edges."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    v = Vehicle(scene)
    face, line = gpu.shader.from_builtin("SMOOTH_COLOR"), gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    parts = []
    focus = scene.ddm.solid_edit
    for p, o, M, S, own in (blocks(v) if walls else []) + [(None, o, o.matrix_world, CUBE, True) for o in tubs(scene, load)]:
        if p is not None and p not in parts:
            parts.append(p)
        c = COLOURS[parts.index(p) % len(COLOURS)] if p is not None else DUMP
        near = o.select_get()
        faint = focus is not None and p is not None and p is not focus          # the other parts while one is edited
        R = M.to_3x3()
        with gpu.matrix.push_pop():
            gpu.matrix.multiply_matrix(M)
            for i, (P, T) in enumerate(S):
                key = (id(S), i, near, faint, c) + tuple(round(x, 2) for r in R for x in r)
                if key not in _made:
                    if len(_made) > 600:
                        _made.clear()
                    P = np.asarray(P, "f4").reshape(-1, 3)
                    pos, col = [], []
                    mid = P.mean(0)
                    for t in T:
                        a, b, d = P[t[0]], P[t[1]], P[t[2]]
                        n = Vector(np.cross(b - a, d - a).tolist())
                        if n.dot(Vector(((a + b + d) / 3 - mid).tolist())) < 0:
                            n.negate()
                        k = .62 + .38 * max(-.6, (R @ n).normalized().dot(LIGHT)) if n.length > 1e-12 else .6
                        pos += [a.tolist(), b.tolist(), d.tolist()]
                        col += [(c[0] * k, c[1] * k, c[2] * k, .05 if faint else .42 if near else .20)] * 3
                    E = edges(P, T)
                    _made[key] = batch_for_shader(face, "TRIS", {"pos": pos, "color": col}), batch_for_shader(line, "LINES", {"pos": E}) if E else None
                A, B = _made[key]
                if fill:
                    face.bind()
                    A.draw(face)
                if B:
                    line.bind()
                    line.uniform_float("viewportSize", size)
                    line.uniform_float("lineWidth", 3.2 if near else 1.0 if faint else 1.8)
                    line.uniform_float("color", (1, 1, 1, 1) if near else c + (.25 if faint else .95,))
                    B.draw(line)
    gpu.state.blend_set("NONE")


def names(v):
    """[([spot], text, colour, [part])], one per part."""
    n, at, how = {}, {}, {}
    focus = v.s.solid_edit
    for p, o, M, S, own in blocks(v):
        if focus is not None and p is not focus:
            continue
        n[p] = n.get(p, 0) + len(S)
        how[p] = own
        for P, _ in S:
            at.setdefault(p, []).append(M @ Vector(np.asarray(P, "f8").reshape(-1, 3).mean(0).tolist()))
    return [([sum(at[p], Vector()) / len(at[p])], "%s: %d %sblock%s" % (p.name, n[p], "own " if how[p] else "automatic ", "" if n[p] == 1 else "s"), COLOURS[i % len(COLOURS)] + (1,), [p]) for i, p in enumerate(n) if p in at]
