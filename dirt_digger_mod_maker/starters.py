# SPDX-License-Identifier: GPL-3.0-or-later
"""Finished starting machines of the newer kinds: excavator, compact track loader, digging bucket, semi tractor and two semi trailers.
Drawn like the trucks in templates.py: front along +X, left +Y, ground z = 0. The bucket fits the machine it says, the semi trailers fit the semi tractor."""
import json
import math

import bpy
from mathutils import Matrix, Vector

from . import rig, rules, templates
from .model import Vehicle, extra
from .shapes import Builder

KINDS = {"EXCAVATOR": "tracked", "CTL": "tracked", "DUMPER": "tracked", "BUCKET": "attachment", "SEMI": "wheeled", "FLATSEMI": "trailer", "TIPSEMI": "trailer"}
FIFTH_Z = 1.25                                               # the height of a fifth wheel and of a kingpin
LEGS = .17                                                   # the landing legs hold the plate this much higher than drawn


def part(scene, b, name, mass, parent, origin=(0, 0, 0)):
    """A drawn mesh that is a moving part of its own."""
    o = b.object(scene, origin, parent)
    o.name = name
    o.ddm.role, o.ddm.mass = "MOVING", mass
    return o


def cylinder(scene, name, a, b, base, moves, lever, plus, seconds, thick, bore=0.0):
    """A cylinder whose plus key turns the part towards `plus` degrees (the sign is what counts).
    bore: a digging cylinder's own thickness. 0: worked out from what it has to lift, which says nothing about digging force."""
    A = rig.ram(scene, name, a, b, base, moves, "boom", seconds, thick)
    if lever in ("tip", "boom", "bucket", "steer", "aux1", "aux2"):
        A.ddm.lever = lever
    else:
        A.ddm.lever_own = lever
    bpy.context.view_layer.update()
    r = Vehicle(scene).ram(A)
    A.ddm.flip = r.length(math.copysign(8, plus)) < r.rest   # plus is the cylinder pushing out, unless it has to be turned round
    if bore:
        A.ddm.auto_size, A.ddm.bore, A.ddm.rod = False, bore, round(bore * .72, 3)
    return A


def lamp(scene, frame, name, at, kind, back=False):
    o = rig.handle(scene, "LAMP", name, at, frame, Matrix.Rotation(math.pi, 4, "Z") if back else None)
    o.ddm.lamp = kind
    return o


def seat(scene, part_, at, exit_at, frame):
    at = Vector(at)
    rig.handle(scene, "SEAT", "SEAT", at, part_)
    rig.handle(scene, "CAM", "CAM_Cab", at + Vector((.08, 0, .72)), part_)
    rig.handle(scene, "EXIT", "EXIT_L", exit_at, frame, Matrix.Rotation(math.pi / 2, 4, "Z"))


# ---------------------------------------------------------------- tracks
def tracks(scene, c, numbers, rubber=False):
    """The four places, the numbers of the undercarriage and the drive, and a track that runs round."""
    from . import belt
    s, f = scene.ddm, Vehicle(scene).frame
    for k, x in numbers.items():
        setattr(s, k, x)
    s.trk_at = (s.trk_yc, s.trk_xe)
    for end, x in (("Front", s.trk_xe), ("Rear", -s.trk_xe)):
        for q, y in (("L", s.trk_yc), ("R", -s.trk_yc)):
            rig.handle(scene, "TRACK", "TRACK_%s%s" % (end, q), (x, y, s.trk_re), f).ddm.track_end = end.lower()
    belt.make(scene, c, rubber)


