"""Generic bake: plain colours, a livery mask, procedural wear and dirt by material class, gloss and ambient occlusion, all through emission bakes into float pictures.
Writes the lay_all_*.npy contract into the work folder.
Run: blender -b unwrapped.blend --factory-startup -P bake.py -- job.json"""
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import recipe  # noqa: E402

job = common.load_job()
S = job["settings"]
size, samples = int(S.get("size", 1024)), int(S.get("samples", 16))
sc = common.link_all()
objs = common.mesh_objects(job)
KINDS, MATS = job["kinds"], job["materials"]


def face_amounts():
    """The per-face wear and dirt amounts: from amounts.npz (written by the add-on at the start of this step; no entry means 1.0 everywhere),
    else what the work copy carries. Every part ends with both attributes, because Cycles reads a missing one as 0."""
    import numpy as _np
    f = os.path.join(job["work"], "amounts.npz")
    z = _np.load(f) if os.path.isfile(f) else None
    for o in objs:
        me, n = o.data, len(o.data.polygons)
        for which, name in recipe.all_attrs().items():
            key = "%s__%s" % (o.name, which)
            arr = None
            if z is not None:
                arr = z[key] if key in z.files and len(z[key]) == n else None
            at = me.attributes.get(name)
            if at is None or at.domain != "FACE" or at.data_type != "FLOAT":
                if at is not None:
                    me.attributes.remove(at)
                at = me.attributes.new(name, "FLOAT", "FACE")
            at.data.foreach_set("value", (arr if arr is not None else _np.ones(n)).astype(_np.float32))


face_amounts()
recipe.set_types(S.get("tpl_sliders"))                       # the global amount of each type of wear and dirt
sc.render.engine = "CYCLES"
cy = sc.cycles
cy.device = "CPU"
cy.samples = samples
cy.use_adaptive_sampling = False
cy.use_denoising = False
b = sc.render.bake
b.use_selected_to_active = False
b.use_clear = True
b.margin = 0
b.margin_type = "EXTEND"
b.target = "IMAGE_TEXTURES"
b.use_pass_direct = b.use_pass_indirect = False


def info(name):
    m = MATS.get(name) or {"kind": "paint", "colour": [.5, .5, .5], "rough": .5, "metal": 0.0}
    k = KINDS.get(m["kind"]) or KINDS["paint"]
    return m, k


NB = recipe.NB
wear, dirt = recipe.wear, recipe.dirt


# ---------------------------------------------------------------- the passes: (kind info) -> emission colour
def p_const(v):
    return lambda nb, k, m: v


def p_base(nb, k, m):
    return tuple(m["colour"][:3])


def p_mask(nb, k, m):
    return (0.0, 1.0 if k.get("livery") else 0.0, 0.0)


def p_clean(nb, k, m):
    return tuple(m["colour"][:3]) if k.get("livery") else (0.0, 0.0, 0.0)


def over(bg, which):
    def f(nb, k, m):
        a, c = (wear(nb, k, m)[:2] if which == "wear" else dirt(nb, k, m))
        return nb.mix(a, (bg, bg, bg), c)
    return f


def p_gloss(nb, k, m):
    a, c, r, mt = wear(nb, k, m)
    return nb.vec(0.0, r, mt)


def p_glossclean(nb, k, m):
    return (0.0, m["rough"], m["metal"])


PASSES = [("cover", "EMIT", p_const((1.0, 1.0, 1.0))), ("base", "EMIT", p_base), ("mask", "EMIT", p_mask), ("clean", "EMIT", p_clean),
          ("wearb", "EMIT", over(0.0, "wear")), ("wearw", "EMIT", over(1.0, "wear")), ("dustb", "EMIT", over(0.0, "dirt")), ("dustw", "EMIT", over(1.0, "dirt")),
          ("gloss", "EMIT", p_gloss), ("glossclean", "EMIT", p_glossclean), ("ao", "AO", p_const((1.0, 1.0, 1.0)))]
if S.get("inside_clean", True):
    PASSES.append(("aofar", "AO", p_const((1.0, 1.0, 1.0))))

orig = {o.name: [(s.material.name if s.material else "") for s in o.material_slots] for o in objs}
for o in objs:                                                # a part without any material gets a slot
    if not o.material_slots:
        o.data.materials.append(None)
        orig[o.name] = [""]


def build_mats(fn, image):
    out = {}
    names = sorted({n for v in orig.values() for n in v})
    for nm in names:
        m, k = info(nm)
        mat = bpy.data.materials.new("bk_" + nm)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        nb = NB(nt)
        o_ = nb.new("ShaderNodeOutputMaterial")
        em = nb.new("ShaderNodeEmission")
        nb.l.new(em.outputs[0], o_.inputs["Surface"])
        nb.put(em.inputs["Color"], fn(nb, k, m))
        t = nb.new("ShaderNodeTexImage")
        t.image = image
        nt.nodes.active = t
        t.select = True
        out[nm] = mat
    return out


bpy.ops.object.select_all(action="DESELECT")
for o in objs:
    o.hide_set(False)
    o.select_set(True)
bpy.context.view_layer.objects.active = objs[0]
common.progress(0.04)
res = {}
for i, (name, typ, fn) in enumerate(PASSES):
    img = bpy.data.images.new("bake_" + name, size, size, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    mats = build_mats(fn, img)
    for o in objs:
        for j, s in enumerate(o.material_slots):
            s.material = mats[orig[o.name][j]]
    if name == "aofar":
        sc.world = sc.world or bpy.data.worlds.new("w")
        sc.world.light_settings.distance = 60.0
    elif typ == "AO":
        sc.world = sc.world or bpy.data.worlds.new("w")
        sc.world.light_settings.distance = 1.2
    bpy.ops.object.bake(type=typ)
    a = np.empty(size * size * 4, np.float32)
    img.pixels.foreach_get(a)
    res[name] = a.reshape(size, size, 4)[..., :3].copy()
    bpy.data.images.remove(img)
    for mt in mats.values():
        bpy.data.materials.remove(mt)
    common.progress(0.04 + 0.92 * (i + 1) / len(PASSES))
    common.say("baked", name)

W = job["work"]


def sv(n, a):
    np.save(os.path.join(W, "lay_all_%s.npy" % n), a)


cover = res["cover"][..., 0] > 0.5
sv("cover", cover)
for n in ("base", "mask", "clean", "wearb", "wearw", "gloss", "glossclean"):
    sv(n, res[n].astype(np.float16))
sv("dustb", res["dustb"].astype(np.float16))
sv("dustw", res["dustw"].astype(np.float16))
sv("ao", res["ao"].astype(np.float16))
sv("normal", np.broadcast_to(np.array([0.5, 0.5, 1.0], np.float16), (size, size, 3)).copy())   # flat: the generic bake has no high-poly model to take a normal from
if "aofar" in res:
    far = res["aofar"][..., 0]
    sv("inside", np.repeat((far < 0.02)[..., None], 3, axis=2).astype(np.float16))
common.say("bake done: %.1f %% of the picture is covered" % (100.0 * cover.mean()))
