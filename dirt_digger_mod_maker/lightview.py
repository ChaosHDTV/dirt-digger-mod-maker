# SPDX-License-Identifier: GPL-3.0-or-later
"""A picture of the vehicle's lights in the 3D view: lamp lenses glow (Material Preview) and soft beams are drawn from the lamp places.

Glow: while it is on, every lamp lens material of the parts (name has "lens" or "lamp", or the finish is Lamp lens) is swapped for a copy named ddm_light_<material>
with an emission in the lens colour (red = tail, amber = beacon or indicator, clear or white = head, reversing or work). The material that was in a slot is remembered in the
custom property ddm_light_orig ({"slot": "material name"}) on the mesh (slot linked to the data) or on the object (slot linked to the object); switching it off puts it back and
removes the copies. Around saving the originals are put back (save_pre) and the glow comes again (save_post); a file opened with the lights on gets the glow again (load_post).
The export, the model check and the playtest build read the slots, so build.compile_scene, build.export and check.run are wrapped while this module is registered: the originals are
in the slots for the time they run, so a copy never reaches a mod.

Which lamp a lens belongs to: red = tail light, amber = beacon, clear or white = the nearest lamp place of a head, reversing or work light when one is less than 1.2 m from the
lens faces, else head when the faces are in the front half of the vehicle (x > middle) and reversing when in the rear half. One material over a big mesh whose faces are spread over
more than 40 % of the length counts as head and reversing together (the whole material glows): this is the limit when a lens is not a separate object.

Beams: soft, layered cones drawn from each lamp place (an empty with role LAMP), a radial pool of light where they meet the ground, and a small glow facing the camera at each lamp.
A beacon is drawn like a headlight but orange and shorter, because that is what the game does for now. Night view dims the views' studio light (studiolight_intensity, remembered in _night and put back
on switching off, around saving and on unregister) and makes the beams stronger. "Beam reach" multiplies every length. The place's own +X arrow is the beam direction (the add-on turns the rear lamps round by 180 degrees when it makes them,
and the head, work and beacon places look forward), so a rotated place turns its beam. The beam sizes are an approximation, not the game's values.
"""
import json
import math
import time
from itertools import chain

import numpy as np

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

PREFIX = "ddm_light_"
KEY = "ddm_light_orig"
KINDS = ("head", "tail", "reverse", "work", "beacon")
MODES = [("ALL", "All lights", "Every kind of light"), ("HEAD", "Headlights", ""), ("TAIL", "Tail lights", ""), ("REVERSE", "Reversing lights", ""), ("WORK", "Work lights", ""), ("BEACON", "Beacons", "")]
STRENGTH = 6.0
COLOURS = {"red": (1.0, .04, .03), "amber": (1.0, .42, .04), "white": (1.0, .88, .65)}
NEAR = 1.2                                                   # m: a lens this close to a lamp place belongs to it
BEACON_HINT = "In the game a beacon is shown like a headlight for now."
HINT = "A nice picture of how the lights look. Size and reach of the beams are an approximation, not the game's exact values."

_held = []                                                   # [(owner kind, owner name, slot, copy name)] while suspended
_depth = [0]
_orig = {}                                                   # the functions that are wrapped: {(module name, name): function}
_handles = []


# ---------------------------------------------------------------- which lenses
def is_lens(m):
    if m is None:
        return False
    from . import rules
    n = m.name.lower()
    return rules.finish(m.name)[0] == "LENS" or "lens" in n or "lamp" in n


def lens_colour(m):
    """"red", "amber" or "white" for a lens material, None when it does not glow (dark, or not to tell)."""
    n = m.name.lower()
    for k, w in (("red", ("red", "brake")), ("amber", ("amber", "orange", "yellow", "indicator")), ("white", ("clear", "white"))):
        if any(x in n for x in w):
            return k
    from . import build
    r, g, b = build.colour(m)[1]
    hi = max(r, g, b)
    if hi < .12:
        return None
    if r > .5 * hi and g < .4 * r and b < .4 * r:
        return "red"
    if r >= .9 * hi and .25 * r < g < .8 * r and b < .6 * g:
        return "amber"
    if min(r, g, b) > .6 * hi:
        return "white"
    return None


