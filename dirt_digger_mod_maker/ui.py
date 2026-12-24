# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel in the sidebar: one numbered step after the other."""
import bpy
from bpy.utils import previews

from . import axles, baking, blockedit, blocks, build, cut, engine, keys, land, lighter, livery, make, moving, ops, pages, points, rules, shelf, stretch, track, view
from . import groups as grp
from .model import Vehicle, owner, up, wheel_centre
from .props import ROLES

ROLE = dict({a: b for a, b, _ in ROLES}, FIXED="Fixed bed")


def wrap(layout, text, context, icon="NONE", less=0):
    """Text over several lines, as wide as the panel."""
    if hasattr(layout, "wrapped"):                           # the panel in the view measures its own text
        return layout.wrapped(text, icon, less)
    k = context.preferences.system.ui_scale if context.preferences else 1
    n = max(16, int(((context.region.width if context.region else 300) / k - 46 - less) / 6.1))
    c = layout.column(align=True)
    c.scale_y = .9
    line, first = "", True
    for w in text.split() + [None]:
        if w is None or len(line) + len(w) + 1 > n:
            c.label(text=line, icon=icon if first else ("BLANK1" if icon != "NONE" else "NONE"))
            first, line = False, w or ""
        else:
            line = (line + " " + w).strip()
    return c


def fold(l, key, title, closed=False):
    """A part of the menu that opens and shuts. Returns its inside, or None while it is shut."""
    head, c = l.panel(key, default_closed=closed)
    head.label(text=title)
    return c


def next_step(scene):
    """One sentence about what to do next."""
    s, v = scene.ddm, Vehicle(scene)
    stop = [p for p in s.problems if p.level == "STOP"]
    if s.mod != "VEHICLE":
        return "%s before it can go into the game:" % ("One thing is missing" if len(stop) == 1 else "%d things are missing" % len(stop)) if stop else "Ready for the game. Export it, or put it into your game."
    if v.frame is None:
        return "Click the main body of your model and press \"Frame\" in %s." % view.at(scene, "PARTS")
    if rules.rolls(s.kind) and len(v.wheels()) < 2:
        return "Select the wheels (hold Shift) and press \"Wheel\" in %s." % view.at(scene, "PARTS")
    if stop:
        return "%s before it can go into the game:" % ("One thing is missing" if len(stop) == 1 else "%d things are missing" % len(stop))
    return "Ready for the game. Take it for a drive, then export it." if rules.rolls(s.kind) else "Ready for the game. Try its moving parts, then export it."


class Side:
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Dirt Digger"


class Step(Side):
    """One step. Only the one that is picked at the top is shown, so nobody has to scroll."""
    step = ""
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return s.active and not s.playtest and s.step == cls.step


TITLES = {"START": "Start", "PARTS": "What is what", "MOVE": "Hydraulics and moving parts", "WHEELS": "Wheels, springs, weight", "ENGINE": "Engine and brakes", "PLACES": "Equipment", "KEYS": "Keys and functions",
          "COLOURS": "Colours", "SOLID": "Collision", "PLAY": "Playtest", "OUT": "Check and export", "PAINTS": "Paints", "STICKERS": "Stickers", "PIECES": "Your pieces", "HULLS": "Collision"}


def title(scene):
    """The heading of the step that is open, with its number."""
    s = scene.ddm
    name = {"tracked": "Tracks", "attachment": "Tool"}.get(s.kind, TITLES["WHEELS"]) if s.step == "WHEELS" and s.mod == "VEHICLE" else TITLES[s.step]
    return name if s.step == "OUT" else "%d  %s" % (view.number(scene, s.step), name)


ICONS = {"START": "HOME", "PARTS": "OBJECT_DATA", "MOVE": "CON_ROTLIKE", "WHEELS": "MESH_TORUS", "ENGINE": "AUTO", "PLACES": "EMPTY_AXIS", "KEYS": "EVENT_K", "COLOURS": "BRUSH_DATA", "SOLID": "MESH_ICOSPHERE", "PLAY": "PLAY", "OUT": "PACKAGE", "PAINTS": "BRUSH_DATA", "STICKERS": "IMAGE_DATA", "PIECES": "MESH_CUBE", "HULLS": "MESH_ICOSPHERE"}


class DDM_PT_steps(Side, bpy.types.Panel):
    bl_label = "Steps"
    bl_order = 0
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and not context.scene.ddm.playtest

    def draw(self, context):
        l, s = self.layout, context.scene.ddm
        n = sum(p.level == "STOP" for p in s.problems)
        g = l.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
        g.scale_y = 1.4
        for i, (k, t) in enumerate(view.steps(context.scene)):
            g.prop_enum(s, "step", k, text="%d %s" % (i + 1, t))
        if s.posing:
            l.operator("ddm.rest", icon="LOOP_BACK")
        elif n and s.step not in ("START", "OUT"):
            l.label(text="%d thing%s missing, see 1 Start" % (n, "" if n == 1 else "s"), icon="ERROR")
        head, c = l.panel("ddm_seen", default_closed=True)
        head.label(text="What you see", icon="HIDE_OFF")
        if c:
            what_you_see(c, context)
        head, c = l.panel("ddm_build", default_closed=True)
        head.label(text="Build", icon="MOD_BUILD")
        if c:
            build_tools(c, context)
        l.separator(type="LINE")
        l.label(text=title(context.scene), icon=ICONS[s.step])


def what_you_see(l, context):
    s, on, p = context.scene.ddm, view.layers(context.scene), view.prefs()
    if p:
        c = fold(l, "ddm_v_menu", "Menu")
        if c:
            c.label(text="Width, or pull the menu's edge:")
            r = c.row(align=True)
            for n, t in ((240, "Small"), (300, "Normal"), (400, "Wide"), (520, "Extra")):
                r.operator("ddm.width", text=t, depress=abs(p.wide - n) < 5).to = n
            c.prop(p, "wide", text="Exact width", slider=True)
            c.prop(p, "big", text="Text size", slider=True)
            r = c.row(align=True)
            r.prop(p, "side", expand=True)
    if view.switches(context.scene):
        c = fold(l, "ddm_v_marks", "Names and lines on the model")
        if c:
            c.label(text="In this step show:")
            g = c.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            for k, t, ic in view.switches(context.scene):
                g.operator("ddm.see", text=t, icon=ic, depress=k in on).what = k
            r = c.row(align=True)
            for k, t in (("ALL", "All"), ("NOTHING", "None"), ("NEEDED", "As usual")):
                r.operator("ddm.see", text=t).what = k
            c.prop(s, "solid_fill")
            if s.mod == "VEHICLE":
                c.prop(s, "show_zones")
                c.label(text="Coloured wheels and cylinders:")
                r = c.row(align=True)
                r.operator("ddm.see", text="Always", depress=s.through).what = "THROUGH"
                r.operator("ddm.see", text="Only in sight", depress=not s.through).what = "INSIGHT"
    if p:
        c = fold(l, "ddm_v_more", "More", True)
        if c:
            c.prop(p, "bar", text="Buttons at the bottom")
            c.prop(p, "menu")
            c.prop(context.preferences.view, "ui_scale", text="Size of all of Blender")


class DDM_OT_width(bpy.types.Operator):
    """Makes the menu this wide"""
    bl_idname = "ddm.width"
    bl_label = "Menu width"
    bl_options = {"INTERNAL"}
    to: bpy.props.IntProperty(default=300)

    def execute(self, context):
        p = view.prefs()
        if p:
            p.wide = self.to
        return {"FINISHED"}


# ---------------------------------------------------------------- equipment: only one place is open at a time
def place_name(role, lamp=""):
    return dict(points.LAMPS).get(lamp) or points.NAMES[role]


def point_op(l, role, lamp, how, text, **k):
    q = l.operator("ddm.point", text=text, **k)
    q.role, q.lamp, q.how = role, lamp, how


NOTES = {"TRACK": "The four ends of the tracks: the middle of each end wheel.", "COUPLER": "Where an attachment meets the machine.", "EDGE": "The two ends of the bucket's cutting edge.",
         "FIFTH": "The fifth wheel: the middle of its jaws, on the top of its plate."}


def place_box(l, context, h):
    """The settings of one place."""
    d, role = h.ddm, h.ddm.role
    lamp = d.lamp if role == "LAMP" else ""
    if role == "LOAD":
        return dump_box(l, context)
    c = l.column(align=True)
    if role == "TIE":
        r = c.row(align=True)
        r.prop(context.scene.ddm, "rings")
        point_op(r, role, lamp, "ROWS", "Place in rows")
    for k in {"WINCH": ("winch_kn", "winch_rope", "winch_speed"), "JACK": ("jack_travel", "jack_stow"), "TOW": ("tow",), "HITCH": ("hitch",), "LAMP": ("lamp",), "FIFTH": ("fifth_pitch", "fifth_roll")}.get(role, ()):
        c.prop(d, k)
    if role == "LAMP":
        c.prop(d, "group")
        wrap(c, "A group name takes the lamps off F7: a Lights function switches them instead.", context, "INFO", 8)
    if role == "HITCH" and d.hitch == "kingpin":
        wrap(c, "A semi trailer: the pin sits under the coupler plate, a little higher than a tractor's fifth wheel. Add a support leg (landing legs).", context, "INFO", 8)
    if role in NOTES:
        wrap(c, NOTES[role], context, "INFO", 8)
        if role == "TRACK":
            c.operator("ddm.tracks_measure", text="Measure from the model", icon="MODIFIER")
        elif role == "COUPLER":
            pages.coupler_box(c, context, Vehicle(context.scene))
        elif role == "EDGE":
            c.operator("ddm.edges", text="Place them again")
        return
    if role == "JACK":
        jack_leg_box(c, context)
    c = l.column(align=True)
    point_op(c, role, lamp, "MODEL", "Put a ready model here")
    point_op(c, role, lamp, "LINK", "Use the model I selected")
    if d.partner:
        point_op(c, role, lamp, "FREE", "Let go of its model")


def jack_leg_box(l, context):
    """The support leg's inner tube and foot as a part of its own, so it slides when the leg is wound."""
    leg = Vehicle(context.scene).one("JACKLEG")
    l.separator()
    if leg is not None:
        l.label(text="Moving leg: \"%s\"" % leg.name, icon="CHECKMARK")
        l.operator("ddm.jack_leg", text="Make it a detail again").undo = True
    else:
        l.operator("ddm.jack_leg", icon="CON_LOCLIKE")
        wrap(l, "Select the leg's inner tube and foot first. It then slides down and up when the leg is wound. Keep the outer tube in the frame, and make the inner tube long enough to stay inside it. It counts as one of the 24 parts.", context, "INFO", 8)


def deck_row(l, context):
    """Can machines be driven onto this vehicle?"""
    c = l.column(align=True)
    c.prop(context.scene.ddm, "deck")
    wrap(c, "A vehicle with ramps or tie-down rings is a deck by itself. Say yes for a flatbed that carries machines without them. The deck and the ramps need flat collision shapes where the wheels run.", context, "INFO", 8)


def keys_table(l, context):
    """The kit's table: which keys the game puts on a lever by its name."""
    c = l.column(align=True)
    for lever, other, keys, pad in rules.DEFAULT_KEYS:
        c.label(text="%s: %s" % (lever, keys))
        c.label(text="  also %s. Controller: %s" % (other, pad))
    wrap(l, rules.MACHINE_KEYS, context, "INFO", 8)
    wrap(l, "Two levers can't share a key: the first by name keeps it, the next go on spare keys with no stick (Insert / Delete, then the number pad).", context, "NONE", 8)


