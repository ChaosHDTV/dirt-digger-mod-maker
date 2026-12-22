# SPDX-License-Identifier: GPL-3.0-or-later
"""Live preview of the bake's wear and dirt on the 3D model, and the per-face amounts.

The preview swaps every material the vehicle's parts use for a copy named ddm_look_<material> that is built by the same recipe (texsteps/recipe.py) as the bake,
puts the 3D views into Material Preview shading (EEVEE), and undoes all of it when switched off (and around saving: save_pre puts the originals back, save_post shows the preview again).

Where things are remembered (so it survives saving, undo and reloading):
  - the original material of a swapped slot: custom property ddm_look_orig ({"slot": "material name"}) on the mesh (slot linked to the data) or on the object (slot linked to the object);
  - the 3D views' earlier shading types: custom property ddm_look_prev on the scene. The preview only sets the views to Material Preview; the render engine is never touched.
Per-face amounts: FACE float attributes ddm_wear and ddm_dirt (0..2); a missing one counts as 1. Cycles reads a missing attribute as 0, so while the preview is on the
attributes are made (filled with 1.0, marked in the mesh's custom property ddm_amount_auto) and taken away again when the preview goes off if they are still all 1.0.

Two sources of looks: the built-in recipe (texsteps/recipe.py), or a template's own materials (texsteps/tplwear.py describes the files its preview step writes). The template's materials are loaded
from <work>/preview_materials.blend as ddm_look_<material> (custom property ddm_tpl), their wear inputs are multiplied by the per-face attributes, and the template's sliders (scene.ddm.bake_tpl)
set the amounts live. The scene's custom property ddm_look_mode ({"mode": "template" | "generic", "work": folder}) says which one is showing.
"""
import json
import os

import bmesh
import bpy
import numpy as np
from bpy.app.handlers import persistent

from .texsteps import recipe, tplwear

PREFIX = "ddm_look_"
KEY_ORIG = "ddm_look_orig"
KEY_PREV = "ddm_look_prev"
KEY_AUTO = "ddm_amount_auto"
KEY_MODE = "ddm_look_mode"
KEY_GRP = "ddm_look_grp"                                     # node groups and pictures that came with the template's materials
ATTR = recipe.ATTR
_resume = []                                                  # scenes whose preview save_pre switched off


# ---------------------------------------------------------------- helpers
def is_on(scene):
    return KEY_PREV in scene


def is_look(m):
    return m is not None and m.get("ddm_look") is not None


def real(m):
    """The material the user made, for a preview copy; any other material as it is."""
    if is_look(m):
        return bpy.data.materials.get(m["ddm_look"]) or m
    return m


def part_objects(scene):
    """Every mesh object of the vehicle's parts (shared meshes included: object-linked slots belong to the object)."""
    from .props import BODY, MESHY
    return [o for o in sorted(scene.objects, key=lambda q: q.name) if o.type == "MESH" and not o.name.startswith("UCX_") and o.ddm.role in BODY | MESHY and len(o.data.polygons)]


def _owner(o, slot):
    return o if slot.link == "OBJECT" else o.data


def _read(owner):
    try:
        d = json.loads(owner.get(KEY_ORIG, "{}"))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _lookname(name):
    return (PREFIX + name)[:63]


# ---------------------------------------------------------------- per-face amounts
def _fill_one(me, name):
    """Makes the FACE float attribute `name` (filled with 1.0) when it is not there. True when it was made."""
    if me.is_editmode:
        bm = bmesh.from_edit_mesh(me)
        if bm.faces.layers.float.get(name) is not None:
            return False
        ly = bm.faces.layers.float.new(name)
        for f in bm.faces:
            f[ly] = 1.0
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return True
    at = me.attributes.get(name)
    if at is not None and at.domain == "FACE" and at.data_type == "FLOAT":
        return False
    if at is not None:
        me.attributes.remove(at)
    at = me.attributes.new(name, "FLOAT", "FACE")
    at.data.foreach_set("value", np.ones(len(me.polygons), np.float32))
    return True