def parts(scene):
    from . import texpreview
    return texpreview.part_objects(scene)


def real(m):
    from . import texpreview
    return texpreview.real(m)


def lamp_places(scene):
    """[(kind, world position)] of the lamp places of the scene."""
    return [(o.ddm.lamp, o.matrix_world.translation.copy()) for o in scene.objects if o.type == "EMPTY" and o.ddm.role == "LAMP"]


def reach(scene):
    """(middle x, length) of the parts, in world space."""
    xs = []
    for o in parts(scene):
        M = o.matrix_world
        xs += [(M @ Vector(c)).x for c in o.bound_box]
    return ((min(xs) + max(xs)) / 2, max(xs) - min(xs)) if xs else (0.0, 0.0)


def faces_of(o, index):
    """World centres of the faces of one slot, as a list of (x, y, z); empty when it has none."""
    import numpy as np
    me = o.data
    n = len(me.polygons)
    if not n:
        return []
    c = np.empty(n * 3, "f4")
    me.polygons.foreach_get("center", c)
    k = np.empty(n, "i4")
    me.polygons.foreach_get("material_index", k)
    c = c.reshape(-1, 3)[k == index]
    if not len(c):
        return []
    M = np.array(o.matrix_world, "f4")
    return list(c @ M[:3, :3].T + M[:3, 3])


def kinds_of(colour, faces, places, mid, length):
    """The set of lamp kinds a lens of this colour shows for, from where its faces are."""
    if colour == "red":
        return {"tail"}
    if colour == "amber":
        return {"beacon"}
    if not len(faces):
        return {"head", "reverse"}
    xs = [f[0] for f in faces]
    if length and max(xs) - min(xs) > .4 * length:
        return {"head", "reverse"}
    at = Vector((sum(f[0] for f in faces) / len(faces), sum(f[1] for f in faces) / len(faces), sum(f[2] for f in faces) / len(faces)))
    near = sorted(((p - at).length, k) for k, p in places if k in ("head", "reverse", "work"))
    if near and near[0][0] < NEAR:
        return {near[0][1]}
    return {"head"} if at.x > mid else {"reverse"}


# ---------------------------------------------------------------- the copies
def glow_copy(base, colour):
    name = (PREFIX + base.name)[:63]
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = base.copy()
    m.name = name
    for k in [k for k in m.keys() if k.startswith("ddm_")]:
        del m[k]
    m["ddm_light"] = base.name
    from . import build
    if m.node_tree is None:
        m.use_nodes = True
    b = build.bsdf(m)
    c = COLOURS[colour]
    if b is not None:
        b.inputs["Emission Color"].default_value = (*c, 1.0)
        b.inputs["Emission Strength"].default_value = STRENGTH
    m.diffuse_color = (*c, 1.0)
    return m


def is_glow(m):
    return m is not None and m.get("ddm_light") is not None


def _read(owner):
    try:
        d = json.loads(owner.get(KEY, "{}"))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _owners():
    return [x for x in list(bpy.data.objects) + list(bpy.data.meshes) if KEY in x]


def _slots(owner):
    """The material list of an owner: an object's slots or a mesh's materials."""
    return owner.material_slots if isinstance(owner, bpy.types.Object) else owner.materials


def _set(owner, i, m):
    if isinstance(owner, bpy.types.Object):
        if i < len(owner.material_slots):
            owner.material_slots[i].material = m
    elif i < len(owner.materials):
        owner.materials[i] = m


def _get(owner, i):
    if isinstance(owner, bpy.types.Object):
        return owner.material_slots[i].material if i < len(owner.material_slots) else None
    return owner.materials[i] if i < len(owner.materials) else None