def keys_link(l, context):
    """To the page where the keys are set."""
    if "KEYS" in dict(view.steps(context.scene)):
        l.operator("ddm.step", text="Keys and functions (%s)" % view.at(context.scene, "KEYS"), icon="EVENT_K").to = "KEYS"


def tex_row(l, b, layer, kind, text, index=-1):
    """One picture of a layer: its file, and the buttons to take another or none."""
    d = b.get(layer) if index < 0 else (b.get("liveries") or [])[index]
    v = d.get(kind) if isinstance(d, dict) else None
    r = l.row(align=True)
    have = isinstance(v, str)
    r.label(text="%s: %s" % (text, v[9:] if have and v.startswith("textures/") else v if have else "%g" % v if isinstance(v, (int, float)) and not isinstance(v, bool) else "none"))
    q = r.operator("ddm.tex_add", text="", icon="FILEBROWSER")
    q.layer, q.kind, q.index = layer, kind, index
    if have or isinstance(v, (int, float)) and kind != "color":
        q = r.operator("ddm.tex_remove", text="", icon="X")
        q.layer, q.kind, q.index = layer, kind, index


def pictures_box(l, context):
    """Baked pictures instead of flat colours (kit 7, the sheet's textures)."""
    sc = context.scene
    s = sc.ddm
    b, have = build.tex_block(sc), build.tex_list(sc)
    from . import picview
    picview.box(l, context)
    wrap(l, "Pictures instead of flat colours. The game lays up to four layers over each other: the machine, its liveries (paints the player can swap), wear and dirt. Opened mods keep their pictures.", context, "NONE", 8)
    wrap(l, "Limits: PNG or JPEG, each side 4 to 4096 and a power of two (256, 512, 1024, 2048, 4096), 48 MB a picture, 120 megapixels in all, 16 paints, 6 liveries, names a-z 0-9 _ -. A picture that breaks a rule is left out in the game, and the paint there stays flat.", context, "INFO", 8)
    if not isinstance(b.get("base"), dict):
        q = l.operator("ddm.tex_add", text="Add the machine's colour picture", icon="FILEBROWSER")
        q.layer, q.kind, q.index = "base", "color", -1
        if b:
            wrap(l, "The pictures here have no colour picture for the machine, so the game leaves them out.", context, "ERROR", 8)
        return
    n = sum(x[1] for x in have.values())
    mp = sum(x[2] * x[3] for x in have.values()) / 1e6
    l.label(text="%d picture%s kept, %.1f MB, %.1f megapixels" % (len(have), "" if len(have) == 1 else "s", n / 1048576, mp), icon="IMAGE_DATA")
    g = l.box()
    g.label(text="Machine")
    for k, t in (("color", "Colour"), ("roughness", "Roughness"), ("normal", "Normal")):
        tex_row(g, b, "base", k, t)
    if isinstance(b["base"].get("metallic"), (int, float)):
        tex_row(g, b, "base", "metallic", "Metallic")
    for layer, t in (("wear", "Wear"), ("dirt", "Dirt")):
        g = l.box()
        g.label(text="%s%s" % (t, "" if isinstance(b.get(layer), dict) else ": none"))
        if isinstance(b.get(layer), dict):
            tex_row(g, b, layer, "color", "Colour")
            g.label(text="Shows %g of the full amount" % b[layer].get("amount", 1) if isinstance(b[layer].get("amount", 1), (int, float)) else "")
            g.operator("ddm.tex_remove", text="Take away", icon="X").layer = layer
        else:
            q = g.operator("ddm.tex_add", text="Add a %s picture" % t.lower(), icon="ADD")
            q.layer, q.kind = layer, "color"
    L = b.get("liveries") if isinstance(b.get("liveries"), list) else []
    g = l.box()
    g.label(text="Liveries: %d of %d" % (len(L), rules.TEX_MAX_LIVERIES))
    for i, x in enumerate(L):
        if isinstance(x, dict):
            c = g.box()
            c.label(text="%s  (%s)" % (x.get("name"), x.get("id")), icon="COLOR")
            tex_row(c, b, "livery", "color", "Colour", i)
            tex_row(c, b, "livery", "roughness", "Roughness", i)
            q = c.operator("ddm.tex_remove", text="Take away", icon="X")
            q.layer, q.index = "livery", i
    if len(L) < rules.TEX_MAX_LIVERIES:
        g.prop(s, "tex_id")
        g.prop(s, "tex_name")
        q = g.operator("ddm.tex_add", text="Add a livery with this picture", icon="ADD")
        q.layer, q.kind, q.index = "livery", "color", -1
    c = l.column(align=True)
    c.prop(s, "tex_mapping", expand=True)
    if s.tex_mapping == "box":
        c.prop(s, "tex_tile")
    c.prop(s, "tex_normal", expand=True)
    m = b.get("materials")
    l.label(text="Pictures go on: %s" % (", ".join(str(x) for x in m)[:70] if isinstance(m, list) and m else "every paint"))
    r = l.row(align=True)
    r.operator("ddm.tex_materials", text="Every paint").what = "ALL"
    r.operator("ddm.tex_materials", text="Paints of the selected").what = "SELECTED"
    wrap(l, "Glass, lamps, mirrors, chrome and rubber never get pictures. The numbers for roughness, metallic and amount stay as they are in the sheet.", context, "NONE", 8)
    l.operator("ddm.tex_remove", text="Remove all pictures", icon="TRASH").layer = "all"


def places(l, context, E, add=True):
    """Places that are there as a list, the picked one open. Below what can be added."""
    sc, o = context.scene, context.object
    H = {e: points.have(sc, *e) for e in E}
    cur = next((e for e in E if o and o.select_get() and o in H[e]), None) or next((e for e in E if H[e] and "%s %s" % e == sc.ddm.place), None)
    c = l.column(align=True)
    for e in E if add else ():
        if H[e]:
            point_op(c, *e, "PLACE", place_name(*e) + (" (%d)" % len(H[e]) if e[0] == "TIE" else ""), icon="CHECKMARK", depress=e == cur)
            if e == cur:
                place_box(c.box(), context, o if o in H[e] else H[e][0])
    miss = [e for e in E if not H[e]]
    if miss:
        g = l.grid_flow(columns=2, even_columns=True, align=True)
        for e in miss:
            point_op(g, *e, "PLACE", "+ " + place_name(*e))


def groups(s):
    """[(key, title, [(role, lamp)])] of everything that can be put on this kind of vehicle."""
    have = points.ONLY[s.kind]
    lamps = [("LAMP", k) for k, _ in points.LAMPS if s.kind != "trailer" or k in points.BACK]
    out = [("seat", "Driver" if rules.has_seat(s.kind) else "Coupling", [(r, "") for r in ("SEAT", "CAM", "EXIT", "HITCH", "JACK") if r in have]),
           ("work", "Coupler, tool and tracks" if s.kind != "wheeled" else "Coupler, edges and fifth wheel", [(r, "") for r in ("TRACK", "COUPLER", "EDGE", "FIFTH") if r in have]),
           ("load", "Load, winch and towing", ([("LOAD", "")] if rules.has_bed(s.kind) else []) + [(r, "") for r in ("TIE", "WINCH", "TOW") if r in have]), ("lamp", "Lights, always a pair", lamps)]
    return [g for g in out if g[2]]


def ramp_ui(l, p):
    """A part the game folds down by itself."""
    c = l.column(align=True)
    c.prop(p.ddm, "ramp", toggle=True)
    if p.ddm.ramp:
        r = c.row(align=True)
        r.prop(p.ddm, "ramp_speed")
        r.prop(p.ddm, "ramp_nm")
        deck_row(l, bpy.context)


def dump_box(l, context):
    """The place the dirt lies in, and where it runs out."""
    s, v = context.scene.ddm, Vehicle(context.scene)
    h = v.one("LOAD")
    if h is None:
        return
    b = l.column(align=True)
    b.label(text="Holds %.1f m³. Move: G, size: S" % v.volume())
    b.operator("ddm.dump_fit")
    b.label(text="Click an edge on the model:")
    g = b.grid_flow(columns=2, even_columns=True, align=True)
    for k, t in (("FLOOR", "Floor"), ("TOP", "Top edge"), ("REAR", "Rear edge"), ("FRONT", "Front wall")):
        g.operator("ddm.pick", text=t).what = k
    b.prop(h.ddm, "tail_open")
    b.prop(h.ddm, "tail_lip")
    b.prop(s, "dirt")
    b = l.column(align=True)
    point_op(b, "LOAD", "", "MODEL", "Put a ready tub here")
    point_op(b, "LOAD", "", "LINK", "Fit it to the bed I selected")


def build_tools(l, context):
    """Everything to build a vehicle from nothing."""
    sc, o = context.scene, context.object
    s, v = sc.ddm, Vehicle(sc)
    if s.mod == "PAINT":
        return sticker_adds(l, context)
    if s.mod == "BLOCKS":
        return piece_adds(l, context)
    if v.frame is None:
        wrap(l, "Add a frame, or model the main body yourself, select it and press Frame.", context, "FORWARD")
    c = fold(l, "ddm_b_piece", "Ready pieces")
    if c:
        g = c.grid_flow(columns=2, even_columns=True, align=True)
        g.scale_y = 1.15
        for k in rules.pieces(s.kind):
            if k == "FRAME" and v.frame or k != "FRAME" and not v.frame and s.kind != "attachment":
                continue
            g.operator("ddm.add", text=make.KINDS[k], icon="ADD").kind = k
    if v.frame:
        c = fold(l, "ddm_b_point", "Equipment")
        if c:
            E = [e for _, _, q in groups(s) for e in q]
            if all(points.have(sc, *e) for e in E):
                c.label(text="Everything is there, see %s" % view.at(context.scene, "PLACES"))
            places(c, context, E, False)
    c = fold(l, "ddm_b_shelf", "My parts shelf")
    if c:
        shelf.panel(c, context)
    c = fold(l, "ddm_b_own", "My own model", bool(v.frame))
    if c:
        q = c.column()
        q.scale_y = 1.25
        if rules.rolls(s.kind):
            q.operator("ddm.rig_wheel", icon="MESH_TORUS")
        c.label(text="The selected piece is the ...")
        g = c.grid_flow(columns=2, even_columns=True, align=True)
        for r in rules.marks(s.kind):
            g.operator("ddm.mark", text=ROLE[r], depress=bool(o and o.select_get() and is_a(o, r))).role = r
        q = c.column(align=True)
        q.operator("ddm.belongs", icon="LINKED")
        q.operator("ddm.mirror", icon="MOD_MIRROR")
    c = fold(l, "ddm_b_move", "Hinges and cylinders", True)
    if c:
        ps = [p for p in v.role("BED", "GATE", "MOVING") if v.hinge(p)]
        if not ps:
            wrap(c, "A tipping bed, a tailgate or a moving part gets its hinge by itself when you mark or add it.", context, "INFO")
        else:
            cur = ops.part_of(context) if o else None
            for p in ps:
                c.operator("ddm.goto", text=p.name, depress=p is cur).target = p.name
            if cur in ps:
                c.operator("ddm.pick", text="Click where it turns").what = "HINGE"
                c.prop(v.hinge(cur).ddm, "model")
            c.label(text="Hydraulic cylinder:")
            r = c.row(align=True)
            r.operator("ddm.pick", text="Click both ends").what = "RAM"
            r.operator("ddm.pick", text="Same, a pair").what = "PAIR"
            r = c.row(align=True)
            r.operator("ddm.ram", text="Place it for me").double = False
            r.operator("ddm.ram", text="A pair for me").double = True


