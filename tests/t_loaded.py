"""A truck and a trailer built from nothing, full to the brim: they have to pull away, and nothing may drag."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot
import bpy
from dirt_digger_mod_maker import moving, overlay, playtest
from dirt_digger_mod_maker.model import Vehicle
bad = 0


def ok(what, good, more=""):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", what, "" if good else more)


def build(kind, length, axles, at, rest):
    bpy.ops.ddm.scratch(kind=kind, name="T " + kind, length=length)
    sc = bpy.context.scene
    if kind == "wheeled":
        bpy.ops.ddm.add(kind="WHEELS", at=2.4, steer=True, drive="4WD")
    bpy.ops.ddm.add(kind="WHEELS", axles=axles, at=at, twin=kind == "wheeled", drive="YES" if kind == "wheeled" else "NO")
    if kind == "wheeled":
        bpy.ops.ddm.add(kind="CAB", at=2.25, height=1.2)
    bpy.ops.ddm.add(kind="BED", length=length - (2 if kind == "wheeled" else .4), at=-1 if kind == "wheeled" else -.2, height=1.372)
    for r in rest:
        bpy.ops.ddm.point(role=r, how="MODEL")
    bpy.context.view_layer.update()
    return sc


truck = build("wheeled", 7, 2, -1.3, ["TOW"])
trailer = build("trailer", 5.6, 2, -.28, ["HITCH", "JACK"])
ok("a big bed gets a big engine", truck.ddm.drive == "HEAVY", (truck.ddm.drive, truck.ddm.payload))
j = Vehicle(trailer).one("JACK").ddm.partner
low = min((j.matrix_world @ q.co).z for q in j.data.vertices)
ok("the ready leg is folded up", low > .4, low)
bpy.context.window.scene = truck
v = Vehicle(truck)
r = v.rams()[0]
h = Vehicle(truck).one("BED")
h.ddm.pose = 100
bpy.context.view_layer.update()
said = [t for _, t, _, _ in overlay.lines(truck)[1] if t.endswith("m out")]
ok("the label says how far the cylinder is out", said and all(abs(float(t.split()[0]) - r.stroke) < .03 for t in said), (said, r.stroke))
moving.rest(truck)
for crew in ((), (trailer,)):
    n = "with the trailer" if crew else "alone"
    st = playtest.Stage(truck, crew, True)
    for i in range(len(st.beds())):
        st.load(i, "FULL")
    k = 0
    while st.wanted and k < 3000:
        st.step(1 / 60); k += 1
    for _ in range(90):
        st.step(1 / 60)
    ok("full " + n, all(c.bed.volume > 10 for c in st.beds()), [c.bed.volume for c in st.beds()])
    apart = 0
    for _ in range(600):
        st.step(1 / 60, throttle=1)
        q = [w.spin * w.r for w in st.car.wheels if w.driven == 2]
        apart = max(apart, max(q) - min(q))
    ok("pulls away " + n, st.car.kmh > 18, st.car.kmh)
    ok("nothing drags " + n, not any(c.touching() for c in st.sim.train()), [c.touching() for c in st.sim.train()])
    ok("the driven wheels turn together " + n, apart < 3, apart)
    st.close()
    playtest.current = None
print("RESULT", "ALL GOOD" if not bad else "%d BAD" % bad)
sys.exit(bool(bad))