def restore(delete=True, hold=False):
    """The materials that were in the slots come back. delete: the copies and the records go. hold: remember the slots for resume()."""
    for owner in _owners():
        for idx in _read(owner):
            m = _get(owner, int(idx))
            if not is_glow(m):
                continue
            if hold:
                _held.append((isinstance(owner, bpy.types.Object), owner.name, int(idx), m.name, _read(owner)[idx]))
            back = bpy.data.materials.get(_read(owner)[idx]) or bpy.data.materials.get(m["ddm_light"])
            if back is not None:
                _set(owner, int(idx), back)
        del owner[KEY]
    if delete:
        for m in [m for m in bpy.data.materials if is_glow(m)]:
            bpy.data.materials.remove(m)


def apply(scene):
    """The glow of one scene, for the mode that is picked. Returns how many slots glow."""
    s = scene.ddm
    mid, length = reach(scene)
    places = lamp_places(scene)
    n = 0
    for o in parts(scene):
        for i, slot in enumerate(o.material_slots):
            m = slot.material
            base = real(m)
            if m is None or is_glow(m) or not is_lens(base):
                continue
            col = lens_colour(base)
            if col is None:
                continue
            if s.lights_mode != "ALL":
                if s.lights_mode.lower() not in kinds_of(col, faces_of(o, i), places, mid, length):
                    continue
            owner = o if slot.link == "OBJECT" else o.data
            d = _read(owner)
            d[str(i)] = m.name
            slot.material = glow_copy(base, col)
            owner[KEY] = json.dumps(d)
            n += 1
    return n


def refresh_all():
    """Puts everything back, then shows the glow again for every scene that has the lights on."""
    restore()
    n = 0
    for sc in bpy.data.scenes:
        if sc.ddm.lights_on:
            n += apply(sc)
    night_sync()
    return n


def is_on(scene):
    return bool(scene.ddm.lights_on)


def changed(scene):
    """The scene's lights switch or mode was changed."""
    refresh_all()
    try:
        from . import view
        view.redraw()
    except Exception:
        pass


def glowing(scene=None):
    """The number of slots that show a glow now."""
    return sum(len(_read(o)) for o in _owners())


# ---------------------------------------------------------------- around export, check and saving
def suspend():
    """The originals into the slots (the copies are kept). Calls can be nested."""
    _depth[0] += 1
    if _depth[0] == 1 and any(sc.ddm.lights_on for sc in bpy.data.scenes):
        _held.clear()
        restore(delete=False, hold=True)


def resume():
    _depth[0] = max(0, _depth[0] - 1)
    if _depth[0]:
        return
    held = list(_held)
    _held.clear()
    for is_obj, name, i, glow, prev in held:
        owner = (bpy.data.objects if is_obj else bpy.data.meshes).get(name)
        g = bpy.data.materials.get(glow)
        if owner is None or g is None:
            continue
        d = _read(owner)
        d[str(i)] = prev
        _set(owner, i, g)
        owner[KEY] = json.dumps(d)


def _guard(f):
    def run(*a, **k):
        suspend()
        try:
            return f(*a, **k)
        finally:
            resume()
    run._ddm_light = True
    run.__wrapped__ = f
    run.__name__ = getattr(f, "__name__", "run")
    return run


def _modules():
    from . import build, check
    return (("build", build, "compile_scene"), ("build", build, "export"), ("check", check, "run"))


@persistent
def _save_pre(*a):
    suspend_for_save()


def suspend_for_save():
    night_off()
    if any(sc.ddm.lights_on for sc in bpy.data.scenes) or _owners():
        restore()


@persistent
def _save_post(*a):
    refresh_all()


@persistent
def _load_post(*a):
    _held.clear()
    _depth[0] = 0
    _night.clear()                                           # the views of the old file are gone
    refresh_all()


# ---------------------------------------------------------------- the beams
def _unit(v):
    v = Vector(v)
    return v.normalized() if v.length > 1e-9 else Vector((1, 0, 0))


def _axis(M, tilt=0.0):
    """The beam's direction in world space: the place's +X arrow, tilted down by tilt degrees."""
    a = M.to_3x3().normalized() @ Vector((math.cos(math.radians(tilt)), 0, -math.sin(math.radians(tilt))))
    return _unit(a)