def slider(l, v, p):
    """Moves a part on its hinge, right here on the model."""
    h = v.hinge(p)
    if h is None:
        return
    far, near = moving.ends(h)
    a = moving.angles(v).get(p, 0)
    c = l.column(align=True)
    c.scale_y = 1.2
    g, members = grp.of(v.scene, p) if not p.ddm.own_values else (None, [])
    c.prop(p.ddm, "pose", text="Move %s:  %.0f°" % ("%s (%d)" % (g.name, len(members)) if g else p.name, abs(a)), slider=True)
    if abs(near) > .5 and far * near < 0:
        c.prop(p.ddm, "pose_back", text="The other way", slider=True)


def is_a(o, role):
    return o.ddm.fixed == "BED" if role == "FIXED" else o.ddm.role == role and role != "NONE"


def bed_box(l, v):
    """Fixed or tipping, and rings to tie things down."""
    o = v.bed()
    if o is None or o is v.frame:
        return
    l.label(text="The bed:")
    r = l.row(align=True)
    r.operator("ddm.bed", text="Fixed", depress=bool(o.ddm.fixed)).tips = False
    r.operator("ddm.bed", text="Tips", depress=not o.ddm.fixed).tips = True
    box = v.one("LOAD")
    if box is not None and not o.ddm.fixed:
        c = l.column(align=True)
        c.prop(box.ddm, "tip_control")
        wrap(c, "Trailers: how the keys tip it (Page Up / Page Down from the towing seat, or Use at its tail). Held: it moves while you hold the key and stops where you let go. A truck always works its bed on the lever, held.", bpy.context, "INFO", 8)
    if not v.role("TIE"):
        point_op(l, "TIE", "", "ROWS", "Add tie-down rings")


def hinge_box(l, v, cur):
    h = v.hinge(cur)
    if h is None:
        return
    b = fold(l, "ddm_hinge", "Hinge")
    if not b:
        return
    b.operator("ddm.goto", text="Select it, then move it with G", icon="RESTRICT_SELECT_OFF").target = h.name
    b.prop(h.ddm, "all_round", text="Turns all the way round")
    r = b.row(align=True)
    r.enabled = not h.ddm.all_round
    r.prop(h.ddm, "lo", text="From °")
    r.prop(h.ddm, "hi", text="To °")
    b.prop(h.ddm, "axis")
    b.prop(h.ddm, "motor", text="Turns by a motor (no cylinder)")
    if h.ddm.motor:
        q = b.box().column(align=True)
        q.prop(h.ddm, "motor_lever", text="Lever")
        q.prop(h.ddm, "motor_speed", text="Speed (° a second)")
        q.prop(h.ddm, "motor_nm", text="Strength (Nm)")
        q.prop(h.ddm, "motor_flow", text="Oil flow (m³/s)")
        wrap(q, "A slewing turret turns on a motor: lever \"swing\", all the way round. 0: the game's usual value.", bpy.context, "INFO", 8)
    if h is v.bends():
        b.prop(h.ddm, "roll_deg")
        wrap(b, "Only for the hinge that bends an articulated machine: the frames roll against each other over a ridge or a rut, so each keeps its wheels on the ground. 0: they stay level to each other.", bpy.context, "INFO", 8)
    b.operator("ddm.pick", text="Click where it turns").what = "HINGE"
    b.prop(h.ddm, "model")
    if h.ddm.model:
        b.prop(h.ddm, "tube_r", text="Drawn thickness")
        b.operator("ddm.own_parts").name = h.name
    b.operator("ddm.hinge_flip", icon="ARROW_LEFTRIGHT")
    b.label(text="Put it at the part's:")
    r = b.row(align=True)
    r.operator("ddm.hinge_spot", text="Top edge").to = "TOPBACK"
    r.operator("ddm.hinge_spot", text="Low back").to = "LOWBACK"
    r.operator("ddm.hinge_spot", text="3D cursor").to = "CURSOR"
    if cur.ddm.role == "GATE":
        b.prop(cur.ddm, "gate")
        if cur.ddm.gate == "GAME":
            b.prop(cur.ddm, "gate_max")
            b.prop(cur.ddm, "gate_swing")
            b.prop(cur.ddm, "gate_locked")
            wrap(b, "The gate has a lock the player works from the seat (Z). Locked, the gate stays shut and the load stays in; unlocked, it swings open as the body comes up.", bpy.context, "INFO", 8)
            box = v.one("LOAD")
            if box:
                b.prop(box.ddm, "tail_open", text="Opens when the bed tips past °")


def ram_box(l, v, r, o, context):
    a = r.a
    q = l.box()
    w = q.row()
    w.operator("ddm.goto", text=build.ram_name(v, a), icon="EMPTY_SINGLE_ARROW", depress=o in (a, a.ddm.partner)).target = a.name
    w.operator("ddm.ram_remove", text="", icon="X").name = a.name
    if not r.ok:
        return wrap(q, r.bad[0].capitalize(), context, "ERROR")
    q.label(text="Pushes %.0f t, needs %.0f t" % (r.force / 9810, r.need / 9810), icon="CHECKMARK" if r.force >= r.need and "DEAD" not in r.bad else "ERROR")
    if context.scene.ddm.posing:
        out = (a.matrix_world.translation - a.ddm.partner.matrix_world.translation).length - r.closed
        q.label(text="Now %.2f m of %.2f m out" % (max(0, out), r.stroke))
    else:
        q.label(text="%.2f m long, slides out %.2f m" % (r.closed, r.stroke))
    if a.ddm.why or a.ddm.held:
        c = q.column(align=True)
        c.alert = bool(a.ddm.why)
        wrap(c, ("Would physically not work: " if a.ddm.why else "Stopped here, further on ") + (a.ddm.why or a.ddm.held), context, "ERROR", 4)
    gr, _ = grp.of(context.scene, a)
    if gr is not None and o in (a, a.ddm.partner):
        r = q.row(align=True)
        r.label(text="Group: %s" % gr.name, icon="STRIP_COLOR_%02d" % int(gr.colour))
        r.prop(a.ddm, "own_values", text="Own", toggle=True)
    if o in (a, a.ddm.partner):
        d = a.ddm
        w = q.row(align=True)
        w.operator("ddm.goto", text="Lower end").target = a.name
        w.operator("ddm.goto", text="Rod end").target = a.ddm.partner.name
        q = fold(l, "ddm_ram_keys", "Keys and strength")
    if q and o in (a, a.ddm.partner):
        q.prop(d, "lever")
        q.prop(d, "lever_own")
        name = keys.ram_lever(a)
        e = keys.for_scene(context.scene, v)[1].get(name)
        wrap(q, "Keys: %s." % ("the steering's" if name == "steer" else keys.text(e) if e else "none"), context, "NONE", 8)
        q.prop(d, "seconds", text="Seconds all the way")
        q.prop(d, "flip")
        q.prop(d, "auto_size")
        w = q.column()
        w.enabled = not d.auto_size
        w.prop(d, "bore")
        w.prop(d, "rod")
    if o in (a, a.ddm.partner):
        t = fold(l, "ddm_ram_table", "The game's own keys", True)
        if t:
            keys_table(t, context)
    q = fold(l, "ddm_ram_look", "Look and brackets", True) if o in (a, a.ddm.partner) else None
    if q:
        own = d.own_tube or d.own_rod
        if own:
            q.operator("ddm.ram_model").name = a.name
        else:
            q.prop(d, "draw_ram")
        if d.draw_ram and not own:
            q.prop(d, "tube_r")
            q.prop(d, "rod_r")
            q.prop(d, "stages", text="Stages (0: automatic)")
        for h, t in ((a, "Lower end (tube):"), (d.partner, "Rod end:")):
            q.label(text=t, icon="RADIOBUT_ON" if h is o else "RADIOBUT_OFF")
            q.prop(h.ddm, "mount", text="")
            if h.ddm.mount != "NONE":
                w = q.row(align=True)
                w.prop(h.ddm, "mount_size", text="Bracket")
                if h.ddm.mount != "FIXED":
                    w.prop(h.ddm, "pin_size", text="Ball" if h.ddm.mount == "BALL" else "Pin")
        if not own and (d.draw_ram or d.mount != "NONE" or d.partner.ddm.mount != "NONE"):
            q.operator("ddm.own_parts").name = a.name
        q.label(text="My own model, selected, is its:")
        w = q.row(align=True)
        for rod, t in ((False, "Tube"), (True, "Rod")):
            e = w.operator("ddm.ram_use", text=t, depress=bool(d.own_rod if rod else d.own_tube))
            e.name, e.rod = a.name, rod


def follow_box(l, context):
    """How the model behaves while you move things."""
    s = context.scene.ddm
    l.prop(s, "pose_block")
    l.prop(s, "ram_follow")
    l.prop(s, "ram_stop")
    if not s.ram_follow:
        l.operator("ddm.ram_fit")


def rams_of(v, p):
    """The cylinders that push a part or stand on it."""
    return [r for r in moving.rams(v) if r.b is not None and (owner(r.a) is p or owner(r.b) is p)]


def wheel_box_ui(l, v, w):
    if axles.wobbles(w):
        q = l.column()
        q.alert = True
        q.label(text="Would wobble: %.1f° crooked, %.1f cm off" % (w.ddm.tilt, w.ddm.off * 100), icon="ERROR")
        l.operator("ddm.fix", text="Straighten", icon="MODIFIER").what = "straight"
    c = l.box().column(align=True)
    if v.s.kind == "wheeled":
        r = c.row(align=True)
        r.prop(w.ddm, "steer", text="Steers", toggle=True)
        r.prop(w.ddm, "drive", text="")
    c.prop(w.ddm, "rock", text="Axle tilts over bumps °")
    c.prop(w.ddm, "auto_tyre")
    c.prop(w.ddm, "duals", text="Twin tyres (the mesh shows both)")
    r = c.row(align=True)
    r.enabled = not w.ddm.auto_tyre
    r.prop(w.ddm, "radius")
    r.prop(w.ddm, "width")


def wheel_sliders(l, v):
    if v.s.step == "WHEELS" and view.bar_on():
        if v.steer_modes():
            l.row(align=True).prop(v.s, "pose_mode", expand=True)
        return
    c = l.column(align=True)
    c.scale_y = 1.2
    if any(w.ddm.steer for w in v.wheels()) or v.bends():
        c.prop(v.s, "pose_steer", text="Steer", slider=True)
        if v.steer_modes():
            c.row(align=True).prop(v.s, "pose_mode", expand=True)
    c.prop(v.s, "pose_roll", text="Spin the wheels", slider=True)
    if any(w.ddm.rock for w in v.wheels()):
        c.prop(v.s, "pose_rock", text="Tilt the axles", slider=True)
    c.prop(v.s, "pose_ride", text="Springs", slider=True)