# ---------------------------------------------------------------- the excavator
def excavator(scene, c):
    s = scene.ddm
    b = Builder("Undercarriage", *c)
    b.box(-.95, .95, -.72, .72, .34, .62, "Dark grey", .05)
    b.cyl((0, 0, .60), (0, 0, .76), .66, "Dark steel", 40, bevel=.015)
    for x in (-.6, .6):
        b.box(x - .18, x + .18, -.90, .90, .34, .56, "Dark grey", .03)
    for s_ in (-1, 1):                                       # ears the blade turns in
        b.box(.85, 1.02, s_ * .5 - .05, s_ * .5 + .05, .34, .56, "Dark steel")
    b.box(.78, .95, -.08, .08, .60, .82, "Dark steel")
    frame = b.object(scene)
    frame.name = "Undercarriage"
    frame.ddm.role, frame.ddm.mass = "FRAME", 3200

    # the turret: deck, engine cover with the counterweight, tank and cab
    T = Builder("Turret", *c)
    T.box(-1.25, 1.10, -1.10, 1.10, .76, .96, "Dark grey", .03)
    rings = [[(x, -w, z0), (x, w, z0), (x, w, z1), (x, -w, z1)] for x, w, z0, z1 in ((-1.70, .80, .84, 1.45), (-1.58, 1.02, .80, 1.62), (-1.30, 1.12, .78, 1.68), (-.62, 1.12, .96, 1.68))]
    T.loft(rings, "Paint")
    T.box(-1.3, -.66, -1.0, 1.0, 1.68, 1.72, "Dark grey", .01)
    for k in range(7):
        T.box(-1.2 + k * .08, -1.15 + k * .08, -.5, .5, 1.72, 1.735, "Black", 0)
    T.box(-.62, .85, -1.10, -.42, .96, 1.42, "Paint", .06)
    T.cyl((-.35, -.75, 1.42), (-.35, -.75, 1.48), .08, "Black", 16)
    T.cyl((-1.0, -.7, 1.68), (-1.0, -.7, 2.15), .06, "Dark steel", 14)
    for y in (-.33, .13):                                    # boom foot
        T.prism([(.45, .96), (1.05, .96), (.86, 1.40), (.66, 1.40)], y - .045, y + .045, "Dark steel", .01)
    cx0, cx1, cy0, cy1, z0, z1 = -.45, 1.05, .28, 1.08, .96, 2.55
    T.box(cx0, cx1, cy0, cy1, z0, 1.02, "Dark grey")
    for x in (cx0, cx1 - .07):
        for y in (cy0, cy1 - .07):
            T.box(x, x + .07, y, y + .07, 1.02, z1, "Paint", .01)
    T.box(cx0, cx0 + .05, cy0, cy1, 1.02, 1.75, "Paint", .01)
    T.box(cx0, cx1, cy1 - .05, cy1, 1.02, 1.45, "Paint", .01)
    T.box(cx1 - .05, cx1, cy0, cy1, 1.02, 1.30, "Paint", .01)
    for y in (cy0, cy1 - .05):
        T.box(cx0, cx1, y, y + .05, z1 - .10, z1, "Paint", .01)
    T.box(cx0 - .05, cx1 + .06, cy0 - .03, cy1 + .03, z1, z1 + .09, "Paint", .03)
    T.box(.62, .84, .42, .58, 1.02, 1.55, "Dark grey", .03)                                                                    # consoles
    T.box(-.02, .42, .46, .90, 1.28, 1.42, "Seat", .05)
    T.prism([(-.06, 1.40), (.06, 1.40), (-.04, 1.98), (-.14, 1.98)], .47, .89, "Seat", .04)
    T.box(.02, .36, .55, .81, 1.02, 1.28, "Dark grey", .02)
    for y in (.45, .91):
        T.tube([(.5, y, 1.3), (.55, y, 1.62)], .014, "Black", 8)
    for k in range(3):
        T.box(-.2 + k * .34, -.02 + k * .34, 1.10, 1.16, .80, .84, "Steel", .004)
    turret = part(scene, T, "Turret", 2900, frame, (0, 0, .76))
    rig.hinge(scene, turret, Vector((0, 0, .76)), -180, 180, "z", "PIN_Swing")
    h = Vehicle(scene).hinge(turret).ddm
    h.all_round, h.motor, h.motor_lever, h.motor_speed, h.motor_nm, h.motor_flow = True, True, "swing", 40, 18000, .0006

    # boom, stick and the coupler's head
    P0, P1, P2, P3 = Vector((.76, -.10, 1.30)), Vector((1.95, -.10, 2.80)), Vector((3.45, -.10, 2.30)), Vector((3.95, -.10, 1.00))
    B = Builder("Boom", *c)
    B.prism([(P0.x - .14, P0.z - .02), (P0.x + .06, P0.z - .14), (P1.x + .10, P1.z - .28), (P2.x + .04, P2.z - .12), (P2.x + .02, P2.z + .12), (P1.x, P1.z + .12), (P1.x - .28, P1.z - .02)], -.22, .02, "Paint", .02)
    B.cyl((P0.x, -.30, P0.z), (P0.x, .10, P0.z), .07, "Dark steel", 20)
    B.cyl((P2.x, -.28, P2.z), (P2.x, .08, P2.z), .06, "Dark steel", 20)
    B.prism([(1.95, 2.86), (2.30, 2.76), (2.28, 3.00), (2.12, 3.02)], -.17, -.03, "Dark steel", .01)
    boom = part(scene, B, "Boom", 620, turret, tuple(P0))
    rig.hinge(scene, boom, P0, -38, 16, "y", "PIN_Boom")
    S = Builder("Stick", *c)
    S.prism([(3.22, 2.62), (3.40, 2.72), (3.62, 2.34), (4.06, 1.04), (3.88, .94), (3.36, 2.20)], -.19, -.01, "Paint", .02)
    S.cyl((P3.x, -.27, P3.z), (P3.x, .07, P3.z), .055, "Dark steel", 20)
    S.prism([(3.34, 1.70), (3.44, 1.64), (3.66, 1.76), (3.58, 1.92), (3.38, 1.78)], -.16, -.04, "Dark steel", .008)
    stick = part(scene, S, "Stick", 340, boom, tuple(P2))
    rig.hinge(scene, stick, P2, -28, 40, "y", "PIN_Stick")
    H = Builder("Bucket link", *c)
    H.prism([(3.84, .86), (4.10, .86), (4.12, 1.14), (4.02, 1.36), (3.90, 1.34), (3.84, 1.08)], -.26, .06, "Dark steel", .02)
    H.box(4.08, 4.14, -.36, .16, .72, 1.28, "Dark grey", .015)
    H.prism([(3.98, 1.16), (4.12, 1.14), (4.14, 1.30), (4.06, 1.34), (3.98, 1.28)], -.15, -.05, "Dark steel", .008)
    head = part(scene, H, "Bucket link", 150, stick, tuple(P3))
    rig.hinge(scene, head, P3, -40, 50, "y", "PIN_Coupler")
    cylinder(scene, "Boom", (1.30, -.10, 1.08), (2.02, -.10, 2.42), turret, boom, "boom", -1, 5, .075, .11)
    cylinder(scene, "Stick", (2.16, -.10, 2.94), (3.30, -.10, 2.64), boom, stick, "stick", 1, 5, .065, .10)
    cylinder(scene, "Bucket", (3.40, -.10, 1.71), (4.10, -.10, 1.28), stick, head, "bucket", 1, 4, .055, .09)
    for y, n in ((.0, "PinTop"), (.0, "PinBottom")):
        rig.handle(scene, "COUPLER", "COUPLER_" + n, (4.16, y - .10, 1.15 if n == "PinTop" else .85), head)

    # the dozer blade
    D = Builder("Blade", *c)
    for s_ in (-1, 1):
        D.prism([(.90, .38), (1.86, .10), (1.90, .30), (.96, .54)], s_ * .5 - .13 if s_ > 0 else s_ * .5 + .05, s_ * .5 - .05 if s_ > 0 else s_ * .5 + .13, "Dark steel", .01)
    D.box(1.82, 1.90, -.6, .6, .18, .36, "Dark steel")
    D.prism([(1.92, .04), (2.02, .06), (1.98, .24), (2.04, .50), (1.96, .52), (1.88, .26)], -1.24, 1.24, "Paint", .012)
    D.box(1.99, 2.05, -1.24, 1.24, .03, .08, "Steel", .006)
    blade = part(scene, D, "Blade", 340, frame, (.94, 0, .45))
    rig.hinge(scene, blade, Vector((.94, 0, .45)), -16, 8, "y", "PIN_Blade")
    cylinder(scene, "Blade", (.88, 0, .80), (1.72, 0, .40), frame, blade, "blade", -1, 3, .06, .08)

    seat(scene, turret, (.20, .68, 1.46), (.3, 2.3, .3), frame)
    for y, q in ((1.0, "L"), (.36, "R")):
        lamp(scene, turret, "LAMP_Head" + q, (1.12, y, 2.60), "head")
    lamp(scene, turret, "LAMP_Work", (1.14, -.90, 1.36), "work")
    for y, q in ((.55, "L"), (-.55, "R")):
        lamp(scene, turret, "LAMP_Tail" + q, (-1.72, y, 1.20), "tail", True)
    tracks(scene, c, dict(trk_width=.45, trk_yc=1.0, trk_xe=1.3, trk_re=.3, trk_belt=.07, trk_roller_r=.1, trk_rollers="-0.8, -0.27, 0.27, 0.8", trk_pitch=.135, trk_belly_l=2.0, trk_belly_w=1.1,
                       trk_belly_c=.34, trk_power=54000, trk_rpm=2200, trk_idle=1000, trk_kmh_low=2.8, trk_kmh_high=4.6, trk_pull_kn=62, trk_travel_kw=34))
    s.controls, s.shelf, s.fuel_tank, s.price = "excavator", "excavator", 120, 96000
    return frame