BUILDS = [0]                                                 # how often the geometry was built (the tests count it)
SEG = 24                                                     # sides of a cone
STEPS = (0, .06, .16, .30, .50, .75, 1.0)                    # rings along the length, closer together near the lamp
POOL = 32                                                    # rays of the ground pool


def _shell(origin, axis, length, half, a0, col, power):
    """(points, colours, normals) of the triangles of one cone surface. alpha a0 at the lamp falling with (1 - t) ** power to 0 at the end;
    the normals let the shader fade the surface where it is seen edge-on, which is what makes the rim soft."""
    u = axis.orthogonal().normalized()
    w = axis.cross(u)
    A, U, W = np.array(axis), np.array(u), np.array(w)
    f = np.arange(SEG) * (2 * math.pi / SEG)
    ring = np.cos(f)[:, None] * U + np.sin(f)[:, None] * W
    d = A * math.cos(half) + ring * math.sin(half)
    nr = ring * math.cos(half) - A * math.sin(half)
    t = np.array(STEPS)
    m = len(t)
    pts = np.array(origin) + d[None, :, :] * (t[:, None, None] * length)
    alpha = a0 * (1 - t) ** power
    i = np.arange(m - 1)[:, None]
    k = np.arange(SEG)[None, :]
    k2 = (k + 1) % SEG
    a, b, c, e = i * SEG + k, i * SEG + k2, (i + 1) * SEG + k, (i + 1) * SEG + k2
    tri = np.stack([a, c, e, a, e, b], -1).reshape(-1)
    P = pts.reshape(-1, 3)[tri]
    C = np.empty((len(tri), 4))
    C[:, :3] = col
    C[:, 3] = np.repeat(alpha, SEG)[tri]
    N = np.tile(nr, (m, 1))[tri]
    return P, C, N


def _pool(origin, axis, length, half, col, peak, ground):
    """(points, colours, normals): the pool of light where the beam meets the ground plane: one fan whose alpha falls to 0 at the border. Empty when it does not reach."""
    u = axis.orthogonal().normalized()
    w = axis.cross(u)
    hit = []
    for k in range(POOL):
        f = 2 * math.pi * k / POOL
        d = axis * math.cos(half) + (u * math.cos(f) + w * math.sin(f)) * math.sin(half)
        if d.z < -1e-6:
            t = (ground - origin.z) / d.z
            if 0 < t <= length:
                hit.append(origin + d * t)
                continue
        hit.append(None)
    if all(h is None for h in hit):
        return np.zeros((0, 3)), np.zeros((0, 4)), np.zeros((0, 3))
    miss = [k for k in range(POOL) if hit[k] is None]
    order = [(miss[0] + 1 + j) % POOL for j in range(POOL)] if miss else list(range(POOL))
    run = [hit[k] for k in order if hit[k] is not None]
    t = (ground - origin.z) / axis.z if axis.z < -1e-6 else -1
    centre = Vector(origin + axis * t) if 0 < t <= length else sum(run, Vector()) / len(run)
    loop = run + ([run[0]] if not miss else [])
    peak *= max(.3, 1 - (centre - origin).length / length)
    ring = ((0.0, 1.0), (.5, .3), (1.0, 0.0))
    P, C = [], []
    for (f0, g0), (f1, g1) in zip(ring, ring[1:]):
        for p, q in zip(loop, loop[1:]):
            a, b = centre + (p - centre) * f0, centre + (q - centre) * f0
            c, e = centre + (p - centre) * f1, centre + (q - centre) * f1
            for x, g in ((a, g0), (c, g1), (e, g1), (a, g0), (e, g1), (b, g0)):
                P.append((x.x, x.y, ground + .004))
                C.append((*col, min(1.0, peak * g)))
    return np.array(P), np.array(C), np.zeros((len(P), 3))


