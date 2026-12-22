"""Generic plain unwrap: every part is unwrapped by angle, all islands get the same texel density and are packed into ONE square layout for the whole vehicle without overlaps.
Run: blender -b work.blend --factory-startup -P unwrap.py -- job.json"""
import json
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import uvstats  # noqa: E402

job = common.load_job()
sc = common.link_all()
objs = common.mesh_objects(job)
size = int(job["settings"].get("size", 1024))
common.progress(0.05)
for o in objs:
    me = o.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
bpy.ops.object.select_all(action="DESELECT")
vl = bpy.context.view_layer
for o in objs:
    o.hide_set(False)
    o.select_set(True)
vl.objects.active = objs[0]
sc.tool_settings.use_uv_select_sync = True
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
common.progress(0.2)
margin = 2.0 / size   # a couple of texels between pieces (the layers step fills 12 outward)
bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.0, area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
common.progress(0.5)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.average_islands_scale()                           # one texel density for everything
common.progress(0.6)
packed = False
for kw in ({"rotate": True, "margin_method": "SCALED", "margin": margin, "shape_method": "AABB"}, {"rotate": True, "margin": margin}, {}):
    try:
        bpy.ops.uv.pack_islands(**kw)
        packed = True
        break
    except (TypeError, RuntimeError) as e:
        common.say("pack_islands", kw, e)
bpy.ops.object.mode_set(mode="OBJECT")
if not packed:
    raise SystemExit("The islands could not be packed")
common.progress(0.8)
rep = uvstats.report(objs, res=1024)
with open(common.path(job, "uv_report.json"), "w", encoding="utf-8") as fh:
    json.dump(rep, fh, indent=1)
bpy.ops.wm.save_as_mainfile(filepath=common.path(job, "unwrapped.blend"), copy=False)
common.say("unwrapped %d parts, %d faces, overlap %.2f %%, stretch over 4x on %.2f %%" % (len(objs), rep["faces"], rep["overlap_pct"], rep["pct_over4"]))
common.progress(1.0)
