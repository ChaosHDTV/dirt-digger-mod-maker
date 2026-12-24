# SPDX-License-Identifier: GPL-3.0-or-later
"""What the add-on remembers on the scene (the vehicle) and on each object (its job). Everything is saved inside the .blend."""
import json

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty,
                       PointerProperty, StringProperty)

from . import rules

ROLES = [
    ("NONE", "Detail", "Just belongs to the part it hangs on"),
    ("FRAME", "Frame", "The main body: frame, engine, cab. Every vehicle has exactly one"),
    ("CAB", "Cab", "The cab. It is drawn as part of the frame"),
    ("STEERWHEEL", "Steering wheel", "Turns with the steering. Counts as one of the 24 parts"),
    ("JACKLEG", "Support leg (moving)", "The inner tube and foot of a trailer's support leg. It slides down and up when the leg is wound. Counts as one of the 24 parts"),
    ("BED", "Tipping bed", "The dump body that tips and holds dirt"),
    ("GATE", "Tailgate", "The flap at the back of the bed"),
    ("WHEEL", "Wheel", "One wheel. Twin tyres count as one wheel"),
    ("MOVING", "Moving part", "Any other part that turns on a hinge, such as a ramp, an arm or a lift"),
    ("SHAPE", "Collision shape", "An invisible block other things bump into"),
    ("RAMMESH", "Cylinder drawing", "Made by the add-on for a hydraulic cylinder"),
    ("RAMOWN", "Own cylinder part", "Your own model of a cylinder's tube or rod"),
    ("HINGE", "Hinge", "The line a part turns around"),
    ("RAM_A", "Cylinder, tube end", "Where the cylinder's tube is fixed"),
    ("RAM_B", "Cylinder, rod end", "Where the cylinder's rod pushes"),
    ("LOAD", "Dump area", "The room the dirt lies in"),
    ("COM", "Centre of weight", "Where the frame's weight sits"),
    ("SEAT", "Driver's seat", "The driver's hips"),
    ("CAM", "Driver's camera", "The view from the cab"),
    ("EXIT", "Exit point", "Where the driver steps out"),
    ("LAMP", "Lamp", "A light"),
    ("HITCH", "Trailer coupling", "Where the truck's ball or pin sits"),
    ("JACK", "Support leg", "Top of the leg the unhitched trailer stands on"),
    ("TOW", "Tow point", "Where a trailer is hooked on"),
    ("WINCH", "Winch", "The drum the rope comes from"),
    ("TIE", "Tie-down ring", "A ring at the deck's edge the chains go to"),
    ("PIECE", "Building block", "One piece of a building blocks mod"),
    ("STICKER", "Sticker", "A picture on the paint of a paint mod"),
    ("SHOWN", "Painted model", "Shows a paint mod on a vehicle. It isn't exported"),
    ("OTHER", "Other place", "A place kept from an opened mod"),
    ("HELPER", "Help model", "Shows a place in Blender. It doesn't go into the game"),
    # only ever add at the end: saved files keep the number
    ("COUPLER", "Coupler place", "Where an attachment and its machine meet"),
    ("EDGE", "Cutting edge", "An end of a bucket's cutting edge"),
    ("TRACK", "Track end", "The middle of a track's front or rear wheel"),
    ("FIFTH", "Fifth wheel", "The middle of the jaws, on the plate's top face"),
    ("STATION", "Work station", "Where Use on foot opens the machine's work panel"),
    ("SPRAY", "Spray bar", "The middle of a water tank's spray bar"),
    ("TRACKLINK", "Track link", "One link of a moving track. The game lays copies of it all the way round. Counts as one of the 24 parts"),
    ("TRACKWHEEL", "Track wheel", "A sprocket, idler or roller that turns with the moving track. Counts as one of the 24 parts"),
]
BODY = {"FRAME", "BED", "GATE", "MOVING", "WHEEL", "RAMMESH", "RAMOWN", "STEERWHEEL", "JACKLEG", "TRACKLINK", "TRACKWHEEL"}
MESHY = {"NONE", "CAB"}
HANDLES = {"HINGE", "RAM_A", "RAM_B", "LOAD", "COM", "SEAT", "CAM", "EXIT", "LAMP", "HITCH", "JACK", "TOW", "WINCH", "TIE", "OTHER", "COUPLER", "EDGE", "TRACK", "FIFTH", "STATION", "SPRAY"}

LEVER_ITEMS = [
    ("tip", "Tipping keys", "Trucks: hold R for up and F for down. Trailers: Page Up and Page Down from the seat of the towing vehicle"),
    ("boom", "I / K", "Keys I and K, right stick on a controller"),
    ("bucket", "L / J", "Keys L and J, right stick sideways on a controller"),
    ("steer", "Steering", "Bends an articulated machine"),
    ("aux1", "Extra 1 (O / U)", "Keys O and U. A bumper pair (RB / LB) on a controller when the body doesn't use them"),
    ("aux2", "Extra 2 (Home / End)", "Keys Home and End, D-pad up and down in work mode"),
]


def touch(self, context):
    from . import live
    live.mark()


def _redraw():
    from . import view
    view.redraw()


def _lights_redraw():
    from . import view
    view.redraw()


def lights_changed(self, context):
    from . import lightview
    lightview.changed(self.id_data)


def lever_picked(self, context):
    """A key picked from the list wins over a lever name of one's own."""
    self.lever_own = ""
    touch(self, context)


def kind_changed(self, context):
    from . import kit9
    kit9.kind_changed(self.id_data)
    touch(self, context)


def pics_changed(self, context):
    from . import picview
    picview.changed(self.id_data)


def pics_values(self, context):
    from . import picview
    picview.values_changed(self.id_data)


def pics_livery_items(self, context):
    from . import picview
    return picview.livery_items(self, context)


def pics_livery_changed(self, context):
    from . import picview
    picview.livery_changed(self.id_data)


def restep(self, context):
    from . import view
    view.changed(self, context)


def followed(self, context):
    from . import follow
    if self.ram_follow:
        follow.renew(self.id_data)
    touch(self, context)


def rocked(self, context):
    """Both wheels of an axle rock by the same angle."""
    from .model import wheel_centre
    o = self.id_data
    if self.role != "WHEEL":
        return
    x = wheel_centre(o).x
    for w in context.scene.objects:
        if w is not o and w.ddm.role == "WHEEL" and abs(wheel_centre(w).x - x) <= .25 and abs(w.ddm.rock - self.rock) > 1e-4:
            w.ddm["rock"] = self.rock
    posed(self, context)
    touch(self, context)


def long_get(self):
    from . import stretch
    return stretch.length(self.id_data, self.stretch_what) if hasattr(stretch, "length") else 0.0


def long_set(self, x):
    from . import live, moving, stretch
    sc = self.id_data
    moving.rest(sc)
    if abs(stretch.change(sc, self.stretch_what, x - stretch.length(sc, self.stretch_what))) > 1e-5:
        live.mark()
        _redraw()


def axle_get(self):
    from . import axles
    from .model import Vehicle
    v = Vehicle(self.id_data)
    ws = axles.wheels_at(v, min(self.axle, max(0, len(v.axles()) - 1)))
    return axles.zone(v, ws)[0] if ws else 0.0


def axle_set(self, x):
    """The whole axle goes to this place, its parts with it."""
    from . import axles, live, moving
    from .model import Vehicle
    sc = self.id_data
    moving.rest(sc)
    v = Vehicle(sc)
    ws = axles.wheels_at(v, min(self.axle, max(0, len(v.axles()) - 1)))
    if ws and axles.shift(sc, ws, x - axles.zone(v, ws)[0]):
        live.mark()
        _redraw()


def _tex(self, key, default):
    from . import build
    return build.tex_block(self.id_data).get(key, default)


def _bake_touch():
    from . import baking
    baking.touch()


def _bake_look(self, context=None):
    """Wear or Dirt strength changed: the preview follows at once."""
    from . import baking, texpreview
    texpreview.set_values(self.id_data if isinstance(self.id_data, bpy.types.Scene) else bpy.context.scene)      # a scene's amount, or a material's
    baking.touch()


_TYPE_ITEMS = [("ALL", "All types", "")]


def type_items(self, context):
    """The types of wear and dirt now offered, for the dropdowns (the built-in ones or the template's)."""
    from . import texpreview
    sc = (context or bpy.context).scene
    names = texpreview.type_names(sc) if sc is not None else []
    _TYPE_ITEMS[:] = [("ALL", "All types", "Every kind of wear and dirt")] + [(n, n, "") for n in names]
    return _TYPE_ITEMS