# ---------------------------------------------------------------- the compact track loader
def track_loader(scene, c):
    s = scene.ddm
    b = Builder("Loader frame", *c)
    b.box(-.90, .88, -.50, .50, .26, .62, "Dark grey", .04)
    b.box(-1.22, -.40, -.70, .70, .56, 1.34, "Paint", .08)                                                                      # engine
    for k in range(6):
        b.box(-1.235, -1.22, -.45, .45, .74 + k * .08, .78 + k * .08, "Black", 0)
    for s_ in (-1, 1):
        a, e = sorted((s_ * .50, s_ * .62))
        b.prism([(-1.20, 1.30), (-.66, 1.30), (-.80, 2.12), (-1.10, 2.12)], a, e, "Paint", .02)                                 # arm towers
        a, e = sorted((s_ * .46, s_ * .51))
        b.box(-.40, .86, a, e, .62, 1.10, "Paint", .02)
        for x0, x1 in ((-.42, -.35), (.62, .69)):
            a, e = sorted((s_ * .40, s_ * .47))
            b.box(x0, x1, a, e, 1.08, 2.20, "Black", .01)
        a, e = sorted((s_ * .40, s_ * .47))
        b.box(-.42, .69, a, e, 1.50, 1.56, "Black", .006)
    b.box(-.46, .74, -.50, .50, 2.20, 2.28, "Paint", .03)
    b.box(-.42, .69, -.47, .47, .62, .68, "Dark grey")
    b.box(-.14, .28, -.24, .24, .90, 1.02, "Seat", .05)
    b.prism([(-.20, 1.00), (-.08, 1.00), (-.16, 1.58), (-.27, 1.58)], -.23, .23, "Seat", .04)
    b.box(-.10, .24, -.14, .14, .68, .90, "Dark grey", .02)
    for y in (-.3, .3):
        b.tube([(.42, y, .68), (.36, y, 1.28)], .016, "Black", 8)
    b.box(.80, .90, -.46, .46, .56, .70, "Dark grey", .02)
    frame = b.object(scene)
    frame.name = "Loader frame"
    frame.ddm.role, frame.ddm.mass = "FRAME", 3300

    pin = Vector((-.95, 0, 2.04))
    A = Builder("Arms", *c)
    for s_ in (-1, 1):
        a, e = sorted((s_ * .64, s_ * .74))
        A.prism([(-1.06, 1.98), (-.98, 2.16), (-.15, 2.18), (.90, 1.30), (1.30, .56), (1.14, .46), (.74, 1.08), (-.22, 1.94)], a, e, "Paint", .02)
        A.cyl((pin.x, s_ * .60, pin.z), (pin.x, s_ * .76, pin.z), .06, "Dark steel", 18)
    A.cyl((1.02, -.66, .92), (1.02, .66, .92), .07, "Dark steel", 18)
    arms = part(scene, A, "Arms", 430, frame, tuple(pin))
    rig.hinge(scene, arms, pin, -55, 0, "y", "PIN_Arm")
    tilt = Vector((1.24, 0, .50))
    Q = Builder("Plate", *c)
    Q.box(1.29, 1.36, -.62, .62, .24, .76, "Dark grey", .015)
    Q.box(1.27, 1.38, -.62, .62, .72, .78, "Dark steel", .01)
    for s_ in (-1, 1):
        a, e = sorted((s_ * .46, s_ * .56))
        Q.prism([(1.20, .44), (1.30, .44), (1.30, .84), (1.20, .84)], a, e, "Dark steel", .01)
    plate = part(scene, Q, "Plate", 110, arms, tuple(tilt))
    rig.hinge(scene, plate, tilt, -30, 40, "y", "PIN_Plate")
    for s_, q in ((1, "L"), (-1, "R")):
        cylinder(scene, "Lift" + q, (-.82, s_ * .57, 1.34), (-.20, s_ * .57, 2.02), frame, arms, "boom", -1, 4, .05, .07)
        cylinder(scene, "Tilt" + q, (.62, s_ * .51, 1.30), (1.24, s_ * .51, .80), arms, plate, "bucket", 1, 2.5, .045, .06)
    rig.handle(scene, "COUPLER", "COUPLER_Plate", (1.38, 0, .34), plate)
    seat(scene, frame, (-.02, 0, 1.06), (.2, 1.7, .3), frame)
    for y, q in ((.34, "L"), (-.34, "R")):
        lamp(scene, frame, "LAMP_Head" + q, (.77, y, 2.24), "head")
        lamp(scene, frame, "LAMP_Tail" + q, (-1.25, y * 1.7, 1.18), "tail", True)
    tracks(scene, c, dict(trk_width=.38, trk_yc=.72, trk_xe=.78, trk_re=.28, trk_belt=.075, trk_roller_r=.1, trk_rollers="-0.56, -0.28, 0, 0.28, 0.56", trk_pitch=.0857, trk_belly_l=1.8,
                       trk_belly_w=.9, trk_belly_c=.26, trk_power=55000, trk_rpm=2500, trk_idle=1100, trk_kmh_low=8.6, trk_kmh_high=12.4, trk_pull_kn=36, trk_travel_kw=38), True)
    s.controls, s.shelf, s.fuel_tank, s.price = "ctl", "ctl", 95, 72000
    return frame


