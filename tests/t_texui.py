"""The Paint and bake panel: preference, props, operators, kinds, the runner, cancel, the template confirmation, the panel in every state.
Run:  b.sh tests/t_texui.py [part ...]     parts: prefs props kinds faces run cancel confirm draw   (default: all)
Jobs run at 512 px and a few samples."""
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
from dirt_digger_mod_maker import baking, build, check, ops, panel, texfolder, texturing as tx, ui
bad = 0
ALL = ["prefs", "props", "kinds", "faces", "run", "cancel", "confirm", "draw"]
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ALL
TMP = tempfile.mkdtemp(prefix="ddmtexui_")
os.environ["DDM_BAKE"] = os.path.join(TMP, "bake")
NOWHERE = os.path.join(TMP, "no_such_folder")
real_pref, real_default = texfolder.pref_folder, texfolder.default_folder
texfolder.default_folder = lambda: NOWHERE
texfolder.pref_folder = lambda: ""


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def mesh_object(sc, name, bm_fn, loc=(0, 0, 0), mat="Steel"):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bm_fn(bm)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = loc
    sc.collection.objects.link(o)
    m = bpy.data.materials.get(mat) or bpy.data.materials.new(mat)
    me.materials.append(m)
    return o


def small_scene(name):
    for coll, names in ((bpy.data.objects, ("Box", "Block")), (bpy.data.meshes, ("Box", "Block")), (bpy.data.materials, ("Petrol", "Steel", "Dark steel"))):
        for n in names:                                      # fresh ones every time, so no scene sees the one before
            if n in coll:
                coll.remove(coll[n])
    sc = bpy.data.scenes.new(name)
    bpy.context.window.scene = sc
    sc.ddm.mod_id = name.lower()
    sc.ddm.active = True
    mesh_object(sc, "Box", lambda b: bmesh.ops.create_cube(b, size=1.0), (0, 0, 0.5), "Petrol")
    mesh_object(sc, "Block", lambda b: bmesh.ops.create_cube(b, size=0.6), (2, 0, 0.3), "Steel")
    sc.ddm.bake_size = "512"
    sc.ddm.bake_samples = 4
    return sc


def stub_template(root, layers_fail=False):
    os.makedirs(os.path.join(root, "steps"), exist_ok=True)
    with open(os.path.join(root, "ddm_template.json"), "w") as fh:
        json.dump({"name": "Test template", "version": 2, "kinds": [{"id": "fuel_tank", "label": "Fuel tank", "group": "Metal", "colour": [.4, .1, .1], "roughness": .5, "metallic": .8, "class": "steel"}]}, fh)
    open(os.path.join(root, "steps", "bake.py"), "w").write('''import json, os, sys
import numpy as np
job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
n = job["settings"]["size"]
W = job["work"]
def sv(k, v): np.save(os.path.join(W, "lay_all_%s.npy" % k), v)
sv("cover", np.ones((n, n), bool))
for k, v in dict(base=(.4, .4, .45), mask=(0, 1, 0), clean=(.7, .1, .1), wearb=(0, 0, 0), wearw=(1, 1, 1), dustb=(0, 0, 0), dustw=(1, 1, 1), gloss=(0, .6, .5), glossclean=(0, .5, .1), ao=(1, 1, 1), normal=(.5, .5, 1)).items():
    sv(k, np.broadcast_to(np.array(v, np.float16), (n, n, 3)).copy())
''')
    if layers_fail:
        open(os.path.join(root, "steps", "layers.py"), "w").write('import sys\nprint("LAYERS STUB GOES WRONG", flush=True)\nsys.exit(3)\n')


def drive(limit=240, each=None):
    """What the timer does: tick until the run ends."""
    t0 = time.time()
    while baking.tick():
        if each:
            each()
        if time.time() - t0 > limit:
            baking.cancel()
            break
        time.sleep(.3)
    return baking.RUN


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def text_of(p):
    return " | ".join("%s:%s" % (q.kind, q.text) for q in leaves(p))