def sticker_adds(l, context):
    L = livery.current(context.scene)
    if L is None:
        return
    n = livery.count(L)
    l.label(text="%d of 4 stickers used" % n)
    c = l.column(align=True)
    c.scale_y = 1.2
    c.enabled = n < 4
    c.operator("ddm.sticker", text="My own picture ...", icon="FILE_FOLDER").kind = "FILE"
    g = c.grid_flow(columns=2, even_columns=True, align=True)
    for k, t in livery.READY:
        g.operator("ddm.sticker", text=t, icon="ADD").kind = k
    wrap(l, "PNG, JPG and others, see-through parts stay see-through. Big pictures are made smaller by themselves. Only your own drawings, no real brands.", context, "INFO", 24)


def sticker_box(l, context, i):
    L = livery.current(context.scene)
    k = L.stickers[i]
    b = l.box()
    r = b.row(align=True)
    q = r.operator("ddm.sticker_edit", text="Sticker %d: %s" % (i + 1, k.image.name if k.image else "no picture"), depress=i == L.sticker)
    q.what, q.index = "PICK", i
    q = r.operator("ddm.sticker_edit", text="", icon="X")
    q.what, q.index = "REMOVE", i
    if i != L.sticker:
        return
    c = b.column(align=True)
    c.scale_y = 1.2
    c.operator("ddm.sticker_place", icon="HAND").index = i
    c.row(align=True).prop(k, "side", expand=True)
    c.prop(k, "part")
    c.prop(k, "u", slider=True)
    c.prop(k, "v", slider=True)
    c.prop(k, "width")
    if k.side in livery.OTHER:
        c.prop(k, "both")


def piece_adds(l, context):
    l.label(text="Add a piece:")
    g = l.grid_flow(columns=2, even_columns=True, align=True)
    g.scale_y = 1.2
    for k, t in blocks.READY:
        g.operator("ddm.block_add", text=t, icon="ADD").kind = k
    c = l.column()
    c.scale_y = 1.3
    c.operator("ddm.block_own", icon="MESH_MONKEY")
    wrap(l, "Your own model: any shape, its length along the red X axis, at real size. Join nothing, select all its objects and press the button.", context, "INFO", 24)


def piece_box(l, context, o):
    d = o.ddm.piece
    c = l.column(align=True)
    c.prop(d, "title")
    c.prop(d, "text")
    if d.shape != "MODEL":
        l.row(align=True).label(text="Shape:")
        g = l.grid_flow(columns=4, even_columns=True, align=True)
        for k in ("BOX", "RAMP", "FENCE", "BRIDGE"):
            g.prop_enum(d, "shape", k)
    l.prop(d, "kind")
    c = l.column(align=True)
    for k in {"BOX": ("length", "width", "height"), "RAMP": ("length", "width", "height"), "FENCE": ("length", "height", "rails", "post", "thick") if d.kind != "post" else ("height", "post"),
              "BRIDGE": ("length", "width", "deck", "kerb"), "MODEL": ("centre",)}[d.shape]:
        c.prop(d, k)
    if d.shape == "MODEL":
        a, w, h = blocks.size(o)
        n = len(blocks.shape_of(o)[0].tri)
        c.label(text="%.2f x %.2f x %.2f m, %s of 20,000 triangles" % (a, w, h, "{:,}".format(n)))
    elif d.shape == "RAMP":
        import math
        c.label(text="Rises %.0f degrees (45 at most)" % math.degrees(math.atan2(d.height, d.length)))
    c = l.column(align=True)
    c.prop(d, "material")
    if d.material == "painted":
        c.prop(d, "colour")
    c.prop(d, "auto_mass")
    if d.auto_mass:
        c.label(text="Weighs {:,.0f} kg".format(blocks.weigh(o)))
    else:
        c.prop(d, "mass")
    c = l.column(align=True)
    c.prop(d, "grid")
    c.prop(d, "price")
    if d.kind in ("ramp", "bridge"):
        c.prop(d, "load_t")
    c.prop(d, "pid")


def item(l, context):
    s = context.scene.ddm
    if s.mod == "PAINT":
        L = livery.current(context.scene)
        if L and len(L.stickers):
            return sticker_box(l, context, min(L.sticker, len(L.stickers) - 1))
        return wrap(l, "Add a sticker in step 3 to see its settings here.", context, "INFO")
    if s.mod == "BLOCKS":
        o = blocks.piece_of(context.object)
        if o:
            return piece_box(l, context, o)
        return wrap(l, "Click one of your pieces to see its settings here.", context, "INFO")
    """Everything about the one thing that is clicked, and nothing else."""
    sc, o = context.scene, context.object
    if o is None or not sc.ddm.active or sc.ddm.playtest:
        wrap(l, "Click a part of your vehicle.", context)
        return
    v, p, k = Vehicle(sc), owner(o), o.ddm.role
    if sc.ddm.posing:
        l.operator("ddm.rest", icon="LOOP_BACK")
    if k in ("RAM_A", "RAM_B"):
        a = o if k == "RAM_A" else next((x for x in v.role("RAM_A") if x.ddm.partner is o), None)
        r = next((r for r in moving.rams(v) if r.a == a), None)
        if r is None:
            return
        l.label(text="Hydraulic cylinder", icon="EMPTY_SINGLE_ARROW")
        for q in {owner(r.a), owner(r.b)} - {None}:
            slider(l, v, q)
        return ram_box(l, v, r, o, context)
    if k == "HINGE" and o.ddm.target:
        p, k = o.ddm.target, o.ddm.target.ddm.role
    elif k in ("LOAD", "TOW", "HITCH", "LAMP", "JACK", "SEAT", "CAM", "EXIT", "WINCH", "TIE", "TRACK", "COUPLER", "EDGE", "FIFTH"):
        l.label(text=place_name(k, o.ddm.lamp if k == "LAMP" else ""), icon="EMPTY_AXIS")
        if k != "LOAD":
            l.label(text="Move it with G.")
        return place_box(l, context, o)
    elif k in ("STATION", "SPRAY"):
        l.label(text="Work station" if k == "STATION" else "Spray bar", icon="EMPTY_AXIS")
        wrap(l, "Move it with G. Its settings are on the Keys and functions page.", context, "INFO")
        return keys_link(l, context)
    elif k == "COM":
        l.label(text=ROLE[k], icon="EMPTY_AXIS")
        return wrap(l, "Move it with G.", context)
    if p is None:
        wrap(l, "\"%s\" isn't part of the vehicle yet. What is it?" % o.name, context, "OBJECT_DATA")
    else:
        k = p.ddm.role
        wrap(l, "\"%s\": %s" % (p.name, ROLE[k].lower()) if p is o or o.ddm.role == "HINGE" else "\"%s\" moves with \"%s\"" % (o.name, p.name), context, "OBJECT_DATA")
    l.menu("DDM_MT_mark", text="This is the ..." if p is None else "It is something else")
    if p is None:
        return
    if k == "WHEEL":
        wheel_box_ui(l, v, p)
        wheel_sliders(l, v)
        return
    if k == "JACKLEG":
        l.label(text="A moving support leg", icon="CON_LOCLIKE")
        wrap(l, "It slides down and up with the support leg. Its zero point has to be at the support leg place (%s)." % view.at(context.scene, "PLACES"), context, "INFO", 8)
        jack_leg_box(l, context)
        return
    if k == "STEERWHEEL":
        c = l.column(align=True)
        c.prop(sc.ddm, "wheel_turns")
        c.prop(p.ddm, "away")
        c.prop(sc.ddm, "pose_steer", text="Steer", slider=True)
        wrap(l, "The green line is the column it turns on. If it is wrong after you changed the model, press Steering wheel again in %s." % view.at(context.scene, "PARTS"), context, "INFO")
        return
    if v.bed() is not v.frame and v.bed() in up(o):
        bed_box(l, v)
    if k in ("FRAME", "BED", "MOVING") or k == "GATE" and p.ddm.gate == "FREE":
        l.prop(p.ddm, "mass", text="Weight (kg)")
    if k in ("BED", "GATE", "MOVING"):
        slider(l, v, p)
        if k == "MOVING":
            ramp_ui(l, p)
        for r in rams_of(v, p):
            ram_box(l, v, r, o, context)
        if not p.ddm.ramp:
            q = l.row(align=True)
            q.operator("ddm.ram", icon="ADD").double = False
            q.operator("ddm.ram", text="A pair").double = True
        hinge_box(l, v, p)
    elif k == "FRAME":
        for q in v.role("BED", "GATE", "MOVING"):
            slider(l, v, q)
        wheel_sliders(l, v)


class DDM_PT_item(bpy.types.Panel):
    """In the sidebar's tab Item, where Blender shows the clicked object."""
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Item"
    bl_label = "Dirt Digger: this part"
    bl_options = {"HIDE_HEADER"}                             # panels without a header stand above all others

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and not context.scene.ddm.playtest and context.object is not None

    def draw(self, context):
        b = self.layout
        b.label(text="Dirt Digger: this part", icon="AUTO")
        item(b, context)


class DDM_PT_object(bpy.types.Panel):
    """The same in the Properties editor, tab Object."""
    bl_space_type, bl_region_type, bl_context = "PROPERTIES", "WINDOW", "object"
    bl_label = "Dirt Digger: this part"
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and not context.scene.ddm.playtest and context.object is not None

    def draw(self, context):
        b = self.layout
        b.label(text="Dirt Digger: this part", icon="AUTO")
        item(b, context)


def other_kinds(c, context):
    s = context.scene.ddm
    c.operator("ddm.paint_new", text="Paint mod for this vehicle" if s.active and s.mod == "VEHICLE" else "New paint mod", icon="BRUSH_DATA").source = "SCENE" if s.active and s.mod == "VEHICLE" else "READY"
    c.operator("ddm.blocks_new", icon="MESH_CUBE")


class DDM_PT_start(Side, bpy.types.Panel):
    bl_label = "1  Start"
    bl_order = 1
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return not s.playtest and (not s.active or s.step == "START")

    def draw(self, context):
        l, s = self.layout, context.scene.ddm
        if not s.active:
            wrap(l, "Make a mod for Dirt Digger. The quickest way is a ready one that you change.", context)
            c = l.column(align=True)
            c.scale_y = 1.4
            c.operator("ddm.template", icon="AUTO")
            c.operator("ddm.open_mod", icon="FILE_FOLDER")
            c.operator("ddm.open_blend", icon="BLENDER")
            c.operator("ddm.scratch", icon="MOD_BUILD")
            c.operator("ddm.own", icon="MESH_MONKEY")
            return other_kinds(c, context)
        if s.mod == "PAINT":
            l.menu("DDM_MT_paint_on", text="Show it on another vehicle", icon="AUTO")
        b = l.box()
        stop = [p for p in s.problems if p.level == "STOP"]
        v = Vehicle(context.scene)
        started = v.frame is not None and len(v.wheels()) > 1 or s.mod != "VEHICLE"
        wrap(b, next_step(context.scene), context, "CHECKMARK" if not stop and s.checked else "FORWARD", 24)
        if started and stop:
            p = stop[0]
            q = b.column()
            q.alert = True
            wrap(q, p.text, context, "CANCEL", 24)
            r = b.row(align=True)
            if p.fix:
                f = r.operator("ddm.fix", text=p.label or "Fix it", icon="MODIFIER")
                f.what, f.target = p.fix, p.target
            if p.target:
                r.operator("ddm.goto", text="" if p.fix else "Show me", icon="VIEWZOOM").target = p.target
            if sum(bool(p.fix) for p in stop) > 1:
                b.operator("ddm.fix_all", icon="MODIFIER")
        elif started:
            r = b.row(align=True)
            r.scale_y = 1.5
            if s.mod == "VEHICLE" and rules.rolls(s.kind):
                r.operator("ddm.playtest", icon="PLAY")
            r.operator("ddm.export", text="Export", icon="PACKAGE")
        if s.mod != "VEHICLE":
            wrap(l, "%s are switched off in the game at first. Press ~ there and type gp.mods.%s 1, then switch your mod ON on the MODS page." % (("Paint mods", "paint") if s.mod == "PAINT" else ("Building block mods", "blocks")), context, "INFO", 24)
        elif started:
            c = b.column(align=True)
            c.scale_y = .85
            c.label(text="{} of 24 parts, weighs {:.1f} t".format(s.bodies, s.weight / 1000))
            c.label(text="{:,} of 300,000 triangles".format(s.tris))