def ensure_amounts(me, auto=False, types=None):
    """The two class attributes and one per type exist afterwards. auto: they were made for the preview only (taken away again when all 1.0)."""
    names = list(ATTR.values()) + [recipe.type_attr(t) for t in (recipe.TYPES if types is None else types)]
    made = [n for n in names if _fill_one(me, n)]
    if made and auto:
        have = set(json.loads(me.get(KEY_AUTO, "[]")))
        me[KEY_AUTO] = json.dumps(sorted(have | set(made)))
    return made


def keep_amount(me, name):
    """The user wrote to this attribute: it is theirs now."""
    if KEY_AUTO in me:
        left = [n for n in json.loads(me[KEY_AUTO]) if n != name]
        if left:
            me[KEY_AUTO] = json.dumps(left)
        else:
            del me[KEY_AUTO]


def _all_ones(me, name):
    if me.is_editmode:
        bm = bmesh.from_edit_mesh(me)
        ly = bm.faces.layers.float.get(name)
        return ly is None or all(f[ly] == 1.0 for f in bm.faces)
    at = me.attributes.get(name)
    if at is None:
        return True
    v = np.empty(len(me.polygons), np.float32)
    at.data.foreach_get("value", v)
    return bool(np.all(v == 1.0))


def drop_amount(me, name):
    if me.is_editmode:
        bm = bmesh.from_edit_mesh(me)
        ly = bm.faces.layers.float.get(name)
        if ly is not None:
            bm.faces.layers.float.remove(ly)
            bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
    else:
        at = me.attributes.get(name)
        if at is not None:
            me.attributes.remove(at)


def _drop_auto(me):
    for n in json.loads(me.get(KEY_AUTO, "[]")):
        if _all_ones(me, n):
            drop_amount(me, n)
    if KEY_AUTO in me:
        del me[KEY_AUTO]


# ---------------------------------------------------------------- the look materials
def _sig(kind, m):
    return json.dumps([kind, [round(float(x), 4) for x in m["colour"]], round(float(m["rough"]), 4), round(float(m["metal"]), 4)])


