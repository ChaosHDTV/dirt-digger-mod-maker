"""Files saved with 1.13.1 or older open with every part's job as it was; newer files stay as they are.
blender -b --factory-startup --python-exit-code 1 -P tests/t_oldfile.py      DDM_OLD: real old .blend files, split by ;"""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
os.environ["DDM_SHELF"] = os.path.join(boot.OUT, "shelf_oldfile")
import shutil                                                 # noqa: E402
shutil.rmtree(os.environ["DDM_SHELF"], ignore_errors=True)     # its own folder, from the last run
from dirt_digger_mod_maker import build, check, oldfile        # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:400]))
    if not good:
        bad.append(what)


def jobs(sc):
    return {o.name: o.ddm.role for o in sc.objects}


def age(sc):
    """The numbers 1.13.1 would have saved, read with today's list."""
    for o in sc.objects:
        if o.ddm.role in oldfile.OLD:
            o.ddm.role = oldfile.NOW[oldfile.OLD.index(o.ddm.role)]
    if oldfile.MARK in sc:
        del sc[oldfile.MARK]


def fresh(kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        boot.A.register()
    except Exception:
        pass
    if kind == "BLOCKS":
        bpy.ops.ddm.blocks_new(); bpy.ops.ddm.block_add(kind="BARRIER"); bpy.ops.ddm.block_add(kind="RAMP")
    elif kind == "PAINT":
        bpy.ops.ddm.template(kind="TIPPER"); bpy.ops.ddm.paint_new(source="SCENE"); bpy.ops.ddm.sticker(kind="HAZARD")
    else:
        bpy.ops.ddm.template(kind=kind)
        if kind == "FLATTRAILER":
            bpy.ops.ddm.add(kind="RAMPS")
    return bpy.context.scene


f = os.path.join(boot.OUT, "old.blend")
for kind in ("TIPPER", "FLATBED", "TRAILER", "FLATTRAILER", "TRACTOR", "PAINT", "BLOCKS"):
    sc = fresh(kind)
    want = jobs(sc)
    old = "JACKLEG" not in want.values()                      # a file of 1.13.1 has no such part
    ok(kind + ": today's own scene is not taken for an old one", oldfile.repair(sc) == 0 and jobs(sc) == want)
    if old:
        age(sc)
        ok(kind + ": aged, the jobs are wrong", jobs(sc) != want)
        ok(kind + ": every job comes back", oldfile.repair(sc) > 0 and jobs(sc) == want, [(k, v, want[k]) for k, v in jobs(sc).items() if v != want[k]][:6])
        ok(kind + ": only once", oldfile.repair(sc) == 0 and jobs(sc) == want)
for kind in ("TIPPER", "EXCAVATOR", "CTL", "BUCKET", "SEMI", "FLATSEMI", "TIPSEMI"):
    sc = fresh(kind)
    want = jobs(sc)
    if oldfile.MARK in sc:
        del sc[oldfile.MARK]
    ok(kind + ": without the mark (1.14, 1.15.0) it stays as it is", oldfile.repair(sc) == 0 and jobs(sc) == want)
sc = fresh("TIPPER")
want = jobs(sc)
n = sc.name
bpy.ops.wm.save_as_mainfile(filepath=f, copy=True)
ok("saving marks the file", sc.get(oldfile.MARK) == 2)
bpy.ops.wm.open_mainfile(filepath=f)
ok("saved and opened: the same jobs", jobs(bpy.data.scenes[n]) == want)
# the shelf
sc = fresh("TIPPER")
import json                                                   # noqa: E402
from dirt_digger_mod_maker import shelf                       # noqa: E402
from dirt_digger_mod_maker.model import Vehicle               # noqa: E402


def only(o):
    bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); bpy.context.view_layer.objects.active = o


only(next(o for o in sc.objects if o.ddm.role == "BED"))
age(sc)                                                       # kept the way 1.13.1 kept it: old numbers, no word about them
bed = bpy.context.view_layer.objects.active
real = oldfile.OLD[oldfile.NOW.index(bed.ddm.role)]
for o in sc.objects:                                          # back, so that the shelf finds the bed; its copies are aged in the file below
    k = oldfile.NOW.index(o.ddm.role)
    if k < len(oldfile.OLD):
        o.ddm.role = oldfile.OLD[k]
bpy.ops.ddm.shelf_save(title="Old bed")
import glob                                                   # noqa: E402
q = next(iter(glob.glob(os.path.join(os.environ["DDM_SHELF"], "**", "Old*bed.blend"), recursive=True)))
info = json.load(open(q[:-6] + ".json", encoding="utf-8"))
ok("a kept part says which list it has", info.get("roles") == 2, info)
with bpy.data.libraries.load(q, link=False) as (a, b):
    b.objects = list(a.objects)
have = sorted(o.ddm.role for o in b.objects)
for o in b.objects:
    if o.ddm.role in oldfile.OLD:
        o.ddm.role = oldfile.NOW[oldfile.OLD.index(o.ddm.role)]
bpy.data.libraries.write(q, set(b.objects))
info.pop("roles"); info["kept"] = oldfile.SURE - 1000
json.dump(info, open(q[:-6] + ".json", "w", encoding="utf-8"))
sc = fresh("FLATBED")
was = {o.name for o in sc.objects}
roots, words = shelf.put(sc, q)
got = sorted(o.ddm.role for o in sc.objects if o.name not in was)
ok("a part kept by 1.13.1 comes from the shelf as what it was", roots and "BED" in got and "GATE" in got and "RAMOWN" not in got, (words, got, have))
for p in filter(None, os.environ.get("DDM_OLD", "").split(";")):
    bpy.ops.wm.open_mainfile(filepath=p)
    for sc in [q for q in bpy.data.scenes if q.ddm.active]:
        c = collections.Counter(o.ddm.role for o in sc.objects)
        stop = [q.text for q in check.run(sc) if q.level == "STOP"]
        ok("%s, %s: wheels are wheels, hinges are hinges, nothing stops the export" % (os.path.basename(p), sc.name), c["WHEEL"] >= 2 and c["HINGE"] and not stop, (c, stop))
        out = os.path.join(boot.OUT, "old_%d.zip" % len(sc.objects))
        bpy.context.window.scene = sc
        build.export(sc, out, png=False)
        good, words = boot.official(out)
        ok("the kit's checker passes it", good, words[-300:])
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