def _tex_set(self, key, value, default):
    from . import build
    b = json.loads(json.dumps(build.tex_block(self.id_data)))
    if not b:
        return
    if value == default and key in b:
        del b[key]
    elif value != default or key in b:
        b[key] = value
    build.tex_set_block(self.id_data, b)
    touch(self, bpy.context)


def tex_mapping_get(self):
    return 1 if _tex(self, "mapping", "uv") == "box" else 0


def tex_mapping_set(self, x):
    _tex_set(self, "mapping", "box" if x == 1 else "uv", "uv")


def tex_normal_get(self):
    return 1 if _tex(self, "normal_format", "opengl") == "directx" else 0


def tex_normal_set(self, x):
    _tex_set(self, "normal_format", "directx" if x == 1 else "opengl", "opengl")


def tex_tile_get(self):
    v = _tex(self, "tile_m", 1.0)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 1.0


def tex_tile_set(self, x):
    _tex_set(self, "tile_m", round(x, 3), 1.0)


def pulled(self, context):
    from . import groups, moving
    if not moving._busy:
        self.pose_auto = False
        if len(context.scene.ddm.groups):
            moving._busy = True                              # one slider moves the whole group, all at once
            try:
                groups.share_pose(context.scene, self.id_data)
            finally:
                moving._busy = False
    posed(self, context)


def shared(name, then=None, end=False):
    """A property the members of a group share."""
    def run(self, context):
        from . import groups
        groups.sharing(name, then or touch, end)(self, context)
    return run


def mirror_picked(self, context):
    from . import blockedit
    blockedit.switched(context.scene, self)


def posed(self, context):
    from . import moving
    moving.pose(context.scene)


def drive_changed(self, context):
    d = rules.DRIVES.get(self.drive)
    if d:
        from . import engine
        for a, b in (("power_kw", "kw"), ("torque", "nm"), ("top_speed", "kmh"), ("max_steer", "steer"), ("steer_ratio", "ratio"), ("fuel_tank", "tank"),
                     ("damping", "damping"), ("travel", "travel")):
            setattr(self, a, d[b])
        engine.fill(self, d)
    touch(self, context)


def torque_changed(self, context):
    """Friction and inertia follow the torque until they are set by hand."""
    from . import engine
    d = rules.DRIVES.get(self.drive)
    if d and not self.eng_touched and not engine.quiet() and len(self.gears):
        engine._quiet = True
        try:
            self.eng_friction, self.eng_inertia = engine.scaled(d, self.torque)
        finally:
            engine._quiet = False
    touch(self, context)


def eng_edited(self, context):
    """A friction or inertia typed by hand: from now on it is written as it stands."""
    from . import engine
    if not engine.quiet():
        self.eng_touched = True
    touch(self, context)


def repaint(self, context):
    from . import livery
    livery.show(self.id_data)
    touch(self, context)


def resticker(self, context):
    """One sticker changed: only that one is drawn again."""
    from . import livery
    L = livery.current(self.id_data)
    i = next((i for i, k in enumerate(L.stickers) if k == self), None) if L else None
    livery.show(self.id_data, i)
    touch(self, context)


def rebuilt(self, context):
    if self.ready:
        from . import blocks
        blocks.settled(self.id_data)
        touch(self, context)


def piece_named(self, context):
    if self.ready:
        self.id_data.name = self.title or "Piece"
        touch(self, context)


class DDM_Gear(bpy.types.PropertyGroup):
    """One forward gear of the gearbox."""
    ratio: FloatProperty(name="Ratio", description="How many turns of the engine make one turn of the shaft behind this gear. High is a low gear: strong, slow", default=1, min=.05, max=40, soft_max=15, precision=2, step=1, update=touch)


class DDM_Point(bpy.types.PropertyGroup):
    """One point of a bucket's side profile."""
    x: FloatProperty(name="Forward (m)", description="From the coupler place, forward", precision=3, step=1, update=touch)
    z: FloatProperty(name="Up (m)", description="From the coupler place, up", precision=3, step=1, update=touch)


class DDM_Step(bpy.types.PropertyGroup):
    """One step of a sequence action."""
    lever: StringProperty(name="Lever", description="A lever of the machine, by the name its cylinders or motors use", maxlen=24, update=touch)
    to: EnumProperty(name="Way", items=[("+", "+", "Plus: out, up, on"), ("-", "-", "Minus: back, down")], default="+", update=touch)
    seconds: FloatProperty(name="Seconds", description="How long it runs. 0: the game's 20 seconds, or to the end of its travel", default=0, min=0, max=60, precision=1, step=100, update=touch)
    raw: StringProperty()


class DDM_Action(bpy.types.PropertyGroup):
    """One action of the work panel. A number left at 0 is the game's own value."""
    name: StringProperty(name="Name", description="Small letters, figures and _, up to 24. Not a lever's name", maxlen=24, update=touch)
    type: EnumProperty(name="Does", items=rules.ACTIONS, default="lights", update=touch)
    label: StringProperty(name="Name on the panel", maxlen=32, update=touch)
    group: StringProperty(name="Lamp group", description="Lights: the group of the lamps it switches", maxlen=24, update=touch)
    steps: CollectionProperty(type=DDM_Step)
    capacity_l: FloatProperty(name="Tank (litres)", default=0, min=0, max=100000, precision=0, step=1000, update=touch)
    pump_lpm: FloatProperty(name="Pump (litres a minute)", default=0, min=0, max=1000, precision=0, step=100, update=touch)
    reach_m: FloatProperty(name="Reach (m)", default=0, min=0, max=50, precision=1, step=10, update=touch)
    fill_lps: FloatProperty(name="Fills (litres a second)", default=0, min=0, max=200, precision=1, step=10, update=touch)
    spray_lps: FloatProperty(name="Sprays (litres a second)", default=0, min=0, max=100, precision=1, step=10, update=touch)
    spray_width_m: FloatProperty(name="Spray width (m)", default=0, min=0, max=20, precision=2, step=10, update=touch)
    spray: PointerProperty(name="Spray bar", type=bpy.types.Object, description="The spray bar's place. Empty: the first one")
    raw: StringProperty()                                    # what the opened sheet had for it


class DDM_Sticker(bpy.types.PropertyGroup):
    image: PointerProperty(name="Picture", type=bpy.types.Image, update=resticker)
    part: StringProperty(name="On the part", description="The part's name, as the game calls it", update=resticker)
    side: EnumProperty(name="Side", items=[("left", "Left", ""), ("right", "Right", ""), ("front", "Front", ""), ("back", "Back", ""), ("top", "Top", "")], default="left", update=resticker)
    u: FloatProperty(name="Left to right", default=.5, min=0, max=1, precision=3, step=.5, update=resticker)
    v: FloatProperty(name="Top to bottom", default=.5, min=0, max=1, precision=3, step=.5, update=resticker)
    width: FloatProperty(name="Width", default=1, min=.05, max=10, unit="LENGTH", precision=3, step=1, update=resticker)
    both: BoolProperty(name="On the other side too", description="Counts as two of the four stickers", default=False, update=repaint)


class DDM_Livery(bpy.types.PropertyGroup):
    """One paint of a paint mod."""
    title: StringProperty(name="Name", description="What the game's PAINT list shows", maxlen=40, update=touch)
    lid: StringProperty(name="Id", description="1 to 20 small letters, figures and _. Never change it once you have shared the mod", maxlen=20, update=touch)
    text: StringProperty(name="Description", maxlen=400, update=touch)
    every: BoolProperty(name="For any machine", description="The game offers this paint for every machine", default=False, update=touch)
    machines: StringProperty(name="Machines", description="Machine ids, with spaces between them: ex20, or my_pack/my_truck", update=touch)
    body_on: BoolProperty(name="Body paint", description="The coloured paint of the machine", default=True, update=repaint)
    body: FloatVectorProperty(name="Body", subtype="COLOR", size=3, min=0, max=1, default=(.03, .11, .04), update=repaint)
    body_rough: FloatProperty(name="Dull", description="0.3 fresh gloss, 0.6 satin, 0.8 flat", default=.45, min=.25, max=.95, precision=2, update=repaint)
    body_metal: FloatProperty(name="Metallic", description="0.1 to 0.2 looks like metallic paint", default=0, min=0, max=.3, precision=2, update=repaint)
    trim_on: BoolProperty(name="Trim", description="The dark painted parts: chassis, posts, steps", default=True, update=repaint)
    trim: FloatVectorProperty(name="Trim", subtype="COLOR", size=3, min=0, max=1, default=(.01, .01, .01), update=repaint)
    trim_rough: FloatProperty(name="Dull", default=.55, min=.25, max=.95, precision=2, update=repaint)
    trim_metal: FloatProperty(name="Metallic", default=0, min=0, max=.3, precision=2, update=repaint)
    stickers: CollectionProperty(type=DDM_Sticker)
    sticker: IntProperty(min=0)


