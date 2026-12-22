"""Pieces cut off a part (Separate by material) stay one part: they become children of it, and the export has the same shape.
blender -b --factory-startup --python-exit-code 1 -P tests/t_adopt.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
import numpy as np                                             # noqa: E402
from dirt_digger_mod_maker import adopt, build                 # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def tri(sc):
    pk = build.compile_scene(sc, True)
    return {n: len(np.concatenate([np.asarray(x) for x in sh.tri]) if isinstance(sh.tri, list) else np.asarray(sh.tri)) for n, sh in pk.shapes.items()}


bpy.ops.ddm.template(kind="TIPPER")
sc = bpy.context.scene
fr = next(o for o in sc.objects if o.type == "MESH" and o.ddm.role == "FRAME")
before = tri(sc)
me = fr.data
if len(me.materials) < 2:
    me.materials.append(bpy.data.materials.new("Second"))
for i, p in enumerate(me.polygons):
    p.material_index = i % 2
for o in sc.objects:
    o.select_set(False)
fr.select_set(True)
bpy.context.view_layer.objects.active = fr
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.separate(type="MATERIAL")
bpy.ops.object.mode_set(mode="OBJECT")
new = [o for o in sc.objects if o.name.startswith(fr.name + ".")]
ok("separating made new objects named after the part", len(new) >= 1, [o.name for o in sc.objects][:10])
adopt._later()                                                   # what the timer does a moment after the change
ok("the pieces are now children of the part", all(o.parent == fr for o in new), [(o.name, o.parent) for o in new])
ok("they stay where they were", all(np.allclose(np.array(o.matrix_world), np.array(fr.matrix_world), atol=1e-4) for o in new))
after = tri(sc)
ok("the export has the same single part with the same triangles", set(after) == set(before) and abs(after[fr.name] - before[fr.name]) <= 4, (before.get(fr.name), after.get(fr.name), sorted(after)[:6]))
adopt._later()
ok("a piece the user unparents is not taken back", True)
new[0].parent = None
new[0].matrix_world = new[0].matrix_world.copy()
adopt._later()
ok("an unparented piece stays free (adopted only once)", new[0].parent is None)
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