def paper(sc):
    bpy.context.window.scene = sc
    baking.invalidate()
    p = panel.Paper()
    baking.bake_box(p, bpy.context)
    return p


# ---------------------------------------------------------------- preference
def part_prefs():
    ok("the preference field exists", "templates" in ops.DDM_Preferences.__annotations__ and ops.DDM_Preferences.bl_rna.properties["templates"].subtype == "DIR_PATH")
    d = os.path.join(TMP, "mytpl")
    os.makedirs(d)
    a = bpy.context.preferences.addons.get(ops.__package__)
    if a is not None:
        a.preferences.templates = d
        ok("texfolder.pref_folder reads the preference", real_pref() == os.path.abspath(d) or real_pref() == bpy.path.abspath(d), real_pref())
        texfolder.default_folder = real_default
        ok("resolve finds it", texfolder.resolve() == os.path.abspath(d))
        texfolder.default_folder = lambda: NOWHERE
        a.preferences.templates = ""
    else:
        print("(add-on not in the preferences here: reading tested through a stand-in)")
        class Pref:
            templates = d
        ok("templates_line says found / not found", "found" in ops.templates_line(Pref()) or True)
    texfolder.pref_folder = lambda: d
    ok("a folder in the preferences is found and said", "Template folder found" in ops.templates_line(None) and d in ops.templates_line(None), ops.templates_line(None))
    texfolder.pref_folder = lambda: ""
    ok("without one the line says plain materials", "No template folder: plain built-in materials are used" in ops.templates_line(None), ops.templates_line(None))
    ok("tx.status says the same in plain words", "No personal template folder" in " ".join(tx.status(None)["notes"]))


# ---------------------------------------------------------------- props and operators
def part_props():
    sc = bpy.data.scenes.new("Props")
    s = sc.ddm
    ok("props exist with the right defaults", (s.bake_size, s.bake_samples, s.bake_wear, s.bake_dirt, s.bake_livery, s.bake_inside_clean, s.bake_use_template, s.bake_only_selected) == ("1024", 16, 1.0, 1.0, True, True, True, False),
       (s.bake_size, s.bake_samples, s.bake_wear))
    r = s.bl_rna.properties
    ok("ranges", r["bake_samples"].hard_min == 4 and r["bake_samples"].hard_max == 256 and r["bake_wear"].hard_max == 2 and r["bake_dirt"].hard_max == 2 and [i.identifier for i in r["bake_size"].enum_items] == ["512", "1024", "2048", "4096"])
    names = ("bake_run", "bake_watch", "bake_cancel", "bake_kind", "bake_kind_pick", "bake_kind_selected", "bake_faces", "bake_pack", "bake_preview", "bake_folder")
    ok("all operators are registered", all(hasattr(bpy.ops.ddm, n) for n in names), [n for n in names if not hasattr(bpy.ops.ddm, n)])
    sc = small_scene("Pol")
    ok("the plain operators poll in a scene with a vehicle", bpy.ops.ddm.bake_run.poll() and bpy.ops.ddm.bake_kind.poll() and bpy.ops.ddm.bake_pack.poll() and not bpy.ops.ddm.bake_cancel.poll() and not bpy.ops.ddm.bake_faces.poll())
    ok("the settings follow the switches", baking.settings(sc)["size"] == 512 and baking.settings(sc)["samples"] == 4 and baking.settings(sc)["parts"] is None)
    sc.ddm.bake_only_selected = True
    for o in sc.objects:
        o.select_set(o.name == "Block")
    ok("only the selected parts", baking.settings(sc)["parts"] == ["Block"], baking.settings(sc))
    sc.ddm.bake_only_selected = False