class DDM_TplSlider(bpy.types.PropertyGroup):
    """One slider of a template's own preview (its name is the group input it multiplies). 1.0 is as the template made it."""
    label: StringProperty(name="Label")
    value: FloatProperty(name="Amount", description="0 none, 1 as the template made it, 2 double", default=1.0, min=0.0, max=2.0, precision=2, update=_bake_look)


class DDM_Piece(bpy.types.PropertyGroup):
    """One building block. It sits on the object that shows it."""
    ready: BoolProperty(default=True)
    title: StringProperty(name="Name", description="The line in the construction menu", maxlen=40, update=piece_named)
    pid: StringProperty(name="Id", description="1 to 32 small letters, figures and _. Saved games keep it: never change it once you have shared the mod", maxlen=32, update=touch)
    text: StringProperty(name="Description", maxlen=400, update=touch)
    kind: EnumProperty(name="Used as", items=[("block", "Block", "A solid piece. Machines can shove it, a crane lifts it"), ("wall", "Wall", "A solid piece"), ("barrier", "Barrier", "A solid piece"), ("ramp", "Ramp", "Machines drive on it"),
                                                ("bridge", "Bridge", "Machines drive on it, it goes over a gap"), ("fence", "Fence", "A bay from its post along its length. Bays snap into a line"), ("post", "End post", "Closes a run of fence")], default="block", update=rebuilt)
    shape: EnumProperty(name="Shape", items=[("BOX", "Box", ""), ("RAMP", "Ramp", ""), ("FENCE", "Fence", ""), ("BRIDGE", "Bridge", ""), ("MODEL", "Own model", "")], default="BOX", update=rebuilt)
    length: FloatProperty(name="Length", default=1.5, min=.05, max=30, unit="LENGTH", update=rebuilt)
    width: FloatProperty(name="Width", default=.75, min=.05, max=30, unit="LENGTH", update=rebuilt)
    height: FloatProperty(name="Height", default=.75, min=.05, max=10, unit="LENGTH", update=rebuilt)
    deck: FloatProperty(name="Deck thickness", default=.45, min=.1, max=2, unit="LENGTH", update=rebuilt)
    kerb: FloatProperty(name="Kerb height", description="0: no kerb", default=.3, min=0, max=1.2, unit="LENGTH", update=rebuilt)
    rails: IntProperty(name="Rails", description="0: a closed panel", default=3, min=0, max=6, update=rebuilt)
    post: FloatProperty(name="Post", default=.12, min=.04, max=.4, unit="LENGTH", update=rebuilt)
    thick: FloatProperty(name="Thickness", default=.05, min=.02, max=.3, unit="LENGTH", update=rebuilt)
    material: EnumProperty(name="Material", items=[("concrete", "Concrete", ""), ("steel", "Weathered steel", ""), ("galvanised", "Galvanised", ""), ("timber", "Timber", ""), ("stone", "Stone", ""), ("rubber", "Rubber", ""),
                                                   ("painted", "Painted steel", "Takes the colour below"), ("model", "Colours of the model", "Only for your own models: up to 8 colours")], default="concrete", update=rebuilt)
    colour: FloatVectorProperty(name="Colour", subtype="COLOR", size=3, min=0, max=1, default=(.58, .35, .03), update=rebuilt)
    auto_mass: BoolProperty(name="Weigh it by its material", default=True, update=rebuilt)
    mass: FloatProperty(name="Weight (kg)", default=1000, min=1, max=200000, precision=0, step=1000, update=touch)
    grid: FloatProperty(name="Snaps every", description="The grid it snaps to with nothing near", default=.5, min=.05, max=5, unit="LENGTH", update=touch)
    price: IntProperty(name="Price", default=100, min=0, max=1000000, update=touch)
    load_t: FloatProperty(name="Carries (t)", description="Shown in the menu. 0: nothing is shown", default=0, min=0, max=200, precision=0, step=100, update=touch)
    centre: BoolProperty(name="Find the base by itself", description="The zero point is the middle of the base. Off: it is the object's own origin", default=False, update=rebuilt)


def name_changed(self, context):
    if self.auto_id:
        self.mod_id = rules.make_id(self.name)
    touch(self, context)


