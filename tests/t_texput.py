"""The machine's pictures are kept in text blocks: a big picture must go in fast (one line of megabytes takes minutes in Blender) and come back byte for byte.
blender -b --factory-startup --python-exit-code 1 -P tests/t_texput.py"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                               # noqa: E402,E401
from dirt_digger_mod_maker import build                        # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


bpy.ops.ddm.template(kind="TIPPER")
sc = bpy.context.scene
data = os.urandom(12 * 1024 * 1024)                              # a 12 MB picture, like the wear picture of a real mod
t0 = time.perf_counter()
build.tex_put(sc, "textures/wear_c.png", data)
dt = time.perf_counter() - t0
ok("a 12 MB picture goes in within 10 s (%.1f s)" % dt, dt < 10, dt)
t0 = time.perf_counter()
back = build.tex_get(sc, "textures/wear_c.png")
ok("and comes back byte for byte (%.1f s)" % (time.perf_counter() - t0), back == data)
build.tex_put(sc, "textures/wear_c.png", data[:1000])
ok("replacing it works", build.tex_get(sc, "textures/wear_c.png") == data[:1000])
t = bpy.data.texts.new("old style")                              # a picture kept by an older version: one long line, still readable
import base64
t.from_string(base64.b64encode(b"x" * 3000).decode("ascii"))
sc.ddm.tex_files = '{"a.png": ["old style", 3000, 0, 0]}'
ok("a picture saved by an older version still reads", build.tex_get(sc, "a.png") == b"x" * 3000)
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
