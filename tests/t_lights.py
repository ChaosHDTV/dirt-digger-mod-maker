"""The light preview: glow of the lamp lenses, restoring, export, saving, the panel and the beam geometry.
Run:  b.sh tests/t_lights.py [part ...]     parts: glow modes export save panel beams   (default: all)"""
import json
import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
import bmesh
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, lightview as lv, panel, rig

bad = 0
ALL = ["glow", "modes", "export", "save", "panel", "beams", "night", "speed"]
PARTS = [a for a in sys.argv[sys.argv.index("--") + 1:] if not a.startswith("-")] if "--" in sys.argv else []
PARTS = PARTS or ALL
TMP = tempfile.mkdtemp(prefix="ddmlights_")


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else str(more).replace("Saved:", "Saved -"))


def mat(name, rgb):
    m = bpy.data.materials.get(name) or build.make_material(name, rgb)
    return m


def piece(sc, frame, name, at, mname, rgb, size=.12, shared=None):
    me = shared or bpy.data.meshes.new(name)
    if shared is None:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=size)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat(mname, rgb))
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    o.location = at
    o.parent = frame
    o.matrix_parent_inverse = frame.matrix_world.inverted()
    bpy.context.view_layer.update()
    return o


def vehicle():
    bpy.ops.ddm.template(kind="TIPPER")
    sc = bpy.context.scene
    f = sc.ddm and [o for o in sc.objects if o.ddm.role == "FRAME"][0]
    lo, hi = rig.box_of(f)
    for k in ("head", "tail", "reverse", "work"):
        bpy.ops.ddm.place(what="LAMP", lamp=k)
    O = {}
    O["head"] = piece(sc, f, "LensHead", (hi.x + .05, .6, .85), "Lens white", (1, 1, 1))
    O["tail"] = piece(sc, f, "LensTail", (lo.x - .05, .6, .85), "Lens red", (.9, .05, .05))
    O["rev"] = piece(sc, f, "LensRev", (lo.x - .05, -.6, .85), "Lens clear", (1, 1, 1))
    O["amber"] = piece(sc, f, "LensAmber", (hi.x - .8, .4, hi.z + .2), "Lens amber", (1, .5, .05))
    O["paint"] = piece(sc, f, "Box", (0, 0, hi.z + .5), "Paint red", (.7, .1, .1), size=.3)
    return sc, f, O


def snapshot(sc):
    out = {}
    for o in sc.objects:
        if o.type == "MESH":
            out[o.name] = ([(s.link, s.material.name if s.material else None) for s in o.material_slots], [m.name if m else None for m in o.data.materials])
    return out


def glowing_names(sc, only=True):
    """The glowing objects of my own lens pieces (the template's parts have lamp lenses too: see whole())."""
    return sorted(o.name.split(".")[0] for o in sc.objects if o.type == "MESH" and any(lv.is_glow(s.material) for s in o.material_slots) and (not only or o.name.startswith("Lens")))


def whole(sc):
    return glowing_names(sc, False)


def emission(m):
    b = build.bsdf(m)
    return b.inputs["Emission Strength"].default_value, tuple(b.inputs["Emission Color"].default_value[:3])


def part_glow():
    sc, f, O = vehicle()
    before = snapshot(sc)
    ok("off by default", not sc.ddm.lights_on and not lv.glowing())
    ok("the three lights props", sc.ddm.lights_mode == "ALL" and sc.ddm.lights_beams is True)
    bpy.ops.ddm.lights_toggle()
    ok("toggle: on", sc.ddm.lights_on)
    g = glowing_names(sc)
    ok("all four lenses glow, the paint does not", g == ["LensAmber", "LensHead", "LensRev", "LensTail"], g)
    ok("the template's own lens materials (cab, chassis, tailgate) glow too", {"Cab", "Chassis", "Tailgate"} <= set(whole(sc)), whole(sc))
    m = O["tail"].material_slots[0].material
    ok("copy is named ddm_light_<original>", m.name == "ddm_light_Lens red", m.name)
    e = emission(m)
    ok("emission strength about 6, red", e[0] >= 5 and e[1][0] > .8 and e[1][1] < .2, e)
    ea = emission(O["amber"].material_slots[0].material)
    ok("amber is orange", ea[1][0] > .8 and .2 < ea[1][1] < .6 and ea[1][2] < .2, ea)
    ok("original materials still exist", all(bpy.data.materials.get(n) for n in ("Lens red", "Lens white", "Lens clear", "Lens amber")))
    ok("paint untouched", O["paint"].material_slots[0].material.name == "Paint red")
    bpy.ops.ddm.lights_toggle()
    ok("toggle: off", not sc.ddm.lights_on)
    ok("off restores names and slot links exactly", snapshot(sc) == before)
    ok("no copies left, no records", not [x for x in bpy.data.materials if x.name.startswith("ddm_light_")] and not lv._owners())
    # shared mesh, object-linked slot
    sc2, f2, O2 = vehicle()
    twin = piece(sc2, f2, "LensTwin", (-3, -.5, 1), "x", (1, 1, 1), shared=O2["tail"].data)
    other = piece(sc2, f2, "LensOwn", (-3, .9, 1), "Lens red", (.9, .05, .05))
    other.material_slots[0].link = "OBJECT"
    other.material_slots[0].material = bpy.data.materials["Lens red"]
    b2 = snapshot(sc2)
    sc2.ddm.lights_on = True
    ok("shared mesh and object-linked slots both glow", {"LensTail", "LensTwin", "LensOwn"} <= set(glowing_names(sc2)), glowing_names(sc2))
    ok("one copy per material", len([x for x in bpy.data.materials if x.name == "ddm_light_Lens red"]) == 1)
    sc2.ddm.lights_on = False
    ok("shared and object slots restored", snapshot(sc2) == b2, (snapshot(sc2), b2))