class DDM_PT_text(Side, bpy.types.Panel):
    bl_label = "Name and text"
    bl_order = 2

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return s.active and not s.playtest and s.step == "START"

    def draw(self, context):
        s, c = context.scene.ddm, self.layout.column()
        c.prop(s, "name")
        c.prop(s, "author")
        c.prop(s, "text")
        if s.mod == "VEHICLE":
            c.prop(s, "kind")
        r = c.row(align=True)
        if s.mod == "VEHICLE":
            r.prop(s, "price")
        r.prop(s, "version")
        if s.mod == "VEHICLE":
            c.prop(s, "shelf", text="Catalog drawing")
            if s.kind == "attachment":
                c.prop(s, "tool_kind")
                c.prop(s, "fits")
                c.prop(s, "fits_version")
        c.prop(s, "auto_id", text="Make the file id from the name")
        r = c.row()
        r.enabled = not s.auto_id
        r.prop(s, "mod_id")


class DDM_PT_new(Side, bpy.types.Panel):
    bl_label = "Start something new"
    bl_order = 3
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return s.active and not s.playtest and s.step == "START"

    def draw(self, context):
        c = self.layout.column(align=True)
        c.operator("ddm.template", icon="AUTO")
        c.operator("ddm.open_mod", icon="FILE_FOLDER")
        c.operator("ddm.open_blend", icon="BLENDER")
        c.operator("ddm.scratch", icon="MOD_BUILD")
        other_kinds(c, context)


class DDM_PT_parts(Step, bpy.types.Panel):
    bl_label = "2  Parts"
    bl_order = 1
    step = "PARTS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, o = self.layout, context.object
        sel = context.selected_objects
        if Vehicle(context.scene).frame:
            cut.panel(l, context)
        if not sel or o is None:
            wrap(l, "Click a piece of the model, then say what it is.", context, "RESTRICT_SELECT_OFF")
        else:
            p = owner(o)
            what = ROLE.get(o.ddm.role, "")
            t = "\"%s\": %s" % (o.name, what.lower())
            if o.ddm.role in ("NONE", "CAB"):
                t = "\"%s\" moves with \"%s\"" % (o.name, p.name) if p else "\"%s\" isn't part of the vehicle yet" % o.name
            wrap(l, t if len(sel) == 1 else "%d objects selected, last one %s" % (len(sel), t), context, "OBJECT_DATA")
        l.label(text="What is it?")
        g = l.grid_flow(columns=2, even_columns=True, align=True)
        for r, ic in (("FRAME", "MOD_BUILD"), ("WHEEL", "MESH_TORUS"), ("BED", "MESH_CUBE"), ("FIXED", "CUBE"), ("GATE", "SNAP_FACE"), ("MOVING", "CON_ROTLIKE"), ("CAB", "AUTO"), ("STEERWHEEL", "MESH_CIRCLE"), ("TRACKLINK", "MOD_ARRAY"), ("TRACKWHEEL", "MESH_CIRCLE"), ("NONE", "DOT")):
            if r not in rules.marks(context.scene.ddm.kind):
                continue
            g.operator("ddm.mark", text=ROLE[r], icon=ic, depress=bool(o and sel and is_a(o, r))).role = r
        c = l.column(align=True)
        c.operator("ddm.belongs", icon="LINKED")
        c.operator("ddm.mirror", icon="MOD_MIRROR")
        c.operator("ddm.adopt_pieces", icon="AUTOMERGE_ON")
        v = Vehicle(context.scene)
        if v.s.kind == "tracked" and v.frame:
            c.operator("ddm.turntable", text="Upper body that turns all round", icon="ORIENTATION_GIMBAL")
        if o and sel and v.bed() is not v.frame and v.bed() in up(o):
            bed_box(l, v)
        p = owner(o) if o else None
        if p and p.ddm.role in ("FRAME", "BED", "MOVING") or p and p.ddm.role == "GATE" and p.ddm.gate == "FREE":
            l.prop(p.ddm, "mass", text="Weight of \"%s\" (kg)" % p.name)
        r = l.row(align=True)
        r.operator("ddm.stand", text="To the ground", icon="AXIS_TOP").turn = False
        r.operator("ddm.stand", text="Turn 90°", icon="FILE_REFRESH").turn = True
        l.operator("ddm.size", icon="DRIVER_DISTANCE")
        c = fold(l, "ddm_long", "Longer or shorter", True) if v.frame else None
        if c:
            stretch.panel(c, context)


class DDM_PT_move(Step, bpy.types.Panel):
    bl_label = "3  Hinges and cylinders"
    bl_order = 1
    step = "MOVE"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, sc, o = self.layout, context.scene, context.object
        v = Vehicle(sc)
        ps = [p for p in v.role("BED", "GATE", "MOVING")]
        bed_box(l, v)
        if not ps:
            wrap(l, "Nothing turns yet. Mark a tipping bed, a tailgate or a moving part in %s and its hinge appears by itself." % view.at(sc, "PARTS"), context)
            return keys_link(l, context)
        n, done = 0, set()
        for p in ps:                                         # the bottom of the view has room for six
            if v.hinge(p):
                gr, _ = grp.of(sc, p)
                if gr and not p.ddm.own_values:              # one slider for the whole group
                    if gr.gid in done:
                        continue
                    done.add(gr.gid)
                n += 1
                if n > 6 or not view.bar_on():
                    slider(l, v, p)
        for p, (o_, _) in moving.held(v).items():
            wrap(l, "\"%s\" can't go further: \"%s\" is in the way." % (p.name, o_.name), context, "ERROR", 24)
        l.operator("ddm.show_move", text="Show every movement", icon="PLAY").every = True
        cur = ops.part_of(context) if o else None
        if o and o.ddm.role in ("RAM_A", "RAM_B"):           # a cylinder belongs to the part it moves
            cur = next((p for p in ps for r in rams_of(v, p) if o in (r.a, r.b)), cur)
        l.label(text="Which part?" if cur not in ps else "Part:")
        c = l.column(align=True)
        rows = {o: q for q in grp.listed(sc, "part") for o in q[1]}
        for p in ps:
            if p in rows:
                if p is rows[p][1][0]:
                    group_rows(c, context, *rows[p], cur)
                continue
            c.operator("ddm.goto", text=p.name if p.name.lower() == ROLE[p.ddm.role].lower() else "%s (%s)" % (p.name, ROLE[p.ddm.role].lower()), depress=p is cur, icon="CON_ROTLIKE").target = p.name
        cylinders = grp.listed(sc, "cyl")
        if cylinders:
            c = l.column(align=True)
            c.label(text="Cylinder groups:")
            for q in cylinders:
                group_rows(c, context, *q, o, True)
        group_buttons(l, context, cur if cur in ps else None)
        if cur in ps:
            if cur.ddm.role == "MOVING":
                ramp_ui(l, cur)
            hinge_box(l, v, cur)
            if not cur.ddm.ramp:
                c = fold(l, "ddm_rams", "Cylinders")
                if c:
                    R = rams_of(v, cur)
                    for r in R:
                        ram_box(c, v, r, o, context)
                    if R and not any(o in (r.a, r.b) for r in R):
                        wrap(c, "Click a cylinder to change it.", context)
                    r = c.row(align=True)
                    r.operator("ddm.ram", text="+ Cylinder", icon="ADD").double = False
                    r.operator("ddm.ram", text="+ A pair").double = True
        c = fold(l, "ddm_move_more", "Options", True)
        if c:
            follow_box(c, context)
            c.prop(sc.ddm, "pressure")
        keys_link(l, context)


def axle_line(l, context, v, i, x, ax, open_):
    """One line for an axle, and its settings below when it is picked."""
    s, d = v.s, ax[0].ddm

    def act(r, what, text, on=False, icon="NONE"):
        q = r.operator("ddm.axle", text=text, depress=on, icon=icon)
        q.index, q.what = i, what
    bad = [w for w in ax if axles.wobbles(w)]
    steer = all(w.ddm.steer for w in ax)
    what = [t for t, on in (("front" if v.is_front(ax[0]) else "rear", s.kind == "wheeled"), ("steers", steer), ("driven", d.drive == "YES" and s.kind == "wheeled"), ("4WD", d.drive == "4WD" and s.kind == "wheeled"), ("crooked!", bad)) if on]
    act(l, "PICK", "Axle %d%s" % (i + 1, ": " + ", ".join(what) if what else ""), open_)
    if bad:
        q = l.column(align=True)
        q.alert = True
        q.label(text="%.1f° crooked, %.1f cm off: it would wobble" % (max(w.ddm.tilt for w in bad), max(w.ddm.off for w in bad) * 100), icon="ERROR")
        act(q, "STRAIGHT", "Straighten", icon="MODIFIER")
    if not open_:
        return
    b = l.box()
    if s.kind == "wheeled":
        c = b.column(align=True)
        c.label(text="Driven by the engine:")
        r = c.row(align=True)
        for k, t in (("NO", "Never"), ("4WD", "In 4WD"), ("YES", "Always")):
            act(r, k, t, all(w.ddm.drive == k for w in ax))
        act(b, "STEER", "These wheels steer" if steer else "These wheels don't steer", steer)
    b.prop(d, "rock", text="Tilts over bumps, up to °")
    r = b.row(align=True)
    for w in ax:
        y = wheel_centre(w).y
        r.operator("ddm.goto", text="Left wheel" if y > .05 else "Right wheel" if y < -.05 else "Middle wheel", depress=w is context.object).target = w.name
    c = b.column(align=True)
    c.label(text="Whole axle, with all its parts:")
    act(c, "MOVE", "Move it with the mouse", icon="ORIENTATION_GLOBAL")
    if i == s.axle:
        c.prop(s, "axle_x", text="Place (m)")
    M, some = axles.members(v, ax), [o for o in axles.loose(v) if o.select_get()]
    if some and not any(w.select_get() for w in ax):         # a part was clicked: in or out
        name = '"%s"' % some[0].name if len(some) == 1 else "%d parts" % len(some)
        inside = all(o in M for o in some)
        act(c, "LEAVE" if inside else "JOIN", ("Take %s out" if inside else "Add %s") % name, icon="REMOVE" if inside else "ADD")
    c.label(text="%d part%s along with its wheels" % (len(M), " goes" if len(M) == 1 else "s go") if M else "Its beam is still part of the frame" if v.frame and v.frame.type == "MESH" else "Only the wheels")
    r = b.row(align=True)
    act(r, "COPY", "Copy axle")
    act(r, "REMOVE", "Delete axle")
    b.label(text="Tyre %.2f m high, %.2f m wide" % (d.radius * 2, d.width))