class DDM_Object(bpy.types.PropertyGroup):
    role: EnumProperty(name="Job", items=ROLES, default="NONE", update=touch)
    # places and hinges of kit 9
    all_round: BoolProperty(name="Turns all the way round", description="No end stops, like a turret. From and To are not written", default=False, update=shared("all_round"))
    motor: BoolProperty(name="Turned by a motor", description="A hydraulic motor turns this hinge, like a turret, a crane's slew or a tilt rotator", default=False, update=shared("motor"))
    motor_lever: StringProperty(name="Lever", description="The lever that works the motor, for example swing", default="swing", maxlen=24, update=shared("motor_lever"))
    motor_speed: FloatProperty(name="Degrees per second", default=40, min=0, max=360, precision=1, step=100, update=shared("motor_speed"))
    motor_nm: FloatProperty(name="Torque (Nm)", default=20000, min=0, max=5000000, precision=0, step=10000, update=shared("motor_nm"))
    motor_flow: FloatProperty(name="Oil flow (m³/s)", default=.0006, min=0, max=.1, precision=6, step=.01, update=shared("motor_flow"))
    lever_own: StringProperty(name="Lever name", description="A lever name of your own, such as stick, blade or outriggers. Empty: the lever picked from the list", maxlen=24, update=shared("lever_own"))
    group: StringProperty(name="Group", description="A light group a lights action switches: small letters, figures and _. Empty: it follows F7", maxlen=24, update=touch)
    fifth_pitch: FloatProperty(name="Rocks fore and aft (°)", default=15, min=3, max=25, precision=1, step=100, update=touch)
    fifth_roll: FloatProperty(name="Rolls (°)", default=3, min=0, max=8, precision=1, step=100, update=touch)
    radius_m: FloatProperty(name="Radius (m)", description="How near the player has to stand. 0: the game's 1.5 m", default=0, min=0, max=4, precision=2, step=10, update=touch)
    station_label: StringProperty(name="Name on the panel", maxlen=32, update=touch)
    station_rows: StringProperty(name="Shows only", description="Lever and action names with commas between them. Empty: all of them", update=touch)
    track_end: EnumProperty(name="End", items=[("front", "Front", ""), ("rear", "Rear", "")], default="front", update=touch)
    axle_name: StringProperty(name="Axle name", description="A name of your own for this wheel's axle, such as middle. Empty: front or rear by where it is", maxlen=24, update=touch)
    duals: BoolProperty(name="Twin tyres", description="Two tyres side by side on this wheel. Draw its model as the pair", default=False, update=touch)
    mass: FloatProperty(name="Weight", description="Weight of this part in kg", default=500, min=.1, max=500000, step=1000, precision=0, update=touch)
    fixed: StringProperty(options={"HIDDEN"})                # BED, GATE, DECK: was made as that, but stands still as a detail of the frame
    # hinge
    target: PointerProperty(name="Turns", type=bpy.types.Object, description="The part that turns on this hinge")
    axis: EnumProperty(name="Around", items=[("y", "Sideways (tips)", "Like a bed or a tailgate: the handle's green line"), ("z", "Upright (swings)", "Like a door: the handle's blue line"),
                                              ("x", "Lengthwise (rolls)", "The handle's red line")], default="y", update=touch)
    lo: FloatProperty(name="From", description="Lowest angle in degrees. 0 is how you modelled it", default=-48, min=-360, max=360, precision=1, step=100, update=shared("lo"))
    hi: FloatProperty(name="To", description="Highest angle in degrees. 0 is how you modelled it", default=0, min=-360, max=360, precision=1, step=100, update=shared("hi"))
    start: FloatProperty(name="Starts at", default=0, min=-360, max=360, precision=1, update=shared("start"))
    # tailgate
    gate: EnumProperty(name="Tailgate", items=[("GAME", "Opens by itself", "The game's own tailgate: shut and latched until the bed has tipped far enough, then it hangs open"),
                                               ("FREE", "Swings freely", "Hangs loose on its hinge all the time and is solid")], default="GAME", update=touch)
    gate_max: FloatProperty(name="Opens at most", default=100, min=10, max=150, precision=0, update=touch)
    gate_swing: EnumProperty(name="Unlocked, it", items=[("free", "Hangs free", "Swings open as the bed tips, from the first degree, like the yellow dump truck's gate"),
                                                         ("tail", "Stays shut until the tail opens", "Held shut until the bed tips past the angle where the tail opens, then hangs free")], default="free", update=touch)
    gate_locked: BoolProperty(name="Comes locked", description="The gate starts locked, so the load stays in until the player unlocks it (Z). The player's own lock is kept in the save", default=False, update=touch)
    tip_control: EnumProperty(name="Tipping keys", items=[("hold", "Move while held", "The body moves while the key is held and stops where you let go, like the yellow dump truck's hoist"),
                                                          ("press", "One press runs it", "One press runs it all the way, a second press stops it. Only for trailers: a truck always works its bed on the lever")], default="hold", update=touch)
    roll_deg: FloatProperty(name="Frames roll up to °", description="An articulated machine's hinge lets the two frames roll against each other this far, either way, so each keeps its wheels on the ground over a ridge or a rut. 0: the frames stay level to each other", default=0, min=0, max=30, precision=1, update=touch)
    # wheel
    steer: BoolProperty(name="Steers", update=touch)
    drive: EnumProperty(name="Driven", items=[("NO", "Rolls", "Not driven"), ("4WD", "In 4WD", "Driven when the player switches to four-wheel drive (G)"), ("YES", "Driven", "Always driven")], default="NO", update=touch)
    auto_tyre: BoolProperty(name="Size from the model", description="Measures radius and width from the wheel itself, also after you change it. Off: you type the numbers", default=False, update=touch)
    radius: FloatProperty(name="Radius", default=.5, min=.05, max=3, unit="LENGTH", precision=3, update=touch)
    width: FloatProperty(name="Width", default=.3, min=.03, max=2, unit="LENGTH", precision=3, update=touch)
    center: FloatVectorProperty(name="Centre", description="Wheel centre, measured in the object's own space", size=3, subtype="XYZ")
    rock: FloatProperty(name="Rocks", description="The whole axle tips this many degrees to either side, so all wheels keep touching rough ground. 0: it doesn't", default=0, min=0, max=20, precision=0, step=100, update=rocked)
    tilt: FloatProperty()                                    # how crooked it stands on its axle, see axles.py
    off: FloatProperty()
    # steering wheel
    column: FloatVectorProperty(size=3)                      # the way its column points towards the driver, in the object's own space
    away: BoolProperty(name="Turn it the other way", description="Turns the wheel's zero point round, so it faces away from the driver. Only for a steering wheel that turns the wrong way in the game", default=False, update=touch)
    # ramp
    ramp: BoolProperty(name="Loading ramp", description="The game folds it down and up by itself: on foot, press Use behind it. It needs no cylinder", default=False, update=shared("ramp"))
    ramp_speed: FloatProperty(name="Degrees per second", default=24, min=.1, max=360, precision=0, step=100, update=shared("ramp_speed"))
    ramp_nm: FloatProperty(name="Strength (Nm)", description="0: worked out from its weight", default=0, min=0, max=5000000, precision=0, step=50000, update=shared("ramp_nm"))
    jack_travel: FloatProperty(name="Winds down by", description="On foot at the leg, hold Use to wind the leg down below where it stands, so the drawbar rises this far. 0: a leg that doesn't wind down", default=.25, min=0, max=.6, unit="LENGTH", precision=2, update=touch)
    track_job: EnumProperty(name="Turns as", items=[("SPROCKET", "Sprocket", "The toothed wheel that drives the track"), ("IDLER", "Idler", "The plain wheel at the other end"),
                                                    ("ROLLER", "Roller", "A small wheel between them, below or above")], default="ROLLER", update=touch)
    link_fixed: BoolProperty()                               # the link keeps the zero point an opened mod gave it
    jack_stow: FloatProperty(name="Winds up by", description="How far the leg winds up above where it stands, so its foot clears the road when hitched (and the drawbar lets down when it is not). 0: no higher", default=0, min=0, max=.6, unit="LENGTH", precision=2, update=touch)
    winch_kn: FloatProperty(name="Pull (kN)", description="10 kN hold about one tonne", default=60, min=1, max=300, precision=0, step=500, update=touch)
    winch_rope: FloatProperty(name="Rope", default=20, min=2, max=60, unit="LENGTH", precision=1, update=touch)
    winch_speed: FloatProperty(name="Rope speed (m/s)", default=.15, min=.02, max=.6, precision=2, step=2, update=touch)
    # cylinder
    partner: PointerProperty(type=bpy.types.Object)
    heavy: PointerProperty(type=bpy.types.Mesh)              # the model before it was made lighter, see lighter.py
    axle_of: PointerProperty(type=bpy.types.Object)          # a wheel of the axle this part moves along with
    axle_in: EnumProperty(items=[("AUTO", "By its place", ""), ("YES", "Yes", ""), ("NO", "No", "")], default="AUTO")
    lever: EnumProperty(name="Keys", items=LEVER_ITEMS, default="tip", update=shared("lever", lever_picked))
    flip: BoolProperty(name="Swap the keys", description="Turns the two directions round", update=shared("flip"))
    auto_size: BoolProperty(name="Work out the size", description="Picks a bore that lifts a heaped load with plenty to spare", default=True, update=shared("auto_size"))
    bore: FloatProperty(name="Bore", default=.15, min=.01, max=.6, unit="LENGTH", precision=3, update=shared("bore"))
    rod: FloatProperty(name="Rod", default=.10, min=.005, max=.5, unit="LENGTH", precision=3, update=shared("rod"))
    seconds: FloatProperty(name="Seconds for the whole way", default=8, min=.2, max=60, precision=1, update=shared("seconds"))
    tube_r: FloatProperty(name="Tube, half its thickness", description="Radius of the drawn tube", default=.1, min=.01, max=.5, unit="LENGTH", precision=3, update=shared("tube_r"))
    draw_ram: BoolProperty(name="Draw it for me", description="Makes a tube and a shiny rod. Uses two of the 24 parts", default=True, update=shared("draw_ram"))
    rod_r: FloatProperty(name="Rod, half its thickness", description="Radius of the drawn rod", default=0, min=0, max=.5, unit="LENGTH", precision=3, update=shared("rod_r"))
    stages: IntProperty(name="Stages", description="How many sections of the rod slide out one after the other. 0: as many as it needs", default=0, min=0, max=5, update=shared("stages"))
    why: StringProperty()                                    # why this cylinder would not work, see reach.py
    held: StringProperty()                                   # why its end was stopped
    brackets: BoolProperty()                                 # files from before 1.7, see follow.py
    mount: EnumProperty(name="Held by", items=[("NONE", "Nothing / already modelled", "No bracket is modelled here"),
                                               ("PIN", "Turning pin", "Two ears with a pin. This end swings freely, like on nearly every real cylinder"),
                                               ("BALL", "Ball joint", "A ball in a cup. Turns in every direction"),
                                               ("FIXED", "Fixed, can't turn", "Bolted to the part. Only for cylinders that push in a nearly straight line, the other end has to turn")], default="NONE", update=shared("mount"))
    mount_size: FloatProperty(name="Bracket size", description="1 fits the thickness of the tube", default=1, min=.3, max=4, precision=2, step=5, update=shared("mount_size"))
    pin_size: FloatProperty(name="Pin or ball size", description="1 fits the thickness of the tube", default=1, min=.3, max=2, precision=2, step=5, update=shared("pin_size"))
    known: FloatVectorProperty(size=27)
    model: BoolProperty(name="Model the hinge for me", description="Ears, a pin and straps that reach to both parts. They follow when you move the hinge", default=False, update=touch)
    own_tube: PointerProperty(name="Own tube", type=bpy.types.Object, description="Your own model of the tube")
    own_rod: PointerProperty(name="Own rod", type=bpy.types.Object, description="Your own model of the rod")
    closed: FloatProperty(default=0)
    stroke: FloatProperty(default=0)
    # places
    lamp: EnumProperty(name="Kind", items=[("head", "Headlight", ""), ("tail", "Tail light", ""), ("reverse", "Reversing light", ""), ("work", "Work light", ""), ("beacon", "Beacon", "")], default="head", update=touch)
    hitch: EnumProperty(name="Coupling", items=[("ball", "Ball", "Cup on a tow ball"), ("eye", "Ring", "A ring on a pin or hook"), ("kingpin", "Kingpin", "A semi trailer: it goes on a fifth wheel")], default="eye", update=touch)
    tow: EnumProperty(name="Tow point", items=[("ball", "Ball", "Takes ball couplings"), ("pintle", "Hook", "Takes a ring"), ("eye", "Pin", "Takes a ring")], default="eye", update=touch)
    tail_open: FloatProperty(name="Dirt runs out from", description="Tipping angle in degrees at which the tail opens", default=6, min=1, max=60, precision=1, update=touch)
    tail_lip: FloatProperty(name="Sill at the tail", default=.05, min=0, max=.5, unit="LENGTH", precision=3, update=touch)
    # collision
    collision: EnumProperty(name="Collision", items=[("AUTO", "Automatic", "The add-on wraps the part in simple collision blocks when you export"), ("MANUAL", "My own shapes", "Only the collision shapes you made are used")], default="AUTO", update=touch)
    extra: StringProperty()
    made: StringProperty()
    piece: PointerProperty(type=DDM_Piece)
    part: StringProperty()                                   # the painted model: which part of the vehicle it is
    index: IntProperty()                                     # and the number of a sticker on it
    twin: BoolProperty()
    # shown in another position for a moment (moving.py): where it belongs, and where it was put
    pose: FloatProperty(name="Move it", description="Moves this part on its hinge, with its cylinders. Only to look at: it goes back by itself before anything is checked, saved or exported", default=0, min=0, max=100, precision=0, subtype="PERCENTAGE", update=pulled, options={"SKIP_SAVE"})
    pose_back: FloatProperty(name="The other way", description="Moves this part to its other end", default=0, min=0, max=100, precision=0, subtype="PERCENTAGE", update=pulled, options={"SKIP_SAVE"})
    gid: IntProperty()                                       # the group it is in, see groups.py. 0: none
    own_values: BoolProperty(name="Own values", description="It stays in the group's row but keeps its own values: changing one leaves the other alone", default=False)
    solid_locked: BoolProperty()                             # not selectable while the collision is edited, see blockedit.py
    posed: BoolProperty(default=False)
    pose_auto: BoolProperty(default=False)                   # a tailgate that hangs open by itself, nobody pulled its slider
    rest: FloatVectorProperty(size=16)
    shown: FloatVectorProperty(size=16)