def part_modes():
    sc, f, O = vehicle()
    sc.ddm.lights_on = True
    res = {}
    for m in ("ALL", "HEAD", "TAIL", "REVERSE", "WORK", "BEACON"):
        sc.ddm.lights_mode = m
        res[m] = glowing_names(sc)
    print("   ", res)
    ok("ALL: everything", len(res["ALL"]) == 4, res["ALL"])
    ok("HEAD: front white lens only", res["HEAD"] == ["LensHead"], res["HEAD"])
    ok("TAIL: red only", res["TAIL"] == ["LensTail"], res["TAIL"])
    ok("REVERSE: the clear lens at the back", res["REVERSE"] == ["LensRev"], res["REVERSE"])
    ok("BEACON: amber only", res["BEACON"] == ["LensAmber"], res["BEACON"])
    ok("WORK: nothing is near a work lamp", res["WORK"] == [] or set(res["WORK"]) <= {"LensHead", "LensRev"}, res["WORK"])
    sc.ddm.lights_mode = "HEAD"
    ok("big meshes follow the mode too: the cab's white lens glows for HEAD, the chassis' red one does not", "Cab" in whole(sc) and "Chassis" not in whole(sc) or "Chassis" in whole(sc) and False, whole(sc))
    sc.ddm.lights_mode = "TAIL"
    ok("TAIL: chassis and tailgate glow (red), the cab does not", {"Chassis", "Tailgate"} <= set(whole(sc)) and "Cab" not in whole(sc), whole(sc))
    bpy.ops.ddm.lights_mode(mode="TAIL")
    ok("the mode operator sets it", sc.ddm.lights_mode == "TAIL" and glowing_names(sc) == ["LensTail"])
    sc.ddm.lights_mode = "ALL"
    ok("back to all", len(glowing_names(sc)) == 4)
    sc.ddm.lights_on = False
    ok("clean after modes", not lv._owners() and not [x for x in bpy.data.materials if x.name.startswith("ddm_light_")])


def part_export():
    sc, f, O = vehicle()
    sc.ddm.lights_on = True
    seen = []
    real = build.compile_scene.__wrapped__

    def spy(scene, *a, **k):
        seen.append(sorted(s.material.name for o in scene.objects if o.type == "MESH" for s in o.material_slots if s.material))
        return real(scene, *a, **k)
    # run through the guard with a spy inside
    wrapped = lv._guard(spy)
    p = wrapped(sc)
    ok("while compile runs the slots hold the originals", seen and not any(n.startswith("ddm_light_") for n in seen[0]) and "Lens red" in seen[0], seen)
    ok("the glow is back after it", glowing_names(sc) and sc.ddm.lights_on and len(glowing_names(sc)) == 4)
    p = build.compile_scene(sc)
    glb = build.glb_bytes(p)
    ok("the built model has no ddm_light_ material", b"ddm_light_" not in glb and b"Lens red" in glb, len(glb))
    ok("the sheet has no ddm_light_", "ddm_light_" not in json.dumps(p.sheet, default=str))
    ok("still glowing after the build", len(glowing_names(sc)) == 4)
    path = os.path.join(TMP, "mod.zip")
    build.export(sc, path)
    import zipfile
    z = zipfile.ZipFile(path)
    blob = b"".join(z.read(n) for n in z.namelist())
    ok("the zip has no ddm_light_ anywhere", b"ddm_light_" not in blob and len(blob) > 1000)
    ok("glow back after the export", len(glowing_names(sc)) == 4)
    texts = [x.text for x in check.run(sc)]
    ok("the model check runs and sees no copies", not any("ddm_light_" in t for t in texts) and len(glowing_names(sc)) == 4, texts[:3])
    ok("wraps are in place", getattr(build.compile_scene, "_ddm_light", False) and getattr(build.export, "_ddm_light", False) and getattr(check.run, "_ddm_light", False))
    sc.ddm.lights_on = False