class DDM_PT_wheels(Step, bpy.types.Panel):
    bl_label = "4  Wheels, springs, weight"
    bl_order = 1
    step = "WHEELS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, sc = self.layout, context.scene
        s, v = sc.ddm, Vehicle(sc)
        ws = v.wheels()
        if s.kind == "tracked":
            return pages.tracks_page(l, context)
        if s.kind == "attachment":
            return pages.tool_page(l, context)
        l.operator("ddm.wheels", text="Set up all wheels for me", icon="MODIFIER")
        if not ws:
            return wrap(l, "Select your wheels and press Wheel in %s, or take ready ones under Add." % view.at(sc, "PARTS"), context, "INFO")
        wheel_sliders(l, v)
        xs, o = v.axles(), context.object
        W = [axles.wheels_at(v, i) for i in range(len(xs))]
        cur = next((i for i, q in enumerate(W) if o in q and o.select_get()), min(s.axle, len(xs) - 1))
        S = moving.springs(v)[0]
        c = fold(l, "ddm_axles", "Axles")
        if c:
            for i, ax in enumerate(W):
                axle_line(c, context, v, i, xs[i], ax, i == cur)
            if not any(axles.wobbles(w) for w in ws):
                c.label(text="All wheels are straight and centred", icon="CHECKMARK")
        low = [str(i + 1) for i, ax in enumerate(W) if ax[0] in S and S[ax[0]][2] > S[ax[0]][1] + .001]
        c = fold(l, "ddm_springs", "Springs and load" if not low else "Springs and load (!)", True)
        if low:
            wrap(l if not c else c, "%s the stop when full. Let the wheels move further, or make the springs stiffer." % ("Axle %s hits" % low[0] if len(low) == 1 else "Axles %s hit" % " and ".join(low)), context, "ERROR")
        if c:
            q = c.column(align=True)
            q.prop(s, "travel", slider=True)
            if s.auto_ride:
                q.prop(s, "sag", slider=True)
            else:
                q.prop(s, "static_front", slider=True)
                q.prop(s, "static_rear", slider=True)
            q.prop(s, "damping", slider=True)
            q = c.column(align=True)
            q.enabled = not (s.auto_drive and s.kind == "wheeled")
            q.prop(s, "payload")
            c.prop(s, "auto_ride")
        weight_fold(l, context, s, v)


def weight_fold(l, context, s, v):
    c = fold(l, "ddm_weight", "Weight: {:,.0f} kg".format(s.weight), True)
    if c:
        com = v.one("COM")
        if com:
            c.operator("ddm.goto", text="Select the middle of the weight", icon="RESTRICT_SELECT_OFF").target = com.name
        else:
            wrap(c, "Its middle is worked out from your model.", context)
            c.operator("ddm.place", text="Place the middle myself", icon="PIVOT_MEDIAN").what = "COM"


def track_folds(l, context, s):
    """The engine of a tracked machine. Its tracks have their own page."""
    c = fold(l, "ddm_track_engine", "Engine")
    if c:
        q = c.column(align=True)
        for k in ("trk_power", "trk_rpm", "trk_idle", "fuel_tank"):
            q.prop(s, k)
    l.operator("ddm.step", text="Tracks and travel speed", icon="MESH_TORUS").to = "WHEELS"


def engine_folds(l, context, s, rad):
    """Engine, gearbox and engine speed: the numbers of a truck or tractor."""
    own = s.drive == "OWN"
    c = fold(l, "ddm_engine", "Engine: %.0f kW" % s.power_kw)
    if c:
        c.prop(s, "auto_drive")
        if s.auto_drive:
            wrap(c, "The engine, gearbox and speeds are chosen from the weight. Switch this off to set them yourself.", context, "INFO", 8)
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        q.prop(s, "drive", text="")
        q.prop(s, "power_kw")
        q.prop(s, "torque")
        q.prop(s, "fuel_tank")
        wrap(c, "= %.0f hp. Full power from about %.0f rpm" % (engine.hp(s.power_kw), engine.power_rpm(s)), context)
        if not len(s.gears):
            wrap(c, "The gearbox and engine speeds of this file are not filled in yet. The game gets the numbers of %s until you do." % ("the preset" if not own else "the opened mod"), context, "INFO", 8)
            c.operator("ddm.engine_reset", text="Use the opened mod's numbers" if own else "Use the preset's numbers", icon="FILE_REFRESH").what = "ALL"
    if not len(s.gears):
        return
    n = engine.numbers(s)
    c = fold(l, "ddm_gears", "Speed and gearbox: %d gears" % len(s.gears))
    if c:
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        q.prop(s, "top_speed")
        c.label(text="Gears, 1 is the strongest:")
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        for i, g in enumerate(s.gears):
            q.prop(g, "ratio", text="Gear %d" % (i + 1))
        r = c.row(align=True)
        r.enabled = not s.auto_drive
        r.operator("ddm.gear_add", text="Add a gear", icon="ADD")
        r.operator("ddm.gear_remove", text="Remove the last", icon="REMOVE")
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        q.prop(s, "gear_reverse")
        q.prop(s, "gear_low")
        q.prop(s, "final_auto")
        if s.final_auto:
            q.label(text="Final drive: %.2f, from the top speed" % engine.final_of(n, s.top_speed, rad))
        else:
            q.prop(s, "final_drive")
        if rules.DRIVES.get(s.drive):
            r = c.row(align=True)
            r.enabled = not s.auto_drive
            r.operator("ddm.engine_reset", text="Reset to the preset's gears", icon="LOOP_BACK").what = "GEARS"
    c = fold(l, "ddm_rpm", "Engine speed: %.0f to %.0f rpm" % (s.idle_rpm, s.max_rpm), True)
    if c:
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        q.prop(s, "idle_rpm")
        q.prop(s, "peak_lo")
        q.prop(s, "peak_hi")
        q.prop(s, "max_rpm")
        q.prop(s, "eng_friction")
        q.prop(s, "eng_inertia")
        q.prop(s, "drag_area")
    c = fold(l, "ddm_conv", "Converter: stall %.0f rpm" % s.conv_stall, True)
    if c:
        q = c.column(align=True)
        q.enabled = not s.auto_drive
        q.prop(s, "conv_stall")
        q.prop(s, "conv_ratio")
        q.prop(s, "conv_coupling")
        q.prop(s, "conv_lockup")


def brake_folds(l, context, s, v):
    c = fold(l, "ddm_brakes", "Brakes")
    if c:
        c.prop(s, "auto_brake")
        q = c.column(align=True)
        q.enabled = not s.auto_brake
        q.prop(s, "brake_front")
        q.prop(s, "brake_rear")
        c.prop(s, "park_auto")
        q = c.column(align=True)
        q.enabled = not s.park_auto
        q.prop(s, "park_brake")


def steering_fold(l, context, s, v):
    c = fold(l, "ddm_steering", "Steering", True)
    if c:
        c.prop(s, "max_steer")
        c.prop(s, "steer_ratio")
        sw = v.one("STEERWHEEL")
        if sw:
            c.prop(s, "wheel_turns")
            c.prop(sw.ddm, "away", text="Steering wheel turns the other way")
            c.operator("ddm.goto", text="Select the steering wheel", icon="MESH_CIRCLE", depress=sw is context.object).target = sw.name
        else:
            wrap(c, "The steering wheel turns in the game when you mark it in %s." % view.at(context.scene, "PARTS"), context, "INFO")


class DDM_PT_engine(Step, bpy.types.Panel):
    bl_label = "5  Engine and brakes"
    bl_order = 1
    step = "ENGINE"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, sc = self.layout, context.scene
        s, v = sc.ddm, Vehicle(sc)
        ws = v.wheels()
        if s.kind == "tracked":
            return track_folds(l, context, s)
        if s.kind == "attachment":
            wrap(l, "An attachment has no engine, brakes or steering. The machine it goes on gives it oil.", context, "INFO")
            return try_moves(l)
        if s.kind == "wheeled":
            engine_folds(l, context, s, max([w.ddm.radius for w in ws] or [.5]))
        brake_folds(l, context, s, v)
        if s.kind == "wheeled":
            steering_fold(l, context, s, v)
        else:
            wrap(l, "A trailer has no engine and no steering. Only its brakes are set here.", context, "INFO")


class DDM_PT_keys(Step, bpy.types.Panel):
    bl_label = "7  Keys and functions"
    bl_order = 1
    step = "KEYS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        pages.keys_page(self.layout, context)


class DDM_PT_places(Step, bpy.types.Panel):
    bl_label = "6  Equipment"
    bl_order = 1
    step = "PLACES"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, sc, o = self.layout, context.scene, context.object
        s, v = sc.ddm, Vehicle(sc)

        for k, t, E in groups(s):
            c = fold(l, "ddm_p_" + k, t)
            if c:
                places(c, context, E)
                if k == "load" and rules.has_bed(s.kind):
                    deck_row(c, context)
        from . import lightview
        lightview.box(l, context)


_icons = None


def finish_box(l, context):
    """What the game makes of the clicked object's colours."""
    o = context.object
    if o is None or not o.select_get() or not any(q.material for q in o.material_slots):
        return wrap(l, "Click a piece to choose its finish: glass, mirror, chrome, and how it wears.", context, "INFO", 24)
    b = l
    at = min(o.active_material_index, len(o.material_slots) - 1)
    g = b.grid_flow(columns=2, even_columns=True, align=True)
    for i, q in enumerate(o.material_slots):
        if q.material and len(o.material_slots) > 1:
            g.operator("ddm.finish", text=q.material.name, depress=i == at).slot = i
    m = o.material_slots[at].material
    if m is None:
        return
    a, w = rules.finish(m.name)
    b.label(text="\"%s\" is:" % m.name)
    g = b.grid_flow(columns=3, even_columns=True, align=True)
    for k, t, _ in rules.FINISH:
        g.operator("ddm.finish", text=t, depress=k == a).kind = k
    if a == "PAINT":
        b.label(text="Wear and dirt:")
        g = b.grid_flow(columns=3, even_columns=True, align=True)
        for k, t, _ in rules.WEAR:
            g.operator("ddm.finish", text=t, depress=k == w).wear = k
    wrap(b, {"GLASS": "Tinted and see-through.", "MIRROR": "Shiny like a mirror. A mod's mirror shows no picture of what is behind.", "LENS": "Lamp glass. The light itself comes from the lights in %s." % view.at(context.scene, "PLACES"), "CHROME": "Shiny metal, no liveries on it.",
             "RUBBER": "Dull black rubber, no liveries on it.", "PAINT": "Liveries can repaint this."}[a], context, "INFO", 24)