SHAPES = {  # kind: (length m, half angle degrees, tilt down degrees, colour, alpha, glow radius m)
    "head": (20.0, 20.0, 3.0, (1.0, .92, .70), .55, .25),
    "tail": (4.0, 26.0, 0.0, (1.0, .05, .03), .45, .12),
    "reverse": (8.0, 30.0, 0.0, (1.0, 1.0, 1.0), .30, .12),
    "work": (8.0, 32.0, 28.0, (1.0, 1.0, .95), .32, .2),
    "beacon": (10.0, 20.0, 3.0, (1.0, .52, .08), .50, .2),                          # in the game a beacon is drawn like a headlight
}


def beams(lamps, ground=0.0, reach=1.0, boost=1.0):
    """(points, colours, normals) as numpy arrays of the triangles of all the beams. lamps: [(kind, world matrix)]. reach: multiplies every length.
    boost: multiplies the alpha (night view). Each beam is one soft cone, a thin hot core inside it and a pool on the ground."""
    BUILDS[0] += 1
    out = [(np.zeros((0, 3)), np.zeros((0, 4)), np.zeros((0, 3)))]
    for kind, M in lamps:
        if kind not in SHAPES:
            continue
        L, h, tilt, col, a0, _ = SHAPES[kind]
        o, ax, L, h = M.translation.copy(), _axis(M, tilt), L * reach, math.radians(h)
        out.append(_shell(o, ax, L, h, min(1.0, a0 * boost), col, 1.6))
        out.append(_shell(o, ax, L * .5, h * .3, min(1.0, a0 * boost * 1.4), col, 2.6))
        out.append(_pool(o, ax, L, h, col, .22 * boost, ground))
    return tuple(np.concatenate([x[i] for x in out]) for i in range(3))


def halo_unit(col, a, n=12):
    """(points, colours) of a unit glow in the XY plane: a fan whose alpha falls from a in the middle to 0 at the rim. It is drawn turned to the camera and scaled."""
    ring = ((0.0, 1.0), (.3, .55), (.62, .2), (1.0, 0.0))
    P, C = [], []
    for (f0, g0), (f1, g1) in zip(ring, ring[1:]):
        for k in range(n):
            a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
            at = lambda f, x: (f * math.cos(x), f * math.sin(x), 0.0)
            for q, g in ((at(f0, a0), g0), (at(f1, a0), g1), (at(f1, a1), g1), (at(f0, a0), g0), (at(f1, a1), g1), (at(f0, a1), g0)):
                P.append(q)
                C.append((*col, min(1.0, a * g)))
    return P, C


def shown(scene):
    """[(kind, matrix)] of the lamp places the mode asks for (also when the markers of the places are hidden)."""
    m = scene.ddm.lights_mode
    return [(o.ddm.lamp, o.matrix_world.copy()) for o in scene.objects if o.type == "EMPTY" and o.ddm.role == "LAMP" and (m == "ALL" or o.ddm.lamp == m.lower())]


# ---------------------------------------------------------------- the drawing: everything is built once and kept until a lamp, the mode, the reach or the night view changes
_lamps = {}                                                  # {scene name: (mode, [(object, kind)])}, new after a change in the scene
_dirty = [True]
_cache = {}                                                  # key, beams (points, colours, normals), halos [(kind, position)], batch
STAT = {"n": 0, "avg": 0.0, "max": 0.0}                       # the time of the draw callback in seconds (rolling average)


@persistent
def _depsgraph(*a):
    _dirty[0] = True


def prepare(scene):
    """The cached beams of the scene, built again only when something they depend on has changed. None when there is nothing to show."""
    s = scene.ddm
    if _dirty[0] or scene.name not in _lamps or _lamps[scene.name][0] != s.lights_mode:
        m = s.lights_mode
        _lamps[scene.name] = (m, [(o, o.ddm.lamp) for o in scene.objects if o.type == "EMPTY" and o.ddm.role == "LAMP" and (m == "ALL" or o.ddm.lamp == m.lower())])
        _dirty[0] = False
    L = _lamps[scene.name][1]
    if not L:
        return None
    key = (scene.name, s.lights_mode, s.lights_beams, s.lights_reach, s.lights_night) + tuple((o.name, k, *chain.from_iterable(o.matrix_world)) for o, k in L)
    if _cache.get("key") == key:
        return _cache
    lamps = [(k, o.matrix_world.copy()) for o, k in L]
    boost = 1.6 if s.lights_night else 1.0
    _cache.clear()
    _cache.update(key=key, beams=beams(lamps, 0.0, s.lights_reach, boost) if s.lights_beams else None, halos=[(k, M.translation.copy()) for k, M in lamps], boost=boost, batch=None)
    return _cache


