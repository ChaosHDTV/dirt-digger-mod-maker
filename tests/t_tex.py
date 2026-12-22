"""Texture and bake engine: kinds, template folders, the full pipeline headless, the check, staleness, failures.
Run:  b.sh tests/t_tex.py [part ...]     parts: kinds templates tipper trailer check stale   (default: kinds templates stale)
Each Blender job inside runs at 256 px and a few samples."""
import json
import os
import shutil
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
import bmesh
import numpy as np
from dirt_digger_mod_maker import build, rules, texfolder, texturing as tx
bad = 0
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ["kinds", "templates", "stale"]
TMP = tempfile.mkdtemp(prefix="ddmtex_")
EXE = bpy.app.binary_path
NOWHERE = os.path.join(TMP, "no_such_folder")
texfolder.default_folder = lambda: NOWHERE                 # never the real Documents folder
texfolder.pref_folder = lambda: ""


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def settings(name, **kw):
    return dict({"size": 256, "samples": 3, "work": os.path.join(TMP, name)}, **kw)


def mesh_object(sc, name, bm_fn, loc=(0, 0, 0), mat="Steel", role="NONE"):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bm_fn(bm)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = loc
    sc.collection.objects.link(o)
    o.ddm.role = role
    m = bpy.data.materials.get(mat) or bpy.data.materials.new(mat)
    if not m.get("ddm_kind"):
        tx.set_kind(m, tx.kind_of(m))
    me.materials.append(m)
    return o


def cube(bm, s=1.0):
    bmesh.ops.create_cube(bm, size=s)


def small_scene(name="Small"):
    sc = bpy.data.scenes.new(name)
    bpy.context.window.scene = sc
    sc.ddm.mod_id = name.lower()
    mesh_object(sc, "Box", lambda b: cube(b, 1.0), (0, 0, 0.5), "Petrol")
    mesh_object(sc, "Block", lambda b: cube(b, 0.6), (2, 0, 0.3), "Steel")
    return sc


def stub_template(root, bake=True, layers_fail=False, unwrap_stretch=False, blender=None, kinds=None):
    os.makedirs(os.path.join(root, "steps"), exist_ok=True)
    meta = {"name": "Test template", "version": 3, "kinds": kinds if kinds is not None else []}
    if blender:
        meta["blender"] = blender
    with open(os.path.join(root, "ddm_template.json"), "w") as fh:
        json.dump(meta, fh)
    if bake:                                                # a TEST stub: constant pictures, same file contract
        open(os.path.join(root, "steps", "bake.py"), "w").write('''import json, os, sys
import numpy as np
job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
n = job["settings"]["size"]
print("STUB BAKE cwd=%s tpl=%s work=%s exe=%s" % (os.getcwd(), os.environ.get("DDM_TEMPLATE"), os.environ.get("DDM_WORK"), sys.executable), flush=True)
W = job["work"]
def sv(k, v): np.save(os.path.join(W, "lay_all_%s.npy" % k), v)
sv("cover", np.ones((n, n), bool))
for k, v in dict(base=(.4, .4, .45), mask=(0, 1, 0), clean=(.7, .1, .1), wearb=(0, 0, 0), wearw=(1, 1, 1), dustb=(0, 0, 0), dustw=(1, 1, 1), gloss=(0, .6, .5), glossclean=(0, .5, .1), ao=(1, 1, 1), normal=(.5, .5, 1)).items():
    sv(k, np.broadcast_to(np.array(v, np.float16), (n, n, 3)).copy())
''')
    if layers_fail:
        open(os.path.join(root, "steps", "layers.py"), "w").write('''import json, os, sys
job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
os.makedirs(os.path.join(job["work"], "game", "textures"), exist_ok=True)
open(os.path.join(job["work"], "game", "textures.json"), "w").write("{half")
print("LAYERS STUB GOES WRONG", flush=True)
sys.exit(3)
''')
    if unwrap_stretch:                                      # the generic unwrap, then one object's UVs pulled 10 times wide
        open(os.path.join(root, "steps", "unwrap.py"), "w").write('''import json, os, sys
import bpy
job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
core = os.path.join(job["texsteps"], "unwrap.py")
exec(compile(open(core).read(), core, "exec"), {"__file__": core, "__name__": "__main__"})
o = bpy.data.objects[[p["object"] for p in job["parts"] if "Stretchy" in p["object"]][0]]
L = o.data.uv_layers[0]
c = sum(d.uv[0] for d in L.data) / len(L.data)
for d in L.data:
    d.uv[0] = c + (d.uv[0] - c) * 10.0
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(job["work"], "unwrapped.blend"), copy=False)
''')