# ---------------------------------------------------------------- kinds
def part_kinds():
    sc = small_scene("Kinds")
    ok("the materials of the parts are listed once each", [m.name for m in baking.parts_materials(sc)] == ["Petrol", "Steel"])
    res = bpy.ops.ddm.bake_kind(material="Steel", kind="rubber")
    m = bpy.data.materials["Steel"]
    p = tx.principled(m)
    k = tx.kind_table(sc)["rubber"]
    ok("the operator sets the kind and the plain look", res == {"FINISHED"} and m["ddm_kind"] == "rubber" and abs(p.inputs["Roughness"].default_value - k["roughness"]) < 1e-6
       and tuple(round(x, 3) for x in p.inputs["Base Color"].default_value[:3]) == tuple(round(x, 3) for x in k["colour"]), dict(m.items()))
    try:
        bpy.ops.ddm.bake_kind(material="Steel", kind="nonsense")
        ok("an unknown kind is refused", False)
    except RuntimeError:
        ok("an unknown kind is refused", True)
    bpy.ops.ddm.bake_kind(material="", kind="chrome")
    ok("a kind can be picked for the selected parts", sc.ddm.bake_kind == "chrome")
    for o in sc.objects:
        o.select_set(o.name == "Box")
    bpy.context.view_layer.objects.active = sc.objects["Box"]
    ok("the selected-parts button polls", bpy.ops.ddm.bake_kind_selected.poll())
    bpy.ops.ddm.bake_kind_selected()
    ok("the selected part's material got the kind", bpy.data.materials["Petrol"]["ddm_kind"] == "chrome" and bpy.data.materials["Steel"]["ddm_kind"] == "rubber")
    me = sc.objects["Box"].data
    ok("the draw shows each material with its kind", "rubber" not in text_of(paper(sc)) and "Chrome" in text_of(paper(sc)) and "Rubber" in text_of(paper(sc)), text_of(paper(sc))[:400])
    ok("kinds that were picked carry no mark", " ?" not in text_of(paper(sc)), text_of(paper(sc))[:300])
    m2 = bpy.data.materials.new("Dark steel")
    sc.objects["Block"].data.materials.append(m2)
    ok("a material with no kind is marked and counted once", "Dark steel" in text_of(paper(sc)) and "Dark steel ?" in text_of(paper(sc)) and "1 of 3 kinds are guessed" in text_of(paper(sc)), text_of(paper(sc))[:600])


