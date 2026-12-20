# SPDX-License-Identifier: GPL-3.0-or-later
"""What the add-on remembers on the scene (the vehicle) and on each object (its job). Everything is saved inside the .blend."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty,
                       PointerProperty, StringProperty)

from . import rules

ROLES = [
    ("NONE", "Detail", "Just belongs to the part it hangs on"),
    ("FRAME", "Frame", "The main body: frame, engine, cab. Every vehicle has exactly one"),
    ("CAB", "Cab", "The cab. It is drawn as part of the frame"),
    ("STEERWHEEL", "Steering wheel", "Turns with the steering. Counts as one of the 24 parts"),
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
]
BODY = {"FRAME", "BED", "GATE", "MOVING", "WHEEL", "RAMMESH", "RAMOWN", "STEERWHEEL"}
MESHY = {"NONE", "CAB"}
HANDLES = {"HINGE", "RAM_A", "RAM_B", "LOAD", "COM", "SEAT", "CAM", "EXIT", "LAMP", "HITCH", "JACK", "TOW", "WINCH", "TIE", "OTHER"}

LEVER_ITEMS = [
    ("tip", "Tipping keys", "Trucks: hold R for up and F for down. Trailers: Page Up and Page Down from the seat of the towing vehicle"),
    ("boom", "I / K", "Keys I and K, right stick on a controller"),
    ("bucket", "L / J", "Keys L and J, right stick sideways on a controller"),
    ("steer", "Steering", "Bends an articulated machine"),
    ("aux1", "Extra 1", "No key is known for it in game 0.5.5"),
    ("aux2", "Extra 2", "No key is known for it in game 0.5.5"),
]


def touch(self, context):
    from . import live
    live.mark()


def _redraw():
    from . import view
    view.redraw()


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


def pulled(self, context):
    from . import moving
    if not moving._busy:
        self.pose_auto = False
    posed(self, context)


def posed(self, context):
    from . import moving
    moving.pose(context.scene)


def drive_changed(self, context):
    d = rules.DRIVES.get(self.drive)
    if d:
        for a, b in (("power_kw", "kw"), ("torque", "nm"), ("top_speed", "kmh"), ("max_steer", "steer"), ("steer_ratio", "ratio"), ("fuel_tank", "tank"),
                     ("damping", "damping"), ("travel", "travel")):
            setattr(self, a, d[b])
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
    mass: FloatProperty(name="Weight", description="Weight of this part in kg", default=500, min=5, max=500000, step=1000, precision=0, update=touch)
    fixed: StringProperty(options={"HIDDEN"})                # BED, GATE, DECK: was made as that, but stands still as a detail of the frame
    # hinge
    target: PointerProperty(name="Turns", type=bpy.types.Object, description="The part that turns on this hinge")
    axis: EnumProperty(name="Around", items=[("y", "Sideways (tips)", "Like a bed or a tailgate: the handle's green line"), ("z", "Upright (swings)", "Like a door: the handle's blue line"),
                                              ("x", "Lengthwise (rolls)", "The handle's red line")], default="y", update=touch)
    lo: FloatProperty(name="From", description="Lowest angle in degrees. 0 is how you modelled it", default=-48, min=-180, max=180, precision=1, step=100, update=touch)
    hi: FloatProperty(name="To", description="Highest angle in degrees. 0 is how you modelled it", default=0, min=-180, max=180, precision=1, step=100, update=touch)
    start: FloatProperty(name="Starts at", default=0, min=-180, max=180, precision=1)
    # tailgate
    gate: EnumProperty(name="Tailgate", items=[("GAME", "Opens by itself", "The game's own tailgate: shut and latched until the bed has tipped far enough, then it hangs open"),
                                               ("FREE", "Swings freely", "Hangs loose on its hinge all the time and is solid")], default="GAME", update=touch)
    gate_max: FloatProperty(name="Opens at most", default=100, min=10, max=150, precision=0, update=touch)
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
    away: BoolProperty(name="Turn it the other way", description="The wheel's zero point faces away from the driver. In game 0.5.5 this is what turned the right way in a test. Change it if yours turns wrong in the game", default=True, update=touch)
    # ramp
    ramp: BoolProperty(name="Loading ramp", description="The game folds it down and up by itself: on foot, press Use behind it. It needs no cylinder", default=False, update=touch)
    ramp_speed: FloatProperty(name="Degrees per second", default=24, min=3, max=90, precision=0, step=100, update=touch)
    ramp_nm: FloatProperty(name="Strength (Nm)", description="0: worked out from its weight", default=0, min=0, max=500000, precision=0, step=50000, update=touch)
    jack_travel: FloatProperty(name="Winds up by", description="On foot at the leg, Use winds the drawbar up this far. 0: a leg that doesn't wind", default=.25, min=0, max=.6, unit="LENGTH", precision=2, update=touch)
    winch_kn: FloatProperty(name="Pull (kN)", description="10 kN hold about one tonne", default=60, min=1, max=300, precision=0, step=500, update=touch)
    winch_rope: FloatProperty(name="Rope", default=20, min=2, max=60, unit="LENGTH", precision=1, update=touch)
    winch_speed: FloatProperty(name="Rope speed (m/s)", default=.15, min=.02, max=.6, precision=2, step=2, update=touch)
    # cylinder
    partner: PointerProperty(type=bpy.types.Object)
    heavy: PointerProperty(type=bpy.types.Mesh)              # the model before it was made lighter, see lighter.py
    axle_of: PointerProperty(type=bpy.types.Object)          # a wheel of the axle this part moves along with
    axle_in: EnumProperty(items=[("AUTO", "By its place", ""), ("YES", "Yes", ""), ("NO", "No", "")], default="AUTO")
    lever: EnumProperty(name="Keys", items=LEVER_ITEMS, default="tip", update=touch)
    flip: BoolProperty(name="Swap the keys", description="Turns the two directions round", update=touch)
    auto_size: BoolProperty(name="Work out the size", description="Picks a bore that lifts a heaped load with plenty to spare", default=True, update=touch)
    bore: FloatProperty(name="Bore", default=.15, min=.01, max=.6, unit="LENGTH", precision=3, update=touch)
    rod: FloatProperty(name="Rod", default=.10, min=.005, max=.5, unit="LENGTH", precision=3, update=touch)
    seconds: FloatProperty(name="Seconds for the whole way", default=8, min=.2, max=60, precision=1, update=touch)
    tube_r: FloatProperty(name="Tube, half its thickness", description="Radius of the drawn tube", default=.1, min=.01, max=.5, unit="LENGTH", precision=3, update=touch)
    draw_ram: BoolProperty(name="Draw it for me", description="Makes a tube and a shiny rod. Uses two of the 24 parts", default=True, update=touch)
    rod_r: FloatProperty(name="Rod, half its thickness", description="Radius of the drawn rod", default=0, min=0, max=.5, unit="LENGTH", precision=3, update=touch)
    stages: IntProperty(name="Stages", description="How many sections of the rod slide out one after the other. 0: as many as it needs", default=0, min=0, max=5, update=touch)
    why: StringProperty()                                    # why this cylinder would not work, see reach.py
    held: StringProperty()                                   # why its end was stopped
    brackets: BoolProperty()                                 # files from before 1.7, see follow.py
    mount: EnumProperty(name="Held by", items=[("NONE", "Nothing / already modelled", "No bracket is modelled here"),
                                               ("PIN", "Turning pin", "Two ears with a pin. This end swings freely, like on nearly every real cylinder"),
                                               ("BALL", "Ball joint", "A ball in a cup. Turns in every direction"),
                                               ("FIXED", "Fixed, can't turn", "Bolted to the part. Only for cylinders that push in a nearly straight line, the other end has to turn")], default="NONE", update=touch)
    mount_size: FloatProperty(name="Bracket size", description="1 fits the thickness of the tube", default=1, min=.3, max=4, precision=2, step=5, update=touch)
    pin_size: FloatProperty(name="Pin or ball size", description="1 fits the thickness of the tube", default=1, min=.3, max=2, precision=2, step=5, update=touch)
    known: FloatVectorProperty(size=27)
    model: BoolProperty(name="Model the hinge for me", description="Ears, a pin and straps that reach to both parts. They follow when you move the hinge", default=False, update=touch)
    own_tube: PointerProperty(name="Own tube", type=bpy.types.Object, description="Your own model of the tube")
    own_rod: PointerProperty(name="Own rod", type=bpy.types.Object, description="Your own model of the rod")
    closed: FloatProperty(default=0)
    stroke: FloatProperty(default=0)
    # places
    lamp: EnumProperty(name="Kind", items=[("head", "Headlight", ""), ("tail", "Tail light", ""), ("reverse", "Reversing light", ""), ("work", "Work light", ""), ("beacon", "Beacon", "")], default="head", update=touch)
    hitch: EnumProperty(name="Coupling", items=[("ball", "Ball", "Cup on a tow ball"), ("eye", "Ring", "A ring on a pin or hook")], default="eye", update=touch)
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
    posed: BoolProperty(default=False)
    pose_auto: BoolProperty(default=False)                   # a tailgate that hangs open by itself, nobody pulled its slider
    rest: FloatVectorProperty(size=16)
    shown: FloatVectorProperty(size=16)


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
    kind: EnumProperty(name="This is a", items=[("wheeled", "Truck or tractor", "Has an engine and a driver"), ("trailer", "Trailer", "Is pulled, has no engine and no seat")], default="wheeled", update=touch)
    name: StringProperty(name="Name", description="The name players see", default="My Truck", maxlen=60, update=name_changed)
    mod_id: StringProperty(name="File id", description="4 to 40 small letters, figures and _. Never change it once you have shared the mod", default="my_truck", maxlen=40, update=touch)
    auto_id: BoolProperty(name="Make it from the name", default=True, update=name_changed)
    author: StringProperty(name="Made by", description="Shown to players. Leave it empty if you like", maxlen=40, update=touch)
    text: StringProperty(name="Description", description="The game shows the first 600 letters", maxlen=2000, update=touch)
    version: IntProperty(name="Version", description="Raise it each time you share a new version", default=1, min=1, max=1000000000)
    price: IntProperty(name="Price", default=90000, min=0, max=5000000)
    shelf: EnumProperty(name="Drawing in the catalog", items=[(k, v, "") for k, v in (("truck", "Truck"), ("pickup", "Pickup"), ("rigid", "Haul truck"), ("tractor", "Tractor"), ("semi", "Semi"), ("adt", "Articulated truck"), ("loader", "Loader"), ("trailer", "Trailer"))], default="truck")
    drive: EnumProperty(name="Engine and gearbox", items=[(k, v["label"], "") for k, v in rules.DRIVES.items()] + [("OWN", "From the opened mod", "Keeps the numbers of the mod you opened")], default="HEAVY", update=drive_changed)
    auto_drive: BoolProperty(name="Choose the engine for me", description="Picks engine, gearbox and load by the weight and the bed", default=False, update=touch)
    power_kw: FloatProperty(name="Power (kW)", default=480, min=1, max=2000, precision=0, step=1000, update=touch)
    torque: FloatProperty(name="Torque (Nm)", default=3200, min=10, max=50000, precision=0, step=5000, update=touch)
    top_speed: FloatProperty(name="Top speed (km/h)", default=89, min=3, max=250, precision=0, step=500, update=touch)
    max_steer: FloatProperty(name="Wheels turn up to °", default=37, min=1, max=60, precision=0, step=100, update=touch)
    steer_ratio: FloatProperty(name="Steering ratio (low is quick)", description="Lower steers quicker", default=12, min=4, max=40, precision=0, step=100, update=touch)
    fuel_tank: FloatProperty(name="Fuel tank (litres)", default=390, min=1, max=5000, precision=0, step=1000)
    payload: FloatProperty(name="Full load (kg)", description="The springs are set for this load", default=15000, min=0, max=200000, precision=0, step=50000, update=touch)
    auto_ride: BoolProperty(name="Set springs and brakes for me", default=True, update=touch)
    sag: FloatProperty(name="Sinks when full", description="How far the springs give when the vehicle is full", default=.095, min=.02, max=.4, soft_max=.3, unit="LENGTH", precision=3, update=touch)
    static_front: FloatProperty(name="Front springs, softness", description="How far the empty vehicle presses its front springs. More is softer", default=.09, min=.005, max=.5, soft_max=.25, unit="LENGTH", precision=3, update=touch)
    static_rear: FloatProperty(name="Rear springs, softness", description="How far the empty vehicle presses its rear springs. More is softer", default=.04, min=.005, max=.5, soft_max=.25, unit="LENGTH", precision=3, update=touch)
    travel: FloatProperty(name="Wheels move up and down", description="How far a wheel can move up and down", default=.135, min=.01, max=.6, soft_min=.02, soft_max=.4, unit="LENGTH", precision=3, update=touch)
    damping: FloatProperty(name="Damping (low bounces)", description="Low bounces, high is stiff", default=.38, min=.05, max=1.5, soft_min=.1, soft_max=1.2, update=touch)
    brake_front: FloatProperty(name="Front brakes (Nm per axle)", default=16000, min=0, max=300000, precision=0, step=10000)
    brake_rear: FloatProperty(name="Rear brakes (Nm per axle)", default=16000, min=0, max=300000, precision=0, step=10000)
    rings: IntProperty(name="Rings per side", default=4, min=2, max=8)
    place: StringProperty()                                  # the place that is open in step 5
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
    manifest: StringProperty()
    preview: StringProperty(name="Own picture", description="A PNG for the mod list. Leave it empty and the add-on takes one, 1024 x 512 is best", subtype="FILE_PATH")
    old_picture: StringProperty()
    keep_picture: BoolProperty(name="Keep the mod's own picture", default=False)
    show_lines: BoolProperty(name="Show markings", default=True, update=lambda s, c: restep(s, c))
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
    step: EnumProperty(name="Step", items=[("START", "Start", "Ready vehicles, name, text and price"), ("PARTS", "Parts", "Say what each piece of the model is"), ("MOVE", "Hydraulics", "Hydraulics and moving parts: hinges and cylinders"),
                                            ("WHEELS", "Wheels", "Wheels, weight and engine"), ("PLACES", "Equipment", "Seat, dump area, lights and coupling"), ("COLOURS", "Colours", "Paint"),
                                            ("SOLID", "Collision", "What other things bump into"), ("PLAY", "Playtest", "Drive it here"), ("OUT", "Export", "Check and export"), ("PAINTS", "Paints", "Body and trim colours"), ("STICKERS", "Stickers", "Pictures on the paint"), ("PIECES", "Pieces", "Your building blocks"), ("HULLS", "Collision", "What other things bump into")], default="START", update=lambda s, c: restep(s, c))
    posing: BoolProperty(default=False)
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


classes = (DDM_Sticker, DDM_Livery, DDM_Piece, DDM_Object, DDM_Problem, DDM_Mate, DDM_Scene)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.ddm = PointerProperty(type=DDM_Object)
    bpy.types.Scene.ddm = PointerProperty(type=DDM_Scene)


def unregister():
    del bpy.types.Object.ddm
    del bpy.types.Scene.ddm
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