# ---------------------------------------------------------------- the tracked dumper
def dumper(scene, c):
    """Cab, engine and tipping bed stand on an upper body that turns all the way round."""
    s = scene.ddm
    b = Builder("Undercarriage", *c)
    b.box(-1.15, 1.15, -.60, .60, .44, .82, "Dark grey", .05)
    b.cyl((0, 0, .80), (0, 0, .94), .62, "Dark steel", 40, bevel=.015)
    for x in (-.75, .75):
        b.box(x - .20, x + .20, -.92, .92, .42, .68, "Dark grey", .03)
    frame = b.object(scene)
    frame.name = "Undercarriage"
    frame.ddm.role, frame.ddm.mass = "FRAME", 4600

    x0, x1, floor, pin = -2.15, .62, 1.62, Vector((-1.73, 0, 1.39))
    T = Builder("Upper body", *c)
    T.cyl((0, 0, .94), (0, 0, 1.02), .66, "Dark steel", 40)
    T.box(-.70, .74, -.72, .72, 1.00, 1.06, "Dark grey", .01)
    for s_ in (-1, 1):                                       # two beams that carry it all, with the ears the bed turns in
        a, e = sorted((s_ * .54, s_ * .68))
        T.box(-1.92, 2.10, a, e, 1.04, 1.26, "Dark grey", .02)
        a, e = sorted((s_ * .55, s_ * .67))
        T.prism([(-1.94, 1.20), (-1.50, 1.20), (-1.64, 1.47), (-1.82, 1.47)], a, e, "Dark steel", .008)
        for x in (-.95, .35):                                # rubber blocks the bed lies on
            T.box(x - .08, x + .08, a, e, 1.25, 1.34, "Rubber", .01)
    T.cyl((pin.x, -.70, pin.z), (pin.x, .70, pin.z), .040, "Steel", 16)
    for x in (-1.80, -1.05, .30):
        T.box(x - .06, x + .06, -.60, .60, 1.06, 1.20, "Dark grey", .01)
    T.box(.68, 2.20, -1.14, 1.14, 1.06, 1.30, "Dark grey", .03)                                                                # platform in front
    T.box(2.12, 2.24, -1.16, 1.16, 1.00, 1.36, "Dark steel", .03)
    T.box(.74, 2.10, -1.10, -.06, 1.30, 2.06, "Paint", .08)                                                                    # engine beside the cab
    for k in range(7):
        T.box(2.095, 2.115, -.98, -.18, 1.40 + k * .08, 1.44 + k * .08, "Black", 0)
        T.box(.90 + k * .14, .96 + k * .14, -1.115, -1.095, 1.55, 1.92, "Black", 0)
    T.cyl((.95, -.84, 2.02), (.95, -.84, 2.46), .055, "Dark steel", 16)
    T.cyl((.95, -.84, 2.14), (.95, -.84, 2.36), .080, "Dark steel", 16, bevel=.01)
    T.box(.80, 1.30, -.60, -.30, 2.05, 2.09, "Dark grey", .01)
    cx0, cx1, cy0, cy1, z0, z1 = .78, 2.12, .02, 1.12, 1.30, 2.86                                                                # the cab
    T.box(cx0, cx1, cy0, cy1, z0, z0 + .06, "Dark grey")
    for x in (cx0, cx1 - .07):
        for y in (cy0, cy1 - .07):
            T.box(x, x + .07, y, y + .07, z0 + .06, z1, "Paint", .01)
    T.box(cx0, cx0 + .05, cy0, cy1, z0 + .06, z0 + .62, "Paint", .01)
    T.box(cx1 - .05, cx1, cy0, cy1, z0 + .06, z0 + .42, "Paint", .01)
    for y in (cy0, cy1 - .05):
        T.box(cx0, cx1, y, y + .05, z0 + .06, z0 + .46, "Paint", .01)
        T.box(cx0, cx1, y, y + .05, z1 - .10, z1, "Paint", .01)
    for x in (cx0, cx1 - .05):
        T.box(x, x + .05, cy0, cy1, z1 - .10, z1, "Paint", .01)
    T.box(cx0 - .05, cx1 + .08, cy0 - .03, cy1 + .03, z1, z1 + .09, "Paint", .03)
    T.box(1.02, 1.44, .36, .80, 1.68, 1.80, "Seat", .05)
    T.prism([(.96, 1.78), (1.08, 1.78), (.98, 2.38), (.88, 2.38)], .37, .79, "Seat", .04)
    T.box(1.08, 1.40, .46, .70, 1.36, 1.68, "Dark grey", .02)
    T.box(1.86, 2.04, .16, 1.00, 1.36, 1.98, "Dark grey", .04)                                                                 # dashboard
    for y in (.40, .76):
        T.tube([(1.62, y, 1.36), (1.58, y, 1.94)], .014, "Black", 8)
        T.ball((1.58, y, 1.96), .026, "Black")
    for k in range(3):
        T.box(1.00 + k * .34, 1.18 + k * .34, 1.13, 1.18, 1.10, 1.14, "Steel", .004)
    turret = part(scene, T, "Upper body", 3500, frame, (0, 0, .94))
    rig.hinge(scene, turret, Vector((0, 0, .94)), -180, 180, "z", "PIN_Swing")
    h = Vehicle(scene).hinge(turret).ddm
    h.all_round, h.motor, h.motor_lever, h.motor_speed, h.motor_nm, h.motor_flow = True, True, "swing", 36, 30000, .0008

    for k, (xa, xb, ya, yb, za, zb) in enumerate(((-1.94, .66, -.68, .68, 1.00, 1.32), (.68, 2.24, -1.16, 1.16, 1.00, 1.36), (.74, 2.12, -1.10, -.06, 1.36, 2.08), (cx0, cx1, cy0, cy1, 1.36, z1 + .09))):
        q = Builder("Block", *c)                             # solid blocks that leave the room for the bed free
        q.box(xa, xb, ya, yb, za, zb, "Dark grey", 0)
        q = q.object(scene, (0, 0, 0), turret)
        q.name = "Block upper body %d" % (k + 1)
        rig.shape_of(scene, q)
    templates.tipper_bed(scene, c, turret, x0, x1, floor, .62, pin)
    bpy.context.view_layer.update()
    seat(scene, turret, (1.22, .58, 1.80), (.4, 2.3, .3), frame)
    for y, q in ((.98, "L"), (-.98, "R")):
        lamp(scene, turret, "LAMP_Head" + q, (2.25, y, 1.20), "head")
        lamp(scene, turret, "LAMP_Tail" + q, (-1.96, y * .62, 1.14), "tail", True)
    for y, q in ((1.02, "L"), (.12, "R")):
        lamp(scene, turret, "LAMP_Work" + q, (cx1 + .09, y, z1 + .04), "work")
    tracks(scene, c, dict(trk_width=.50, trk_yc=.95, trk_xe=1.42, trk_re=.40, trk_belt=.085, trk_roller_r=.11, trk_rollers="-0.9, -0.45, 0, 0.45, 0.9", trk_pitch=.15, trk_belly_l=2.3, trk_belly_w=1.1,
                          trk_belly_c=.42, trk_power=65000, trk_rpm=2200, trk_idle=900, trk_kmh_low=5, trk_kmh_high=10, trk_pull_kn=95, trk_travel_kw=60))
    for name, text, keys, pad in (("tip", "Tip the bed", ("I", "K"), "right_y"), ("swing", "Turn the upper body", None, None)):
        d = s.levers.add()
        d.name, d.label = name, text
        if keys:
            d.plus, d.minus, d.pad = *keys, pad
    s.controls, s.shelf, s.fuel_tank, s.price, s.payload = "excavator", "adt", 180, 88000, 6000
    return frame