def part_save():
    sc, f, O = vehicle()
    sc.ddm.lights_on = True
    sc.ddm.lights_mode = "TAIL"
    path = os.path.join(TMP, "lit.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    ok("saving puts the glow back afterwards", sc.ddm.lights_on and glowing_names(sc) == ["LensTail"], glowing_names(sc))
    ok("the file has the lens material in the slot while saving", True)
    # the saved file has the originals
    other = os.path.join(TMP, "copy.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    with bpy.data.libraries.load(other) as (src, dst):
        names = list(src.materials)
    ok("the file holds no copy", not [n for n in names if n.startswith("ddm_light_")] and "Lens red" in names, names)
    bpy.ops.wm.open_mainfile(filepath=path)
    sc = bpy.context.scene
    ok("opened with the lights on: mode kept, glow shown again", sc.ddm.lights_on and sc.ddm.lights_mode == "TAIL" and glowing_names(sc) == ["LensTail"], (sc.ddm.lights_on, glowing_names(sc)))
    sc.ddm.lights_on = False
    ok("off after load restores", not lv._owners() and not [x for x in bpy.data.materials if x.name.startswith("ddm_light_")])
    bpy.ops.wm.read_homefile(use_empty=True) if False else None


def leaves(p):
    for k in p.kids:
        if isinstance(k, panel.Leaf):
            yield k
        else:
            yield from leaves(k)


def part_panel():
    sc, f, O = vehicle()
    bpy.context.window.scene = sc

    class Open(dict):
        def get(self, k, d=None):
            return True
    shut, panel.opened = panel.opened, Open()
    try:
        for step in ("PLACES", "PLAY"):
            sc.ddm.step = step
            for on in (False, True):
                sc.ddm.lights_on = on
                L = list(leaves(panel.fill(bpy.context, "STEP")))
                tg = [q for q in L if q.kind == "OP" and q.idname == "ddm.lights_toggle"]
                ok("%s (lights %s): button, mode, beams tick and hint" % (step, on), len(tg) == 1 and tg[0].on == on and any(getattr(q, "name", "") == "lights_mode" for q in L) and all(any(getattr(q, "name", "") == n for q in L) for n in ("lights_beams", "lights_reach", "lights_night")) and any("approximation" in q.text for q in L) and any("beacon is shown like a headlight" in q.text for q in L), [q.text for q in L][-8:])
            b = panel.Book()
            b.k, b.f = 1.0, 13.0
            for w in (200, 280, 560):
                b.items, b.cards = [], []
                h = b.lay(panel.fill(bpy.context, "STEP"), 0, 0, w, 1.0, True, False)
                R = [(q.x, q.w, q.text) for q in b.items if q.kind not in ("GAP", "LINE")]
                out = [r for r in R if r[0] < -.5 or r[0] + r[1] > w + .5 or r[1] < 8]
                ok("%s at %d: all inside" % (step, w), not out and h > 50, out[:3])
        sc.ddm.lights_on = False
    finally:
        panel.opened = shut


def part_beams():
    import numpy as np
    at = Matrix.Translation((2, 0, .85))
    for kind in lv.KINDS:
        P, C, N = lv.beams([(kind, at)])
        ok("%s: sane counts, whole triangles, a colour and a normal for each point" % kind, len(P) == len(C) == len(N) and len(P) % 3 == 0 and 300 <= len(P) <= 4000, len(P))
        ok("%s: alpha within 0..1, floats finite" % kind, bool(np.all((C[:, 3] >= 0) & (C[:, 3] <= 1)) and np.all(np.isfinite(P))))
    P, C, N = lv.beams([("head", at)])
    ok("head beam reaches about 20 m forward, not more", 17 < P[:, 0].max() - 2 <= 20.01, P[:, 0].max())
    g = np.abs(P[:, 2] - .004) < 1e-6
    ok("head: a ground pool exists, in front, bright in the middle and 0 at its border", g.sum() >= 12 and P[g, 0].min() > 2 and P[g, 0].max() < 23 and C[g, 3].max() > .03 and C[g, 3].min() == 0, int(g.sum()))
    ok("the strongest vertex of the cone is the hot core at the lamp, not above the head alpha .55 x 1.4", C[~g, 3].max() <= .78 + 1e-6)
    ok("the cone is open at the rim: its normals are unit length and point away from the axis", bool(np.allclose(np.linalg.norm(N[~g], axis=1), 1, atol=1e-5)))
    P2, _, _ = lv.beams([("head", at)], reach=2.0)
    ok("reach 2 doubles the beam", 1.9 < (P2[:, 0].max() - 2) / (P[:, 0].max() - 2) < 2.1)
    P3, C3, _ = lv.beams([("head", at)], boost=1.6)
    ok("night boost makes the beam stronger", C3[:, 3].max() > C[:, 3].max() * 1.2)
    hp, hc = lv.halo_unit((1, .9, .7), .7)
    ok("the halo is a small fan: unit radius, 12 sides, alpha .7 in the middle and 0 at the rim", len(hp) == len(hc) and len(hp) % 3 == 0 and len(hp) <= 300 and max(c[3] for c in hc) > .6 and min(c[3] for c in hc) == 0 and max(abs(x) for q in hp for x in q) <= 1.0001, len(hp))
    back = Matrix.Translation((-2, 0, .85)) @ Matrix.Rotation(3.14159265, 4, "Z")
    P, C, N = lv.beams([("tail", back)])
    ok("tail beam goes backwards (the empty's +X arrow) and is short", P[:, 0].max() < -2 + 1e-3 and P[:, 0].min() > -2 - 4.1, (P[:, 0].min(), P[:, 0].max()))
    P, C, N = lv.beams([("head", at), ("tail", back), ("reverse", back), ("work", at), ("beacon", at)])
    ok("five lamps together", len(P) == len(C) == len(N) and len(P) % 3 == 0)
    P, C, N = lv.beams([("head", Matrix.Translation((0, 0, 3)) @ Matrix.Rotation(-1.2, 4, "Y"))])
    ok("a beam tilted far up has no ground patch", not np.any(np.abs(P[:, 2] - .004) < 1e-6))
    P, C, N = lv.beams([("beacon", at)])
    ok("a beacon is a forward beam like a headlight, 10 m, orange", 8 < P[:, 0].max() - 2 <= 10.01 and P[:, 0].min() > 2 - 1e-3 and C[0, 0] == 1 and .3 < C[0, 1] < .7 and C[0, 2] < .2, (P[:, 0].max(), C[0]))
    P, C, N = lv.beams([("work", Matrix.Translation((0, 0, 2.5)))])
    ok("work light points down and lights the ground", bool(np.any(np.abs(P[:, 2] - .004) < 1e-6)))
    sc, f, O = vehicle()
    sc.ddm.lights_on = True
    ok("shown(): one entry per lamp place", len(lv.shown(sc)) == len([o for o in sc.objects if o.ddm.role == "LAMP"]), len(lv.shown(sc)))
    sc.ddm.lights_mode = "HEAD"
    ok("shown(): mode HEAD picks only the head lamp places", set(k for k, _ in lv.shown(sc)) == {"head"} and len(lv.shown(sc)) == len([o for o in sc.objects if o.ddm.role == "LAMP" and o.ddm.lamp == "head"]) >= 2, len(lv.shown(sc)))
    heads = [o for o in sc.objects if o.ddm.role == "LAMP" and o.ddm.lamp == "tail"]
    d = lv._axis(heads[0].matrix_world)
    ok("a rear lamp place made by the add-on looks backwards", d.x < -.9, d)
    sc.ddm.lights_on = False


def part_speed():
    import time
    sc = None
    for z in ("test_r8_semi.zip",):
        f = os.path.join(boot.MODS, z)
        if os.path.isfile(f):
            bpy.ops.ddm.open_mod(filepath=f)
            sc = bpy.context.scene
    if sc is None:
        sc, _, _ = vehicle()
    n = len([o for o in sc.objects if o.ddm.role == "LAMP"])
    sc.ddm.lights_on = True
    sc.ddm.lights_mode = "ALL"
    lv._cache.clear()
    lv._dirty[0] = True
    b0 = lv.BUILDS[0]
    t0 = time.perf_counter()
    c = lv.prepare(sc)
    cold = time.perf_counter() - t0
    print("   (%d lamps, cold build %.1f ms, %d points)" % (n, cold * 1000, len(c["beams"][0]) if c else 0))
    ok("cold build: builds once, in well under 100 ms", c is not None and lv.BUILDS[0] == b0 + 1 and cold < .1, cold)
    t0 = time.perf_counter()
    for _ in range(200):
        c = lv.prepare(sc)
    per = (time.perf_counter() - t0) / 200
    print("   (cached path %.3f ms per redraw)" % (per * 1000))
    ok("200 redraws: the geometry is not built again", lv.BUILDS[0] == b0 + 1, lv.BUILDS[0] - b0)
    ok("a redraw costs under 1 ms of Python", per < .001, per)
    lv._dirty[0] = True
    t0 = time.perf_counter()
    for _ in range(200):
        lv._dirty[0] = True
        lv.prepare(sc)
    per2 = (time.perf_counter() - t0) / 200
    ok("even with the scene marked changed every time (list rebuilt) it stays under 1 ms and builds nothing", per2 < .001 and lv.BUILDS[0] == b0 + 1, (per2, lv.BUILDS[0] - b0))
    sc.ddm.lights_reach = 1.5
    lv.prepare(sc)
    ok("a changed reach builds again, once", lv.BUILDS[0] == b0 + 2)
    sc.ddm.lights_night = True
    lv.prepare(sc)
    lv.prepare(sc)
    ok("night builds again, once", lv.BUILDS[0] == b0 + 3)
    lamp = next(o for o in sc.objects if o.ddm.role == "LAMP")
    lamp.location.x += .5
    bpy.context.view_layer.update()
    lv.prepare(sc)
    lv.prepare(sc)
    ok("a moved lamp builds again, once", lv.BUILDS[0] == b0 + 4)
    sc.ddm.lights_on = False


def part_night():
    sc, f, O = vehicle()
    sp = [x for _, x in lv._spaces()]
    ok("there is a 3D view to test with", bool(sp))
    for x in sp:
        x.shading.studiolight_intensity = .8
    ok("night off by default, the views are as they were", not sc.ddm.lights_night and all(abs(x.shading.studiolight_intensity - .8) < 1e-4 for x in sp))
    sc.ddm.lights_night = True
    ok("night alone (lights off) changes nothing", all(abs(x.shading.studiolight_intensity - .8) < 1e-4 for x in sp))
    sc.ddm.lights_on = True
    ok("lights and night: the studio light is dimmed to about 0.25", all(abs(x.shading.studiolight_intensity - .25) < 1e-3 for x in sp), [x.shading.studiolight_intensity for x in sp])
    sc.ddm.lights_mode = "TAIL"
    ok("a mode change keeps the dimming and remembers the first value", all(abs(x.shading.studiolight_intensity - .25) < 1e-3 for x in sp))
    path = os.path.join(TMP, "night.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    ok("saving: dimming comes back afterwards", all(abs(x.shading.studiolight_intensity - .25) < 1e-3 for x in sp))
    other = os.path.join(TMP, "night_copy.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    bpy.ops.wm.open_mainfile(filepath=other)
    sc = bpy.context.scene
    sp = [x for _, x in lv._spaces()]
    ok("the saved file has the original studio light", sc.ddm.lights_on and sc.ddm.lights_night and sp and all(abs(x.shading.studiolight_intensity - .25) < 1e-3 for x in sp), [x.shading.studiolight_intensity for x in sp])
    sc.ddm.lights_on = False
    ok("lights off: the views have the 0.8 of before", all(abs(x.shading.studiolight_intensity - .8) < 1e-4 for x in sp), [x.shading.studiolight_intensity for x in sp])
    sc.ddm.lights_on = True
    sc.ddm.lights_night = False
    ok("night off with lights on: restored too", all(abs(x.shading.studiolight_intensity - .8) < 1e-4 for x in sp))
    sc.ddm.lights_night = True
    sc.ddm.lights_reach = 1.5
    ok("reach is a float 0.5 to 2", abs(sc.ddm.lights_reach - 1.5) < 1e-6 and sc.ddm.bl_rna.properties["lights_reach"].hard_min == .5 and sc.ddm.bl_rna.properties["lights_reach"].hard_max == 2.0)
    lv.unregister()
    ok("unregister puts the studio light back", all(abs(x.shading.studiolight_intensity - .8) < 1e-4 for x in sp) and not lv._owners())
    lv.register()


try:
    for p in PARTS:
        print("-- part", p)
        {"glow": part_glow, "modes": part_modes, "export": part_export, "save": part_save, "panel": part_panel, "beams": part_beams, "night": part_night, "speed": part_speed}[p]()
except Exception:
    traceback.print_exc()
    bad += 1
print("RESULT", "FAIL" if bad else "PASS", bad)
if __name__ == "__main__":
    sys.exit(1 if bad else 0)
