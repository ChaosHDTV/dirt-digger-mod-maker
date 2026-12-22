"""The baked pictures in the 3D view: UV map from the file, the look of base, livery, wear and dirt, restoring, export, saving, the panel, timing.
Run:  b.sh tests/t_picview.py [part ...]     parts: uv look values off export save panel nouv timing   (default: all)
Needs a finished mod with pictures: test_c870_semi.zip or euro_8x4.zip in DDM_MODS (or the project folder); skipped politely when there is none."""
import json
import os
import sys
import tempfile
import time
import traceback
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
import numpy as np
from dirt_digger_mod_maker import build, check, glb, importer, panel, picview as pv, rules

bad = 0
ALL = ["uv", "look", "values", "off", "export", "save", "panel", "nouv", "timing"]
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ALL
TMP = tempfile.mkdtemp(prefix="ddmpics_")
T = {}


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def find():
    for d in (boot.MODS, boot.PROJECT, boot.HOME):
        for n in ("test_c870_semi.zip", "euro_8x4.zip"):
            p = os.path.join(d, n)
            if os.path.isfile(p):
                try:
                    if any(x.startswith("textures/") for x in zipfile.ZipFile(p).namelist()):
                        return p
                except zipfile.BadZipFile:
                    pass
    return None


def open_it(path):
    sc = bpy.data.scenes.new("pics")
    bpy.context.window.scene = sc
    t = time.time()
    bpy.ops.ddm.open_mod(filepath=path)
    sc = bpy.context.scene
    T["open"] = time.time() - t
    return sc


def swapped(sc):
    return sorted({sl.material.name for o in pv.part_objects(sc) for sl in o.material_slots if pv.is_pic(sl.material)})


def slots(sc):
    return [(o.name, i, sl.link, sl.material.name if sl.material else None) for o in pv.part_objects(sc) for i, sl in enumerate(o.material_slots)]


def fresh():
    if "sc" not in T:
        T["sc"] = open_it(T["path"])
    return T["sc"]


def part_uv():
    sc = fresh()
    P = pv.part_objects(sc)
    have = [o for o in P if len(o.data.uv_layers)]
    ok("UV layers on >90%% of the parts (%d of %d)" % (len(have), len(P)), len(have) > .9 * len(P))
    bad_uv = 0
    for o in have:
        L = o.data.uv_layers[0]
        a = np.empty(len(L.data) * 2, "f4")
        L.data.foreach_get("uv", a)
        if len(a) and (a.min() < -.01 or a.max() > 1.01):
            bad_uv += 1
    ok("UV values lie in 0..1", bad_uv == 0, bad_uv)
    ok("the layer is called UVMap", all(o.data.uv_layers[0].name == "UVMap" for o in have))