class DDM_Group(bpy.types.PropertyGroup):
    """Parts or cylinders that belong together, such as two ramps. Its members carry its number."""
    gid: IntProperty()
    name: StringProperty(name="Name", description="The group's name in the lists", maxlen=40)
    colour: EnumProperty(name="Colour", items=[(str(i), str(i), "", "STRIP_COLOR_%02d" % i, i) for i in range(1, 9)], default="1")
    open: BoolProperty(name="Show the members", default=False)
    mirror: BoolProperty(name="Same on the other side", description="The collision blocks of one side are kept the mirror image of the other. Switching it on copies the blocks of the part you are on over to the other", default=False, update=mirror_picked)


class DDM_Lever(bpy.types.PropertyGroup):
    """One lever with its own keys and pad (the sheet's "levers")."""
    name: StringProperty(name="Lever", description="The lever's name, as the cylinders use it: for example aux1, outriggers or mast. Small letters, no spaces", maxlen=32, update=touch)
    plus: StringProperty(name="Plus key", description="The key that pushes it out or up, by its name: a letter, Insert, Delete, Home, End, Up, Down, Comma, Period, NumPadEight ... Empty: the table's key", maxlen=20, update=touch)
    minus: StringProperty(name="Minus key", description="The key that pulls it back", maxlen=20, update=touch)
    pad: EnumProperty(name="Controller", items=[("DEFAULT", "As the table", "The controller buttons the table says. Nothing is written"), ("none", "No controller", "No pad button works it"),
                                                ("left_x", "Left stick sideways", "Only in work mode"), ("left_y", "Left stick up / down", "Only in work mode"), ("right_x", "Right stick sideways", ""), ("right_y", "Right stick up / down", ""),
                                                ("PAIR", "Two buttons", "A plus and a minus button")], default="DEFAULT", update=touch)
    pad_a: EnumProperty(name="Plus button", items=[(k, k.upper().replace("_", "-"), "") for k in rules.LEVER_PADS], default="rb", update=touch)
    pad_b: EnumProperty(name="Minus button", items=[(k, k.upper().replace("_", "-"), "") for k in rules.LEVER_PADS], default="lb", update=touch)
    invert: BoolProperty(name="Stick the other way", description="Turns the stick round", default=False, update=touch)
    mode: EnumProperty(name="Keys", items=[("DEFAULT", "Move while held", "It moves while the key is held. Nothing is written"), ("hold", "Move while held (written)", "As the table, but written into the sheet"),
                                           ("press", "One press runs it", "A press runs it all the way to the end of its stroke, the next press stops it. For light masts and outriggers")], default="DEFAULT", update=touch)
    label: StringProperty(name="Name on the F4 panel", description="Up to 32 letters. Empty: the lever's name", maxlen=32, update=touch)
    raw: StringProperty()                                    # what the opened sheet had for it, so nothing unknown is lost


class DDM_Problem(bpy.types.PropertyGroup):
    level: StringProperty()
    text: StringProperty()
    fix: StringProperty()
    label: StringProperty()
    target: StringProperty()


class DDM_Mate(bpy.types.PropertyGroup):
    """One more vehicle for the playtest. The name is the one shown in the list."""
    source: EnumProperty(items=[("SCENE", "Open in Blender", ""), ("ZIP", "Mod zip", ""), ("READY", "Ready vehicle", "")], default="READY")
    scene: PointerProperty(type=bpy.types.Scene)
    value: StringProperty()
    trailer: BoolProperty(default=False)
    on: BoolProperty(name="On the track", description="Off: it stays in the list but doesn't come along", default=True, update=lambda s, c: restep(s.id_data.ddm, c))

    def title(self):
        return self.scene.ddm.name if self.source == "SCENE" and self.scene else self.name


