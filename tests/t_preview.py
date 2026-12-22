"""The live preview of wear and dirt, the per-face amounts, and the bake honouring them.
Run:  b.sh tests/t_preview.py [part ...]     parts: attrs preview save kinds bake stale template levels   (default: all)"""
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
import bmesh
import numpy as np
from dirt_digger_mod_maker import baking, panel, texfolder, texpreview, texturing as tx
from dirt_digger_mod_maker.texsteps import recipe, tplwear

bad = 0
ALL = ["attrs", "preview", "save", "kinds", "bake", "stale", "template", "levels"]
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ALL
TMP = tempfile.mkdtemp(prefix="ddmprev_")
os.environ["DDM_BAKE"] = os.path.join(TMP, "bake")
texfolder.default_folder = lambda: os.path.join(TMP, "no_such_folder")
texfolder.pref_folder = lambda: ""


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def cube(sc, name, loc, mat, size=1.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = loc
    sc.collection.objects.link(o)
    me.materials.append(bpy.data.materials.get(mat) or bpy.data.materials.new(mat))
    return o


def scene(name, mats=("Petrol", "Steel")):
    for coll, names in ((bpy.data.objects, ("Box", "Block")), (bpy.data.meshes, ("Box", "Block")), (bpy.data.materials, ("Petrol", "Steel"))):
        for n in names:
            if n in coll:
                coll.remove(coll[n])
    sc = bpy.data.scenes.new(name)
    bpy.context.window.scene = sc
    sc.ddm.mod_id = name.lower()
    sc.ddm.active = True
    sc.ddm.bake_size = "512"
    sc.ddm.bake_samples = 4
    sc.ddm.bake_use_template = False
    cube(sc, "Box", (0, 0, .5), mats[0])
    cube(sc, "Block", (2, 0, .3), mats[1], .6)
    for m in mats:
        tx.set_kind(bpy.data.materials[m], "paint" if m == "Petrol" else "steel")
    return sc


def pick(sc, *names):
    vl = bpy.context.view_layer
    for o in sc.objects:
        o.select_set(o.name in names)
    vl.objects.active = sc.objects[names[0]]


def vals(me, name):
    a = me.attributes.get(name)
    if a is None:
        return None
    v = np.empty(len(me.polygons), np.float32)
    a.data.foreach_get("value", v)
    return v


def slots(sc):
    return {o.name: [(s.material.name if s.material else None, s.link) for s in o.material_slots] for o in sc.objects if o.type == "MESH"}


# ---------------------------------------------------------------- amounts
def part_attrs():
    sc = scene("Attrs")
    box = sc.objects["Box"]
    pick(sc, "Box")
    ok("no attributes at first", box.data.attributes.get("ddm_wear") is None and box.data.attributes.get("ddm_dirt") is None)
    ok("the new operators exist", all(hasattr(bpy.ops.ddm, n) for n in ("bake_amount_faces", "bake_amount_parts", "bake_amount_reset", "bake_preview_on", "bake_preview_off")))
    ok("faces operator does not poll in Object Mode", not bpy.ops.ddm.bake_amount_faces.poll() and bpy.ops.ddm.bake_amount_parts.poll())
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(box.data)
    bpy.ops.mesh.select_mode(type="FACE")
    bpy.ops.mesh.select_all(action="DESELECT")
    bm = bmesh.from_edit_mesh(box.data)
    bm.faces.ensure_lookup_table()
    for i in (0, 1):
        bm.faces[i].select_set(True)
    bmesh.update_edit_mesh(box.data)
    ok("faces operator polls in Edit Mode", bpy.ops.ddm.bake_amount_faces.poll())
    r = bpy.ops.ddm.bake_amount_faces(kind="wear", value=0.25)
    bpy.ops.object.mode_set(mode="OBJECT")
    w, d = vals(box.data, "ddm_wear"), vals(box.data, "ddm_dirt")
    ok("Edit Mode: the selected faces got 0.25 wear, the others stay 1.0", r == {"FINISHED"} and w is not None and list(np.round(w, 3)) == [.25, .25, 1, 1, 1, 1], w)
    ok("dirt untouched (not made)", d is None, d)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.ddm.bake_amount_faces(kind="both", value=1.5)
    bpy.ops.object.mode_set(mode="OBJECT")
    w, d = vals(box.data, "ddm_wear"), vals(box.data, "ddm_dirt")
    ok("both: the same selection, dirt made filled with 1.0", list(np.round(w, 3)) == [1.5, 1.5, 1, 1, 1, 1] and list(np.round(d, 3)) == [1.5, 1.5, 1, 1, 1, 1], (w, d))
    ok("the attribute is a FACE float", box.data.attributes["ddm_wear"].domain == "FACE" and box.data.attributes["ddm_wear"].data_type == "FLOAT")
    pick(sc, "Block")
    r = bpy.ops.ddm.bake_amount_parts(kind="dirt", value=0.5)
    blk = sc.objects["Block"].data
    ok("Object Mode: all faces of the selected part got 0.5 dirt", r == {"FINISHED"} and list(np.round(vals(blk, "ddm_dirt"), 3)) == [.5] * 6, vals(blk, "ddm_dirt"))
    ok("and wear there is 1.0", list(vals(blk, "ddm_wear")) == [1.0] * 6)
    ok("the other part is unchanged", list(np.round(vals(box.data, "ddm_wear"), 3)) == [1.5, 1.5, 1, 1, 1, 1])
    pick(sc, "Box", "Block")
    r = bpy.ops.ddm.bake_amount_reset()
    ok("reset removes both attributes on the selected parts", r == {"FINISHED"} and all(o.data.attributes.get(n) is None for o in sc.objects for n in ("ddm_wear", "ddm_dirt")))
    bpy.ops.ddm.bake_amount_parts(kind="both", value=0.0)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.ddm.bake_amount_reset()
    bpy.ops.object.mode_set(mode="OBJECT")
    ok("reset works in Edit Mode too", sc.objects["Box"].data.attributes.get("ddm_wear") is None and sc.objects["Box"].data.attributes.get("ddm_dirt") is None)
    for w_ in (3.0, -1.0):
        try:
            bpy.ops.ddm.bake_amount_parts(kind="wear", value=w_)
            ok("a value outside 0..2 is refused or clamped", np.all(vals(box.data, "ddm_wear") <= 2.0))
        except (RuntimeError, TypeError, ValueError):
            ok("a value outside 0..2 is refused or clamped", True)
        pick(sc, "Box")
    bpy.ops.ddm.bake_amount_reset()


# ---------------------------------------------------------------- preview
def part_preview():
    sc = scene("Prev")
    sc.render.engine = "BLENDER_EEVEE"
    views = texpreview._views(sc)
    print("   (viewports: %d)" % len(views))
    for sp in views:
        sp.shading.type = "SOLID"
    before = slots(sc)
    cy0 = sc.cycles.preview_samples
    n = bpy.ops.ddm.bake_preview_on()
    ok("preview on", n == {"FINISHED"} and texpreview.is_on(sc))
    now = slots(sc)
    ok("every used material is swapped for its ddm_look copy", all(m.startswith("ddm_look_") for v in now.values() for m, _ in v) and [m[0][0][9:] for m in now.values()] == [m[0][0] for m in before.values()], now)
    ok("the originals are remembered on the meshes", all(json.loads(o.data["ddm_look_orig"]) == {"0": before[o.name][0][0]} for o in sc.objects))
    ok("the engine and Cycles settings are untouched", sc.render.engine == "BLENDER_EEVEE" and sc.cycles.preview_samples == cy0, sc.render.engine)
    ok("the viewport shows Material Preview", all(sp.shading.type == "MATERIAL" for sp in views) if views else True, "(no viewport here)" if not views else [sp.shading.type for sp in views])
    ok("the copies are EEVEE-safe: dithered, no Bevel node", all(m.surface_render_method == "DITHERED" and not any(n.type == "BEVEL" for n in m.node_tree.nodes) for m in bpy.data.materials if m.get("ddm_look")))
    ok("the attributes exist for the preview, filled with 1.0", all(list(vals(o.data, n_)) == [1.0] * 6 for o in sc.objects for n_ in ("ddm_wear", "ddm_dirt")))
    g = bpy.data.node_groups.get("DDM Look")
    ok("one group DDM Look with wear and dirt values", g is not None and set(g.nodes.keys()) >= {"wear", "dirt"} and recipe.strengths() == (1.0, 1.0))
    lm = bpy.data.materials["ddm_look_Petrol"]
    types = {n.bl_idname for n in lm.node_tree.nodes}
    ok("the look is emission free, with Principled, attributes and the group", "ShaderNodeEmission" not in types and "ShaderNodeBsdfPrincipled" in types and "ShaderNodeAttribute" in types and "ShaderNodeGroup" in types and "ShaderNodeBevel" not in types and "ShaderNodeAmbientOcclusion" in types, types)
    sc.ddm.bake_wear = 0.4
    sc.ddm.bake_dirt = 1.7
    ok("the sliders change the group values live", all(abs(a - b) < 1e-6 for a, b in zip(recipe.strengths(), (0.4, 1.7))), recipe.strengths())
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(kind="wear", value=0.3)
    ok("amounts written while the preview is on are kept as the user's own", "ddm_amount_auto" not in sc.objects["Box"].data or "ddm_wear" not in json.loads(sc.objects["Box"].data["ddm_amount_auto"]))
    ok("the panel draws with the preview on", "Preview off" in " ".join(q.text for q in leaves(paper(sc))))
    bpy.ops.ddm.bake_preview_off()
    ok("preview off", not texpreview.is_on(sc))
    after = slots(sc)
    ok("the originals are back exactly (names and links)", after == before, after)
    ok("no preview copies, group or bookkeeping are left", not [m for m in bpy.data.materials if m.name.startswith("ddm_look_")] and bpy.data.node_groups.get("DDM Look") is None and all("ddm_look_orig" not in o.data for o in sc.objects))
    ok("the engine and the shading are back", sc.render.engine == "BLENDER_EEVEE" and all(sp.shading.type == "SOLID" for sp in views))
    ok("auto-made attributes went again, the user's stayed", sc.objects["Block"].data.attributes.get("ddm_wear") is None and sc.objects["Box"].data.attributes.get("ddm_wear") is not None)
    bpy.ops.ddm.bake_amount_reset()
    # a shared mesh and an object-linked slot
    sc2 = scene("Shared")
    o2 = bpy.data.objects.new("Box2", sc2.objects["Box"].data)
    sc2.collection.collection_objects if False else sc2.collection.objects.link(o2)
    o2.ddm.role = sc2.objects["Box"].ddm.role
    b2 = slots(sc2)
    texpreview.on(sc2)
    m = [s.material.name for s in o2.material_slots] + [s.material.name for s in sc2.objects["Box"].material_slots]
    ok("a shared mesh is handled once", m == ["ddm_look_Petrol"] * 2 and len([x for x in bpy.data.materials if x.name == "ddm_look_Petrol"]) == 1, m)
    texpreview.off(sc2)
    ok("and restored for both", slots(sc2) == b2, slots(sc2))
    bpy.data.objects.remove(o2)


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def paper(sc):
    bpy.context.window.scene = sc
    baking.invalidate()
    p = panel.Paper()
    baking.bake_box(p, bpy.context)
    return p


def part_save():
    sc = scene("Save")
    before = slots(sc)
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(kind="wear", value=0.5)
    texpreview.on(sc)
    path = os.path.join(TMP, "with_preview.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    ok("after saving, the preview is on again in the session", texpreview.is_on(sc) and all(m.startswith("ddm_look_") for v in slots(sc).values() for m, _ in v), slots(sc))
    texpreview.off(sc)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc = bpy.data.scenes["Save"]
    ok("the saved file holds the originals, no copies, no group, engine as before", slots(sc) == before and not [m for m in bpy.data.materials if m.name.startswith("ddm_look_")] and bpy.data.node_groups.get("DDM Look") is None
       and not texpreview.is_on(sc) and sc.render.engine != "CYCLES", (slots(sc), sc.render.engine))
    ok("the user's amounts survived the round trip", list(np.round(vals(sc.objects["Box"].data, "ddm_wear"), 3)) == [.5] * 6)
    ok("the originals' kinds survived", bpy.data.materials["Petrol"]["ddm_kind"] == "paint")


# ---------------------------------------------------------------- kinds
def part_kinds():
    sc = scene("Kinds")
    texpreview.on(sc)
    ok("the kind list shows the real materials, not the copies", [m.name for m in baking.parts_materials(sc)] == ["Petrol", "Steel"])
    sig0 = bpy.data.materials["ddm_look_Steel"]["ddm_sig"]
    n0 = len(bpy.data.materials["ddm_look_Steel"].node_tree.nodes)
    bpy.ops.ddm.bake_kind(material="Steel", kind="rubber")
    lm = bpy.data.materials["ddm_look_Steel"]
    ok("a kind change rebuilds that preview", lm["ddm_sig"] != sig0 and "rubber" in lm["ddm_sig"] and lm.node_tree.nodes.get("Principled BSDF") is not None, lm["ddm_sig"])
    ok("the slot still holds the copy and the original got the kind", sc.objects["Block"].material_slots[0].material == lm and bpy.data.materials["Steel"]["ddm_kind"] == "rubber")
    bpy.ops.ddm.bake_kind(material="Steel", kind="glass")
    ok("glass keeps its own (see-through) material in the preview", sc.objects["Block"].material_slots[0].material == bpy.data.materials["Steel"])
    pick(sc, "Block")
    bpy.ops.ddm.bake_kind(material="", kind="wood")
    bpy.ops.ddm.bake_kind_selected()
    ok("the kind for the selected parts works with the preview on", bpy.data.materials["Steel"]["ddm_kind"] == "wood" and "wood" in bpy.data.materials["ddm_look_Steel"]["ddm_sig"])
    bpy.ops.ddm.bake_preview_off()
    ok("off restores", [m for m, _ in slots(sc)["Block"]] == ["Steel"])


# ---------------------------------------------------------------- the bake honours the amounts
def stamps(sc, st):
    s = tx.status(sc, settings=st)
    return [s["steps"][k]["state"] for k in ("unwrap", "bake", "layers", "check", "pack")]


def part_bake():
    sc = scene("BakeA", ("Petrol", "Petrol"))
    st = dict(size=256, samples=4, use_template=False, work=os.path.join(TMP, "work_bake"), wear=1.0, dirt=1.0)
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(kind="both", value=0.0)
    r = tx.run_all(sc, st)
    ok("the pipeline runs with amounts on one part", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    w = st["work"]
    wb, ww, db, dw = (np.load(os.path.join(w, "lay_all_%s.npy" % n)).astype(np.float32) for n in ("wearb", "wearw", "dustb", "dustw"))
    aw = 1.0 - (ww - wb).mean(axis=2)
    ad = 1.0 - (dw - db).mean(axis=2)
    lay = np.load(os.path.join(w, "uv_layout.npz"))
    job, _ = tx.collect(sc, st)
    size = 256
    res = {}
    for p in job["parts"]:
        me = sc.objects[p["scene_object"]].data
        uv = lay[p["object"]]
        ok("the UVs fit the faces of %s" % p["scene_object"], len(uv) == len(me.loops))
        sw, sd = [], []
        for poly in me.polygons:
            c = uv[poly.loop_start:poly.loop_start + poly.loop_total].mean(axis=0)
            x, y = int(c[0] * size), int(c[1] * size)
            sw.append(aw[y - 1:y + 2, x - 1:x + 2].mean())
            sd.append(ad[y - 1:y + 2, x - 1:x + 2].mean())
        res[p["scene_object"]] = (float(np.mean(sw)), float(np.mean(sd)))
    print("   mean wear / dirt alpha:", res)
    ok("the part with amount 0 has no wear and no dirt picture alpha", res["Box"][0] < 0.005 and res["Box"][1] < 0.005, res)
    ok("the other part clearly has them", res["Block"][0] > 0.03 and res["Block"][1] > 0.1, res)


def part_stale():
    sc = scene("StaleA")
    st = dict(size=256, samples=4, use_template=False, work=os.path.join(TMP, "work_stale"), wear=1.0, dirt=1.0)
    r = tx.run_all(sc, st)
    ok("pipeline done", all(v[0] == "done" for v in r.values()), r)
    yes, msgs = tx.pack(sc, settings=st, force=True)
    ok("all fresh, packed", yes and stamps(sc, st) == ["done"] * 5, (msgs, stamps(sc, st)))
    texpreview.on(sc)
    ok("the preview's attributes (all 1.0) change nothing", stamps(sc, st) == ["done"] * 5, stamps(sc, st))
    texpreview.off(sc)
    pick(sc, "Block")
    bpy.ops.ddm.bake_amount_parts(kind="wear", value=0.2)
    s = stamps(sc, st)
    ok("an amount change makes bake, layers, check, pack stale but not the unwrap", s == ["done", "stale", "stale", "stale", "stale"], s)
    r = tx.run_all(sc, st, steps=("bake", "layers", "check"))
    ok("bake again gets it fresh (no new unwrap)", all(v[0] == "done" for v in r.values()) and stamps(sc, st)[:4] == ["done"] * 4, (r, stamps(sc, st)))
    z = np.load(os.path.join(st["work"], "amounts.npz"))
    ok("amounts.npz carries the part's wear amounts", any(k.endswith("__wear") for k in z.files) and all(np.allclose(z[k], 0.2) for k in z.files if k.endswith("__wear")), z.files)
    bpy.ops.ddm.bake_amount_reset()
    ok("reset makes it stale again", stamps(sc, st)[1] == "stale", stamps(sc, st))

# ---------------------------------------------------------------- a template's own preview (a fake template: proves the generic schema, no private script)
FAKE_PREVIEW = r"""
import json, os, sys
import bpy
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
W = os.environ["DDM_WORK"]
g = bpy.data.node_groups.new("Wear layers", "ShaderNodeTree")
i, o = g.nodes.new("NodeGroupInput"), g.nodes.new("NodeGroupOutput")
for k in ("Chips", "Rust", "Grime"):
    g.interface.new_socket(k, in_out="INPUT", socket_type="NodeSocketFloat")
g.interface.new_socket("Colour", in_out="OUTPUT", socket_type="NodeSocketColor")
c = g.nodes.new("ShaderNodeCombineXYZ")
for n, k in enumerate(("Chips", "Rust", "Grime")):
    g.links.new(i.outputs[k], c.inputs[n])
g.links.new(c.outputs[0], o.inputs["Colour"])
mats = []
for name, m in job["materials"].items():
    if m["kind"] in ("glass", "lens", "chrome"):
        continue
    mt = bpy.data.materials.new("M_" + name)
    mt.use_nodes = True
    nt = mt.node_tree
    n = nt.nodes.new("ShaderNodeGroup")
    n.node_tree = g
    n.name = n.label = "Wear layers"
    for k, v in (("Chips", .5), ("Rust", .3), ("Grime", .4)):
        n.inputs[k].default_value = v
    p = nt.nodes["Principled BSDF"]
    nt.links.new(n.outputs["Colour"], p.inputs["Base Color"])
    bv = nt.nodes.new("ShaderNodeBevel")
    nt.links.new(bv.outputs["Normal"], p.inputs["Normal"])
    mt["ddm_orig"] = name
    mats.append(mt)
bpy.data.libraries.write(os.path.join(W, "preview_materials.blend"), set(mats), fake_user=True, compress=False)
sl = [{"input": k, "label": k + " (fake)", "value": 1.0, "min": 0.0, "max": 2.0, "base": b} for k, b in (("Chips", .5), ("Rust", .3), ("Grime", .4))]
json.dump({"group": "Wear layers", "node": "Wear layers", "mode": "multiply_inputs", "sliders": sl, "classes": {"Chips": "wear", "Rust": "wear", "Grime": "dirt"}, "materials": sorted(m.name for m in mats)}, open(os.path.join(W, "preview.json"), "w"))
print("fake preview", len(mats), flush=True)
"""


def fake_template(name, preview=FAKE_PREVIEW):
    d = os.path.join(TMP, name)
    os.makedirs(os.path.join(d, "steps"), exist_ok=True)
    json.dump({"name": "Fake", "version": 1, "kinds": []}, open(os.path.join(d, "ddm_template.json"), "w"))
    if preview is not None:
        open(os.path.join(d, "steps", "preview.py"), "w").write(preview)
    return d


def wait():
    t0 = time.time()
    while baking.running() and time.time() - t0 < 120:
        baking.tick()
        time.sleep(.2)
    baking.tick()


def fail(op, **kw):
    try:
        return op(**kw)
    except RuntimeError as e:
        return {"CANCELLED": str(e)}


def part_template():
    tpl = fake_template("tpl_fake")
    texfolder.pref_folder = lambda: tpl
    sc = scene("Tpl")
    sc.ddm.bake_use_template = True
    baking.invalidate()
    before = slots(sc)
    v = baking.info(sc, True)
    ok("a template with steps/preview.py offers its own preview (not one of the pictures' steps)", v["preview"]["available"] and v["preview"]["state"] == "todo" and "preview" not in tx.ORDER and "preview" in v["template"]["steps"], v.get("preview"))
    ok("its Python needs the user's yes first", tx.needs_confirm(baking.settings(sc)))
    r = fail(bpy.ops.ddm.bake_preview_on)
    ok("without the yes nothing runs and the preview stays off", r != {"FINISHED"} and not texpreview.is_on(sc) and not baking.running(), r)
    r = bpy.ops.ddm.bake_preview_on(confirmed=True)
    ok("with the yes a run starts in the background (not blocking)", r == {"FINISHED"} and baking.running() and not texpreview.is_on(sc) and baking.RUN.after == "preview", r)
    ok("the panel shows the progress while it is made", any("Making your template" in q.text for q in leaves(paper(sc))))
    wait()
    ok("the run is done and the preview turned itself on", not baking.running() and baking.RUN.state == "done" and texpreview.is_on(sc) and texpreview.mode(sc) == "template", (baking.RUN.state, baking.RUN.message))
    now = slots(sc)
    ok("every used material is swapped for the template's ddm_look copy", all(m.startswith("ddm_look_") and bpy.data.materials[m].get("ddm_tpl") for v_ in now.values() for m, _ in v_) and [m[0][0][9:] for m in now.values()] == [m[0][0] for m in before.values()], now)
    ok("the originals are remembered like the built-in preview does", all(json.loads(o.data["ddm_look_orig"]) == {"0": before[o.name][0][0]} for o in sc.objects))
    lm = bpy.data.materials["ddm_look_Petrol"]
    ok("EEVEE-safe: the template's Bevel node is bypassed, materials dithered", all(not any(n_.type == "BEVEL" for n_ in m.node_tree.nodes) and m.surface_render_method == "DITHERED" and m.node_tree.nodes["Principled BSDF"].inputs["Normal"].links[0].from_node.type == "NEW_GEOMETRY" for m in bpy.data.materials if m.get("ddm_tpl")))
    ok("the engine is untouched and the panel says which preview shows", sc.render.engine != "CYCLES" and texpreview.source_line(sc) == "Preview: your template's recipes", texpreview.source_line(sc))
    wl = lm.node_tree.nodes["Wear layers"]
    feeds = {}
    for k in ("Chips", "Rust", "Grime"):
        outer = wl.inputs[k].links[0].from_node
        inner = outer.inputs[0].links[0].from_node
        feeds[k] = (outer.type, outer.operation, outer.inputs[1].links[0].from_node.attribute_name, inner.type, inner.operation, inner.inputs[1].links[0].from_node.attribute_name, inner.inputs[0].links[0].from_node.type)
    ok("every wear input is Value x class attribute x its own attribute through Math multiplies", all(f[0] == "MATH" and f[1] == "MULTIPLY" and f[3] == "MATH" and f[4] == "MULTIPLY" and f[6] == "VALUE" for f in feeds.values()), feeds)
    ok("wear-class inputs read ddm_wear, dirt-class ones ddm_dirt, each also its own ddm_a_<input>", [(feeds[k][5], feeds[k][2]) for k in ("Chips", "Rust", "Grime")] == [("ddm_wear", "ddm_a_Chips"), ("ddm_wear", "ddm_a_Rust"), ("ddm_dirt", "ddm_a_Grime")], feeds)
    ok("the Value nodes hold the template's own amounts", [round(wl.id_data.nodes[n].outputs[0].default_value, 3) for n in sorted(x.name for x in wl.id_data.nodes if x.name.startswith("ddm_amt_"))] == [.5, .4, .3], [x.name for x in wl.id_data.nodes])
    ok("the attributes exist for the preview, filled with 1.0 (the two classes and one per input)", all(list(vals(o.data, n_)) == [1.0] * 6 for o in sc.objects for n_ in ("ddm_wear", "ddm_dirt", "ddm_a_Chips", "ddm_a_Rust", "ddm_a_Grime")) and sc.objects["Box"].data.attributes.get("ddm_a_Soot") is None)
    ok("the template's sliders are in the scene (3), shown next to the masters", [(it.name, it.label) for it in sc.ddm.bake_tpl] == [("Chips", "Chips (fake)"), ("Rust", "Rust (fake)"), ("Grime", "Grime (fake)")] and
       any(q.text == "Wear" for q in leaves(paper(sc))) and sum(q.kind == "NUMBER" and "(fake)" in q.text for q in leaves(paper(sc))) == 3)
    sc.ddm.bake_tpl["Chips"].value = 0.5
    sc.ddm.bake_tpl["Grime"].value = 2.0
    def amt(mat, k):
        return round([x for x in mat.node_tree.nodes if x.name.startswith("ddm_amt_") and x.label == k][0].outputs[0].default_value, 4)
    ok("dragging a slider sets base x amount on every loaded material", all((amt(m, "Chips"), amt(m, "Rust"), amt(m, "Grime")) == (.25, .3, .8) for m in texpreview.tpl_looks()), [(amt(m, "Chips"), amt(m, "Grime")) for m in bpy.data.materials if m.get("ddm_tpl")])
    ok("the bake gets the sliders in its settings (only the ones that are not 1.0)", baking.settings(sc)["tpl_sliders"] == {"Chips": .5, "Grime": 2.0} and tx.merged(baking.settings(sc))["tpl_sliders"] == {"Chips": .5, "Grime": 2.0}, baking.settings(sc).get("tpl_sliders"))
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(kind="dirt", value=0.0)
    ok("the Apply buttons drive the template's attributes too", list(vals(sc.objects["Box"].data, "ddm_dirt")) == [0.0] * 6)
    # glass keeps its own material
    bpy.ops.ddm.bake_kind(material="Steel", kind="glass")
    ok("glass keeps the real see-through material in the template preview", sc.objects["Block"].material_slots[0].material == bpy.data.materials["Steel"])
    bpy.ops.ddm.bake_kind(material="Steel", kind="steel")
    ok("and a material that is not glass any more is swapped again (the built-in look where the template has none for it)", sc.objects["Block"].material_slots[0].material.name == "ddm_look_Steel")
    # off restores everything
    bpy.ops.ddm.bake_preview_off()
    ok("off: the originals are back exactly and the preview is off", slots(sc) == before and not texpreview.is_on(sc), slots(sc))
    ok("no copies, node groups, pictures or bookkeeping are left", not [m for m in bpy.data.materials if m.name.startswith("ddm_look_")] and bpy.data.node_groups.get("Wear layers") is None and bpy.data.node_groups.get("DDM Look") is None
       and not [g for g in bpy.data.node_groups if g.get("ddm_look_grp")] and "ddm_look_mode" not in sc and all("ddm_look_orig" not in o.data for o in sc.objects), [g.name for g in bpy.data.node_groups])
    ok("the engine was never changed", sc.render.engine != "CYCLES")
    ok("the sliders keep their values", abs(sc.ddm.bake_tpl["Chips"].value - .5) < 1e-6)
    # made already: on again loads at once, no run
    n_runs = baking.RUN
    r = bpy.ops.ddm.bake_preview_on()
    ok("switching on again with nothing changed loads at once (no new run)", r == {"FINISHED"} and baking.RUN is n_runs and not baking.running() and texpreview.is_on(sc) and texpreview.mode(sc) == "template" and baking.info(sc, True)["preview"]["state"] == "done", baking.info(sc, True)["preview"])
    ok("and the sliders are applied again", all((amt(m, "Chips"), amt(m, "Grime")) == (.25, .8) for m in bpy.data.materials if m.get("ddm_tpl")))
    # save round trip
    path = os.path.join(TMP, "with_tpl.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    ok("after saving, the template preview is on again in the session", texpreview.is_on(sc) and texpreview.mode(sc) == "template" and all(m.startswith("ddm_look_") for v_ in slots(sc).values() for m, _ in v_) and len([m for m in bpy.data.materials if m.get("ddm_tpl")]) == 2, slots(sc))
    ok("the amounts are still the sliders'", all((amt(m, "Chips"), amt(m, "Grime")) == (.25, .8) for m in bpy.data.materials if m.get("ddm_tpl")))
    texpreview.off(sc)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc = bpy.data.scenes["Tpl"]
    ok("the saved file holds the originals and no copies, groups or mode", slots(sc) == before and not [m for m in bpy.data.materials if m.name.startswith("ddm_look_")] and bpy.data.node_groups.get("Wear layers") is None and "ddm_look_mode" not in sc and not texpreview.is_on(sc), slots(sc))
    ok("the sliders survived the round trip", abs(sc.ddm.bake_tpl["Chips"].value - .5) < 1e-6 and abs(sc.ddm.bake_tpl["Grime"].value - 2.0) < 1e-6)
    texfolder.pref_folder = lambda: tpl
    # stale rules
    st = dict(baking.settings(sc), size=256, samples=4, work=os.path.join(TMP, "work_tpl"))
    r = tx.run_all(sc, st)
    ok("the pipeline runs with the template's sliders set", all(v_[0] == "done" for v_ in r.values()) and len(r) == 5, r)
    tx.pack(sc, settings=st, force=True)
    ok("all fresh", stamps(sc, st) == ["done"] * 5, stamps(sc, st))
    st2 = dict(st, tpl_sliders={"Chips": .5, "Grime": 1.5})
    ok("a change of a template slider makes bake, layers, check, pack stale but not the unwrap", stamps(sc, st2) == ["done", "stale", "stale", "stale", "stale"], stamps(sc, st2))
    st3 = dict(st, tpl_sliders={"Grime": 2.0, "Chips": .5})
    ok("the same sliders in another order change nothing", stamps(sc, st3) == ["done"] * 5, stamps(sc, st3))
    st4 = dict(st, tpl_sliders={"Grime": 2.0, "Chips": .5, "Rust": 1.0})
    ok("a slider at 1.0 is the same as none", stamps(sc, st4) == ["done"] * 5, stamps(sc, st4))
    sv = tx.status(sc, settings=st)["preview"]
    ok("the preview's stamp does not depend on the sliders", tx.status(sc, settings=st2)["preview"]["stamp"] == sv["stamp"])
    bpy.data.materials["Petrol"].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.9, .1, .1, 1)
    baking.invalidate()
    ok("a changed material colour makes the preview out of date", baking.info(sc, True)["preview"]["state"] == "stale", baking.info(sc, True)["preview"])
    # built-in on request, and a template without preview, and a failing preview
    r = bpy.ops.ddm.bake_preview_on(mode="BUILTIN")
    ok("the built-in recipe on request", r == {"FINISHED"} and texpreview.mode(sc) == "generic" and texpreview.source_line(sc) == "Preview: built-in recipe" and any(q.text == "Wear" for q in leaves(paper(sc))))
    bpy.ops.ddm.bake_preview_off()
    plain = fake_template("tpl_plain", None)
    texfolder.pref_folder = lambda: plain
    baking.invalidate()
    bpy.ops.ddm.bake_preview_on()
    ok("a template without a preview step: the built-in recipe shows", texpreview.mode(sc) == "generic" and not baking.running(), texpreview.mode(sc))
    bpy.ops.ddm.bake_preview_off()
    bad_t = fake_template("tpl_bad", "raise SystemExit('no preview today')\n")
    texfolder.pref_folder = lambda: bad_t
    baking.invalidate()
    bpy.ops.ddm.bake_preview_on(confirmed=True)
    wait()
    ok("a preview step that fails: the built-in recipe shows and the panel says so", baking.RUN.state == "failed" and texpreview.mode(sc) == "generic" and any("did not work" in l for l in baking.LAST["lines"]), (baking.RUN.state, baking.LAST["lines"]))
    bpy.ops.ddm.bake_preview_off()

# ---------------------------------------------------------------- three levels: everywhere x this material x these faces (the built-in recipe)
def measure(sc, st):
    """{object: (wear alpha mean, dirt alpha mean)} under each part's faces, from the bake's pictures."""
    w = st["work"]
    wb, ww, db, dw = (np.load(os.path.join(w, "lay_all_%s.npy" % n)).astype(np.float32) for n in ("wearb", "wearw", "dustb", "dustw"))
    aw, ad = 1.0 - (ww - wb).mean(axis=2), 1.0 - (dw - db).mean(axis=2)
    lay = np.load(os.path.join(w, "uv_layout.npz")) if os.path.isfile(os.path.join(w, "uv_layout.npz")) else None
    job, _ = tx.collect(sc, st)
    size, res = st["size"], {}
    for p in job["parts"]:
        me = sc.objects[p["scene_object"]].data
        uv = np.load(os.path.join(w, "uv_all.npz"))[p["object"]] if lay is None else lay[p["object"]]
        sw, sd = [], []
        for poly in me.polygons:
            c = uv[poly.loop_start:poly.loop_start + poly.loop_total].mean(axis=0)
            x, y = int(c[0] * size), int(c[1] * size)
            sw.append(aw[y - 1:y + 2, x - 1:x + 2].mean())
            sd.append(ad[y - 1:y + 2, x - 1:x + 2].mean())
        res[p["scene_object"]] = (float(np.mean(sw)), float(np.mean(sd)))
    return res


def part_levels():
    sc = scene("Lev")
    tx.set_kind(bpy.data.materials["Steel"], "paint")
    st = dict(size=256, samples=4, use_template=False, work=os.path.join(TMP, "work_lev"), wear=1.0, dirt=1.0)
    types = list(recipe.TYPES)
    texpreview.on(sc)
    ok("the preview offers the nine kinds of wear and dirt", [it.name for it in sc.ddm.bake_tpl] == types and all([it.name for it in m.ddm_amounts] == types for m in (bpy.data.materials["Petrol"], bpy.data.materials["Steel"])), [it.name for it in sc.ddm.bake_tpl])
    lm = lambda n: bpy.data.materials["ddm_look_" + n].node_tree
    g = bpy.data.node_groups["DDM Look"]
    ok("every kind has a layer in the look (value, attributes, the group's amount)", all(lm("Petrol").nodes.get("mat_" + t) is not None for t in types) and any(n.type == "ATTRIBUTE" and n.attribute_name == "ddm_a_Rust" for n in lm("Petrol").nodes))
    sc.ddm.bake_tpl["Rust"].value = 0.5
    ok("global: the slider of one kind sets it in the group, and goes to the bake", abs(g.nodes["t_Rust"].outputs[0].default_value - .5) < 1e-6 and g.nodes["t_Chips"].outputs[0].default_value == 1.0 and baking.settings(sc)["tpl_sliders"] == {"Rust": .5})
    sc.ddm.bake_tpl["Rust"].value = 1.0
    bpy.ops.ddm.bake_amount_material(material="Steel", type="Chips", value=0.0)
    ok("material: only that material's look changes", lm("Steel").nodes["mat_Chips"].outputs[0].default_value == 0.0 and lm("Petrol").nodes["mat_Chips"].outputs[0].default_value == 1.0 and lm("Steel").nodes["mat_Rust"].outputs[0].default_value == 1.0)
    job, _ = tx.collect(sc, st)
    ok("and the job carries it (only for that material)", job["materials"]["Steel"].get("amounts") == {"Chips": 0.0} and "amounts" not in job["materials"]["Petrol"], job["materials"])
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(type="Rust", value=0.0)
    ok("faces/parts: one kind on one part, as its own attribute", list(vals(sc.objects["Box"].data, "ddm_a_Rust")) == [0.0] * 6 and list(vals(sc.objects["Box"].data, "ddm_wear")) == [1.0] * 6 and (sc.objects["Block"].data.attributes.get("ddm_a_Rust") is None or list(vals(sc.objects["Block"].data, "ddm_a_Rust")) == [1.0] * 6))
    pick(sc, "Block")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="FACE")
    bpy.ops.mesh.select_all(action="DESELECT")
    bm = bmesh.from_edit_mesh(sc.objects["Block"].data)
    bm.faces.ensure_lookup_table()
    bm.faces[0].select_set(True)
    bmesh.update_edit_mesh(sc.objects["Block"].data)
    bpy.ops.ddm.bake_amount_faces(type="Soot", value=0.25)
    bpy.ops.object.mode_set(mode="OBJECT")
    ok("faces in Edit Mode: one face, one kind", list(np.round(vals(sc.objects["Block"].data, "ddm_a_Soot"), 2)) == [.25, 1, 1, 1, 1, 1])
    bpy.ops.ddm.bake_amount_reset(type="Soot")
    ok("reset of one kind puts only that kind back to 1.0 (the preview keeps its attribute)", list(vals(sc.objects["Block"].data, "ddm_a_Soot")) == [1.0] * 6)
    texpreview.off(sc)
    ok("the amounts of materials and the global ones survive the preview being off", bpy.data.materials["Steel"].ddm_amounts["Chips"].value == 0.0)
    bpy.ops.ddm.bake_amount_material(material="Steel", reset=True)
    bpy.ops.ddm.bake_amount_reset()
    bpy.ops.ddm.bake_amount_parts(type="ALL", kind="both", value=1.0)
    bpy.ops.ddm.bake_amount_reset()
    # the bake follows, level by level
    r = tx.run_all(sc, st)
    ok("the pipeline runs", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    base = measure(sc, st)
    print("   baseline", base)
    ok("with nothing set both parts have wear and dirt", all(v[0] > .03 and v[1] > .1 for v in base.values()), base)
    stamps0 = stamps(sc, dict(st, **baking.settings(sc)) if False else st)
    for t in ("Chips", "Rust", "Scratches", "Fade"):
        bpy.ops.ddm.bake_amount_material(material="Steel", type=t, value=0.0)
    s = stamps(sc, st)
    ok("a material amount makes bake, layers, check, pack stale but not the unwrap", s[:4] == ["done", "stale", "stale", "stale"], s)
    tx.run_all(sc, st, steps=("bake",))
    m1 = measure(sc, st)
    print("   material Steel wear off", m1)
    ok("material: its wear is gone, the other material's is as before, dirt is unchanged", m1["Block"][0] < .004 and abs(m1["Box"][0] - base["Box"][0]) < .02 and abs(m1["Block"][1] - base["Block"][1]) < .02, (m1, base))
    pick(sc, "Box")
    bpy.ops.ddm.bake_amount_parts(kind="dirt", type="ALL", value=0.0)
    tx.run_all(sc, st, steps=("bake",))
    m2 = measure(sc, st)
    print("   Box dirt off", m2)
    ok("faces: that part's dirt is gone, the other part's dirt is as before, wear is unchanged", m2["Box"][1] < .004 and abs(m2["Block"][1] - base["Block"][1]) < .02 and abs(m2["Box"][0] - m1["Box"][0]) < .02, (m2, m1))
    sc.ddm.bake_tpl["Grime"].value = 0.0
    for t in ("Streaks", "Joints", "Oil", "Soot"):
        sc.ddm.bake_tpl[t].value = 0.0
    st2 = dict(st, tpl_sliders=baking.settings(sc)["tpl_sliders"])
    ok("global: five sliders at 0 are in the settings", st2["tpl_sliders"] == {"Grime": 0.0, "Streaks": 0.0, "Joints": 0.0, "Oil": 0.0, "Soot": 0.0}, st2["tpl_sliders"])
    ok("and make bake stale but not unwrap", stamps(sc, st2)[:2] == ["done", "stale"], stamps(sc, st2))
    tx.run_all(sc, st2, steps=("bake",))
    m3 = measure(sc, st2)
    print("   all dirt kinds global 0", m3)
    ok("global: dirt is gone on every part", all(v[1] < .004 for v in m3.values()) and m3["Box"][0] > .03, m3)
    for t in ("Grime", "Streaks", "Joints", "Oil", "Soot"):
        sc.ddm.bake_tpl[t].value = 1.0


try:
    for p in PARTS:
        print("-- part", p)
        {"attrs": part_attrs, "preview": part_preview, "save": part_save, "kinds": part_kinds, "bake": part_bake, "stale": part_stale, "template": part_template, "levels": part_levels}[p]()
except Exception:
    traceback.print_exc()
    bad += 1
if os.environ.get("DDM_KEEP"):
    print("kept", TMP)
else:
    shutil.rmtree(TMP, ignore_errors=True)
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