# ---------------------------------------------------------------- the digging bucket
def bucket(scene, c, small):
    """small: for the excavator (two pins, with teeth), else for the track loader (quick plate, smooth edge)."""
    s = scene.ddm
    w, z = (.80, .30) if small else (1.70, .28)
    h = w / 2
    b = Builder("Bucket", *c)
    b.box(.05, .11, -h, h, z - .24, z + .36, "Paint", .008)                                                                     # back
    b.prism([(.05, z - .28), (.80, z - .28), (.86, z - .25), (.80, z - .22), (.05, z - .22)], -h, h, "Paint", .006)               # floor
    b.box(.07, .34, -h, h, z + .33, z + .38, "Paint", .008)                                                                     # top lip
    for y0, y1 in ((-h - .03, -h), (h, h + .03)):
        b.prism([(.05, z - .28), (.82, z - .28), (.82, z - .22), (.46, z + .18), (.34, z + .38), (.05, z + .38)], y0, y1, "Paint", .006)
    b.box(.78, .87, -h - .03, h + .03, z - .28, z - .245, "Dark steel", .004)
    teeth = 4 if small else 0
    for k in range(teeth):
        y = -h + .08 + k * (w - .16) / (teeth - 1)
        b.prism([(.84, z - .285), (.98, z - .265), (.98, z - .255), (.84, z - .225)], y - .03, y + .03, "Dark steel", .003)
    b.box(-.01, .05, -min(.28, h - .05), min(.28, h - .05), z - .18, z + .24, "Dark grey", .01)                                   # where the machine takes it
    for y in (-.2, .2):
        b.box(.11, .13, y - .02, y + .02, z - .1, z + .3, "Dark grey", .004)
    frame = b.object(scene)
    frame.name = "Bucket"
    frame.ddm.role, frame.ddm.mass = "FRAME", 170 if small else 260
    if small:
        rig.handle(scene, "COUPLER", "COUPLER_PinTop", (-.01, 0, z + .15), frame)
        rig.handle(scene, "COUPLER", "COUPLER_PinBottom", (-.01, 0, z - .15), frame)
    else:
        rig.handle(scene, "COUPLER", "COUPLER_Plate", (-.01, 0, z - .06), frame)
    bpy.context.view_layer.update()
    from . import pages
    s.tool_kind, s.tool_heap, s.tool_mass, s.tool_teeth = "bucket", .4, frame.ddm.mass, teeth
    s.fits, s.fits_version = rules.make_id(templates.NAMES["EXCAVATOR" if small else "CTL"]), 1
    pages.measure_tool(scene)
    s.shelf, s.price = "attachment", 2400 if small else 3600
    return frame