class DDM_Scene(bpy.types.PropertyGroup):
    active: BoolProperty(default=False)
    mod: EnumProperty(name="Kind of mod", items=[("VEHICLE", "Vehicle", ""), ("PAINT", "Paint mod", ""), ("BLOCKS", "Building blocks", "")], default="VEHICLE")
    liveries: CollectionProperty(type=DDM_Livery)
    livery: IntProperty(min=0, update=repaint)
    shown: StringProperty()                                  # the machine id of the vehicle a paint is shown on
    shown_name: StringProperty()
    kind: EnumProperty(name="This is a", items=[("wheeled", "Truck or tractor", "Has wheels, an engine and a driver"), ("trailer", "Trailer", "Is pulled, has no engine and no seat"),
                                              ("tracked", "Tracked machine", "Runs on two tracks, has an engine and a driver"), ("attachment", "Attachment", "A bucket, forks or a hook that goes on a machine's coupler")], default="wheeled", update=kind_changed)
    name: StringProperty(name="Name", description="The name players see", default="My Truck", maxlen=60, update=name_changed)
    mod_id: StringProperty(name="File id", description="4 to 40 small letters, figures and _. Never change it once you have shared the mod", default="my_truck", maxlen=40, update=touch)
    auto_id: BoolProperty(name="Make it from the name", default=True, update=name_changed)
    author: StringProperty(name="Made by", description="Shown to players. Leave it empty if you like", maxlen=40, update=touch)
    text: StringProperty(name="Description", description="The game shows the first 600 letters", maxlen=2000, update=touch)
    version: IntProperty(name="Version", description="Raise it each time you share a new version", default=1, min=1, max=1000000000)
    price: IntProperty(name="Price", default=90000, min=0, max=5000000)
    shelf: EnumProperty(name="Drawing in the catalog", items=[(k, v, "") for k, v in rules.SHELVES] + [("OWN", "From the opened mod", "Keeps what the mod you opened says, or says nothing")], default="truck")
    drive: EnumProperty(name="Engine and gearbox", items=[(k, v["label"], "") for k, v in rules.DRIVES.items()] + [("OWN", "From the opened mod", "Keeps the numbers of the mod you opened")], default="HEAVY", update=drive_changed)
    auto_drive: BoolProperty(name="Choose the engine for me", description="Picks engine, gearbox and load by the weight and the bed", default=False, update=touch)
    power_kw: FloatProperty(name="Power (kW)", default=480, min=1, max=2000, precision=0, step=1000, update=touch)
    torque: FloatProperty(name="Torque (Nm)", description="The strongest pull of the engine, in newton metres, between the two speeds of the peak", default=3200, min=10, max=50000, precision=0, step=5000, update=torque_changed)
    top_speed: FloatProperty(name="Top speed (km/h)", description="The fastest the game lets it go on a road. The final drive follows it when it is set automatically", default=89, min=3, max=250, precision=0, step=500, update=touch)
    gears: CollectionProperty(type=DDM_Gear)
    gear_reverse: FloatProperty(name="Reverse", description="Ratio of the reverse gear", default=7.4, min=.05, max=40, soft_max=15, precision=2, step=1, update=touch)
    gear_low: FloatProperty(name="Low range", description="Extra reduction of the low range, for crawling and heavy loads. 1 is none", default=2, min=.05, max=20, precision=2, step=1, update=touch)
    final_auto: BoolProperty(name="Final drive from the top speed", description="On: the final drive is worked out so that the top gear reaches the top speed. Off: it is the number you type", default=True, update=touch)
    final_drive: FloatProperty(name="Final drive", description="Reduction in the axles, after the gearbox. High is strong and slow", default=4.5, min=.1, max=100, soft_max=60, precision=2, step=5, update=touch)
    idle_rpm: FloatProperty(name="Idle (rpm)", description="Speed of the engine when it is not pressed. In revolutions per minute", default=550, min=100, max=3000, precision=0, step=1000, update=touch)
    peak_lo: FloatProperty(name="Full torque from (rpm)", description="Below this speed the pull gets weaker. In revolutions per minute", default=900, min=100, max=10000, precision=0, step=1000, update=touch)
    peak_hi: FloatProperty(name="Full torque up to (rpm)", description="Above this speed the pull gets weaker. In revolutions per minute", default=1400, min=100, max=12000, precision=0, step=1000, update=touch)
    max_rpm: FloatProperty(name="Highest speed (rpm)", description="The engine is not turned faster than this. In revolutions per minute", default=2100, min=500, max=12000, precision=0, step=1000, update=touch)
    eng_friction: FloatProperty(name="Engine friction (Nm)", description="How strongly the engine brakes itself when you lift the pedal, in newton metres", default=190, min=0, max=5000, soft_max=1000, precision=0, step=500, update=eng_edited)
    eng_inertia: FloatProperty(name="Engine inertia (kg m²)", description="How heavy the turning parts of the engine are, in kilogram square metres. High is slow to rev up and down", default=3.2, min=.01, max=200, soft_max=30, precision=2, step=10, update=eng_edited)
    engine_ver: IntProperty(description="0: saved before the Engine and brakes step existed", default=0, min=0)
    eng_touched: BoolProperty(description="Friction or inertia were typed by hand. Off: they follow the torque of the preset", default=False)
    conv_stall: FloatProperty(name="Stall speed (rpm)", description="The speed the engine runs at when the vehicle stands and the pedal is down. In revolutions per minute", default=1400, min=200, max=8000, precision=0, step=1000, update=touch)
    conv_ratio: FloatProperty(name="Stall ratio", description="How much the converter multiplies the pull when the vehicle stands. 1 is nothing", default=1.9, min=1, max=5, precision=2, step=1, update=touch)
    conv_coupling: FloatProperty(name="Coupling ratio", description="Output speed over engine speed at which the converter stops multiplying and just carries on", default=.87, min=.3, max=1, precision=2, step=1, update=touch)
    conv_lockup: FloatProperty(name="Lock-up (km/h)", description="From this speed the converter is locked and carries the power without slip. In kilometres per hour", default=8, min=0, max=100, precision=0, step=100, update=touch)
    drag_area: FloatProperty(name="Air drag area (m²)", description="Frontal area times the drag coefficient, in square metres. More drag means a lower top speed on the road", default=6.2, min=.05, max=50, soft_max=15, precision=2, step=10, update=touch)
    max_steer: FloatProperty(name="Wheels turn up to °", default=37, min=1, max=60, precision=0, step=100, update=touch)
    steer_ratio: FloatProperty(name="Steering ratio (low is quick)", description="Lower steers quicker", default=12, min=4, max=40, precision=0, step=100, update=touch)
    fuel_tank: FloatProperty(name="Fuel tank (litres)", default=390, min=1, max=5000, precision=0, step=1000)
    payload: FloatProperty(name="Full load (kg)", description="The springs are set for this load", default=15000, min=0, max=200000, precision=0, step=50000, update=touch)
    auto_ride: BoolProperty(name="Set the springs for me", description="Works out how soft the springs are from the weight and the full load", default=True, update=touch)
    auto_brake: BoolProperty(name="Brakes from the weight", description="Works out the brakes from the weight of the vehicle and the size of its wheels", default=True, update=touch)
    park_auto: BoolProperty(name="Parking brake automatic", description="On: the parking brake is as strong as the stronger of the two axle brakes. Off: you type its strength", default=True, update=touch)
    park_brake: FloatProperty(name="Parking brake (Nm)", description="How hard the hand brake holds, in newton metres (Nm)", default=16000, min=0, max=600000, precision=0, step=10000, update=touch)
    sag: FloatProperty(name="Sinks when full", description="How far the springs give when the vehicle is full", default=.095, min=.02, max=.4, soft_max=.3, unit="LENGTH", precision=3, update=touch)
    static_front: FloatProperty(name="Front springs, softness", description="How far the empty vehicle presses its front springs. More is softer", default=.09, min=.005, max=.5, soft_max=.25, unit="LENGTH", precision=3, update=touch)
    static_rear: FloatProperty(name="Rear springs, softness", description="How far the empty vehicle presses its rear springs. More is softer", default=.04, min=.005, max=.5, soft_max=.25, unit="LENGTH", precision=3, update=touch)
    travel: FloatProperty(name="Wheels move up and down", description="How far a wheel can move up and down", default=.135, min=.01, max=.6, soft_min=.02, soft_max=.4, unit="LENGTH", precision=3, update=touch)
    damping: FloatProperty(name="Damping (low bounces)", description="Low bounces, high is stiff", default=.38, min=.05, max=1.5, soft_min=.1, soft_max=1.2, update=touch)
    brake_front: FloatProperty(name="Front brakes (Nm)", description="Braking torque of each front axle, in newton metres (Nm per axle)", default=16000, min=0, max=600000, precision=0, step=10000, update=touch)
    brake_rear: FloatProperty(name="Rear brakes (Nm)", description="Braking torque of each rear axle, in newton metres (Nm per axle)", default=16000, min=0, max=600000, precision=0, step=10000, update=touch)
    rings: IntProperty(name="Rings per side", default=4, min=2, max=8)
    place: StringProperty()                                  # the place that is open in step 6
    axle: IntProperty(min=0)                                 # and the axle in step 4
    light_keep: FloatProperty(name="Keep about", description="How much of the triangles stays. Hidden pieces go first, then small parts get simpler", default=70, min=15, max=100, precision=0, step=500, subtype="PERCENTAGE")
    light_before: BoolProperty()                             # the models from before are shown
    stretch_what: EnumProperty(name="Length of", items=[("ALL", "Whole vehicle", "Frame, bed and everything behind the cab"), ("BED", "Only the bed", "The frame stays as it is")], default="ALL")
    long: FloatProperty(name="Length (m)", description="Makes it longer or shorter. Wheels, cab and tanks keep their size", get=lambda s: long_get(s), set=lambda s, x: long_set(s, x), precision=2, step=10)
    axle_x: FloatProperty(name="Place along the vehicle (m)", description="Moves the whole axle: its wheels, beam, springs and the parts you added", get=axle_get, set=axle_set, precision=2, step=5)
    wheel_turns: FloatProperty(name="Steering wheel turns", description="From straight ahead to the end of the steering", default=1.75, min=.25, max=4, precision=2, step=25, update=touch)
    pressure: FloatProperty(name="Hydraulic pressure (bar)", default=320, min=10, max=350, precision=0, step=1000, update=touch)
    dirt: FloatProperty(name="Dirt (t per m³)", description="Weight of wet dirt, used to size the cylinders and for the playtest", default=1.9, min=.5, max=3, update=touch)
    source: StringProperty()
    kit: IntProperty()                                       # 9: opened or made with the kit 9 fields, so they say what is written
    controls: StringProperty(name="Controls of", description="The game machine whose controls it uses: pickup, loader, semi, truck, excavator, miniexcavator, crane, ctl. Empty: the usual one for its kind", maxlen=24, update=touch)
    mass_given: FloatProperty()                              # the weight an opened mod gave for the whole machine, kept while
    mass_sum: FloatProperty()                                # its parts still add up to this
    # an attachment, and the coupler it or a machine has
    coupler_kind: EnumProperty(name="Coupler", items=[("NONE", "None", "No attachment goes on it"), ("PINS", "Two pins", "Pin-on, like a loader's: two places"), ("PLATE", "Quick-attach plate", "One place")], default="NONE", update=touch)
    fits: StringProperty(name="Goes on machine", description="The file id of the machine this attachment fits", maxlen=40, update=touch)
    fits_version: IntProperty(name="Its version", description="The lowest version of that machine's mod", default=1, min=1, max=1000000000, update=touch)
    tool_kind: EnumProperty(name="Tool", items=[("NONE", "Not chosen", ""), ("bucket", "Bucket", "Digs, carries and dumps"), ("forks", "Forks", "Solid steel for now"), ("hook", "Hook", "Solid steel for now")], default="NONE", update=touch)
    tool_width: FloatProperty(name="Width (m)", default=0, min=0, max=25, precision=2, step=5, update=touch)
    tool_mass: FloatProperty(name="Weight (kg)", description="As the dealer shows it. Keep it the same as the part's weight", default=0, min=0, max=100000, precision=0, step=1000, update=touch)
    tool_struck: FloatProperty(name="Struck volume (m³)", default=0, min=0, max=100, precision=3, step=1, update=touch)
    tool_heap: FloatProperty(name="Heaped on top", description="Extra load when heaped, as a share of the struck volume: 0.4 is 40 percent more", default=0, min=0, max=5, precision=2, step=5, update=touch)
    tool_teeth: IntProperty(name="Teeth", description="0: a smooth edge. -1: not written", default=-1, min=-1, max=100, update=touch)
    tool_cavity: CollectionProperty(type=DDM_Point)
    tool_has_tip: BoolProperty(name="Teeth tips given", default=False, update=touch)
    tool_tip_x: FloatProperty(name="Teeth tips forward (m)", precision=3, step=1, update=touch)
    tool_tip_z: FloatProperty(name="Teeth tips up (m)", precision=3, step=1, update=touch)
    # actions of the work panel
    actions: CollectionProperty(type=DDM_Action)
    action_pick: IntProperty(min=0)
    # tracks. 0: not written
    trk_width: FloatProperty(name="Shoe width (m)", default=0, min=0, max=3, precision=3, step=1, update=touch)
    trk_yc: FloatProperty(name="Track middle from the centre (m)", description="Follows the track places when you move them", default=0, min=0, max=25, precision=3, step=1, update=touch)
    trk_xe: FloatProperty(name="Half length between end wheels (m)", description="Follows the track places when you move them", default=0, min=0, max=25, precision=3, step=1, update=touch)
    trk_re: FloatProperty(name="Half height of the track (m)", description="From the middle of an end wheel to the outer line of the track: as high as the track places sit above the ground", default=0, min=0, max=3, precision=3, step=1, update=touch)
    trk_belt: FloatProperty(name="Track thickness (m)", default=0, min=0, max=1, precision=3, step=1, update=touch)
    trk_roller_r: FloatProperty(name="Roller radius (m)", default=0, min=0, max=1, precision=3, step=1, update=touch)
    trk_rollers: StringProperty(name="Rollers at (m)", description="Where the lower rollers sit, from the middle of the track, forward positive, with commas between them", update=touch)
    trk_pitch: FloatProperty(name="Shoe pitch (m)", default=0, min=0, max=1, precision=4, step=.1, update=touch)
    trk_belly_l: FloatProperty(name="Belly length (m)", description="The flat underside of the undercarriage", default=0, min=0, max=25, precision=2, step=5, update=touch)
    trk_belly_w: FloatProperty(name="Belly width (m)", default=0, min=0, max=25, precision=2, step=5, update=touch)
    trk_belly_c: FloatProperty(name="Ground clearance (m)", default=0, min=0, max=5, precision=3, step=1, update=touch)
    trk_power: FloatProperty(name="Engine power (W)", default=0, min=0, max=2000000, precision=0, step=100000, update=touch)
    trk_rpm: FloatProperty(name="Governed speed (rpm)", default=0, min=0, max=12000, precision=0, step=1000, update=touch)
    trk_idle: FloatProperty(name="Idle (rpm)", default=0, min=0, max=5000, precision=0, step=1000, update=touch)
    trk_kmh_low: FloatProperty(name="Travel, low range (km/h)", default=0, min=0, max=60, precision=1, step=10, update=touch)
    trk_kmh_high: FloatProperty(name="Travel, high range (km/h)", default=0, min=0, max=60, precision=1, step=10, update=touch)
    trk_pull_kn: FloatProperty(name="Pull (kN)", default=0, min=0, max=2000, precision=0, step=100, update=touch)
    trk_travel_kw: FloatProperty(name="Travel power (kW)", default=0, min=0, max=2000, precision=0, step=100, update=touch)
    trk_links: IntProperty(name="Links on each side", description="How many links lie round one track, 12 to 120. 0: as many as the distance between shoes asks for", default=0, min=0, max=400, update=touch)
    trk_shoe: BoolProperty(name="No track in the model: use the game's own", description="A machine without a track gets plain dark shoes from the game. Switch it off if yours is meant to have none", default=True, update=touch)
    trk_show: BoolProperty(name="Show the whole track", description="Copies of the link all the way round, as the game lays them. Only to look at", default=True, update=restep)
    trk_at: FloatVectorProperty(size=2)                      # yc and xe of the places when they were last looked at
    tex_files: StringProperty()                              # the pictures of the machine's textures: {path: name of the text that holds them}, see build.tex_*
    levers: CollectionProperty(type=DDM_Lever)
    lever_pick: IntProperty(min=0)
    lever_open: StringProperty()                             # the lever that is open on the keys page
    tex_id: StringProperty(name="Livery id", description="1 to 20 small letters, figures, _ or -. Players' saves keep it: never change it once you have shared the mod", maxlen=20, default="my_paint")
    tex_name: StringProperty(name="Livery name", description="What the game's PAINT list shows, 1 to 40 letters", maxlen=40, default="My paint")
    tex_mapping: EnumProperty(name="Pictures wrap by", items=[("uv", "The model's UV map", "The first UV set of the model"), ("box", "Boxes", "Projected from each part's own sides: for a model without a UV map")], get=tex_mapping_get, set=tex_mapping_set)
    tex_tile: FloatProperty(name="One picture covers (m)", description="Box mapping only: how many metres one picture covers, 0.05 to 20", get=tex_tile_get, set=tex_tile_set, min=.05, max=20, precision=2, unit="LENGTH")
    tex_normal: EnumProperty(name="Normal pictures are", items=[("opengl", "OpenGL", "As glTF and Blender make them"), ("directx", "DirectX", "Green channel the other way round")], get=tex_normal_get, set=tex_normal_set)
    bake_size: EnumProperty(name="Picture size", description="How many pixels each side of the pictures has. Bigger is sharper and slower to make", items=[("512", "512", ""), ("1024", "1024", ""), ("2048", "2048", ""), ("4096", "4096", "")], default="1024", update=lambda s, c: _bake_touch())
    bake_samples: IntProperty(name="Samples", description="How carefully the shading is baked. More is smoother and slower", default=16, min=4, max=256, update=lambda s, c: _bake_touch())
    bake_wear: FloatProperty(name="Wear", description="How strong the wear layer is: 0 none, 1 normal, 2 heavy", default=1.0, min=0.0, max=2.0, precision=2, update=_bake_look)
    bake_dirt: FloatProperty(name="Dirt", description="How strong the dirt layer is: 0 none, 1 normal, 2 heavy", default=1.0, min=0.0, max=2.0, precision=2, update=_bake_look)
    bake_tpl: CollectionProperty(type=DDM_TplSlider)
    bake_amount_type: EnumProperty(name="Which", description="Which kind of wear or dirt the Apply buttons set", items=type_items)
    bake_amount_value: FloatProperty(name="Amount", description="0 none, 1 as it is, 2 double", default=1.0, min=0.0, max=2.0, precision=2)
    bake_amount_wear: FloatProperty(name="Wear of the chosen faces / parts", description="The wear the Apply button gives the selected faces (Edit Mode) or parts (Object Mode): 0 none, 1 normal, 2 heavy", default=1.0, min=0.0, max=2.0, precision=2)
    bake_amount_dirt: FloatProperty(name="Dirt of the chosen faces / parts", description="The dirt the Apply button gives the selected faces (Edit Mode) or parts (Object Mode): 0 none, 1 normal, 2 heavy", default=1.0, min=0.0, max=2.0, precision=2)
    bake_livery: BoolProperty(name="Livery layer", description="Makes the layer the player's paints go on", default=True, update=lambda s, c: _bake_touch())
    bake_inside_clean: BoolProperty(name="Clean inside", description="No wear and no dirt inside the cab and the bed", default=True, update=lambda s, c: _bake_touch())
    bake_use_template: BoolProperty(name="Use my template folder", description="Off: only the plain built-in steps and materials are used", default=True, update=lambda s, c: _bake_touch())
    bake_only_selected: BoolProperty(name="Only the selected parts", description="Bakes only the parts that are selected now", default=False, update=lambda s, c: _bake_touch())
    bake_kind: StringProperty(name="Kind", description="The material kind the buttons below give to the selected parts or faces", default="steel")
    deck: EnumProperty(name="Machines can drive onto it", items=[("AUTO", "Let the game decide", "A vehicle with ramps or tie-down rings is a deck, any other is not. Nothing is written"),
                                                                ("YES", "Yes", "Other machines can be driven onto its back and chained down"), ("NO", "No", "Not even with ramps or rings")], default="AUTO", update=touch)
    manifest: StringProperty()
    preview: StringProperty(name="Own picture", description="A PNG for the mod list. Leave it empty and the add-on takes one, 1024 x 512 is best", subtype="FILE_PATH")
    old_picture: StringProperty()
    keep_picture: BoolProperty(name="Keep the mod's own picture", default=False)
    show_lines: BoolProperty(name="Show markings", default=True, update=lambda s, c: restep(s, c))
    show_zones: BoolProperty(name="Show where Use works", description="Draws the places where the player presses Use on foot, what they reach and how big, and how far apart they must be. Sizes from the modding kit and from places seen in the game; the exact reach isn't published", default=True, update=lambda s, c: restep(s, c))
    pics_on: BoolProperty(name="Show the baked pictures", description="Shows the pictures of the mod (base, livery, wear, dirt) on the model in Material Preview. Only a picture, nothing of it goes into the mod", default=False, update=pics_changed)
    pics_livery: EnumProperty(name="Livery", description="Which livery of the mod the viewport shows", items=pics_livery_items, update=pics_livery_changed)
    pics_wear: FloatProperty(name="Wear in the viewport", description="How much of the wear picture shows (1 is the sheet's amount)", default=1.0, min=0.0, max=1.5, update=pics_values)
    pics_dirt: FloatProperty(name="Dirt in the viewport", description="How much of the dirt picture shows (1 is the sheet's amount)", default=1.0, min=0.0, max=1.5, update=pics_values)
    pics_base: BoolProperty(name="Base picture", description="Shows the machine's own colour, roughness and normal pictures. Off: only the plain colours of the materials under the livery, wear and dirt", default=True, update=pics_values)
    lights_on: BoolProperty(name="Show the lights", description="Shows how the lights look: lamp lenses glow and soft beams are drawn. Only a picture, nothing of it goes into the mod", default=False, update=lights_changed)
    lights_mode: EnumProperty(name="Which lights", items=[("ALL", "All lights", ""), ("HEAD", "Headlights", ""), ("TAIL", "Tail lights", ""), ("REVERSE", "Reversing lights", ""), ("WORK", "Work lights", ""), ("BEACON", "Beacons", "")], default="ALL", update=lights_changed)
    lights_beams: BoolProperty(name="Show the beams", description="Soft cones of light from the lamp places, and where they fall on the ground", default=True, update=lights_changed)
    lights_night: BoolProperty(name="Night view", description="Dims the 3D view's lighting so the lights stand out", default=False, update=lights_changed)
    lights_reach: FloatProperty(name="Beam reach", description="Makes all beams longer or shorter", default=1.0, min=.5, max=2.0, update=lambda s, c: _lights_redraw())
    seen: StringProperty()
    solid_fill: BoolProperty(name="See-through boxes", description="Fills the collision blocks and the dump area with colour. Off: only their edges", default=True, update=lambda s, c: restep(s, c))
    through: BoolProperty(name="Colour shows through other parts", description="The coloured wheels and cylinders always show, also behind other parts. Off: only where you can really see them", default=False, update=lambda s, c: restep(s, c))
    problems: CollectionProperty(type=DDM_Problem)
    checked: BoolProperty(default=False)
    tris: IntProperty()
    bodies: IntProperty()
    weight: FloatProperty()
    colour: FloatVectorProperty(name="Own colour", subtype="COLOR", size=3, min=0, max=1, default=(.012, .115, .135))
    colour_name: StringProperty(name="Colour name", default="My colour")
    playtest: BoolProperty(default=False)
    last_file: StringProperty()
    official: StringProperty()
    crew: CollectionProperty(type=DDM_Mate)
    step: EnumProperty(name="Step", items=[("START", "Start", "Ready vehicles, name, text and price", 0),
                                            ("PARTS", "Parts", "Say what each piece of the model is", 1),
                                            ("MOVE", "Hydraulics", "Hydraulics and moving parts: hinges and cylinders", 2),
                                            ("WHEELS", "Wheels", "Wheels, springs and weight; the tracks of a tracked machine, the tool of an attachment", 3),
                                            ("ENGINE", "Engine and brakes", "Engine, gearbox, brakes and steering", 4),
                                            ("PLACES", "Equipment", "Seat, dump area, lights and coupling", 5),
                                            ("KEYS", "Keys and functions", "Which keys work what, and what else the machine can do", 14),
                                            ("COLOURS", "Colours", "Paint", 6),
                                            ("SOLID", "Collision", "What other things bump into", 7),
                                            ("PLAY", "Playtest", "Drive it here", 8),
                                            ("OUT", "Export", "Check and export", 9),
                                            ("PAINTS", "Paints", "Body and trim colours", 10),
                                            ("STICKERS", "Stickers", "Pictures on the paint", 11),
                                            ("PIECES", "Pieces", "Your building blocks", 12),
                                            ("HULLS", "Collision", "What other things bump into", 13)], default="START", update=lambda s, c: restep(s, c))
    posing: BoolProperty(default=False)
    groups: CollectionProperty(type=DDM_Group)
    group_seq: IntProperty()
    solid_edit: PointerProperty(type=bpy.types.Object)       # the part whose collision is being edited
    solid_part: PointerProperty(type=bpy.types.Object)       # the part picked in the Collision step
    tab: EnumProperty(items=[("STEP", "This step", ""), ("PART", "Selected", ""), ("BUILD", "Add", ""), ("VIEW", "Settings", "")], default="STEP", update=lambda s, c: _redraw())
    ram_stop: BoolProperty(name="Only places where it can work", description="The ends of a cylinder only go where it would work in reality. Off: you can put them anywhere, and what can't work turns red", default=True)
    ram_follow: BoolProperty(name="Cylinder fits itself when I move its ends", description="Move a point of a cylinder, and its tube, rod and brackets fit themselves to it. Off: only the points move", default=True, update=followed)
    pose_block: BoolProperty(name="Parts block each other", description="The sliders stop where the collision block of a part hits another one, like in the game. Two parts joined by a hinge may overlap", default=True, update=posed)
    pose_steer: FloatProperty(name="Steer", description="Turns the wheels, to see if they touch anything. Only to look at", default=0, min=-100, max=100, precision=0, subtype="PERCENTAGE", update=posed, options={"SKIP_SAVE"})
    pose_ride: FloatProperty(name="Springs", description="Pushes the wheels up as far as the springs allow, or lets them hang. Only to look at", default=0, min=-100, max=100, precision=0, subtype="PERCENTAGE", update=posed, options={"SKIP_SAVE"})
    pose_rock: FloatProperty(name="Tilt the axles", description="Tips the axles that can rock. Only to look at", default=0, min=-100, max=100, precision=0, subtype="PERCENTAGE", update=posed, options={"SKIP_SAVE"})
    pose_roll: FloatProperty(name="Spin the wheels", description="Turns every wheel round its own axle, one whole turn. A wheel that wobbles isn't centred. Only to look at", default=0, min=-100, max=100, precision=0, subtype="PERCENTAGE", update=posed, options={"SKIP_SAVE"})
    pose_mode: EnumProperty(name="Steering", items=[("ALL", "All wheels", "Front and rear turn against each other: the tightest bend"), ("FRONT", "Front only", "The rear stays straight"), ("CRAB", "Crab", "All wheels the same way: it moves sideways")], default="ALL", update=posed)
    play_look: EnumProperty(name="Picture", items=[("FAST", "Solid", "Blender's plain view: starts at once and runs smoothly"), ("NICE", "Rendered", "Sun, sky and shadows. Needs a graphics card for games, and the first time up to half a minute")], default="FAST")
    play_ready: BoolProperty(name="With a ready tipper trailer", description="Puts a ready trailer on the track", default=True)
    play_hooked: BoolProperty(name="Trailers hooked on at the start", description="Off: you back up to the first trailer yourself and press H", default=True)


classes = (DDM_Gear, DDM_Point, DDM_Step, DDM_Action, DDM_Sticker, DDM_Livery, DDM_TplSlider, DDM_Piece, DDM_Object, DDM_Group, DDM_Lever, DDM_Problem, DDM_Mate, DDM_Scene)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.ddm = PointerProperty(type=DDM_Object)
    bpy.types.Scene.ddm = PointerProperty(type=DDM_Scene)
    bpy.types.Material.ddm_amounts = CollectionProperty(type=DDM_TplSlider)       # per-material amount of each type of wear and dirt


def unregister():
    del bpy.types.Object.ddm
    del bpy.types.Scene.ddm
    del bpy.types.Material.ddm_amounts
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