class DDM_PT_colours(Step, bpy.types.Panel):
    bl_label = "8  Colours"
    bl_order = 1
    step = "COLOURS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, s = self.layout, context.scene.ddm
        wrap(l, "Click a piece of the model, then a colour. For single faces press Tab first.", context)
        g = l.grid_flow(columns=2, even_columns=True, align=True)
        for n, _ in rules.PALETTE:
            g.operator("ddm.colour", text=n, icon_value=swatch(n)).name = n
        b = fold(l, "ddm_c_finish", "Surface: glass, mirror, wear")
        if b:
            finish_box(b, context)
        b = fold(l, "ddm_c_bake", "Paint and bake (make the pictures)", True)
        if b:
            baking.bake_box(b, context)
        b = fold(l, "ddm_c_pics", "Pictures (baked textures)", True)
        if b:
            pictures_box(b, context)
        b = fold(l, "ddm_c_own", "More colours", True)
        if b:
            r = b.row()
            r.prop(s, "colour", text="")
            r.prop(s, "colour_name", text="")
            b.operator("ddm.colour", text="Paint with my colour", icon="BRUSH_DATA").name = ""
            b.operator("ddm.swap_paint", icon="MATERIAL")
            wrap(b, "Up to 16 colours per part. Pictures go on with a paint mod, see Start.", context, "INFO", 24)


class DDM_PT_paints(Step, bpy.types.Panel):
    bl_label = "2  Paints"
    bl_order = 1
    step = "PAINTS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, s = self.layout, context.scene.ddm
        L = livery.current(context.scene)
        c = l.column(align=True)
        for i, q in enumerate(s.liveries):
            e = c.operator("ddm.paint_edit", text=q.title or "Paint %d" % (i + 1), icon="BRUSH_DATA", depress=i == s.livery)
            e.what, e.index = "PICK", i
        r = l.row(align=True)
        r.operator("ddm.paint_edit", text="New", icon="ADD").what = "ADD"
        if L is None:
            return
        r.operator("ddm.paint_edit", text="Copy").what = "COPY"
        r.operator("ddm.paint_edit", text="Delete").what = "REMOVE"
        b = l.box()
        b.prop(L, "title")
        for k in ("body", "trim"):
            b.prop(L, k + "_on", toggle=True)
            if getattr(L, k + "_on"):
                r = b.row(align=True)
                r.prop(L, k, text="")
                c = b.column(align=True)
                c.prop(L, k + "_rough", slider=True)
                c.prop(L, k + "_metal", slider=True)
        head, c = l.panel("ddm_ready_paint")
        head.label(text="Ready colours")
        if c:
            g = c.grid_flow(columns=2, even_columns=True, align=True)
            for i, (t, _, _) in enumerate(livery.PAINTS):
                q = g.operator("ddm.paint_edit", text=t)
                q.what, q.index = "READY", i
        head, c = l.panel("ddm_for")
        head.label(text="Which machines get it")
        if c:
            c.prop(L, "every", toggle=True)
            if not L.every:
                m = livery.machines(L)
                if s.shown:
                    q = c.operator("ddm.paint_edit", text=s.shown_name, depress=s.shown in m)
                    q.what, q.index = "FOR", -1
                g = c.grid_flow(columns=2, even_columns=True, align=True)
                for i, (k, t) in enumerate(livery.GAME):
                    q = g.operator("ddm.paint_edit", text=t, depress=k in m)
                    q.what, q.index = "FOR", i
                c.prop(L, "machines", text="Ids")
        head, c = l.panel("ddm_paint_more", default_closed=True)
        head.label(text="Description and id")
        if c:
            c.prop(L, "text")
            c.prop(L, "lid")
        wrap(l, "The game decides by itself what is body and what is trim: coloured paint is body, black and dark grey paint is trim. Glass, rubber, chrome and bare steel stay. What you see here is a close guess.", context, "INFO", 24)


class DDM_PT_stickers(Step, bpy.types.Panel):
    bl_label = "3  Stickers"
    bl_order = 1
    step = "STICKERS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, L = self.layout, livery.current(context.scene)
        if L is None:
            return wrap(l, "Add a paint in step 2 first.", context, "INFO")
        for i in range(len(L.stickers)):
            sticker_box(l, context, i)
        sticker_adds(l, context)


class DDM_PT_pieces(Step, bpy.types.Panel):
    bl_label = "2  Pieces"
    bl_order = 1
    step = "PIECES"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, cur = self.layout, blocks.piece_of(context.object)
        Q = blocks.pieces(context.scene)
        c = l.column(align=True)
        for o in Q:
            c.operator("ddm.goto", text=o.ddm.piece.title or o.name, depress=o is cur).target = o.name
        if cur:
            piece_box(l.box(), context, cur)
        head, c = l.panel("ddm_piece_add")
        head.label(text="More pieces")
        if c:
            piece_adds(c, context)
        wrap(l, "Copy a piece with Shift D, delete it with X. Where the pieces stand here doesn't matter.", context, "INFO", 24)


class DDM_PT_hulls(Step, bpy.types.Panel):
    bl_label = "3  Collision"
    bl_order = 1
    step = "HULLS"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, o = self.layout, blocks.piece_of(context.object)
        wrap(l, "What things bump into and wheels stand on. The game makes it for boxes, ramps, fences and bridges. For your own models the add-on does it, the coloured boxes show it.", context)
        Q = [q for q in blocks.pieces(context.scene) if q.ddm.piece.shape == "MODEL"]
        if not Q:
            return wrap(l, "None of your pieces has a model of its own, so there is nothing to do here.", context, "CHECKMARK")
        c = l.column(align=True)
        for q in Q:
            c.operator("ddm.goto", text="%s: %d %s" % (q.ddm.piece.title, len(blocks.shape_of(q)[1]), "own" if blocks.own_hulls(q) else "automatic"), depress=q is o).target = q.name
        if o and o.ddm.piece.shape == "MODEL":
            c = l.column(align=True)
            c.scale_y = 1.2
            if blocks.own_hulls(o):
                c.operator("ddm.block_hull", text="Let the add-on do it again", icon="FILE_REFRESH").what = "AUTO"
                c.operator("ddm.block_hull", text="One more block", icon="ADD").what = "ADD"
            else:
                c.operator("ddm.block_hull", text="Change them myself", icon="EDITMODE_HLT").what = "OWN"
        l.prop(context.scene.ddm, "solid_fill")


def group_rows(l, context, g, members, cur, ends=False):
    """A group as one row that opens to its members. ends: they are cylinders."""
    r = l.row(align=True)
    r.prop(g, "open", text="", icon="TRIA_DOWN" if g.open else "TRIA_RIGHT", toggle=True)
    r.operator("ddm.group_pick", text="%s (%d)" % (g.name, len(members)), icon="STRIP_COLOR_%02d" % int(g.colour), depress=cur in members).gid = g.gid
    if not g.open:
        return
    b = l.box().column(align=True)
    b.prop(g, "name", text="")
    b.row(align=True).prop(g, "colour", expand=True)
    for o in members:
        r = b.row(align=True)
        name = build.ram_name(Vehicle(context.scene), o) if ends else o.name
        r.operator("ddm.goto", text=name, depress=o is cur).target = o.name
        r.prop(o.ddm, "own_values", text="Own", toggle=True)
    b.operator("ddm.ungroup", text="Ungroup", icon="X").gid = g.gid


def group_buttons(l, context, cur):
    """Grouping and making the other side, under the list of parts."""
    sc = context.scene
    g, _ = grp.of(sc, cur) if cur is not None else (None, [])
    c = l.column(align=True)
    if cur is not None and g is None:
        other = grp.partner(sc, cur) if cur.ddm.role in ("MOVING", "GATE") else None
        if other is not None:
            c.operator("ddm.group", text="Group with \"%s\"" % other.name, icon="LINKED").name = cur.name
        elif grp.can_mirror(sc, cur):
            c.operator("ddm.other_side", icon="MOD_MIRROR").name = cur.name
    if len([o for o in context.selected_objects if grp.thing(sc, o) is not None]) > 1:
        c.operator("ddm.group", text="Group the selected", icon="LINKED")


def block_tools(l):
    g = l.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
    g.operator("ddm.solid_fit", text="Fit")
    g.operator("ddm.solid_wedge", text="Wedge")
    g.operator("ddm.solid_turn", text="Turn")
    g.operator("ddm.solid_grow", text="Grow").amount = 2
    g.operator("ddm.solid_grow", text="Shrink").amount = -2
    g.operator("ddm.solid_split", text="Split")
    g.operator("ddm.solid_join", text="Join")
    g.operator("ddm.solid_copy", text="Copy")
    g.operator("ddm.solid_remove", text="Delete")


class DDM_PT_solid(Step, bpy.types.Panel):
    bl_label = "9  Collision"
    bl_order = 1
    step = "SOLID"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, sc = self.layout, context.scene
        s = sc.ddm
        v = Vehicle(sc)
        if context.mode == "EDIT_MESH":
            wrap(l, "Select faces of the model, then:", context, "INFO")
            l.operator("ddm.solid_faces", icon="MESH_CUBE")
        elif not s.solid_edit:
            wrap(l, "Every part has collision blocks by itself. Change them only if something bumps or sinks in.", context)
        p = blockedit.chosen(context)
        if p is None:
            return
        g = l.grid_flow(columns=2, even_columns=True, align=True)
        for q in blockedit.parts(v):
            gr, _ = grp.of(sc, q)
            g.operator("ddm.solid_part", text=q.name, depress=q is p, icon="STRIP_COLOR_%02d" % int(gr.colour) if gr else "NONE").name = q.name
        r = l.column(align=True)
        r.scale_y = 1.3
        if s.solid_edit:
            r.operator("ddm.solid_edit", text="Done editing", icon="CHECKMARK", depress=True).done_ = True
        else:
            r.operator("ddm.solid_edit", icon="EDITMODE_HLT").done_ = False
        slider(l, v, p)
        for q, (o, _) in moving.held(v).items():
            if q is p:
                wrap(l, "\"%s\" can't go further: \"%s\" is in the way." % (p.name, o.name), context, "ERROR", 24)
        gr, other = blockedit.twin(sc, p)
        if gr is not None:
            l.prop(gr, "mirror", toggle=True)
            if not gr.mirror and not blockedit.alike(sc, p, other):
                wrap(l, "\"%s\" has other blocks than this side." % other.name, context, "INFO", 24)
                l.operator("ddm.solid_over", icon="MOD_MIRROR")
        own = blockedit.shapes(v, p)
        c = l.column(align=True)
        if not own:
            c.label(text="Automatic blocks")
            c.operator("ddm.solid_auto", text="Change these blocks", icon="EDITMODE_HLT")
        else:
            c.label(text="%d own block%s:" % (len(own), "" if len(own) == 1 else "s"))
            g = c.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
            for i, o in enumerate(own):
                g.operator("ddm.solid_pick", text="Block %d" % (i + 1), depress=o.select_get()).name = o.name
            block_tools(l.column(align=True))
        c = l.column(align=True)
        r = c.row(align=True)
        r.operator("ddm.solid_new", text="New block", icon="ADD")
        if not s.solid_edit:
            r.operator("ddm.solid", text="Round selected")
        if own:
            c.operator("ddm.solid_auto", text="New automatic blocks", icon="FILE_REFRESH")
        for words, good, _ in blockedit.fit(sc):
            wrap(l, words, context, "INFO" if good is None else "CHECKMARK" if good else "ERROR", 24)
        c = fold(l, "ddm_solid_more", "Options", True)
        if c:
            c.row(align=True).prop(p.ddm, "collision", expand=True)
            c.prop(s, "solid_fill")
            c.operator("ddm.solid_show", icon="HIDE_OFF")


NO_DRIVE = "Driving isn't simulated for this kind of machine. Try its hinges and cylinders in %s, and the whole thing in the game."


def try_moves(l):
    l.operator("ddm.step", text="To hinges and cylinders", icon="CON_ROTLIKE").to = "MOVE"