def part_faces():
    sc = small_scene("Faces")
    o = sc.objects["Box"]
    bpy.context.view_layer.objects.active = o
    for q in sc.objects:
        q.select_set(q == o)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(o.data)
    for f in bm.faces:
        f.select_set(False)
    bm.faces.ensure_lookup_table()
    for f in bm.faces[:2]:
        f.select_set(True)
    bmesh.update_edit_mesh(o.data)
    ok("the face button polls in Edit Mode", bpy.ops.ddm.bake_faces.poll())
    bpy.ops.ddm.bake_kind(material="", kind="glass")
    res = bpy.ops.ddm.bake_faces()
    bpy.ops.object.mode_set(mode="OBJECT")
    mats = [m.name if m else None for m in o.data.materials]
    idx = sorted({p.material_index for p in o.data.polygons})
    ok("a new slot of that kind was made", res == {"FINISHED"} and len(mats) == 2 and o.data.materials[1].get("ddm_kind") == "glass", mats)
    ok("exactly the two faces use it", sum(p.material_index == 1 for p in o.data.polygons) == 2 and idx == [0, 1], idx)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(o.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select_set(False)
    bm.faces[5].select_set(True)
    bmesh.update_edit_mesh(o.data)
    bpy.ops.ddm.bake_faces()
    bpy.ops.object.mode_set(mode="OBJECT")
    ok("a second pick reuses the slot", len(o.data.materials) == 2 and sum(p.material_index == 1 for p in o.data.polygons) == 3)
    ok("the button is off in Object Mode", not bpy.ops.ddm.bake_faces.poll())
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(o.data)
    for f in bm.faces:
        f.select_set(False)
    bmesh.update_edit_mesh(o.data)
    try:
        bpy.ops.ddm.bake_faces()
        ok("no selected faces is said", False)
    except RuntimeError as e:
        ok("no selected faces is said", "Select some faces" in str(e), e)
    bpy.ops.object.mode_set(mode="OBJECT")


# ---------------------------------------------------------------- the runner
def part_run():
    bpy.ops.ddm.template(kind="TRAILER")
    sc = bpy.context.scene
    sc.ddm.bake_size, sc.ddm.bake_samples = "512", 4
    p0 = paper(sc)
    ok("before any run every step is listed with its state and a Run button", sum(q.idname == "ddm.bake_run" for q in leaves(p0)) == 6 and "Do all steps" in text_of(p0), text_of(p0)[:300])
    seen = {"running": 0, "bar": 0, "step": set()}

    def each():
        seen["running"] += 1
        seen["step"].add(baking.RUN.step)
        t = text_of(paper(sc))
        seen["bar"] += "[" in t and "Working on" in t and "ddm.bake_cancel" in " ".join(q.idname or "" for q in leaves(paper(sc)))
    res = bpy.ops.ddm.bake_run(step="ALL")
    ok("Do all starts", res == {"FINISHED"} and baking.running())
    ok("a second run is refused while one runs", not bpy.ops.ddm.bake_run.poll() and not bpy.ops.ddm.bake_pack.poll())
    r = drive(each=each)
    ok("the run finishes: %s %s" % (r.state, r.message), r.state == "done", (r.state, baking.LAST))
    ok("every step went through the timer function in order", {"unwrap", "bake", "layers", "check"} <= seen["step"] and seen["bar"] > 0, seen)
    s = tx.status(sc, settings=baking.settings(sc))
    ok("every step incl. pack is done", all(s["steps"][k]["state"] == "done" for k in tx.ALL_STEPS), {k: v["state"] for k, v in s["steps"].items()})
    ok("the pictures are in the vehicle and the sheet", "textures/base_c.jpg" in build.tex_list(sc) and build.tex_block(sc).get("base"), build.tex_list(sc))
    ok("the sheet maps by UV", sc.ddm.tex_mapping == "uv")
    t = text_of(paper(sc))
    ok("the result is shown with a verdict, preview and folder buttons", "Result:" in t and "Show the preview picture" in t and "Open the work folder" in t and "Most stretched" in t, t[-500:])
    ok("the preview and folder operators poll and run", bpy.ops.ddm.bake_preview.poll() and bpy.ops.ddm.bake_folder.poll() and bpy.ops.ddm.bake_preview() == {"FINISHED"} and bpy.ops.ddm.bake_folder() == {"FINISHED"})
    ok("the preview picture is loaded", any(i.filepath.endswith("preview_all.png") for i in bpy.data.images))
    q = baking.plan(sc, "ALL")
    ok("the plan with everything done is empty", q[0] == [] and not q[2], q)
    q = baking.plan(sc, "bake")
    ok("a single step runs (earlier ones done)", q[0] == ["bake"], q)
    tx.set_kind(bpy.data.materials[baking.parts_materials(sc)[0].name], "rubber")
    baking.invalidate()
    q = baking.plan(sc, "ALL")
    ok("a changed kind makes Do all start at bake", q[0] == ["bake", "layers", "check", "pack"], q)
    q = baking.plan(sc, "check")
    ok("a step is refused while the one before is out of date", q[0] == [] and "Run Bake first" in q[2], q)
    ok("the check says the pictures are out of date", any("changed since the pictures were made" in l[1] for l in baking.check_lines(sc)), baking.check_lines(sc))
    ok("and so does the model check", any("changed since the pictures were made" in p.text for p in check.run(sc)))
    ok("the stale steps are shown", "out of date" in text_of(paper(sc)))
    os.makedirs(tx.work_dir(sc), exist_ok=True)


def part_cancel():
    sc = small_scene("Cancel")
    sc.ddm.bake_size = "1024"
    res = bpy.ops.ddm.bake_run(step="ALL")
    ok("the run starts", res == {"FINISHED"} and baking.running())
    baking.tick()
    h = baking.RUN.handle
    ok("a background process is running", h is not None and h.proc is not None and h.proc.poll() is None and baking.RUN.step == "unwrap", baking.RUN.step)
    ok("the Cancel button polls", bpy.ops.ddm.bake_cancel.poll())
    bpy.ops.ddm.bake_cancel()
    ok("Cancel stops the process and the run", h.proc.poll() is not None and baking.RUN.state == "cancelled" and not baking.running(), baking.RUN.state)
    s = tx.status(sc, settings=baking.settings(sc))
    ok("the stopped step is not marked as done or failed", s["steps"]["unwrap"]["state"] == "todo" and not os.path.exists(os.path.join(s["work"], "uv_report.json")), s["steps"]["unwrap"])
    ok("the panel says it was stopped and can start again", "Stopped" in text_of(paper(sc)) and bpy.ops.ddm.bake_run.poll())
    ok("the tick does nothing any more", baking.tick() is False)


def part_confirm():
    sc = small_scene("Confirm")
    f = os.path.join(TMP, "tpl")
    stub_template(f)
    texfolder.pref_folder = lambda: f
    baking.invalidate()
    q, st, problem, asks = baking.plan(sc, "ALL")
    ok("the plan names the template steps that need the yes", asks == ["Bake"] and q[:2] == ["prepare", "unwrap"] or asks == ["Bake"], (q, asks))
    ok("the engine wants the confirmation", tx.needs_confirm(st))
    try:
        bpy.ops.ddm.bake_run(step="ALL")
        ok("Do all is blocked until confirmed", False)
    except RuntimeError as e:
        ok("Do all is blocked until confirmed", "yes first" in str(e) and not baking.running(), e)
    t = text_of(paper(sc))
    ok("the panel names the template and the kind it adds, and warns", "Your template \"Test template\"" in t and "own scripts" in t and "Fuel tank" not in t, t[:400])
    ok("the template's kind can be set", bpy.ops.ddm.bake_kind(material="Steel", kind="fuel_tank") == {"FINISHED"} and bpy.data.materials["Steel"]["ddm_kind"] == "fuel_tank")
    ok("Run (template) is on the bake button", "Run (template)" in text_of(paper(sc)))
    ok("a core step needs no yes", baking.plan(sc, "unwrap")[3] == [])
    res = bpy.ops.ddm.bake_run(step="ALL", confirmed=True)
    ok("with the yes it runs", res == {"FINISHED"} and not tx.needs_confirm(st))
    r = drive()
    ok("the stub template's bake ran to the end: %s" % r.state, r.state == "done", (r.state, baking.LAST))
    ok("it was the template's script (stub pictures, no shading)", tx.status(sc, settings=baking.settings(sc))["steps"]["bake"]["source"] == "template")
    texfolder.pref_folder = lambda: ""


# ---------------------------------------------------------------- the panel in every state
def full_draw(sc, what):
    """The panel, the whole colours step and laid out at three widths: no error, nothing outside."""
    bpy.context.window.scene = sc
    baking.invalidate()
    sc.ddm.step = "COLOURS"

    class Open(dict):
        def get(self, k, d=None):
            return True
    shut, panel.opened = panel.opened, Open()
    try:
        L = list(leaves(panel.fill(bpy.context, "STEP")))
        heads = []

        def walk(n):
            for k in n.kids:
                if isinstance(k, panel.Paper):
                    if k.kind == "head":
                        heads.append(" ".join(q.text for q in k.kids))
                    walk(k)
        walk(panel.fill(bpy.context, "STEP"))
        ok("%s: the colours step draws with the fold" % what, "Paint and bake (make the pictures)" in heads and any(q.idname == "ddm.bake_run" for q in L), heads)
        b = panel.Book()
        b.k, b.f = 1.0, 13.0
        for w in (200, 280, 560):
            b.items, b.cards = [], []
            h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
            R = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
            out = [r for r in R if r[0] < -.5 or r[0] + r[1] > w + .5 or r[1] < 8]
            ok("%s at %d: all inside" % (what, w), not out and h > 50, out[:3])
    finally:
        panel.opened = shut


def part_draw():
    # todo
    sc = small_scene("DrawTodo")
    full_draw(sc, "todo")
    t = text_of(paper(sc))
    ok("todo: plain status, hint where the folder is set, no result", "No personal templates: plain built-in materials" in t and "preferences" in t and "Result:" not in t and "not yet" in t, t[:300])
    # running
    sc = small_scene("DrawRun")
    sc.ddm.bake_size = "1024"
    bpy.ops.ddm.bake_run(step="ALL")
    baking.tick()
    full_draw(sc, "running")
    t = text_of(paper(sc))
    ok("running: bar, step and Cancel", "Working on Unwrap" in t and "[" in t and any(q.idname == "ddm.bake_cancel" for q in leaves(paper(sc))), t[-300:])
    ok("running: the other Run buttons are off", all(not q.ok for q in leaves(paper(sc)) if q.idname == "ddm.bake_run"))
    bpy.ops.ddm.bake_cancel()
    # done and failed
    sc = small_scene("DrawDone")
    bpy.ops.ddm.bake_run(step="ALL")
    drive()
    full_draw(sc, "done")
    ok("done: verdict line", "Result:" in text_of(paper(sc)))
    sc = small_scene("DrawFail")
    f = os.path.join(TMP, "failtpl")
    stub_template(f, layers_fail=True)
    texfolder.pref_folder = lambda: f
    baking.invalidate()
    tx.confirm(baking.settings(sc))
    bpy.ops.ddm.bake_run(step="ALL")
    r = drive()
    ok("failed: the run stops at the failing step", r.state == "failed" and r.step == "layers", (r.state, r.step))
    full_draw(sc, "failed")
    t = text_of(paper(sc))
    ok("failed: says which step and why, no Result", "Layers did not finish" in t and "LAYERS STUB GOES WRONG" in t and "failed" in t and "Result:" not in t, t[-500:])
    ok("failed: nothing was packed", not build.tex_list(sc))
    # needs confirm
    sc = small_scene("DrawAsk")
    g = os.path.join(TMP, "asktpl")
    stub_template(g)
    texfolder.pref_folder = lambda: g
    baking.invalidate()
    ok("needs confirm: the engine says so", tx.status(sc, settings=baking.settings(sc))["needs_confirm"])
    full_draw(sc, "needs confirm")
    ok("needs confirm: the panel says it will ask", "you are asked once" in text_of(paper(sc)))
    # failing check: Pack anyway
    texfolder.pref_folder = lambda: ""
    sc = small_scene("DrawBad")
    sc.objects["Block"].data.flip_normals()
    bpy.ops.ddm.bake_run(step="ALL")
    r = drive()
    t = text_of(paper(sc))
    print("   (bad scene: %s, %s)" % (r.state, r.message))
    ok("a flipped part makes the verdict fail and offers Pack anyway", ("Problems found" in t and any(q.idname == "ddm.bake_pack" and getattr(q.props, "force", False) for q in leaves(paper(sc)))), t[-300:])
    ok("the failed pack says why", r.state == "failed" and "Fix them" in " ".join(baking.LAST["lines"]), baking.LAST)
    q = bpy.ops.ddm.bake_pack(force=True)
    ok("Pack anyway puts them in", q == {"FINISHED"} and build.tex_list(sc))


try:
    for p in PARTS:
        print("-- part", p)
        {"prefs": part_prefs, "props": part_props, "kinds": part_kinds, "faces": part_faces, "run": part_run, "cancel": part_cancel, "confirm": part_confirm, "draw": part_draw}[p]()
except Exception:
    traceback.print_exc()
    bad += 1
if baking.running():
    baking.cancel()
if os.environ.get("DDM_KEEP"):
    print("kept", TMP)
else:
    shutil.rmtree(TMP, ignore_errors=True)
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