_gpu = {}


def _beam_shader():
    """A small shader that fades the cone where its surface is seen edge-on (soft rim from one surface). Falls back to the plain colour shader."""
    if "beam" in _gpu:
        return _gpu["beam"]
    import gpu
    try:
        iface = gpu.types.GPUStageInterfaceInfo("ddm_light_iface")
        iface.smooth("VEC4", "vcol")
        iface.smooth("VEC3", "vn")
        iface.smooth("VEC3", "vw")
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant("MAT4", "mvp")
        info.push_constant("VEC3", "eye")
        info.vertex_in(0, "VEC3", "pos")
        info.vertex_in(1, "VEC4", "color")
        info.vertex_in(2, "VEC3", "nrm")
        info.vertex_out(iface)
        info.fragment_out(0, "VEC4", "FragColor")
        info.vertex_source("void main() { vcol = color; vn = nrm; vw = pos; gl_Position = mvp * vec4(pos, 1.0); }")
        info.fragment_source("void main() { float f = 1.0; if (dot(vn, vn) > 0.25) { f = abs(dot(normalize(vn), normalize(eye - vw))); f = pow(f, 1.5); } FragColor = vec4(vcol.rgb, vcol.a * f); }")
        _gpu["beam"] = gpu.shader.create_from_info(info), True
    except Exception:
        _gpu["beam"] = gpu.shader.from_builtin("SMOOTH_COLOR"), False
    return _gpu["beam"]


def draw():
    t0 = time.perf_counter()
    try:
        _draw()
    finally:
        dt = time.perf_counter() - t0
        STAT["n"] += 1
        STAT["avg"] = dt if STAT["n"] == 1 else STAT["avg"] * .9 + dt * .1
        STAT["max"] = max(STAT["max"] * .98, dt)


def _draw():
    c = bpy.context
    sc = c.scene
    rd = getattr(c, "region_data", None)
    if sc is None or rd is None or not sc.ddm.lights_on:
        return
    cache = prepare(sc)
    if cache is None:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Matrix
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("LESS_EQUAL")
    gpu.state.depth_mask_set(False)
    try:
        inv = rd.view_matrix.inverted()
        eye = inv.translation
        if cache["beams"] is not None and len(cache["beams"][0]):
            sh, custom = _beam_shader()
            if cache["batch"] is None:
                P, C, N = cache["beams"]
                data = {"pos": P.astype("f4"), "color": C.astype("f4")}
                if custom:
                    data["nrm"] = N.astype("f4")
                cache["batch"] = batch_for_shader(sh, "TRIS", data)
            sh.bind()
            if custom:
                sh.uniform_float("mvp", gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix())
                sh.uniform_float("eye", eye)
            cache["batch"].draw(sh)
        sh = gpu.shader.from_builtin("SMOOTH_COLOR")
        rot = inv.to_3x3().to_4x4()
        for kind, pos in cache["halos"]:
            key = ("halo", kind, cache["boost"])
            if key not in _gpu:
                col, gr = SHAPES[kind][3], SHAPES[kind][5]
                P, C = halo_unit(col, min(1.0, .7 * cache["boost"]))
                _gpu[key] = batch_for_shader(sh, "TRIS", {"pos": P, "color": C})
            gr = SHAPES[kind][5]
            to = eye - pos
            at = pos + to.normalized() * .06 if to.length > 1e-6 else pos
            with gpu.matrix.push_pop():
                gpu.matrix.multiply_matrix(Matrix.Translation(at) @ rot @ Matrix.Diagonal((gr, gr, gr, 1)))
                _gpu[key].draw(sh)
    finally:
        gpu.state.depth_mask_set(True)
        gpu.state.depth_test_set("NONE")
        gpu.state.blend_set("NONE")