class DDM_PT_play(Step, bpy.types.Panel):
    bl_label = "10  Playtest"
    bl_order = 1
    step = "PLAY"

    def draw(self, context):
        l, s = self.layout, context.scene.ddm
        if not rules.rolls(s.kind):
            wrap(l, NO_DRIVE % view.at(context.scene, "MOVE"), context, "INFO")
            return try_moves(l)
        c = l.column()
        c.scale_y = 1.6
        c.operator("ddm.playtest", icon="PLAY")
        from . import lightview
        lightview.box(l, context)
        r = l.row(align=True)
        r.label(text="Picture:")
        r.prop(s, "play_look", expand=True)
        b = l.box()
        b.label(text="Who comes along (tick):")
        q = b.column(align=True)
        q.label(text=s.name, icon="CHECKMARK")
        for i, m in enumerate(s.crew):
            r = q.row(align=True)
            r.prop(m, "on", text="")
            lost = m.source == "SCENE" and m.scene is None
            r.label(text=m.title() + (" (closed)" if lost else ""), icon="ERROR" if lost else "LINKED" if m.trailer else "AUTO")
            if i:
                e = r.operator("ddm.crew_edit", text="", icon="TRIA_UP", emboss=False)
                e.index, e.what = i, "UP"
            e = r.operator("ddm.crew_edit", text="", icon="X", emboss=False)
            e.index, e.what = i, "REMOVE"
        if not len(s.crew):
            if s.kind == "wheeled":
                b.prop(s, "play_ready")
            else:
                wrap(b, "A ready test truck pulls it.", context, less=20)
        b.menu("DDM_MT_crew", text="Add a truck or trailer", icon="ADD")
        if s.kind == "trailer" or any(m.trailer and m.on for m in s.crew) or (s.play_ready and not len(s.crew)):
            b.prop(s, "play_hooked")
        if sum(m.trailer and m.on for m in s.crew) + (s.kind == "trailer") > 1:
            wrap(b, "A trailer behind a trailer: the modding guide allows it, but try it in the game before you count on it.", context, "INFO", 44)
        if s.kind == "trailer" and any(m.trailer and m.on for m in s.crew) and not Vehicle(context.scene).one("TOW"):
            wrap(b, "\"%s\" needs a tow point at its tail before another trailer fits behind it." % s.name, context, "INFO", 44)
            b.operator("ddm.place", text="Add a tow point", icon="ADD").what = "TOW"
        wrap(l, "Drive, tip, load dirt and pull a trailer right here. It uses your real numbers, but it is an approximation: the game has its own physics, so always try the mod there too.", context, "INFO", 24)


class DDM_PT_out(Step, bpy.types.Panel):
    bl_label = "Check and export"
    bl_order = 1
    step = "OUT"

    def draw(self, context):
        self.layout.scale_y = 1.12
        l, s = self.layout, context.scene.ddm
        ps = list(s.problems)
        if not s.checked:
            l.operator("ddm.check", icon="VIEWZOOM")
            return
        n = sum(p.level == "STOP" for p in ps)
        if not ps:
            l.label(text="Everything is fine", icon="CHECKMARK")
        elif not n:
            l.label(text="Ready for the game, with remarks", icon="CHECKMARK")
        if sum(bool(p.fix) and p.level != "TIP" for p in ps) > 1:
            l.operator("ddm.fix_all", icon="MODIFIER")
        for p in ps[:14]:
            b = l.box()
            b.alert = p.level == "STOP"
            wrap(b, p.text, context, {"STOP": "CANCEL", "WARN": "ERROR", "TIP": "INFO"}[p.level], 20)
            b.alert = False
            r = b.row(align=True)
            if p.fix:
                q = r.operator("ddm.fix", text=p.label or "Fix it", icon="MODIFIER")
                q.what, q.target = p.fix, p.target
            if p.target:
                r.operator("ddm.goto", icon="VIEWZOOM").target = p.target
        if len(ps) > 14:
            l.label(text="and %d more" % (len(ps) - 14))
        l.operator("ddm.check", icon="FILE_REFRESH")
        c = fold(l, "ddm_light", "Make it lighter", True) if s.mod == "VEHICLE" else None
        if c:
            lighter.panel(c, context)
        if s.old_picture:
            l.prop(s, "keep_picture")
        if not s.keep_picture or not s.old_picture:
            l.prop(s, "preview")
        c = l.column(align=True)
        c.scale_y = 1.5
        c.enabled = n == 0
        c.operator("ddm.export", icon="PACKAGE")
        c.operator("ddm.install", icon="IMPORT")
        if ops.checker(context):
            l.operator("ddm.official", icon="FAKE_USER_ON")
            if s.official:
                ok = s.official.startswith("PASS")
                wrap(l, "Official checker: passed" if ok else s.official.split("\n", 1)[-1], context, "CHECKMARK" if ok else "CANCEL")
        if s.last_file:
            l.operator("ddm.folder", icon="FILE_FOLDER")


class DDM_PT_playing(Side, bpy.types.Panel):
    bl_label = "Playtest"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.playtest

    def draw(self, context):
        l = self.layout
        l.scale_y = 1.12
        wrap(l, "You are in the test scene. Nothing here changes your vehicle.", context, "INFO")
        c = l.column()
        c.scale_y = 1.5
        c.operator("ddm.playtest_stop", icon="X")
        from . import playtest
        st = playtest.current
        B = st.beds() if st else []
        if B:
            b = l.box()
            b.label(text="Load dirt:", icon="MOD_FLUIDSIM")
            for i, q in enumerate(B):
                c = b.column(align=True)
                c.operator("ddm.play_tap", text="%s: %.1f m³" % (st.name_of(q), q.bed.volume), icon="RADIOBUT_ON" if q is st.takes() else "RADIOBUT_OFF", depress=q is st.takes()).key = "LOAD THIS %d" % i
                r = c.row(align=True)
                for k, t in (("EMPTY", "Empty"), ("HALF", "Half"), ("FULL", "Full")):
                    r.operator("ddm.play_tap", text=t).key = "LOAD %s %d" % (k, i)
        if st:
            r = l.row(align=True)
            r.operator("ddm.play_tap", text="Diff lock", icon="LOCKED" if st.car.lock else "UNLOCKED", depress=st.car.lock).key = "X"
            r.operator("ddm.play_tap", text=playtest.mode_text(st.car), icon="DRIVER").key = "G"
            q = [(k, t, on) for k, t, ok, on in (
                ("N", {"ALL": "All wheels steer", "FRONT": "Front steers", "CRAB": "Crab steering"}[st.car.smode], st.car.modes(), st.car.smode != "ALL"),
                ("Z", "Tailgate lock", any(x.bed and x.bed.gate for x in st.sim.train()), any(x.bed and x.bed.locked for x in st.sim.train())),
                ("U", "Ramps", any(x.ramps for x in st.sim.cars()), any(j.down for x in st.sim.cars() for j in x.ramps))) if ok]
            if q:
                r = l.row(align=True)
                for k, t, on in q:
                    r.operator("ddm.play_tap", text=t, depress=on).key = k
            if any(not q.engine for q in st.sim.cars()):
                l.operator("ddm.play_tap", text="Hook a trailer on or off", icon="LINKED").key = "H"
        c = fold(l, "ddm_t_go", "Go to")
        c = c.grid_flow(row_major=True, columns=2, even_columns=True, align=True) if c else None
        for k, q in () if c is None else land.PLACES.items():
            c.operator("ddm.play_tap", text=q[3]).key = k
        c = fold(l, "ddm_t_test", "Test stations", True)
        c = c.grid_flow(row_major=True, columns=2, even_columns=True, align=True) if c else None
        for k, (_, _, _, n, hint) in () if c is None else track.STATIONS.items():
            c.operator("ddm.play_tap", text="%s %s" % (track.DIGITS[k], n)).key = k
        r = l.row(align=True)
        r.operator("ddm.play_tap", text="Camera", icon="VIEW_CAMERA").key = "C"
        r.operator("ddm.play_tap", text="Next vehicle", icon="AUTO").key = "TAB"
        if st:
            l.label(text="Picture:")
            l.row(align=True).prop(st.home.ddm, "play_look", expand=True)
        wrap(l, "The bars show how far every spring is pushed. Red: it hit its end.", context, "INFO", 24)


class DDM_MT_mark(bpy.types.Menu):
    bl_label = "This is the ..."

    def draw(self, context):
        for k in rules.marks(context.scene.ddm.kind):
            self.layout.operator("ddm.mark", text=ROLE[k]).role = k


class DDM_MT_crew(bpy.types.Menu):
    bl_label = "Add a truck or trailer"

    def draw(self, context):
        l = self.layout
        mine = [c for c in bpy.data.scenes if c is not context.scene and c.ddm.active and c.ddm.mod == "VEHICLE" and not c.ddm.playtest]
        if mine:
            l.label(text="Open in Blender")
        for c in mine:
            q = l.operator("ddm.crew_add", text=c.ddm.name, icon="LINKED" if c.ddm.kind == "trailer" else "AUTO")
            q.source, q.value = "SCENE", c.name
        if mine:
            l.separator()
        l.operator_context = "INVOKE_DEFAULT"
        l.operator("ddm.crew_zip", text="My mod zips ...", icon="FILE_FOLDER")
        l.separator()
        l.label(text="Ready ones")
        for k, n, t in ops.READY:
            q = l.operator("ddm.crew_add", text=n, icon="LINKED" if t else "AUTO")
            q.source, q.value = "READY", k


# ---------------------------------------------------------------- little colour squares
def swatch(name):
    return _icons[name].icon_id if _icons and name in _icons else 0


def srgb_of(c):
    return tuple(srgb(x) for x in c[:3])


def srgb(x):
    return 12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055


def make_swatches():
    global _icons
    _icons = previews.new()
    for n, c in rules.PALETTE:
        i = _icons.new(n)
        i.icon_size = (16, 16)
        rgb = [srgb(x) for x in c]
        px = []
        for y in range(16):
            for x in range(16):
                e = x in (0, 15) or y in (0, 15)
                px += ([.5, .5, .5] if e else rgb) + [1.0]
        i.icon_pixels_float = px


class DDM_PT_here(Side, bpy.types.Panel):
    bl_label = "Dirt Digger"
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and view.menu_on()

    def draw(self, context):
        l, p = self.layout, view.prefs()
        wrap(l, "The menu is right in the 3D view now. Close this sidebar with N to have more room.", context, "INFO")
        if p:
            if p.folded:
                l.prop(p, "folded", text="Open the menu in the view", invert_checkbox=True)
            l.row().prop(p, "side", expand=True)
            l.prop(p, "menu")


def only_without_menu(c):
    """In the sidebar a panel shows only while the menu isn't in the view. The view asks c.when() itself."""
    c.when = classmethod(c.poll.__func__)
    c.poll = classmethod(lambda cls, x: cls.when(x) and not (x.scene.ddm.active and view.menu_on()))


classes = [c for n, c in list(globals().items()) if n.startswith(("DDM_PT_", "DDM_MT_", "DDM_OT_")) and isinstance(c, type)]

for _c in classes:
    if getattr(_c, "bl_category", "") == "Dirt Digger" and _c is not DDM_PT_here:
        only_without_menu(_c)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    if not bpy.app.background:
        make_swatches()


def unregister():
    global _icons
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    if _icons is not None:
        previews.remove(_icons)
        _icons = None