def run(sc, st, steps=None, **kw):
    return tx.run_all(sc, st, steps=steps, **kw)


# ---------------------------------------------------------------- kinds
def part_kinds():
    ids = [k["id"] for k in tx.kinds()]
    ok("the built-in table has the 12 kinds", set(ids) >= {"paint", "paint_trim", "steel", "dark_steel", "chrome", "rubber", "glass", "lens", "wood", "seat", "plastic", "light_metal"} and len(ids) == 12, ids)
    ok("every kind has colour, roughness, metallic, class, group, label", all(len(k["colour"]) == 3 and "class" in k and k["group"] and k["label"] and 0 <= k["roughness"] <= 1 for k in tx.kinds()))
    m = bpy.data.materials.new("Plain")
    k = tx.set_kind(m, "steel")
    p = tx.principled(m)
    ok("set_kind sets the property and the Principled values", m["ddm_kind"] == "steel" and abs(p.inputs["Roughness"].default_value - k["roughness"]) < 1e-6 and abs(p.inputs["Metallic"].default_value - 1.0) < 1e-6
       and tuple(round(x, 3) for x in p.inputs["Base Color"].default_value[:3]) == tuple(round(x, 3) for x in k["colour"]), (dict(m.items()), p.inputs["Roughness"].default_value))
    ok("kind_of reads the property", tx.kind_of(m) == "steel")
    m2 = bpy.data.materials.new("Dark steel")
    m3 = bpy.data.materials.new("Cab glass")
    ok("kind_of guesses from the name", tx.kind_of(m2) == "dark_steel" and tx.kind_of(m3) == "glass" and tx.kind_of(bpy.data.materials.new("Petrol")) == "paint")
    c = tx.principled(m).inputs["Base Color"].default_value[:]
    tx.set_kind(m, "chrome", keep_colour=True)
    ok("keep_colour keeps the colour", tuple(tx.principled(m).inputs["Base Color"].default_value[:]) == tuple(c))
    try:
        tx.set_kind(m, "nonsense")
        ok("an unknown kind is refused", False)
    except ValueError:
        ok("an unknown kind is refused", True)
    f = os.path.join(TMP, "kt")
    stub_template(f, bake=False, kinds=[{"id": "fuel_tank", "label": "Fuel tank", "group": "Metal", "colour": [.4, .1, .1], "roughness": .5, "metallic": .8, "class": "steel"},
                                       {"id": "steel", "label": "Steel", "group": "Metal", "colour": [.9, .9, .1], "roughness": .3, "metallic": 1.0, "class": "steel"}, {"id": "bad kind"}])
    t = {k["id"]: k for k in tx.kinds(None, f)}
    ok("a template adds a kind", "fuel_tank" in t and t["fuel_tank"]["class"] == "steel" and len(t) == 13, list(t))
    ok("a template overrides a kind", t["steel"]["colour"][0] == .9, t["steel"])
    ok("a broken kind is left out and said", len(texfolder.read(f)["problems"]) == 1)
    m4 = bpy.data.materials.new("Tank")
    tx.set_kind(m4, "fuel_tank", folder=f)
    ok("set_kind knows the template's kind", m4["ddm_kind"] == "fuel_tank" and tx.kind_of(m4, t) == "fuel_tank")
    ok("an explicit folder that doesn't exist is no template", texfolder.resolve(NOWHERE) is None and texfolder.resolve(f) == os.path.abspath(f))