# ---------------------------------------------------------------- night view
NIGHT = .25
_night = {}                                                  # {"screen/area/space": the intensity it had}


def _spaces():
    for scr in bpy.data.screens:
        for ai, a in enumerate(scr.areas):
            for si, sp in enumerate(a.spaces):
                if sp.type == "VIEW_3D":
                    yield "%s/%d/%d" % (scr.name, ai, si), sp


def night_off():
    """The views get their own light back."""
    for k, sp in _spaces():
        if k in _night:
            sp.shading.studiolight_intensity = _night[k]
    _night.clear()


def night_sync():
    """Dims the views' studio light while some scene has the lights and the night view on, else puts it back."""
    want = any(sc.ddm.lights_on and sc.ddm.lights_night for sc in bpy.data.scenes)
    if not want:
        return night_off()
    for k, sp in _spaces():
        if k not in _night:
            _night[k] = sp.shading.studiolight_intensity
        sp.shading.studiolight_intensity = NIGHT


# ---------------------------------------------------------------- the buttons
class DDM_OT_lights_toggle(bpy.types.Operator):
    """Shows the vehicle's lights in the 3D view: glowing lenses and soft beams"""
    bl_idname = "ddm.lights_toggle"
    bl_label = "Show the lights"

    def execute(self, context):
        context.scene.ddm.lights_on = not context.scene.ddm.lights_on
        return {"FINISHED"}


class DDM_OT_lights_mode(bpy.types.Operator):
    """Which lights are shown"""
    bl_idname = "ddm.lights_mode"
    bl_label = "Which lights"
    mode: bpy.props.EnumProperty(items=MODES, default="ALL")

    def execute(self, context):
        context.scene.ddm.lights_mode = self.mode
        return {"FINISHED"}


def box(l, context):
    """The fold "Lights" of the panel."""
    from . import ui
    s = context.scene.ddm
    c = ui.fold(l, "ddm_lights", "Lights", True)
    if not c:
        return
    b = c.column()
    b.scale_y = 1.4
    b.operator("ddm.lights_toggle", text="Show the lights", icon="LIGHT_SPOT", depress=s.lights_on)
    c.prop(s, "lights_mode", text="Which")
    c.prop(s, "lights_beams")
    c.prop(s, "lights_reach", slider=True)
    c.prop(s, "lights_night")
    ui.wrap(c, HINT, context, "INFO")
    ui.wrap(c, BEACON_HINT, context, "INFO")


classes = (DDM_OT_lights_toggle, DDM_OT_lights_mode)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post), (bpy.app.handlers.load_post, _load_post), (bpy.app.handlers.depsgraph_update_post, _depsgraph)):
        if fn not in lst:
            lst.append(fn)
    for name, mod, fn in _modules():
        f = getattr(mod, fn)
        if not getattr(f, "_ddm_light", False):
            _orig[(name, fn)] = f
            setattr(mod, fn, _guard(f))
    if not bpy.app.background:
        _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw, (), "WINDOW", "POST_VIEW"))


def unregister():
    while _handles:
        bpy.types.SpaceView3D.draw_handler_remove(_handles.pop(), "WINDOW")
    for name, mod, fn in _modules():
        f = getattr(mod, fn)
        if getattr(f, "_ddm_light", False):
            setattr(mod, fn, _orig.pop((name, fn), getattr(f, "__wrapped__", f)))
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post), (bpy.app.handlers.load_post, _load_post), (bpy.app.handlers.depsgraph_update_post, _depsgraph)):
        if fn in lst:
            lst.remove(fn)
    try:
        restore()
        night_off()
    except Exception:
        pass
    _held.clear()
    _depth[0] = 0
    _cache.clear()
    _gpu.clear()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
