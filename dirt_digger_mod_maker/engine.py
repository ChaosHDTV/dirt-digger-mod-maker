# SPDX-License-Identifier: GPL-3.0-or-later
"""Engine, gearbox and brake numbers: how a preset fills the fields, what the fields say, and how an opened mod fills them. The fields live on the scene (props.py)."""
import json
import math

import bpy
from bpy.app.handlers import persistent

from . import rules

MIN_GEARS, MAX_GEARS = 2, 14
HP = 1.341                                                   # horse power in a kilowatt
_quiet = False                                               # while the add-on fills the fields itself, they don't count as edited


def rnd(x, k=3):
    return round(float(x), k)


def num(x):
    """A whole number stays whole (2100, not 2100.0), like the game's own sheets write it."""
    x = float(x)
    r = round(x)
    return int(r) if abs(x - r) < 1e-4 else round(x, 3)


def quiet():
    return _quiet


def scaled(d, torque):
    """Friction and inertia of a preset for another torque."""
    k = torque / d["nm"]
    return d["friction"] * k, d["inertia"] * max(.5, k)


def fill(s, d):
    """Every engine, gearbox and converter field from a preset (power, torque and top speed are set by the caller)."""
    global _quiet
    _quiet = True
    try:
        s.gears.clear()
        for g in d["gears"]:
            s.gears.add().ratio = g
        s.gear_reverse, s.gear_low = d["reverse"], d["low"]
        s.idle_rpm, s.peak_lo, s.peak_hi, s.max_rpm = d["idle"], d["peak"][0], d["peak"][1], d["rpm"]
        s.eng_friction, s.eng_inertia = scaled(d, s.torque)
        s.conv_stall, s.conv_ratio, s.conv_coupling, s.conv_lockup = d["conv"]
        s.drag_area = d["drag"]
        s.final_auto = True
        s.eng_touched = False
        s.engine_ver = 1
    finally:
        _quiet = False


def show_brakes(scene):
    """While the brakes are worked out, their fields show the numbers (and give a start when the switch goes off)."""
    from .model import Vehicle
    s = scene.ddm
    v = Vehicle(scene)
    if v.frame is None or not (s.auto_brake or s.park_auto):
        return
    b = v.brakes()
    if s.auto_brake and (abs(s.brake_front - b[0]) > .5 or abs(s.brake_rear - b[1]) > .5):
        s.brake_front, s.brake_rear = b
    if s.park_auto and abs(s.park_brake - max(b)) > .5:
        s.park_brake = max(b)


def fill_gears(s, d):
    """Only the gears of a preset: ratios, reverse and low range."""
    global _quiet
    _quiet = True
    try:
        s.gears.clear()
        for g in d["gears"]:
            s.gears.add().ratio = g
        s.gear_reverse, s.gear_low = d["reverse"], d["low"]
    finally:
        _quiet = False


def ensure(scene):
    """A vehicle from before the fields existed gets the preset's numbers into them. Never call it while a panel draws."""
    s = scene.ddm
    if s.mod != "VEHICLE" or not s.active:
        return False
    if rules.rolls(s.kind):
        show_brakes(scene)
    if s.kind != "wheeled" or len(s.gears):
        return False
    d = rules.DRIVES.get(s.drive)
    if d:
        fill(s, d)
        return True
    return False


def from_sheet(s, M):
    """Every field from the "machine" part of an opened mod. What the sheet doesn't say comes from the heavy preset."""
    global _quiet
    d = rules.DRIVES["HEAVY"]
    e, c = M.get("engine") if isinstance(M.get("engine"), dict) else {}, M.get("converter") if isinstance(M.get("converter"), dict) else {}
    _quiet = True
    try:
        s.gears.clear()
        for g in M.get("gears") or d["gears"]:
            s.gears.add().ratio = g
        s.gear_reverse, s.gear_low = abs(M.get("reverse") or d["reverse"]), M.get("low_range") or d["low"]      # a sheet may write reverse with a minus: kept when written
        pk = e.get("peak_rpm") or d["peak"]
        s.idle_rpm, s.peak_lo, s.peak_hi, s.max_rpm = e.get("idle_rpm") or d["idle"], pk[0], pk[-1], e.get("max_rpm") or d["rpm"]
        s.eng_friction, s.eng_inertia = e.get("friction_nm", d["friction"]), e.get("inertia", d["inertia"])
        s.conv_stall, s.conv_ratio = c.get("stall_rpm", d["conv"][0]), c.get("stall_ratio", d["conv"][1])
        s.conv_coupling, s.conv_lockup = c.get("coupling_sr", d["conv"][2]), c.get("lockup_kmh", d["conv"][3])
        s.drag_area = M.get("drag_area") or d["drag"]
        s.final_auto = "final_drive" not in M
        s.final_drive = M.get("final_drive") or d["final"]
        s.eng_touched = True
        s.engine_ver = 1
    finally:
        _quiet = False