def _look_for(orig, table):
    """The preview copy of a material, made or rebuilt when its kind or colours changed."""
    from . import texturing
    kind = texturing.kind_of(orig, table)
    k = table.get(kind) or table["paint"]
    c, r, mt = texturing.material_values(orig)
    m = {"colour": c, "rough": r, "metal": mt}
    sig = _sig(kind, m)
    m["amounts"] = texturing_amounts(orig)                    # not part of the signature: the amounts change live
    name = _lookname(orig.name)
    look = bpy.data.materials.get(name)
    if look is not None and look.get("ddm_tpl") and look.get("ddm_look") == orig.name:
        return look                                           # the template's own look is never rebuilt by the built-in recipe
    if look is not None and look.get("ddm_look") != orig.name:
        look = None                                           # a name clash: another material's copy
        name = _lookname(orig.name[:40] + "_" + str(abs(hash(orig.name)) % 10000))
        look = bpy.data.materials.get(name)
    if look is None:
        look = bpy.data.materials.new(name)
    elif look.get("ddm_sig") == sig:
        return look
    look["ddm_look"] = orig.name
    look["ddm_sig"] = sig
    src = next((x for x in orig.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None) if orig.use_nodes and orig.node_tree else None
    recipe.build_look(look, k, m, src, eevee=True)
    look.surface_render_method = "DITHERED"
    look.diffuse_color = tuple(c) + (1.0,)
    return look


SEE_THROUGH = ("glass", "lens", "chrome")                   # these keep their own material in the preview: glass has to stay see-through


def owner_of(o, sl):
    return _owner(o, sl)


# ---------------------------------------------------------------- a template's own looks
def mode_info(scene):
    """{"mode": "template" | "generic", "work": folder} of the preview that is on ({} when off)."""
    if not is_on(scene):
        return {}
    try:
        d = json.loads(scene.get(KEY_MODE, "{}"))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def mode(scene):
    """"template" when the template's own materials are showing, "generic" for the built-in recipe, "" when the preview is off."""
    return (mode_info(scene).get("mode") or "generic") if is_on(scene) else ""


def tpl_values(scene):
    """{input: amount} of the template's sliders."""
    return {it.name: float(it.value) for it in scene.ddm.bake_tpl}


def tpl_looks():
    return [m for m in bpy.data.materials if m.get("ddm_tpl")]


def sync_list(col, want):
    """A collection of (name, label, value) items follows `want`; amounts already set stay."""
    if [(it.name, it.label) for it in col] == [(a, b) for a, b, _ in want]:
        return
    old = {it.name: float(it.value) for it in col}
    col.clear()
    for name, label, v in want:
        it = col.add()
        it.name, it.label = name, label
        it.value = old.get(name, v)


def sync_sliders(scene, spec):
    """scene.ddm.bake_tpl (the global amount of each type) follows the template's slider list."""
    sync_list(scene.ddm.bake_tpl, [(s["input"], s["label"], s["value"]) for s in spec["sliders"]])


def sync_generic(scene):
    sync_list(scene.ddm.bake_tpl, [(t, t, 1.0) for t in recipe.TYPES])


def type_names(scene):
    """The types of wear and dirt now offered: the template's or the built-in ones."""
    return [it.name for it in scene.ddm.bake_tpl] or list(recipe.TYPES)


def type_class(scene, t):
    """"wear" or "dirt" for a type (a template's classes come from its preview.json)."""
    d = mode_info(scene)
    if d.get("mode") == "template":
        spec = _spec(d.get("work", ""))
        if spec and t in spec["classes"]:
            return spec["classes"][t]
    return recipe.TYPES.get(t, "wear")


_specs = {}


def _spec(work):
    p = os.path.join(work, "preview.json")
    try:
        key = (p, os.path.getmtime(p))
    except OSError:
        return None
    if _specs.get("key") != key:
        _specs.update(key=key, spec=tplwear.read_spec(p))
    return _specs["spec"]


def sync_materials(scene):
    """Every material of the parts carries one amount per type (ddm_amounts, 1.0 = as it is)."""
    names = type_names(scene)
    for o in part_objects(scene):
        for sl in o.material_slots:
            m = real(sl.material)
            if m is not None and hasattr(m, "ddm_amounts"):
                sync_list(m.ddm_amounts, [(t, t, 1.0) for t in names])


def _load_template(work, spec):
    """Loads the template's materials once (named ddm_look_<your material>), wraps their wear inputs. Returns how many came."""
    path = os.path.join(work, "preview_materials.blend")
    if not os.path.isfile(path):
        return 0
    g0 = {x.as_pointer() for x in bpy.data.node_groups}
    i0 = {x.as_pointer() for x in bpy.data.images}
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.materials = list(src.materials)
    made = []
    for m in dst.materials:
        if m is None:
            continue
        orig = m.get("ddm_orig")
        if not isinstance(orig, str) or bpy.data.materials.get(orig) is None:
            bpy.data.materials.remove(m)
            continue
        m.use_fake_user = False
        m.surface_render_method = "DITHERED"
        name = _lookname(orig)
        old = bpy.data.materials.get(name)
        if old is not None and old is not m:
            old.user_remap(m)
            bpy.data.materials.remove(old)
        m.name = name
        m["ddm_look"] = orig
        m["ddm_tpl"] = 1
        made.append(m)
    for coll, seen in ((bpy.data.node_groups, g0), (bpy.data.images, i0)):
        for x in coll:
            if x.as_pointer() not in seen:
                x[KEY_GRP] = 1
                x.use_fake_user = False
    tplwear.wrap_materials(made, spec)                          # (the amounts go in with set_values)
    for coll in (bpy.data.node_groups,):
        for x in coll:
            if x.get(KEY_GRP):
                tplwear.eevee_fix_tree(x)
    for m in made:
        if m.node_tree:
            tplwear.eevee_fix_tree(m.node_tree)
    return len(made)


def _template_ready(scene):
    """The template's preview spec when its materials are showing (loaded now when needed), else None (the built-in recipe shows)."""
    d = mode_info(scene)
    if d.get("mode") != "template":
        return None
    spec = tplwear.read_spec(os.path.join(d.get("work", ""), "preview.json"))
    if spec is None or not (tpl_looks() or _load_template(d["work"], spec)):
        d["mode"] = "generic"
        scene[KEY_MODE] = json.dumps(d)
        return None
    sync_sliders(scene, spec)
    return spec


def refresh(scene):
    """Swaps in what is not swapped yet and rebuilds copies whose kind or colours changed. Safe to call any time; does nothing when the preview is off."""
    if not is_on(scene):
        return 0
    from . import baking, texturing
    table = baking.kind_table(scene)
    recipe.look_group()
    tpl = _template_ready(scene)
    if tpl is None:
        sync_generic(scene)
    names = type_names(scene)
    sync_materials(scene)
    n = 0
    for o in part_objects(scene):
        ensure_amounts(o.data, auto=True, types=names)
        for i, sl in enumerate(o.material_slots):
            m = sl.material
            if m is None:
                continue
            if is_look(m):
                orig = bpy.data.materials.get(m["ddm_look"])
                if orig is not None and texturing.kind_of(orig, table) in SEE_THROUGH:         # its kind was changed to glass: back to the real see-through material
                    d = _read(owner_of(o, sl))
                    d.pop(str(i), None)
                    ow = owner_of(o, sl)
                    ow[KEY_ORIG] = json.dumps(d)
                    sl.material = orig
                elif orig is not None and not m.get("ddm_tpl"):
                    _look_for(orig, table)
                continue
            if texturing.kind_of(m, table) in SEE_THROUGH:                                      # glass stays the real see-through material, like in the game
                continue
            owner = _owner(o, sl)
            d = _read(owner)
            d[str(i)] = m.name
            owner[KEY_ORIG] = json.dumps(d)
            sl.material = _look_for(m, table)
            n += 1
    set_values(scene)
    return n


def set_values(scene):
    """Any of the amounts changed (the masters, the global amount of a type, a material's, a face's attribute is live by itself)."""
    if not is_on(scene):
        return
    s = scene.ddm
    vals = tpl_values(scene)
    recipe.set_strengths(s.bake_wear, s.bake_dirt)
    recipe.set_types(vals)
    for m in bpy.data.materials:
        if is_look(m) and not m.get("ddm_tpl") and m.node_tree:
            recipe.set_material_amounts(m.node_tree, texturing_amounts(real(m)))
    if mode(scene) == "template":
        d = mode_info(scene)
        spec = _spec(d.get("work", "")) or {"classes": {}}
        master = {"wear": s.bake_wear, "dirt": s.bake_dirt}
        pairs = []
        for m in tpl_looks():
            if m.node_tree:
                am = texturing_amounts(real(m))
                pairs.append((m.node_tree, {t: vals.get(t, 1.0) * am.get(t, 1.0) * master.get(spec["classes"].get(t), 1.0) for t in set(vals) | set(spec["classes"])}))
        tplwear.set_multipliers(pairs)


def texturing_amounts(orig):
    from . import texturing
    return texturing.material_amounts(orig) if orig is not None else {}


def looks(scene):
    """How many materials are showing their preview copy."""
    return len({sl.material.name for o in part_objects(scene) for sl in o.material_slots if is_look(sl.material)})


# ---------------------------------------------------------------- the viewport
def _views(scene):
    out = []
    wm = bpy.context.window_manager
    if wm is None:
        return out
    for w in wm.windows:
        if w.scene != scene or w.screen is None:
            continue
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                out.append(a.spaces.active)
    return out


def _look_start(scene):
    """The 3D views of the scene show Material Preview (EEVEE, studio lighting); what they showed is remembered. The render engine and Cycles are not touched."""
    scene[KEY_PREV] = json.dumps({"shading": [sp.shading.type for sp in _views(scene)]})
    for sp in _views(scene):
        sp.shading.type = "MATERIAL"


def _look_end(scene):
    try:
        prev = json.loads(scene.get(KEY_PREV, "{}"))
    except ValueError:
        prev = {}
    if scene.get(KEY_PREV) is not None:
        del scene[KEY_PREV]
    for sp, st in zip(_views(scene), prev.get("shading", [])):
        sp.shading.type = st if isinstance(st, str) else st[0]


# ---------------------------------------------------------------- on and off
def on(scene, how="generic", work=None):
    """Switches the preview on. how: "generic" (the built-in recipe) or "template" (the template's own materials from <work>/preview_materials.blend, falling back to generic when they are not there).
    Returns how many materials were swapped."""
    if is_on(scene):
        return refresh(scene)
    if scene.ddm.pics_on:                                    # the baked-pictures look and this one swap the same slots
        scene.ddm.pics_on = False
    _look_start(scene)
    scene[KEY_MODE] = json.dumps({"mode": how if how == "template" and work else "generic", "work": work or ""})
    return refresh(scene)


def off(scene):
    """Puts everything back and removes the copies."""
    if not is_on(scene):
        return
    for owner in list(bpy.data.objects) + list(bpy.data.meshes):
        d = _read(owner)
        if KEY_ORIG not in owner:
            continue
        for idx, name in d.items():
            i = int(idx)
            orig = bpy.data.materials.get(name)
            if isinstance(owner, bpy.types.Object):
                if i < len(owner.material_slots) and is_look(owner.material_slots[i].material):
                    owner.material_slots[i].material = orig
            elif i < len(owner.materials) and is_look(owner.materials[i]):
                owner.materials[i] = orig
        del owner[KEY_ORIG]
    for m in [m for m in bpy.data.materials if is_look(m)]:
        bpy.data.materials.remove(m)
    g = recipe.look_group(False)
    if g is not None:
        bpy.data.node_groups.remove(g)
    for coll in (bpy.data.node_groups, bpy.data.images):          # what came with the template's materials
        for x in [x for x in coll if x.get(KEY_GRP)]:
            coll.remove(x)
    if KEY_MODE in scene:
        del scene[KEY_MODE]
    for me in bpy.data.meshes:
        if KEY_AUTO in me:
            _drop_auto(me)
    _look_end(scene)


def line(scene):
    """One plain line for the panel."""
    if is_on(scene):
        return "Preview is on: %d material%s show the wear and dirt." % (looks(scene), "" if looks(scene) == 1 else "s")
    return "Preview is off."


def source_line(scene):
    """Which recipes the preview shows (the panel's second line)."""
    m = mode(scene)
    return "Preview: your template's recipes" if m == "template" else ("Preview: built-in recipe" if m else "")


# ---------------------------------------------------------------- around saving
@persistent
def _save_pre(*a):
    _resume.clear()
    for sc in bpy.data.scenes:
        if is_on(sc):
            _resume.append((sc.name, mode_info(sc)))
            off(sc)


@persistent
def _save_post(*a):
    names = list(_resume)
    _resume.clear()
    for n, d in names:
        sc = bpy.data.scenes.get(n)
        if sc is not None and not is_on(sc):
            on(sc, d.get("mode", "generic"), d.get("work"))


def register():
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post)):
        if fn not in lst:
            lst.append(fn)


def unregister():
    for lst, fn in ((bpy.app.handlers.save_pre, _save_pre), (bpy.app.handlers.save_post, _save_post)):
        if fn in lst:
            lst.remove(fn)