# ---------------------------------------------------------------- template folders
def part_templates():
    sc = small_scene("Tpl")
    s0 = tx.status(sc, settings=settings("tpl0"))
    ok("no folder: plain words", s0["template"] is None and any("No personal template folder found" in n and "preferences" in n for n in s0["notes"]), s0["notes"])
    ok("no folder: every step todo, prepare needs nothing", s0["steps"]["bake"]["state"] == "todo" and s0["steps"]["prepare"]["state"] == "done" and not s0["needs_confirm"])
    f = os.path.join(TMP, "tpl")
    stub_template(f, blender=EXE)
    st = settings("tpl1", template=f)
    s1 = tx.status(sc, settings=st)
    ok("a template folder is found and lists its steps", s1["template"] and s1["template"]["name"] == "Test template" and s1["template"]["version"] == 3 and s1["template"]["steps"] == ["bake"], s1["template"])
    ok("the template's bake is the bake source and its Blender is named", s1["steps"]["bake"]["source"] == "template" and s1["steps"]["unwrap"]["source"] == "core" and s1["steps"]["bake"]["exe"] == os.path.abspath(EXE)
       and any("uses Blender at" in n and "bake" in n for n in s1["notes"]), (s1["steps"]["bake"], s1["notes"]))
    ok("it must be confirmed first", s1["needs_confirm"] and tx.needs_confirm(st))
    try:
        tx.start(sc, "bake", st)
        ok("a template step is refused before the user confirms", False)
    except PermissionError:
        ok("a template step is refused before the user confirms", True)
    tx.confirm(st)
    ok("after the confirmation it is not asked again", not tx.needs_confirm(st))
    r = tx.run_all(sc, st)
    ok("all steps run with the template's bake", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    log = open(os.path.join(st["work"], "log_bake.txt"), errors="replace").read()
    ok("the stub ran in the template folder with the environment set", "STUB BAKE" in log and ("cwd=" + os.path.abspath(f)).lower() in log.lower() and "work=" + os.path.abspath(st["work"]) in log, log[-400:])
    ok("the stub's files have the contract shapes", all(os.path.isfile(os.path.join(st["work"], "lay_all_%s.npy" % k)) for k in tx.CONTRACT))
    ok("its own layers and check still work on the stub's pictures", os.path.isfile(os.path.join(st["work"], "game", "textures.json")) and os.path.isfile(os.path.join(st["work"], "preview_all.png")))
    g = json.load(open(os.path.join(st["work"], "check_report.json")))
    ok("the check ran on the template's output", g["verdict"] in ("ok", "warnings", "fail") and "pictures" in g, g.get("verdict"))
    f2 = os.path.join(TMP, "tpl2")
    stub_template(f2, bake=False, blender=os.path.join(TMP, "nope", "blender.exe"))
    s2 = tx.status(sc, settings=settings("tpl2", template=f2))
    ok("a template without steps asks for no confirmation; a missing Blender is said", not s2["needs_confirm"] and any("not there" in n for n in s2["notes"]), s2["notes"])
    s3 = tx.status(None, folder=f)
    ok("status without a scene works", s3["template"]["name"] == "Test template" and s3["steps"]["bake"]["source"] == "template")
    j = json.load(open(os.path.join(st["work"], "job.json")))
    ok("job.json carries texsteps, kinds, materials and the template", os.path.isdir(j["texsteps"]) and "paint" in j["kinds"] and j["materials"]["Petrol"]["kind"] == "paint" and j["template"]["folder"], list(j))


# ---------------------------------------------------------------- stale and failures
def part_stale():
    sc = small_scene("Stale")
    st = settings("stale")
    r = tx.run_all(sc, st)
    ok("the generic pipeline runs on a small scene", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    s = tx.status(sc, settings=st)
    ok("every step is done", all(s["steps"][k]["state"] == "done" for k in tx.ORDER), {k: v["state"] for k, v in s["steps"].items()})
    ok("pack still todo", s["steps"]["pack"]["state"] == "todo")
    yes, msgs = tx.pack(sc, settings=st, force=True)
    ok("pack works", yes, msgs)
    ok("pack replaced the sheet block and kept the pictures", build.tex_block(sc).get("base", {}).get("color") == "textures/base_c.jpg" and "textures/base_c.jpg" in build.tex_list(sc), build.tex_block(sc))
    ok("pack puts UV maps on the meshes", all(len(o.data.uv_layers) == 1 for o in sc.objects), msgs)
    s = tx.status(sc, settings=st)
    ok("pack is done", s["steps"]["pack"]["state"] == "done")
    tx.set_kind(bpy.data.materials["Steel"], "rubber")
    s = tx.status(sc, settings=st)
    ok("a changed kind makes bake, layers, check and pack stale", [s["steps"][k]["state"] for k in ("unwrap", "bake", "layers", "check", "pack")] == ["done", "stale", "stale", "stale", "stale"], {k: v["state"] for k, v in s["steps"].items()})
    yes, msgs = tx.pack(sc, settings=st)
    ok("a stale pack is refused", not yes and "changed" in " ".join(msgs), msgs)
    tx.set_kind(bpy.data.materials["Steel"], "steel")
    s = tx.status(sc, settings=st)
    ok("changing it back makes them fresh", all(s["steps"][k]["state"] == "done" for k in tx.ALL_STEPS), {k: v["state"] for k, v in s["steps"].items()})
    s = tx.status(sc, settings=dict(st, wear=0.5))
    ok("a wear strength makes only layers, check, pack stale", [s["steps"][k]["state"] for k in ("unwrap", "bake", "layers", "check", "pack")] == ["done", "done", "stale", "stale", "stale"], {k: v["state"] for k, v in s["steps"].items()})
    next(o for o in sc.objects if o.name.startswith("Box")).data.transform(__import__("mathutils").Matrix.Translation((0, 0, 0.3)))
    s = tx.status(sc, settings=st)
    ok("a moved mesh makes everything stale", all(s["steps"][k]["state"] == "stale" for k in ("unwrap", "bake", "layers", "check", "pack")), {k: v["state"] for k, v in s["steps"].items()})
    # a failing template step
    sc2 = small_scene("Fail")
    f = os.path.join(TMP, "failtpl")
    stub_template(f, bake=True, layers_fail=True)
    st2 = settings("fail", template=f)
    before = dict(build.tex_list(sc2))
    r = tx.run_all(sc2, st2)
    ok("a template layers step that exits non-zero is failed", r["layers"][0] == "failed" and "check" not in r, r)
    ok("with its last log lines", any("LAYERS STUB GOES WRONG" in l for l in r["layers"][1]) and any("code 3" in l for l in r["layers"][1]), r["layers"][1])
    ok("nothing half written stays", not os.path.exists(os.path.join(st2["work"], "game")))
    s = tx.status(sc2, settings=st2)
    ok("status says failed, with the log", s["steps"]["layers"]["state"] == "failed" and s["steps"]["layers"]["log"] and s["steps"]["check"]["state"] == "todo")
    yes, msgs = tx.pack(sc2, settings=st2)
    ok("nothing is packed", not yes and build.tex_list(sc2) == before and not build.tex_block(sc2), msgs)


# ---------------------------------------------------------------- full runs on ready vehicles
def full(kind):
    bpy.ops.ddm.template(kind=kind)
    sc = bpy.context.scene
    st = settings("full_" + kind, size=256, samples=4)
    r = tx.run_all(sc, st)
    ok(kind + ": all steps succeed headless", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    w = st["work"]
    shapes = {}
    for n in tx.CONTRACT:
        p = os.path.join(w, "lay_all_%s.npy" % n)
        a = np.load(p) if os.path.isfile(p) else None
        shapes[n] = None if a is None else (a.shape, str(a.dtype))
    good = shapes["cover"] == ((256, 256), "bool") and all(shapes[n] == ((256, 256, 3), "float16") for n in tx.CONTRACT if n != "cover")
    ok(kind + ": every contract file has the right shape and dtype", good, shapes)
    cover = np.load(os.path.join(w, "lay_all_cover.npy"))
    ok(kind + ": the bake covered something and the mask marks paint", cover.mean() > 0.01 and np.load(os.path.join(w, "lay_all_mask.npy"))[..., 1].max() > 0.5, cover.mean())
    block = json.load(open(os.path.join(w, "game", "textures.json")))
    files = {p: rules.tex_meta(open(os.path.join(w, "game", p), "rb").read()) for p in rules.tex_files(block)}
    ok(kind + ": textures.json passes the kit's rules", not rules.tex_problems(block, files) and block["liveries"][0]["id"] == "factory" and len(block["liveries"]) == 2, (rules.tex_problems(block, files), files))
    ok(kind + ": jpg are real JPEG, png are PNG", all((open(os.path.join(w, "game", p), "rb").read(2) == b"\xff\xd8") == p.endswith(".jpg") for p in files))
    rep = json.load(open(os.path.join(w, "check_report.json")))
    ok(kind + ": check verdict is ok or warnings (%s)" % rep["verdict"], rep["verdict"] in ("ok", "warnings"), rep["problems"])
    ok(kind + ": preview_all.png exists", os.path.getsize(os.path.join(w, "preview_all.png")) > 1000 and os.path.isfile(os.path.join(w, "preview_layers.png")))
    uv = json.load(open(os.path.join(w, "uv_report.json")))
    ok(kind + ": uv_report.json has per-part stretch", uv["parts"] and "stretch_max" in uv["parts"][0] and uv["overlap_pct"] < 1, uv["overlap_pct"])
    yes, msgs = tx.pack(sc, settings=st)
    ok(kind + ": pack succeeds", yes, msgs)
    b = build.tex_block(sc)
    ok(kind + ": the scene store holds the files and tex_block gives the block", b == block and set(rules.tex_files(b)) == set(build.tex_list(sc)) and build.tex_get(sc, "textures/base_c.jpg")[:2] == b"\xff\xd8", (b, list(build.tex_list(sc))))
    f = os.path.join(boot.OUT, "tex_%s.zip" % kind.lower())
    res = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(kind + ": the vehicle exports with the pictures", res == {"FINISHED"} and os.path.isfile(f))
    good, words = boot.official(f)
    ok(kind + ": the kit's own checker passes", good, words[-400:])
    from dirt_digger_mod_maker import importer
    z = importer.read_zip(f)
    ok(kind + ": the zip has the pictures and the textures block", set(z[5]) == set(rules.tex_files(block)) and z[1][0].get("textures") == block)
    import zipfile, struct
    g = zipfile.ZipFile(f).read("meshes/%s.glb" % sc.ddm.mod_id)
    jl = struct.unpack("<I", g[12:16])[0]
    gj = json.loads(g[20:20 + jl])
    nuv = sum(1 for m in gj["meshes"] for q in m["primitives"] if "TEXCOORD_0" in q["attributes"])
    nall = sum(len(m["primitives"]) for m in gj["meshes"])
    ok(kind + ": the exported model carries UVs on every piece (%d of %d)" % (nuv, nall), nall > 0 and nuv == nall)
    bin0 = g[20 + jl + 8:]
    lo, hi = 9, -9
    for m in gj["meshes"]:
        for q in m["primitives"]:
            ac = gj["accessors"][q["attributes"]["TEXCOORD_0"]]; bv = gj["bufferViews"][ac["bufferView"]]
            arr = np.frombuffer(bin0, "<f4", ac["count"] * 2, bv.get("byteOffset", 0) + ac.get("byteOffset", 0)); lo, hi = min(lo, arr.min()), max(hi, arr.max())
    ok(kind + ": the UV numbers lie inside the picture (%.2f..%.2f)" % (lo, hi), lo >= -0.01 and hi <= 1.01)


# ---------------------------------------------------------------- the check on bad meshes
def part_check():
    sc = bpy.data.scenes.new("Bad")
    bpy.context.window.scene = sc
    sc.ddm.mod_id = "bad"

    def inverted(bm):
        cube(bm, 1.0)
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])

    def one_flipped(bm):
        cube(bm, 1.0)
        bm.faces.ensure_lookup_table()
        bmesh.ops.reverse_faces(bm, faces=[bm.faces[0]])

    def plates(bm):
        for z, up in ((0.0, True), (0.0, False)):
            v = [bm.verts.new(p) for p in ((-.5, -.5, z), (.5, -.5, z), (.5, .5, z), (-.5, .5, z))]
            bm.faces.new(v if up else v[::-1])
    mesh_object(sc, "Inside out", inverted, (0, 0, .5), "Steel")
    mesh_object(sc, "One flipped", one_flipped, (20, 0, .5), "Steel")
    mesh_object(sc, "Plates", plates, (40, 0, 0.0), "Steel")
    mesh_object(sc, "Stretchy", lambda b: cube(b, 1.0), (60, 0, .5), "Petrol")
    mesh_object(sc, "Fine", lambda b: cube(b, 1.0), (80, 0, .5), "Petrol")
    f = os.path.join(TMP, "badtpl")
    stub_template(f, bake=False, unwrap_stretch=True)
    st = settings("bad", template=f)
    tx.confirm(st)
    r = tx.run_all(sc, st)
    ok("the bad scene runs through every step", all(v[0] == "done" for v in r.values()) and len(r) == 5, r)
    rep = json.load(open(os.path.join(st["work"], "check_report.json")))
    txt = " | ".join(rep["problems"])
    ok("verdict is fail", rep["verdict"] == "fail", rep)
    ok("the stretch is said in plain words", "stretched more than 4 times" in txt and "Stretchy" in txt, txt)
    ok("the flipped faces are said, with their parts", "Flipped faces" in txt and "Inside out" in txt and "One flipped" in txt, txt)
    ok("flipped counts are right (6 + 1)", rep["backfaces"]["flipped"] == 7, rep["backfaces"])
    ok("the fine cube is not accused", "Fine" not in txt and "Fine" not in rep["backfaces"]["by_part"])
    ok("two plates on one plane are noticed", rep["backfaces"]["same_plane_two_sided"] == 1, rep["backfaces"])
    ok("the preview exists even for a failing check", os.path.isfile(os.path.join(st["work"], "preview_all.png")))
    ok("the stretch numbers are in the report", rep["uv"]["pct_over4"] > 2 and rep["uv"]["worst"][0]["name"].endswith("Stretchy"), rep["uv"])
    yes, msgs = tx.pack(sc, settings=st)
    ok("pack refuses a failing check", not yes and any("Flipped faces" in m for m in msgs) and not build.tex_list(sc), msgs)
    yes, msgs = tx.pack(sc, settings=st, force=True)
    ok("pack(force=True) goes ahead", yes and "textures/base_c.jpg" in build.tex_list(sc), msgs)


try:
    for p in PARTS:
        print("-- part", p)
        {"kinds": part_kinds, "templates": part_templates, "stale": part_stale, "check": part_check, "tipper": lambda: full("TIPPER"), "trailer": lambda: full("TRAILER")}[p]()
except Exception:
    traceback.print_exc()
    bad += 1
if os.environ.get("DDM_KEEP"):
    print("kept", TMP)
else:
    shutil.rmtree(TMP, ignore_errors=True)
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