# ---------------------------------------------------------------- the semi tractor
def semi(scene, c):
    r, w, tw, hy, ty = .52, .29, .60, 1.03, .93
    rail0, rail1 = .76, 1.02
    xf, rears, fifth, tail = 1.95, [-1.25, -2.60], -1.92, -3.35
    b = Builder("Chassis", *c)
    for s_ in (-1, 1):
        a, e = sorted((s_ * .385, s_ * .397))
        b.box(tail, xf + 1.05, a, e, rail0, rail1, "Dark grey", 0)
        a, e = sorted((s_ * .385, s_ * .465))
        for z in (rail0, rail1 - .012):
            b.box(tail, xf + 1.05, a, e, z, z + .012, "Dark grey", 0)
    for x in (tail + .06, -1.9, -.55, .55, xf + .95):
        b.box(x - .05, x + .05, -.39, .39, rail0 + .02, rail1 - .05, "Dark grey")
    for x in rears:
        templates.axle(b, x, r, ty - .12, .065)
        for s_ in (-1, 1):
            templates.leaf(b, x, r, s_ * .43, rail0 + .02, .46)
    b.box(xf - .05, xf + .05, -hy + .16, hy - .16, r - .13, r - .03, "Dark steel", .015)
    for s_ in (-1, 1):
        templates.leaf(b, xf, r - .06, s_ * .43, rail0 + .02, .55)
    b.cyl((rears[0] + .3, 0, r + .03), (xf - .75, 0, .74), .045, "Dark steel", 14)
    b.box(xf - .95, xf + .65, -.30, .30, .50, 1.02, "Dark steel", .05)
    for s_ in (-1, 1):                                       # the two tanks
        b.cyl((-.45, s_ * .86, .74), (1.05, s_ * .86, .74), .27, "Chrome", 28, bevel=.03)
        for x in (-.15, .75):
            b.cyl((x - .03, s_ * .86, .74), (x + .03, s_ * .86, .74), .276, "Dark grey", 28)
            b.box(x - .03, x + .03, min(s_ * .46, s_ * .86), max(s_ * .46, s_ * .86), .98, 1.02, "Dark grey")
    for x in rears:                                          # mudguards
        for s_ in (-1, 1):
            a, e = sorted((s_ * .60, s_ * 1.24))
            b.arch(x, r, r + .12, 35, 145, a, e, .012, "Black")
    for s_ in (-1, 1):
        a, e = sorted((s_ * .62, s_ * 1.22))
        b.box(rears[-1] - r - .14, rears[-1] - r - .125, a, e, .28, .95, "Rubber", 0)
    b.box(tail - .07, tail, -.46, .46, rail0 - .02, rail1, "Dark grey")
    lamps = templates.lamps_back(scene, b, None, tail - .10, .80)
    b.cyl((.95, -1.02, 1.0), (.95, -1.02, 3.05), .07, "Steel", 18)                                                              # exhaust stack
    b.cyl((.95, -1.02, 1.25), (.95, -1.02, 2.2), .11, "Dark steel", 18, bevel=.02)
    b.box(.88, 1.02, -1.02, -.46, 1.02, 1.08, "Dark grey", .006)
    # the fifth wheel: a plate with its jaws open to the back, on two feet
    z = FIFTH_Z
    for s_ in (-1, 1):
        a, e = sorted((s_ * .40, s_ * .47))
        b.box(fifth - .50, fifth + .45, a, e, rail1, rail1 + .07, "Dark grey", .006)
        a, e = sorted((s_ * .34, s_ * .46))
        b.prism([(fifth - .18, rail1 + .06), (fifth + .18, rail1 + .06), (fifth + .09, z - .06), (fifth - .09, z - .06)], a, e, "Dark steel", .01)
        a, e = sorted((s_ * .07, s_ * .45))
        b.box(fifth - .38, fifth + .02, a, e, z - .07, z, "Dark steel", .012)
        b.prism([(fifth - .62, z - .14), (fifth - .38, z - .07), (fifth - .38, z), (fifth - .62, z - .10)], a, e, "Dark steel", .006)
    b.box(fifth, fifth + .46, -.45, .45, z - .07, z, "Dark steel", .02)
    frame = b.object(scene)
    frame.name = "Chassis"
    frame.ddm.role, frame.ddm.mass = "FRAME", 5200
    templates.cab(scene, c, frame, xf)
    front = templates.wheel_mesh(scene, "Wheel_front", c, r, w, .29)
    twin = templates.wheel_mesh(scene, "Wheel_twin", c, r, tw, .29, True)
    for s_, q in ((1, "L"), (-1, "R")):
        templates.put_wheel(scene, frame, "Wheel1" + q, front, (xf, s_ * hy, r), r, w, True, "4WD")
    for n, x in enumerate(rears):
        for s_, q in ((1, "L"), (-1, "R")):
            o = templates.put_wheel(scene, frame, "Wheel%d%s" % (n + 2, q), twin, (x, s_ * ty, r), r, tw, False, "YES")
            o.ddm.duals = True
    for s_, at, rev in lamps:
        q = "L" if s_ > 0 else "R"
        lamp(scene, frame, "LAMP_Tail" + q, at, "tail", True)
        lamp(scene, frame, "LAMP_Reverse" + q, rev, "reverse", True)
    rig.handle(scene, "FIFTH", "FIFTH_Plate", (fifth, 0, z), frame)
    s = scene.ddm
    s.controls, s.shelf, s.drive = "semi", "semi", "HEAVY"
    s.power_kw, s.torque, s.payload, s.price = 370, 2500, 11000, 148000
    return frame