def part_look():
    sc = fresh()
    ok("pics_on is on after open", sc.ddm.pics_on)
    names = pv.block(sc).get("materials")
    sw = swapped(sc)
    ok("some materials swapped (%d)" % len(sw), len(sw) > 0, sw)
    allm = {pv.real(sl.material).name for o in pv.part_objects(sc) for sl in o.material_slots if sl.material}
    glass = [n for n in allm if rules.finish(n)[0] in pv.NO_PICTURE]
    ok("glass, lens, chrome, rubber, mirror are not swapped (%d such)" % len(glass), not [n for n in sw if rules.finish(n[len(pv.PREFIX):])[0] in pv.NO_PICTURE], sw)
    if isinstance(names, list) and names:
        ok("only the listed materials swapped", all(n[len(pv.PREFIX):] in names for n in sw))
    m = bpy.data.materials[sw[0]]
    kinds = [n.type for n in m.node_tree.nodes]
    imgs = {n.name: n.image.name for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
    b = pv.block(sc)
    ok("base colour image node", imgs.get("ddm_base_c") == pv.PREFIX + b["base"]["color"], imgs)
    ok("wear and dirt colour image nodes", imgs.get("ddm_wear_c") == pv.PREFIX + b["wear"]["color"] and imgs.get("ddm_dirt_c") == pv.PREFIX + b["dirt"]["color"], imgs)
    L = pv.liveries(sc)
    ok("the first livery's picture is in the livery node", imgs.get("ddm_liv_img") == pv.PREFIX + L[0]["color"], imgs)
    ok("a Normal Map node", "NORMAL_MAP" in kinds)
    ok("images are packed, one per picture", all(i.packed_file for i in bpy.data.images if i.name.startswith(pv.PREFIX)) and len([i for i in bpy.data.images if i.name.startswith(pv.PREFIX)]) == len({i.name for i in bpy.data.images if i.name.startswith(pv.PREFIX)}))
    ok("sRGB for colour, Non-Color for the rest", bpy.data.images[pv.PREFIX + b["base"]["color"]].colorspace_settings.name == "sRGB" and bpy.data.images[pv.PREFIX + b["base"]["roughness"]].colorspace_settings.name == "Non-Color")
    ok("a copy per original, shared images", len({i.name for i in bpy.data.images if i.name.startswith(pv.PREFIX)}) <= len(pv.paths(sc)) + len(L) + 1)
    ok("the line says showing", "Showing the baked pictures" in pv.line(sc) or "Switch" in pv.line(sc), pv.line(sc))


def part_values():
    sc = fresh()
    sw = swapped(sc)
    m = bpy.data.materials[sw[0]]
    n = m.node_tree.nodes
    sc.ddm.pics_wear = .4
    sc.ddm.pics_dirt = 1.2
    ok("wear and dirt sliders set the node values", abs(n["ddm_wear"].outputs[0].default_value - .4) < 1e-6 and abs(n["ddm_dirt"].outputs[0].default_value - 1.2) < 1e-6)
    sc.ddm.pics_base = False
    ok("base tick sets its node", n["ddm_base"].outputs[0].default_value == 0.0)
    sc.ddm.pics_base = True
    L = pv.liveries(sc)
    if len(L) > 1:
        sc.ddm.pics_livery = L[1]["id"]
        ok("another livery changes the picture", n["ddm_liv_img"].image.name == pv.PREFIX + L[1]["color"], n["ddm_liv_img"].image)
        ok("a livery without alpha vs with alpha is told", n["ddm_liv_alpha"].outputs[0].default_value in (0.0, 1.0))
        sc.ddm.pics_livery = L[0]["id"]
    if len(L) > 0:
        r = L[0].get("roughness")
        if isinstance(r, float):
            ok("the livery's roughness number reaches the node", abs(n["ddm_liv_rough"].outputs[0].default_value - r) < 1e-6 and n["ddm_liv_rough_on"].outputs[0].default_value == 1.0)
    sc.ddm.pics_livery = "-"
    ok("no livery switches it off", n["ddm_liv_on"].outputs[0].default_value == 0.0)
    sc.ddm.pics_livery = L[0]["id"] if L else "-"
    sc.ddm.pics_wear = sc.ddm.pics_dirt = 1.0


def part_off():
    sc = fresh()
    before = None
    sc.ddm.pics_on = False
    before = slots(sc)
    ok("off: no copies, no records, no pictures", not swapped(sc) and not pv._owners() and not [m for m in bpy.data.materials if pv.is_pic(m)] and not [i for i in bpy.data.images if i.name.startswith(pv.PREFIX)])
    sc.ddm.pics_on = True
    t0 = time.time()
    on = slots(sc)
    sc.ddm.pics_on = False
    ok("off restores names and slot links exactly", slots(sc) == before, (before[:3], slots(sc)[:3]))
    ok("the originals' names have no ddm_pic_", not any((n or "").startswith(pv.PREFIX) for *_, n in slots(sc)))
    sc.ddm.pics_on = True
    ok("on again swaps the same slots", [x[:3] for x in slots(sc)] == [x[:3] for x in before] and len(swapped(sc)) > 0)


def part_export():
    sc = fresh()
    sc.ddm.pics_on = True
    ok("wraps are in place", getattr(build.compile_scene, "_ddm_pic", False) or getattr(build.compile_scene, "__wrapped__", None) is not None)
    seen = []
    realf = build.compile_scene.__wrapped__ if hasattr(build.compile_scene, "__wrapped__") else build.compile_scene

    def spy(scene, *a, **k):
        seen.append(sorted({s.material.name for o in scene.objects if o.type == "MESH" for s in o.material_slots if s.material}))
        return realf(scene, *a, **k)
    pv._guard(spy)(sc)
    ok("while compile runs the slots hold the originals", seen and not any(n.startswith(pv.PREFIX) for n in seen[0]) and len(swapped(sc)) > 0, seen[:1])
    p = build.compile_scene(sc)
    data = build.glb_bytes(p)
    ok("the built model has no ddm_pic_", b"ddm_pic_" not in data and len(data) > 1000, len(data))
    ok("still showing after the build", len(swapped(sc)) > 0 and sc.ddm.pics_on)
    path = os.path.join(TMP, "mod.zip")
    build.export(sc, path)
    z = zipfile.ZipFile(path)
    ok("the zip has no ddm_pic_ in the sheet or the model", all(b"ddm_pic_" not in z.read(n) for n in z.namelist() if n.endswith((".json", ".glb"))))
    ok("the pictures are in the zip", any(n.startswith("textures/") for n in z.namelist()))
    texts = [x.text for x in check.run(sc)]
    ok("the model check runs and sees no copies", not any("ddm_pic_" in t for t in texts) and len(swapped(sc)) > 0, texts[:3])
    # UVs: the exported model has the imported ones
    src = zipfile.ZipFile(T["path"])
    gn = [n for n in src.namelist() if n.endswith(".glb")][0]
    a, b = glb.Reader(src.read(gn)), glb.Reader(z.read(gn))
    worst, tot, miss = 0, 0, 0
    names = {n.get("name"): n.get("mesh") for n in a.nodes if n.get("mesh") is not None}
    nb = {n.get("name"): n.get("mesh") for n in b.nodes if n.get("mesh") is not None}
    for k, ia in names.items():
        if k not in nb:
            continue
        ua = np.concatenate([r[-1] for r in a.mesh(ia, uv=True) if r[-1] is not None] or [np.zeros((0, 2), "f4")])
        ub = np.concatenate([r[-1] for r in b.mesh(nb[k], uv=True) if r[-1] is not None] or [np.zeros((0, 2), "f4")])
        if not len(ua):
            continue
        tot += 1
        ga = {tuple(x) for x in np.round(ua * 1000).astype(int)}
        gb = {tuple(x) for x in np.round(ub * 1000).astype(int)}
        if len(ga ^ gb) > .02 * max(1, len(ga)):
            miss += 1
    ok("export UV sets equal the imported ones (%d meshes, %d differ)" % (tot, miss), tot > 0 and miss <= max(1, tot // 50))
    sc.ddm.pics_on = True


def part_save():
    sc = fresh()
    sc.ddm.pics_on = True
    sc.ddm.pics_wear = .7
    path = os.path.join(TMP, "p.blend")
    n = len(swapped(sc))
    bpy.ops.wm.save_as_mainfile(filepath=path)
    ok("saving puts the look back afterwards", sc.ddm.pics_on and len(swapped(sc)) == n and n > 0, (n, len(swapped(sc))))
    other = os.path.join(TMP, "copy.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    with bpy.data.libraries.load(other) as (src, dst):
        mats, imgs = list(src.materials), list(src.images)
    ok("the saved file holds no copy and no picture image", not [m for m in mats if m.startswith(pv.PREFIX)] and not [i for i in imgs if i.startswith(pv.PREFIX)], (mats[:3], imgs[:3]))
    bpy.ops.wm.open_mainfile(filepath=path)
    sc = bpy.context.scene
    ok("reopened: pictures shown again, slider kept", sc.ddm.pics_on and len(swapped(sc)) == n and abs(sc.ddm.pics_wear - .7) < 1e-6, (sc.ddm.pics_on, len(swapped(sc))))
    sc.ddm.pics_wear = 1.0
    ok("the pictures are still kept in the file", len(build.tex_list(sc)) >= 5 and build.tex_get(sc, "textures/base_c.jpg") is not None)
    T["sc"] = sc


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def part_panel():
    sc = fresh()
    bpy.context.window.scene = sc
    sc.ddm.step = "COLOURS"

    class Open(dict):
        def get(self, k, d=None):
            return True
    shut, panel.opened = panel.opened, Open()
    try:
        L = list(leaves(panel.fill(bpy.context, "STEP")))
        ids = [q.idname for q in L]
        ok("the panel has the toggle", "ddm.pics_toggle" in ids, ids[:10])
        texts = " ".join(str(getattr(q, "text", "")) for q in L)
        b = panel.Book()
        b.k, b.f = 1.0, 13.0
        for w in (200, 280, 560):
            b.items, b.cards = [], []
            h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
            R = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
            out = [r for r in R if r[0] < -.5 or r[0] + r[1] > w + .5 or r[1] < 8]
            ok("panel at %d: all inside" % w, not out and h > 50, out[:3])
            if w == 280:
                tt = " ".join(r[2] for r in R if r[2])
                ok("the texts are in the panel", "Wear in the viewport" in tt and "Dirt in the viewport" in tt and "Switch it off before you export" in tt, tt[-300:])
    finally:
        panel.opened = shut


def part_nouv():
    # a mod without pictures does nothing
    other = os.path.join(boot.MODS, "test_r8_semi.zip")
    if os.path.isfile(other):
        sc = open_it(other)
        ok("a mod without pictures: nothing on, nothing swapped, no line", not sc.ddm.pics_on and not swapped(sc) and pv.line(sc) == "")
    # pictures but no UV map: says so, does nothing
    sc = open_it(T["path"])
    sc.ddm.pics_on = False
    for o in pv.part_objects(sc):
        while len(o.data.uv_layers):
            o.data.uv_layers.remove(o.data.uv_layers[0])
    msg = pv.after_open(sc)
    ok("no UV map: a plain line and nothing swapped", "no UV map" in msg and not sc.ddm.pics_on and not swapped(sc) and "no UV map" in pv.line(sc), (msg, pv.line(sc)))
    r = bpy.ops.ddm.pics_toggle()
    ok("the button refuses without a UV map", r == {"CANCELLED"} and not sc.ddm.pics_on)


def part_timing():
    t = time.time()
    sc = open_it(T["path"])
    t_open = time.time() - t
    ok("open with the look on: %.1f s" % t_open, sc.ddm.pics_on and len(swapped(sc)) > 0)
    t = time.time()
    sc.ddm.pics_on = False
    t_off = time.time() - t
    t = time.time()
    bpy.ops.ddm.pics_toggle()
    t_on = time.time() - t
    print("TIMING open %.2f s (first build inside), toggle on %.2f s, toggle off %.2f s" % (T.get("open", 0), t_on, t_off))
    ok("toggling on under 15 s, off under 3 s", t_on < 15 and t_off < 3, (t_on, t_off))
    sc2 = bpy.context.scene
    t = time.time()
    bpy.ops.ddm.pics_toggle()
    ok("off by the button under 3 s", time.time() - t < 3 and not swapped(sc2))


RUN = {"uv": part_uv, "look": part_look, "values": part_values, "off": part_off, "export": part_export, "save": part_save, "panel": part_panel, "nouv": part_nouv, "timing": part_timing}
T["path"] = find()
if not T["path"]:
    print("skip: no mod with pictures found")
    sys.exit(0)
print("mod:", T["path"])
for k in ALL:
    if k in PARTS:
        try:
            RUN[k]()
        except Exception:
            traceback.print_exc()
            ok("part %s ran" % k, False)
print("RESULT", "FAIL %d" % bad if bad else "OK")
sys.exit(1 if bad else 0)
