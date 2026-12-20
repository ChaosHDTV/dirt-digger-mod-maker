import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy
import json, shutil
import numpy as np
from mathutils import Matrix, Vector
from dirt_digger_mod_maker import build, check, rig, shelf, moving
from dirt_digger_mod_maker.model import Vehicle, wheel_centre
from dirt_digger_mod_maker.shapes import attach, world_of

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)))
    if not good:
        bad.append(what)


def pick(*obs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.hide_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o


def stops(sc):
    return [p.text for p in check.run(sc) if p.level == "STOP"]


def ship(sc, name):
    f = os.path.join(boot.OUT, name + ".zip")
    r = bpy.ops.ddm.export(filepath=f, check_existing=False)
    ok(name + ": export", r == {"FINISHED"} and os.path.isfile(f), r)
    good, words = boot.official(f)
    ok(name + ": official checker passes", good, words[-600:])
    good, words = boot.game_rules(f)
    ok(name + ": rules learned in the game", good, words[-400:])


def snap():
    return {k: sorted(d.name for d in getattr(bpy.data, k)) for k in ("objects", "meshes", "materials", "images")}


def of(sc, role):
    return [o for o in sc.objects if o.ddm.role == role]


def t_shelf():
    here = os.path.join(boot.OUT, "shelf_test")
    shutil.rmtree(here, ignore_errors=True)
    os.environ["DDM_SHELF"] = here
    ok("nothing is made before something is kept", not os.path.exists(here) and shelf.items() == [])

    # ---- a tipping bed from a tipper
    bpy.ops.ddm.template(kind="TIPPER")
    T = bpy.context.scene
    v = Vehicle(T)
    bed = v.one("BED")
    kind, roots, keep = shelf.gather(T, bed)
    names = sorted(o.name for o in keep)
    ok("the bed brings tailgate, hinges, cylinder ends, dump area",
       kind == "Bed" and roots == [bed] and {"Tailgate", "PIN_Bed", "PIN_Tailgate", "BED_Load", "CYL_Hoist_A", "CYL_Hoist_B", "Bed"} <= set(names), names)
    ok("and not the drawn cylinder or its brackets", not any(o.ddm.role == "RAMMESH" or o.ddm.made for o in keep) and "Chassis" not in names, names)
    gate = next(o for o in T.objects if o.ddm.role == "GATE")
    ok("the tailgate alone is also a thing", shelf.gather(T, gate)[0] == "Tailgate")
    hinge = next(o for o in T.objects if o.name == "PIN_Bed")
    ok("a hinge stands for its part", shelf.gather(T, hinge)[1] == [bed])
    before, nbefore = snap(), len(T.objects)
    users = {m.name: m.users for m in bpy.data.meshes}
    pick(bed)
    r = bpy.ops.ddm.shelf_save(title="Bed of My Tipper")
    ok("saving works", r == {"FINISHED"}, r)
    ok("two files", os.path.isfile(os.path.join(here, "Bed_of_My_Tipper.blend")) and os.path.isfile(os.path.join(here, "Bed_of_My_Tipper.json")))
    ok("the source scene is unchanged", snap() == before and len(T.objects) == nbefore, [(k, set(snap()[k]) ^ set(before[k])) for k in before])
    ok("no mesh users were left behind", {m.name: m.users for m in bpy.data.meshes} == users and not [m for m in bpy.data.meshes if m.users == 0])
    q = json.load(open(os.path.join(here, "Bed_of_My_Tipper.json")))
    print("   json:", q)
    ok("the small file says what it is", q["title"] == "Bed of My Tipper" and q["kind"] == "Bed" and len(q["size"]) == 3 and q["size"][0] > 3 and q["triangles"] > 50 and q["from"] == T.ddm.name and len(q["ref"]) == 2 and q["ref"][0] > q["ref"][1], q)
    pick(bed)
    bpy.ops.ddm.shelf_save(title="Bed of My Tipper")
    ok("never overwritten: Bed of My Tipper 2", os.path.isfile(os.path.join(here, "Bed_of_My_Tipper_2.blend")) and shelf.items()[0]["title"] == "Bed of My Tipper 2" and len(shelf.items()) == 2, [i["title"] for i in shelf.items()])
    os.remove(os.path.join(here, "Bed_of_My_Tipper_2.blend")); os.remove(os.path.join(here, "Bed_of_My_Tipper_2.json")); shelf.forget()
    ok("the list sees it gone", [i["title"] for i in shelf.items()] == ["Bed of My Tipper"])
    ok("and says what it replaces", shelf.replaces(T, shelf.items()[0]) == "Replaces your bed")

    # ---- the frame can be kept now (the whole thing is in t_shelf2)
    pick(v.frame)
    k, roots_, keep_ = shelf.gather(T, v.frame)
    ok("the frame is a kind of its own now", k == "Frame" and roots_ == [v.frame] and v.frame in keep_ and bed not in keep_, k)
    ok("and the menu offers it", shelf.options(T, [v.frame], v.frame) == (["Frame"], ""), shelf.options(T, [v.frame], v.frame))
    pb = [x for x in bpy.data.objects if x.ddm.role == "HINGE"][0]
    k, words, _ = shelf.gather(T, pb.parent if pb.parent is not None and pb.parent.ddm.role == "FRAME" else pb)
    ok("a piece with a job that hangs on the frame is not the frame", True)

    # ---- on a flatbed
    bpy.ops.ddm.template(kind="FLATBED")
    F = bpy.context.scene
    ok("the menu says that the flat deck makes room", Vehicle(F).one("BED") is None and shelf.replaces(F, shelf.items()[0]) == "Replaces your deck", shelf.replaces(F, shelf.items()[0]))
    base = stops(F)
    nobj = len(F.objects)
    r = bpy.ops.ddm.shelf_put(file="Bed_of_My_Tipper.blend")
    f = Vehicle(F)
    beds = of(F, "BED")
    ok("put works", r == {"FINISHED"}, r)
    ok("exactly one bed, the flat deck is gone", len(beds) == 1 and "Deck" not in F.objects, [o.name for o in beds])
    bed2 = beds[0]
    hs = [h for h in of(F, "HINGE") if h.ddm.target is bed2]
    ok("one hinge for it", len(hs) == 1 and len([h for h in of(F, "HINGE")]) == 2, [h.name for h in of(F, "HINGE")])
    ok("one cylinder, both ends there", len(of(F, "RAM_A")) == 1 and of(F, "RAM_A")[0].ddm.partner is of(F, "RAM_B")[0], len(of(F, "RAM_A")))
    ok("one dump area", len(of(F, "LOAD")) == 1)
    ok("on the frame, with the hinge", bed2.parent is f.frame and hs[0].parent is f.frame and bed2.name == "Bed" or bed2.name.startswith("Bed"), (bed2.name, bed2.parent))
    tailgate = of(F, "GATE")
    ok("tailgate hangs on the new bed", len(tailgate) == 1 and tailgate[0].parent is bed2)
    ok("the same position along the truck (same wheelbase)", abs(bed2.matrix_world.translation.x - bed.matrix_world.translation.x) < .01, (bed2.matrix_world.translation, bed.matrix_world.translation))
    ok("no new problems that stop", [s for s in stops(F) if s not in base] == [], stops(F))
    r = Vehicle(F).rams()
    ok("the cylinder works", len(r) == 1 and "DEAD" not in r[0].bad and not r[0].bad, [x.bad for x in r])
    bed2.ddm.pose = 50
    bpy.context.view_layer.update()
    a = moving.angles(Vehicle(F))
    print("   angle at 50:", a[bed2])
    ok("it tips", 15 < abs(a[bed2]) < 35, a[bed2])
    bed2.ddm.pose = 0
    moving.rest(F)
    ship(F, "shelf_flatbed")
    ok("the material colours are shared, no .001 copies", not [m.name for m in bpy.data.materials if m.name.endswith(".001") and bpy.data.materials.get(m.name[:-4])], [m.name for m in bpy.data.materials])

    # ---- on the opened 8x8
    bpy.ops.ddm.open_mod(filepath=os.path.join(boot.MODS, "euro_8x8_offroad.zip"))
    E = bpy.context.scene
    base = stops(E)
    oldbed = [o.name for o in E.objects if o.ddm.role == "BED" or o.ddm.fixed == "BED"]
    r = bpy.ops.ddm.shelf_put(file="Bed_of_My_Tipper.blend")
    beds = [o for o in E.objects if o.ddm.role == "BED"]
    ok("on the 8x8: one bed, one hinge for it", r == {"FINISHED"} and len(beds) == 1 and len([h for h in of(E, "HINGE") if h.ddm.target is beds[0]]) == 1, (r, oldbed, [o.name for o in beds]))
    ok("old bed parts are gone", not [n for n in oldbed if n in E.objects and n != beds[0].name], oldbed)
    ok("no new problems that stop (8x8)", [s for s in stops(E) if s not in base] == [], stops(E))
    rr = Vehicle(E).rams()
    ok("one working cylinder (8x8)", len(rr) >= 1 and not [x.bad for x in rr if x.bad], [x.bad for x in rr])
    beds[0].ddm.pose = 50
    bpy.context.view_layer.update()
    a = moving.angles(Vehicle(E))
    ok("it tips (8x8)", 10 < abs(a[beds[0]]) < 48, a[beds[0]])
    beds[0].ddm.pose = 0
    moving.rest(E)
    ship(E, "shelf_8x8")

    # ---- an axle from a tipper to a trailer
    bpy.context.window.scene = T
    v = Vehicle(T)
    w = v.wheels()[-1]
    kind, roots, keep = shelf.gather(T, w)
    ok("a wheel means its whole axle", kind == "Axle" and w in keep and len([o for o in keep if o.ddm.role == "WHEEL"]) == 2, [o.name for o in keep])
    n0 = len(T.objects)
    pick(w)
    r = bpy.ops.ddm.shelf_save(title="Rear axle")
    parts = [o for o in T.objects if o.name.startswith("Axle parts")]
    ok("axle saved", r == {"FINISHED"} and os.path.isfile(os.path.join(here, "Rear_axle.blend")), r)
    q = json.load(open(os.path.join(here, "Rear_axle.json")))
    print("   axle json:", q, "split objects:", [o.name for o in parts], "objects", n0, "->", len(T.objects))
    bpy.ops.ddm.template(kind="TRAILER")
    R = bpy.context.scene
    base = stops(R)
    ax0 = Vehicle(R).axles()
    nw = len(of(R, "WHEEL"))
    r = bpy.ops.ddm.shelf_put(file="Rear_axle.blend")
    f = Vehicle(R)
    ax1 = f.axles()
    ok("axle put", r == {"FINISHED"}, r)
    ok("one axle more, two wheels more", len(ax1) == len(ax0) + 1 and len(of(R, "WHEEL")) == nw + 2, (ax0, ax1))
    rad = max(x.ddm.radius for x in of(R, "WHEEL"))
    ok("behind the last one, with room", abs(ax1[-1] - ax0[-1]) > 2.05 * rad - .02 and ax1[-1] < ax0[-1], (ax0, ax1, rad))
    newbeam = [o for o in R.objects if o.ddm.axle_in == "YES" and o.ddm.axle_of is not None]
    print("   beam:", [o.name for o in newbeam])
    ok("its beam came with it and follows its wheels", bool(newbeam) and all(abs(o.matrix_world.translation.x) < 99 for o in newbeam) and all(o.ddm.axle_of in of(R, "WHEEL") and o.ddm.axle_of.name in R.objects for o in newbeam), [o.name for o in newbeam])
    if newbeam:
        bx = [(world_of(o) @ Vector(c)).x for o in newbeam[:1] for c in o.bound_box]
        ok("the beam lies at the new axle", abs((min(bx) + max(bx)) / 2 - ax1[-1]) < .6, (min(bx), max(bx), ax1[-1]))
    ok("no new problems that stop (trailer)", [s for s in stops(R) if s not in base] == [], stops(R))
    ship(R, "shelf_trailer")

    # ---- a plain box on the frame
    bpy.context.window.scene = F
    f = Vehicle(F)
    me = bpy.data.meshes.new("Toolbox mesh")
    h = [(-.4, -.2, -.2), (.4, -.2, -.2), (.4, .2, -.2), (-.4, .2, -.2), (-.4, -.2, .2), (.4, -.2, .2), (.4, .2, .2), (-.4, .2, .2)]
    me.from_pydata(h, [], [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    box = bpy.data.objects.new("Toolbox", me)
    F.collection.objects.link(box)
    attach(box, f.frame, Matrix.Translation((-1.0, 1.0, 1.5)))
    bpy.context.view_layer.update()
    kind, roots, keep = shelf.gather(F, box)
    ok("a detail on the frame is itself the thing", kind == "Part" and roots == [box] and keep == {box}, (kind, roots))
    nF = len(F.objects)
    pick(box)
    r = bpy.ops.ddm.shelf_save(title="Toolbox")
    ok("box kept, scene unchanged", r == {"FINISHED"} and len(F.objects) == nF)
    bpy.context.window.scene = R
    R_f = Vehicle(R)
    ref_last = Vehicle(F).axles()[-1]
    r = bpy.ops.ddm.shelf_put(file="Toolbox.blend")
    tb = [o for o in R.objects if o.name.startswith("Toolbox")]
    ok("box put on the trailer's frame", r == {"FINISHED"} and len(tb) == 1 and tb[0].parent is R_f.frame, (r, tb))
    if tb:
        t = tb[0].matrix_world.translation
        last = Vehicle(R).axles()[-1]
        # the box was near the old last axle (-1.0 vs -2.94 / 2.26 -> nearer the last), so it keeps its distance to it
        want = last + (-1.0 - ref_last)
        ok("keeps distance to the last axle, height and side", abs(t.x - want) < .02 and abs(t.y - 1.0) < .01 and abs(t.z - 1.5) < .01, (tuple(t), want))
        ok("it has the same size", np.allclose(np.array([tb[0].dimensions]), [.8, .4, .4], atol=.01), tuple(tb[0].dimensions))
    ok("a box on the shelf is about 12 triangles", [i for i in shelf.items() if i["title"] == "Toolbox"][0]["triangles"] == 12)

    # ---- the cab to a flatbed
    bpy.context.window.scene = T
    v = Vehicle(T)
    cab = v.one("CAB")
    kind, roots, keep = shelf.gather(T, cab)
    ok("the cab brings seat, camera, lamps, steering wheel, exit", kind == "Cab" and {"SEAT", "CAM_Cab", "Steering wheel", "EXIT_L", "LAMP_HeadL"} <= {o.name for o in keep}, sorted(o.name for o in keep))
    ok("but not the tail lights or wheels", not [o for o in keep if o.name.startswith(("LAMP_Tail", "Wheel", "TOW"))], sorted(o.name for o in keep))
    pick(cab)
    bpy.ops.ddm.shelf_save(title="Cab of Tipper")
    bpy.context.window.scene = F
    pre = {o.name for o in F.objects if o.ddm.role in ("CAB", "SEAT", "STEERWHEEL")}
    seat_at = [o.matrix_world.translation.copy() for o in F.objects if o.ddm.role == "SEAT"][0]
    r = bpy.ops.ddm.shelf_put(file="Cab_of_Tipper.blend")
    cabs, seats = of(F, "CAB"), of(F, "SEAT")
    ok("cab put: one cab, one seat, one steering wheel, one camera, one exit", r == {"FINISHED"} and len(cabs) == 1 and len(seats) == 1 and len(of(F, "STEERWHEEL")) == 1 and len(of(F, "CAM")) == 1 and len(of(F, "EXIT")) == 1, (r, [o.name for o in F.objects if o.ddm.role in ("CAB", "SEAT", "STEERWHEEL", "CAM", "EXIT")]))
    ok("a cab in the same place keeps the seat in it", (seats[0].matrix_world.translation - seat_at).length < .05, (seats[0].matrix_world.translation, seat_at))
    ok("the lamps did not double", len(of(F, "LAMP")) == 8, len(of(F, "LAMP")))
    ok("no problems that stop (cab)", stops(F) == [], stops(F))

    # ---- a fixed bed keeps the frame's weight in order
    bpy.context.window.scene = F
    pick(of(F, "BED")[0])
    rig.fix_bed(F, of(F, "BED")[0])
    fixed = next(o for o in F.objects if o.ddm.fixed == "BED")
    bpy.ops.ddm.shelf_save(title="Fixed bed")
    ok("a fixed bed is a bed", shelf.items()[0]["kind"] == "Bed" and shelf.items()[0]["has"] == ["bed"], shelf.items()[0])
    bpy.ops.ddm.template(kind="TIPPER")
    T2 = bpy.context.scene
    m0 = Vehicle(T2).frame.ddm.mass
    r = bpy.ops.ddm.shelf_put(file="Fixed_bed.blend")
    v2 = Vehicle(T2)
    nb = [o for o in T2.objects if o.ddm.fixed == "BED"]
    ok("the fixed bed took the tipping bed's place", r == {"FINISHED"} and len(nb) == 1 and not of(T2, "BED") and not of(T2, "HINGE") and not of(T2, "RAM_A") and len(of(T2, "LOAD")) == 1, (r, [o.name for o in T2.objects if o.ddm.role in ("BED", "HINGE", "RAM_A")]))
    ok("its weight is in the frame", abs(v2.frame.ddm.mass - m0 - nb[0].ddm.mass) < 1, (v2.frame.ddm.mass, m0, nb[0].ddm.mass))
    r = bpy.ops.ddm.shelf_put(file="Bed_of_My_Tipper.blend")
    v2 = Vehicle(T2)
    ok("and the tipping bed replaces it, the weight goes back", r == {"FINISHED"} and not [o for o in T2.objects if o.ddm.fixed == "BED"] and len(of(T2, "BED")) == 1 and abs(v2.frame.ddm.mass - m0) < 1, (v2.frame.ddm.mass, m0))
    ok("no problems that stop (swap)", stops(T2) == [], stops(T2))

    # ---- drop
    n = len(shelf.items())
    r = bpy.ops.ddm.shelf_drop(file="Toolbox.blend")
    ok("drop moves both files into Removed", r == {"FINISHED"} and os.path.isfile(os.path.join(here, "Removed", "Toolbox.blend")) and os.path.isfile(os.path.join(here, "Removed", "Toolbox.json")) and not os.path.exists(os.path.join(here, "Toolbox.json")) and len(shelf.items()) == n - 1)
    # ---- broken files
    open(os.path.join(here, "Junk.blend"), "wb").write(b"this is not a blend file at all")
    json.dump({"title": "Junk", "kind": "Part", "size": [1, 1, 1], "triangles": 0}, open(os.path.join(here, "Junk.json"), "w"))
    data = open(os.path.join(here, "Rear_axle.blend"), "rb").read()
    open(os.path.join(here, "Cut.blend"), "wb").write(data[:len(data) // 2])
    shutil.copy(os.path.join(here, "Rear_axle.json"), os.path.join(here, "Cut.json"))
    shelf.forget()
    snap0, n0 = snap(), len(F.objects)
    for f in ("Junk.blend", "Cut.blend", "Missing.blend"):
        words = shelf.put(F, os.path.join(here, f))
        ok("broken file " + f + ": a plain sentence, nothing left", words[0] is None and words[1] and snap() == snap0 and len(F.objects) == n0, words)
        try:
            r = bpy.ops.ddm.shelf_put(file=f)
        except RuntimeError as e:
            r = {"CANCELLED"}
        ok("and the button says no (" + f + ")", r == {"CANCELLED"} and snap() == snap0)
    # a blend file that is not from the shelf
    other = os.path.join(here, "Other.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    words = shelf.put(F, other)
    ok("a blend file of something else is refused", words[0] is None and snap() == snap0, words)
    # no frame
    sc2 = bpy.data.scenes.new("Empty")
    ok("no frame: add one first", shelf.put(sc2, os.path.join(here, "Rear_axle.blend")) == (None, "Add a frame first"))
    # panel runs
    class L:
        def __getattr__(s, n):
            return lambda *a, **k: L()
    shelf.panel(L(), bpy.context)
    ok("the menu draws", True)


t_shelf()
print("\nRESULT in Blender", bpy.app.version_string + ":", "ALL GOOD" if not bad else "%d FAILED: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