# ---------------------------------------------------------------- semi trailers
def semi_trailer(scene, c, tipper, axles, length, height):
    r, tw, ty = .50, .56, .93
    L = min(12.5, length + 3.4)
    x0, x1 = -L / 2, L / 2
    king = x1 - .90
    axles = max(1, min(3, axles))
    xs = [x0 + 1.15 + 1.32 * k for k in range(axles)][::-1]
    low, neck, top = 1.04, FIFTH_Z + .05, 1.40
    step = king - 1.85                                       # behind this the frame is deep, in front of it the tractor turns underneath
    b = Builder("Trailer frame", *c)
    for s_ in (-1, 1):
        a, e = sorted((s_ * .39, s_ * .47))
        b.box(x0 + .10, step - .30, a, e, low, top, "Paint", .008)
        b.loft([[(step - .30, a, low), (step - .30, e, low), (step - .30, e, top), (step - .30, a, top)], [(step, a, neck), (step, e, neck), (step, e, top), (step, a, top)]], "Paint")
        b.box(step, x1 - .02, a, e, neck, top, "Paint", .008)
    n = max(4, int(L / 1.3))
    for k in range(n + 1):
        x = x0 + .15 + k * (L - .22) / n
        b.box(x - .05, x + .05, -.40, .40, (low if x < step - .2 else neck) + .02, top - .04, "Dark grey")
    b.box(king - .65, x1 - .04, -.95, .95, FIFTH_Z, neck + .02, "Dark grey", .006)                                               # coupler plate and pin
    b.cyl((king, 0, FIFTH_Z - .09), (king, 0, FIFTH_Z), .045, "Steel", 18)
    b.cyl((king, 0, FIFTH_Z - .10), (king, 0, FIFTH_Z - .08), .060, "Steel", 18)
    jx, jz = king - 2.05, .92
    for s_ in (-1, 1):                                       # the outer tubes of the landing legs
        y = s_ * 1.02
        b.box(jx - .08, jx + .08, y - .08, y + .08, .62, low + .06, "Dark steel", .012)
        b.box(jx - .10, jx + .10, min(s_ * .47, y), max(s_ * .47, y), low + .02, low + .12, "Dark grey", .008)
    b.tube([(jx, -1.02, .70), (jx, 1.02, .70)], .025, "Dark steel", 10)
    b.tube([(jx, 1.12, .86), (jx, 1.24, .86), (jx, 1.24, .70)], .012, "Steel", 8)
    for x in xs:
        templates.axle(b, x, r, ty - .12, .065, False)
        for s_ in (-1, 1):
            templates.leaf(b, x, r, s_ * .43, low + .02, .46)
            a, e = sorted((s_ * .62, s_ * 1.24))
            b.arch(x, r, r + .11, 40, 140, a, e, .012, "Black")
    for s_ in (-1, 1):
        a, e = sorted((s_ * .62, s_ * 1.22))
        b.box(xs[-1] - r - .14, xs[-1] - r - .125, a, e, .26, .95, "Rubber", 0)
        b.box(x0 + .06, x0 + .12, s_ * .60 - .04, s_ * .60 + .04, .50, low + .04, "Dark grey")
    b.box(x0 + .03, x0 + .10, -.47, .47, low, top, "Dark grey")
    lamps = templates.lamps_back(scene, b, None, x0 + .0, .72)
    b.box(x0 + .02, x0 + .12, -1.18, 1.18, .44, .56, "Dark grey", .012)
    pin = Vector((x0 + .40, 0, 1.30))
    if tipper:
        for s_ in (-1, 1):
            a, e = sorted((s_ * .40, s_ * .46))
            b.prism([(pin.x - .16, 1.14), (pin.x + .16, 1.14), (pin.x + .06, 1.36), (pin.x - .06, 1.36)], a, e, "Dark steel")
            for x in (x1 - .4, x1 - 2.2):
                b.box(x - .07, x + .07, s_ * .43 - .04, s_ * .43 + .04, top - .005, top + .045, "Rubber", .008)
        b.cyl((pin.x, -.54, pin.z), (pin.x, .54, pin.z), .036, "Steel", 16)
    frame = b.object(scene)
    frame.name = "Trailer frame"
    frame.ddm.role, frame.ddm.mass = "FRAME", round(1800 + 900 * axles + 220 * L, -2)
    mesh = templates.wheel_mesh(scene, "Wheel_twin", c, r, tw, .29, True)
    for k, x in enumerate(xs):
        for s_, q in ((1, "L"), (-1, "R")):
            o = templates.put_wheel(scene, frame, "Wheel%d%s" % (k + 1, q), mesh, (x, s_ * ty, r), r, tw, False, "NO")
            o.ddm.duals = True
    g = Builder("Landing legs", *c)                          # inner tubes and feet, as long as the game winds them
    foot = jz - (jz + LEGS)
    for s_ in (-1, 1):
        y = s_ * 1.02
        g.box(jx - .055, jx + .055, y - .055, y + .055, foot + .04, .86, "Steel", .008)
        g.box(jx - .15, jx + .15, y - .13, y + .13, foot, foot + .045, "Dark steel", .012)
    legs = g.object(scene, (jx, 0, jz), frame)
    legs.name = "Landing legs"
    legs.ddm.role = "JACKLEG"
    floor = top + .14
    if tipper:
        _, a, _ = templates.tipper_bed(scene, c, frame, x0 + .05, x1 - .02, floor, height, pin)
        bpy.context.view_layer.update()
        bed = a.ddm.partner.parent                           # two hoists side by side: one alone would be far too fat for a load like this
        other = rig.ram(scene, "Hoist2", a.matrix_world.translation + Vector((0, -.30, 0)), a.ddm.partner.matrix_world.translation + Vector((0, -.30, 0)), frame, bed, "tip", 8, .095)
        other.ddm.mount = other.ddm.partner.ddm.mount = "PIN"
        for o in (a, a.ddm.partner):
            o.matrix_world = Matrix.Translation((0, .30, 0)) @ o.matrix_world
        bpy.context.view_layer.update()
    else:
        D = Builder("Deck", *c)
        templates.deck(D, x0, x1, top + .12, top, 1.24)
        for y in (-1.0, -.5, 0, .5, 1.0):
            D.box(x1 - .05, x1 + .0, y - .03, y + .03, top + .12, top + .85, "Dark grey")
        for z in (top + .48, top + .85):
            D.box(x1 - .06, x1 + .0, -1.2, 1.2, z - .03, z + .03, "Dark grey")
        D.object(scene, (0, 0, 0), frame).ddm.fixed = "DECK"
        from . import points
        bpy.context.view_layer.update()
        points.ring_rows(scene, 5)
        bpy.context.view_layer.update()
        for h_ in points.have(scene, "TIE"):
            points.build(scene, h_)
    for s_, at, _ in lamps:
        lamp(scene, frame, "LAMP_Tail" + ("L" if s_ > 0 else "R"), at, "tail", True)
    rig.handle(scene, "HITCH", "HITCH_Kingpin", (king, 0, FIFTH_Z), frame).ddm.hitch = "kingpin"
    j = rig.handle(scene, "JACK", "JACK_Legs", (jx, 0, jz), frame)
    j.ddm.jack_travel, j.ddm.jack_stow = .3, .45
    j.ddm.extra = json.dumps(dict(extra(j), jack_m=round(jz + LEGS, 2)))
    q = scene.ddm
    q.shelf, q.damping, q.travel, q.sag = "trailer", .7, .08, .08
    q.payload = round(min(32000, L * 2.34 * height * 1.9 * 600), -3) if tipper else 24000
    q.price = int(26000 + 12000 * axles)
    return frame


def make(scene, kind, c, axles, length, height, tool_for="CTL"):
    if kind == "EXCAVATOR":
        return excavator(scene, c)
    if kind == "CTL":
        return track_loader(scene, c)
    if kind == "DUMPER":
        return dumper(scene, c)
    if kind == "BUCKET":
        return bucket(scene, c, tool_for == "EXCAVATOR")
    if kind == "SEMI":
        return semi(scene, c)
    return semi_trailer(scene, c, kind == "TIPSEMI", axles, length, height)