def final_auto_value(maxr, top_gear, top_kmh, rad):
    """The final drive that lets the top gear reach the top speed at three quarters of the engine's speed."""
    return min(60, max(1, maxr * .75 * math.pi / 30 * rad / (top_kmh / 3.6) / top_gear))


def numbers(s):
    """What the sheet will say, as plain Python numbers; None for an opened mod whose fields were never filled (its old numbers stay)."""
    d = rules.DRIVES.get(s.drive)
    if len(s.gears) >= MIN_GEARS:
        n = dict(gears=[rnd(g.ratio, 4) for g in s.gears], reverse=s.gear_reverse, low=s.gear_low, idle=s.idle_rpm, peak=(s.peak_lo, s.peak_hi), max=s.max_rpm,
                 friction=s.eng_friction, inertia=s.eng_inertia, conv=(s.conv_stall, s.conv_ratio, s.conv_coupling, s.conv_lockup), drag=s.drag_area,
                 final_auto=s.final_auto, final=s.final_drive)
        if d and not s.eng_touched:                          # untouched: friction and inertia follow the torque, as they always did
            n["friction"], n["inertia"] = scaled(d, s.torque)
        return n
    if not d:
        return None
    f, i = scaled(d, s.torque)
    return dict(gears=list(d["gears"]), reverse=d["reverse"], low=d["low"], idle=d["idle"], peak=tuple(d["peak"]), max=d["rpm"], friction=f, inertia=i, conv=tuple(d["conv"]),
                drag=d["drag"], final_auto=True, final=d["final"])


def final_of(n, top_kmh, rad):
    return final_auto_value(n["max"], n["gears"][-1], top_kmh, rad) if n["final_auto"] else n["final"]


def sheet(s, rad):
    """The engine part of the "machine" sheet: {"engine": {...}, "gears": ..., ...} or None."""
    n = numbers(s)
    if n is None:
        return None
    f = final_of(n, s.top_speed, rad)
    return dict(engine={"power_w": rnd(s.power_kw * 1000, 0), "peak_torque_nm": rnd(s.torque, 0), "peak_rpm": [num(n["peak"][0]), num(n["peak"][1])], "max_rpm": num(n["max"]), "idle_rpm": num(n["idle"]),
                        "friction_nm": rnd(n["friction"], 0), "inertia": rnd(n["inertia"], 2)},
                gears=[rnd(g, 4) for g in n["gears"]], reverse=rnd(n["reverse"], 4), final_drive=rnd(min(60, max(1, f)), 2) if n["final_auto"] else rnd(f, 3), low_range=rnd(n["low"], 4),
                converter=dict(zip(("stall_rpm", "stall_ratio", "coupling_sr", "lockup_kmh"), (num(n["conv"][0]), rnd(n["conv"][1], 3), rnd(n["conv"][2], 3), num(n["conv"][3])))), drag_area=rnd(n["drag"], 3))


def park_value(s, bf, br):
    return rnd(max(bf, br), 0) if s.park_auto else rnd(s.park_brake, 0)


def hp(kw):
    return kw * HP


def power_rpm(s):
    """The speed at which the peak torque times the speed gives the power: below it the engine can't give all its power."""
    return s.power_kw * 1000 / max(1.0, s.torque) * 30 / math.pi


# ---------------------------------------------------------------- files from before this step existed
def migrate(scene):
    """Brakes typed in by hand stay typed in, and the fields get the preset's numbers. Once per vehicle."""
    s = scene.ddm
    if s.engine_ver or s.mod != "VEHICLE" or not s.active:
        return
    if not s.auto_ride:                                      # before, the brakes were typed in whenever the springs were
        s.auto_brake = False
        try:
            k = ((json.loads(s.source or "{}").get("machine") or {}).get("park_brake_nm"))
        except ValueError:
            k = None
        if isinstance(k, (int, float)):
            s.park_auto, s.park_brake = False, k
    if not ensure(scene):
        s.engine_ver = 1


@persistent
def _load_post(*a):
    for sc in bpy.data.scenes:
        if hasattr(sc, "ddm"):
            migrate(sc)


def register():
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)


def unregister():
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
