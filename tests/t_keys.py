"""Which keys work a lever:  blender -b --factory-startup --python-exit-code 1 -P tests/t_keys.py
The expected values are written down from the game's guide (kit 9, "Default keys", "The excavator's controls", "levers"), not worked out by the add-on."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot, bpy                                              # noqa: E402,E401
from dirt_digger_mod_maker import build, keys, pages          # noqa: E402
from dirt_digger_mod_maker.model import Vehicle               # noqa: E402

bad = []


def ok(what, good, more=""):
    print(("  ok    " if good else "  FAIL  ") + what + ("" if good else "   " + str(more)[:900]))
    if not good:
        bad.append(what)


def pairs(s):
    return {n: (e["plus"], e["minus"]) for n, e in s.items()}


def is_(what, got, want):
    ok(what, got == want, "got %s, wanted %s" % (got, want))


# ---------------------------------------------------------------- the normal table
s = keys.solve(["boom", "bucket", "aux1", "swing", "stick", "aux2"])
is_("normal table", pairs(s), {"boom": ("I", "K"), "bucket": ("L", "J"), "aux1": ("O", "U"), "swing": ("Comma", "Period"), "stick": ("Y", "H"), "aux2": ("Home", "End")})
is_("work-mode levers", sorted(n for n, e in s.items() if e["work"]), ["aux2", "stick", "swing"])
is_("controller: boom on the right stick, up and down", s["boom"]["pad"], "right_y")
is_("controller: aux on RB / LB when no body has them", tuple(s["aux1"]["pad"]), ("rb", "lb"))
for n, want in (("lift", ("I", "K")), ("luff", ("I", "K")), ("tilt", ("L", "J")), ("crowd", ("L", "J")), ("telescope", ("L", "J")), ("extend", ("L", "J")), ("tip", ("R", "F")),
                ("bed", ("R", "F")), ("body", ("R", "F")), ("dump", ("R", "F")), ("aux", ("O", "U")), ("slew", ("Comma", "Period")), ("rotate", ("Comma", "Period")),
                ("arm", ("Y", "H")), ("hoist", ("Y", "H")), ("winch", ("Y", "H")), ("outriggers", ("Home", "End")), ("jack", ("Home", "End"))):
    is_("other name %s" % n, pairs(keys.solve([n]))[n], want)

s = keys.solve(["tip", "aux1"], body="tip")
is_("beside a tipping body aux keeps its keys", pairs(s), {"tip": ("R", "F"), "aux1": ("O", "U")})
is_("but the body has RB / LB", (tuple(s["tip"]["pad"]), s["aux1"]["pad"]), (("rb", "lb"), None))

# ---------------------------------------------------------------- no key does two things
s = keys.solve(["lift", "boom"])
is_("two names for one place: by the alphabet, the other on the first spare pair", pairs(s), {"boom": ("I", "K"), "lift": ("Insert", "Delete")})
ok("and it says which has its keys", s["lift"]["where"] == "spare" and s["lift"]["lost"] == "boom", s["lift"])
s = keys.solve(["bed", "raise", "dump"], body="dump")
is_("a tipping body goes first", pairs(s), {"dump": ("R", "F"), "bed": ("Insert", "Delete"), "raise": (None, None)})
is_("a name of my own has no key", (s["raise"]["where"], keys.text(s["raise"])), ("none", "no key"))
s = keys.solve(["aux3", "aux4", "aux5", "aux6", "aux7", "aux8"])
is_("the spare keys in their order", pairs(s), {"aux3": ("Insert", "Delete"), "aux4": ("NumPadEight", "NumPadTwo"), "aux5": ("NumPadSix", "NumPadFour"), "aux6": ("NumPadNine", "NumPadThree"),
                                               "aux7": ("NumPadSeven", "NumPadOne"), "aux8": (None, None)})
is_("printed as on the keyboard", (keys.shown("NumPadEight"), keys.shown("Comma"), keys.shown("PageUp")), ("Num 8", ",", "Page Up"))
ok("steering is no lever", "steer" not in keys.solve(["steer", "boom"]))

# ---------------------------------------------------------------- the excavator
s = keys.solve(["swing", "stick", "boom", "bucket", "blade", "aux1", "aux2", "thumb"], "tracked", "excavator")
is_("excavator table", pairs(s), {"swing": ("A", "D"), "stick": ("W", "S"), "boom": ("K", "I"), "bucket": ("L", "J"), "blade": ("R", "G"), "aux1": ("O", "U"),
                                  "aux2": ("Period", "Comma"), "thumb": ("Insert", "Delete")})
ok("no work mode on an excavator", not any(e["work"] for e in s.values()))
is_("blade on X / B", tuple(s["blade"]["pad"]), ("x", "b"))
is_("a tracked machine without a choice is an excavator", pairs(keys.solve(["boom"], "tracked", ""))["boom"], ("K", "I"))
is_("miniexcavator too", pairs(keys.solve(["swing"], "tracked", "miniexcavator"))["swing"], ("A", "D"))
is_("a tracked loader is not", pairs(keys.solve(["boom"], "tracked", "ctl"))["boom"], ("I", "K"))
is_("a wheeled machine on excavator controls keeps the table", pairs(keys.solve(["boom", "stick"], "wheeled", "excavator")), {"boom": ("I", "K"), "stick": ("Y", "H")})

# ---------------------------------------------------------------- levers of my own
s = keys.solve(["boom", "mast"], levers={"mast": {"keys": ["I", "O"], "pad": ["rb", "lb"], "label": "Light mast"}})
is_("my keys take a key away from the table", pairs(s), {"mast": ("I", "O"), "boom": ("Insert", "Delete")})
is_("and the name on the panel", s["mast"]["label"], "Light mast")
s = keys.solve(["outriggers", "boom"], levers={"outriggers": {"mode": "press"}})
is_("one press, the keys stay the table's", (s["outriggers"]["mode"], pairs(s)["outriggers"], s["boom"]["mode"]), ("press", ("Home", "End"), "hold"))
s = keys.solve(["claw"], levers={"claw": {"pad": "left_x"}})
is_("a controller stick alone works a lever of my own", (s["claw"]["where"], s["claw"]["pad"], s["claw"]["work"]), ("own", "left_x", True))
s = keys.solve(["claw", "grab"], levers={"claw": {"keys": ["Home", "End"]}, "grab": {"keys": ["Home", "Insert"]}})
is_("the same key twice is a clash", (s["claw"]["clash"], s["grab"]["clash"]), ("grab", "claw"))

# ---------------------------------------------------------------- trailers
s = keys.solve(["tip", "boom", "mast"], "trailer", body="tip")
is_("a trailer's bed", (pairs(s)["tip"], s["tip"]["pad"]), (("PageUp", "PageDown"), "view_y"))
is_("the rest of a trailer is on the work panel", (s["boom"]["where"], keys.text(s["mast"])), ("panel", "work panel (;)"))
is_("ramps are moved with Use", keys.text(keys.solve(["ramps"], ramps=["ramps"])["ramps"]), "Use on foot")

# ---------------------------------------------------------------- what a lever may be given
for k in "W A S D Q E T G B X Z N C V M".split() + ["SpaceBar", "PageUp", "PageDown", "F7", "Escape", "Tab"]:
    if not keys.refused(k):
        ok("refused: " + k, False)
ok("the machine's own keys are refused", all(keys.refused(k) for k in "W A S D Q E T G B X Z N C V M SpaceBar PageUp PageDown F1 F12 Escape Tab".split()))
ok("free keys are not", not any(keys.refused(k) for k in "I O U Y H J K L R F P Insert Delete Home End Up Comma NumPadEight".split()))
ok("plain words", "machine" in keys.refused("W"), keys.refused("W"))

# ---------------------------------------------------------------- in a scene: capture, swap, rename
bpy.ops.ddm.template(kind="EXCAVATOR")
sc = bpy.context.scene
q = sc.ddm


def said():
    return keys.for_scene(sc)[1]


ok("capture: two free keys", bpy.ops.ddm.key_capture(name="boom", plus="O", minus="U") == {"FINISHED"})
is_("they work the boom", pairs(said())["boom"], ("O", "U"))


def refuses(**k):
    try:
        return bpy.ops.ddm.key_capture(**k) != {"FINISHED"}
    except RuntimeError:
        return True


before = pairs(said())
ok("capture refuses a driving key", refuses(name="stick", plus="W", minus="S"))
ok("capture refuses the same key twice", refuses(name="stick", plus="P", minus="P"))
ok("capture refuses another lever's chosen key", refuses(name="stick", plus="O", minus="P"))
is_("and nothing changed", pairs(said()), before)
ok("swap plus and minus", bpy.ops.ddm.lever_swap(name="boom") == {"FINISHED"})
is_("swapped", pairs(said())["boom"], ("U", "O"))
ok("back to the game's keys", bpy.ops.ddm.lever_default(name="boom") == {"FINISHED"})
is_("the excavator's again", pairs(said())["boom"], ("K", "I"))

bpy.ops.ddm.action_add(type="sequence")
d = q.actions[0]
d.steps[0].lever = "stick"
bpy.ops.ddm.station_add()
stn = Vehicle(sc).role("STATION")[0]
stn.ddm.station_rows = "stick, boom"
ok("rename to a name of my own", bpy.ops.ddm.lever_rename(name="stick", choice="OWN", own="Dipper Arm") == {"FINISHED"})
v = Vehicle(sc)
is_("every cylinder follows", sorted(keys.ram_lever(a) for a in v.role("RAM_A")).count("dipper_arm"), 1)
is_("the sequence step follows", d.steps[0].lever, "dipper_arm")
is_("the station row follows", stn.ddm.station_rows, "dipper_arm, boom")
ok("no lever is called stick any more", "stick" not in keys.machine_levers(v))
ok("a motor's lever renames too", bpy.ops.ddm.lever_rename(name="swing", choice="aux2") == {"FINISHED"})
is_("on the turret's motor", [keys.motor_lever(h) for h in Vehicle(sc).role("HINGE") if h.ddm.motor], ["aux2"])
pages.rename(sc, "dipper_arm", "stick")
q.actions.clear()
bpy.ops.ddm.station_remove(name=stn.name)
pages.rename(sc, "aux2", "swing")

# what the sheet gets
bpy.ops.ddm.key_capture(name="blade", plus="O", minus="U")
bpy.ops.ddm.lever_entry(name="blade")
pages.entry(q, "blade").mode = "press"
p = build.sheet(sc) if hasattr(build, "sheet") else None
p = p[0] if isinstance(p, tuple) else p
f = os.path.join(boot.OUT, "t_keys.zip")
bpy.ops.ddm.export(filepath=f, check_existing=False)
from dirt_digger_mod_maker import importer                    # noqa: E402
got = importer.read_zip(f)[1][0].get("levers")
is_("the sheet's levers", got, {"blade": {"keys": ["O", "U"], "mode": "press"}})
good, words = boot.official(f)
ok("the kit's checker passes", good, words[-500:])

print("%d failed" % len(bad), bad)
sys.exit(1 if bad else 0)
