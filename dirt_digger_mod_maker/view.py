# SPDX-License-Identifier: GPL-3.0-or-later
"""What the 3D view shows: which markings belong to which step, and the big buttons at the bottom of the view."""
import json
import math

import bpy
from bpy.props import StringProperty

from .model import owner

LAYERS = (("NAME", "Part names", "FONT_DATA"), ("HINGE", "Hinges", "CON_ROTLIKE"), ("RAM", "Cylinders", "EMPTY_SINGLE_ARROW"), ("WHEEL", "Wheels", "MESH_TORUS"), ("SPRING", "Suspension", "FORCE_HARMONIC"), ("WEIGHT", "Weight", "PIVOT_MEDIAN"),
          ("PLACE", "Equipment", "EMPTY_AXIS"), ("LOAD", "Dump area", "MESH_CUBE"), ("LAMP", "Lights", "LIGHT_SPOT"), ("SOLID", "Collision", "MESH_ICOSPHERE"))
ALL = {k for k, _, _ in LAYERS}
NEEDED = {"START": ALL, "PARTS": {"NAME"}, "MOVE": {"HINGE", "RAM"}, "WHEELS": {"WHEEL", "SPRING", "WEIGHT"}, "ENGINE": {"WHEEL"}, "PLACES": {"PLACE", "LOAD", "LAMP"},
          "KEYS": {"RAM"}, "COLOURS": set(), "PAINTS": set(), "STICKERS": {"PLACE"}, "PIECES": {"NAME"}, "HULLS": {"SOLID"}, "SOLID": {"SOLID"}, "PLAY": set(), "OUT": set()}
OF = {"HINGE": "HINGE", "RAM_A": "RAM", "RAM_B": "RAM", "COM": "WEIGHT", "LOAD": "LOAD", "LAMP": "LAMP", "SHAPE": "SOLID", "SEAT": "PLACE", "CAM": "PLACE",
      "EXIT": "PLACE", "TOW": "PLACE", "HITCH": "PLACE", "JACK": "PLACE", "WINCH": "PLACE", "TIE": "PLACE", "OTHER": "PLACE", "HELPER": "PLACE",
      "COUPLER": "PLACE", "EDGE": "PLACE", "TRACK": "PLACE", "FIFTH": "PLACE", "STATION": "PLACE", "SPRAY": "PLACE"}
STEPS = (("START", "Start"), ("PARTS", "Parts"), ("MOVE", "Hydraulics"), ("WHEELS", "Wheels"), ("ENGINE", "Engine"), ("PLACES", "Equipment"), ("KEYS", "Keys"), ("COLOURS", "Colours"), ("SOLID", "Collision"), ("PLAY", "Playtest"), ("OUT", "Export"))
OTHERS = {"PAINT": (("START", "Start"), ("PAINTS", "Paints"), ("STICKERS", "Stickers"), ("OUT", "Export")), "BLOCKS": (("START", "Start"), ("PIECES", "Pieces"), ("HULLS", "Collision"), ("OUT", "Export"))}
CARD, SOFT, OFF, HOT, ACCENT = (.07, .08, .10, .90), (.17, .19, .23, 1), (.11, .12, .15, 1), (.27, .30, .36, 1), (1, .62, .13, 1)
INK, WHITE, DIM, GOOD, RED = (.08, .07, .05), (1, 1, 1), (.66, .70, .76), (.33, .90, .45, 1), (1, .25, .22, 1)


def steps(scene):
    """(key, short name) of the steps this mod and kind of machine have."""
    if scene.ddm.mod in OTHERS:
        return OTHERS[scene.ddm.mod]
    kind = scene.ddm.kind
    if kind == "tracked":
        return tuple((k, "Tracks" if k == "WHEELS" else t) for k, t in STEPS)
    if kind == "attachment":                                 # no engine and no levers of its own
        return tuple((k, "Tool" if k == "WHEELS" else t) for k, t in STEPS if k not in ("ENGINE", "KEYS"))
    return STEPS


def label(scene, step):
    return dict(steps(scene)).get(step) or dict(STEPS).get(step, step)


def number(scene, step):
    """The number on a step's button, for texts that send somebody there."""
    keys = [k for k, _ in steps(scene)]
    return keys.index(step) + 1 if step in keys else [k for k, _ in STEPS].index(step) + 1


def at(scene, step):
    return "step %d" % number(scene, step)


def switches(scene):
    """The markings that mean something in this kind of mod."""
    return {"PAINT": (), "BLOCKS": (("NAME", "Names", "FONT_DATA"), ("SOLID", "Collision", "MESH_ICOSPHERE"))}.get(scene.ddm.mod, LAYERS)


def prefs():
    a = bpy.context.preferences.addons.get(__package__)
    return a.preferences if a else None


def scale():
    p = prefs()
    return bpy.context.preferences.system.ui_scale * (p.big if p else 1)


def redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()


# ---------------------------------------------------------------- which markings
def remembered(s):
    try:
        return json.loads(s.seen) if s.seen else {}
    except ValueError:
        return {}


def layers(scene):
    """The kinds of markings that show now: what the step needs, or what the user chose for it."""
    s = scene.ddm
    if not s.show_lines:
        return set()
    need = NEEDED[s.step]
    if s.step == "WHEELS" and s.kind in ("tracked", "attachment"):
        need = need | {"PLACE"}
    return set(remembered(s).get(s.step, need)) & ALL


def apply(scene, spare=True):
    """Shows or hides the handles and solid blocks to match. spare: what is selected stays visible."""
    s = scene.ddm
    if not s.active or s.playtest:
        return
    if s.mod != "VEHICLE":
        for o in scene.objects:
            if o.ddm.role == "SHAPE" and o.name in scene.view_layers[0].objects:
                o.hide_set(s.step != "HULLS", view_layer=scene.view_layers[0])
        return
    on, vl = layers(scene), bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
    for o in scene.objects:
        k = OF.get(o.ddm.role)
        if k is None or o.name not in vl.objects:
            continue
        hide = k not in on
        if o.get("ddm_belt"):                                # the track as the game lays it is part of the picture
            hide = not s.trk_show
        if k == "SOLID" and s.solid_edit is not None:        # while editing: only the part's own blocks
            hide = o.parent is None or owner(o.parent) is not s.solid_edit
        if hide and o.select_get(view_layer=vl):
            if spare:
                continue
            o.select_set(False, view_layer=vl)
        if o.hide_get(view_layer=vl) != hide:
            o.hide_set(hide, view_layer=vl)


def changed(self, context):
    """Another step was picked."""
    from . import blockedit, moving, solid
    sc = self.id_data
    if sc.ddm.step != "SOLID":
        blockedit.leave(sc)
    elif sc.ddm.posing:
        moving.resting(sc, lambda: solid.warm(sc))
    apply(self.id_data, False)
    redraw()


class DDM_OT_see(bpy.types.Operator):
    """Shows or hides this kind of marking. Every step remembers your choice"""
    bl_idname = "ddm.see"
    bl_label = "Show or hide"
    bl_options = {"UNDO", "INTERNAL"}
    what: StringProperty()

    @classmethod
    def poll(cls, context):
        return context.scene.ddm.active and not context.scene.ddm.playtest

    def execute(self, context):
        s = context.scene.ddm
        if self.what in ("THROUGH", "INSIGHT"):
            s.through = self.what == "THROUGH"
            return {"FINISHED"}
        m, on = remembered(s), layers(context.scene)
        if self.what == "NEEDED":
            m.pop(s.step, None)
        else:
            on = set(ALL) if self.what == "ALL" else set() if self.what == "NOTHING" else on ^ {self.what}
            m[s.step] = sorted(on)
        s.seen = json.dumps(m)
        s.show_lines = True                                  # this also applies it
        return {"FINISHED"}


class DDM_OT_step(bpy.types.Operator):
    """Goes to this step"""
    bl_idname = "ddm.step"
    bl_label = "Go to the step"
    bl_options = {"UNDO", "INTERNAL"}
    to: StringProperty()

    def execute(self, context):
        context.scene.ddm.step = self.to
        for r in context.area.regions if context.area and context.area.type == "VIEW_3D" else []:
            r.tag_redraw()
        return {"FINISHED"}


# ---------------------------------------------------------------- painting
_shapes = {}                                                 # {(width, height, corner): ready for the graphics card}


def card(x, y, w, h, col, r=6):
    """A filled box with round corners, in pixels."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    if w <= 0 or h <= 0:
        return
    r = min(r, w / 2, h / 2)
    sh, key = gpu.shader.from_builtin("UNIFORM_COLOR"), (round(w, 1), round(h, 1), round(r, 1))
    b = _shapes.get(key)
    if b is None:
        if len(_shapes) > 800:
            _shapes.clear()
        P = []
        for cx, cy, a0 in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
            for i in range(7):
                a = math.radians(a0 + i * 15)
                P.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        b = _shapes[key] = batch_for_shader(sh, "TRIS", {"pos": P}, indices=[(0, i, i + 1) for i in range(1, len(P) - 1)])
    gpu.state.blend_set("ALPHA")
    with gpu.matrix.push_pop():
        gpu.matrix.translate((x, y))
        sh.bind()
        sh.uniform_float("color", col)
        for _ in range(2 if col[3] >= 1 else 1):             # the second coat hides the seams between the triangles
            b.draw(sh)


def thread(x0, y0, x1, y1, col):
    """A thin line from a name to its spot."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    sh.bind()
    sh.uniform_float("color", col)
    batch_for_shader(sh, "LINES", {"pos": [(x0, y0), (x1, y1)]}).draw(sh)


def wide(t, size):
    import blf
    blf.size(0, size)
    return blf.dimensions(0, t)[0]


def write(x, y, t, size, col=WHITE):
    import blf
    blf.size(0, size)
    blf.color(0, col[0], col[1], col[2], 1)
    blf.position(0, round(x), round(y), 0)
    blf.draw(0, t)


# ---------------------------------------------------------------- the buttons at the bottom
choosing = False                                             # the row of switches is open


class Item:
    def __init__(self, kind, key, text, w, on=False, value=0.0, low=0.0, number=""):
        self.kind, self.key, self.text, self.w, self.on, self.value, self.low, self.number = kind, key, text, w, on, value, low, number
        self.x = self.y = self.h = 0

    def hit(self, x, y):
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h


def room(context):
    """(left, right) of the view that no side panel covers."""
    from . import panel
    side = {r.type: r.width for r in context.area.regions if r.width > 1}
    a, b, w = side.get("TOOLS", 0) + 12, context.region.width - side.get("UI", 0) - 12, panel.width(context)
    if w:
        a, b = (a + w + 4, b) if panel.side() == "LEFT" else (a, b - w - 4)
    return a, b


def menu_on():
    """The menu is drawn in the view instead of the sidebar."""
    p = prefs()
    return p is None or p.menu


def tidy(context):
    """With the menu in the view the sidebar only takes room. N opens it again."""
    a = context.area
    if menu_on() and a and a.type == "VIEW_3D":
        a.spaces.active.show_region_ui = False


def bar_on():
    p = prefs()
    return p is None or p.bar


def pose_text(name, x):
    """How far something is moved to look at it, in words."""
    if abs(x) < .5:
        return "0"
    if name == "pose_roll":
        return "%.0f°" % (x * 3.6)
    a, b = {"pose_steer": ("right", "left"), "pose_ride": ("up", "down"), "pose_rock": ("left up", "right up")}.get(name, ("", ""))
    return "%.0f %% %s" % (abs(x), a if x > 0 else b)


def sliders(scene):
    """[(key, name, value, low, number)] for the things this step can move."""
    from . import moving
    from .model import Vehicle
    s = scene.ddm
    if s.step == "STICKERS":
        from . import livery
        L = livery.current(scene)
        if L is None or not len(L.stickers):
            return []
        k = L.stickers[min(L.sticker, len(L.stickers) - 1)]
        return [("@u", "Left to right", k.u, 0.0, "%.0f %%" % (k.u * 100)), ("@v", "Top to bottom", k.v, 0.0, "%.0f %%" % (k.v * 100)), ("@width", "Width", min(1, k.width / 8), 0.0, "%.2f m" % k.width)]
    if s.step in ("MOVE", "SOLID"):
        from . import groups
        v = Vehicle(scene)
        A, out, done = moving.angles(v), [], set()
        only = None
        if s.step == "SOLID":
            p = s.solid_edit or s.solid_part
            only = [p] if p is not None and p.name in scene.objects else []
        for p in v.role("BED", "GATE", "MOVING") if only is None else only:
            h = v.hinge(p)
            g, m = groups.of(scene, p)
            if h and not (g and g.gid in done and not p.ddm.own_values):
                if g and not p.ddm.own_values:
                    done.add(g.gid)
                far, near = moving.ends(h)
                both = abs(near) > .5 and far * near < 0
                out.append((p.name, "%s (%d)" % (g.name, len(m)) if g and not p.ddm.own_values else p.name, (p.ddm.pose - (p.ddm.pose_back if both else 0)) / 100, -1.0 if both else 0.0, "%.0f°" % abs(A.get(p, 0))))
        return out[:6]
    if s.step == "WHEELS":
        W = [o for o in scene.objects if o.ddm.role == "WHEEL"]
        if any(o.ddm.role == "TRACKLINK" for o in scene.objects):
            return [("*roll", "Run the track", s.pose_roll / 100, -1.0, pose_text("pose_roll", s.pose_roll))]
        if not W:
            return []
        a = [("*steer", "Steer")] if any(w.ddm.steer for w in W) or any(o.ddm.role == "STEERWHEEL" for o in scene.objects) else []
        a.append(("*ride", "Springs"))
        if any(o.ddm.rock for o in W):
            a.append(("*rock", "Tilt the axles"))
        a.append(("*roll", "Spin the wheels"))
        return [(k, t, getattr(s, "pose_" + k[1:]) / 100, -1.0, pose_text("pose_" + k[1:], getattr(s, "pose_" + k[1:]))) for k, t in a]
    return []


def split(items, space, gap):
    """As many rows as the width needs, each about equally long."""
    total = sum(q.w + gap for q in items)
    n = max(1, math.ceil(total / space))
    while True:
        rows, part, w = [], [], 0
        for q in items:
            if part and (w + q.w > space or w + q.w / 2 > total / n and len(rows) < n - 1):
                rows.append(part)
                part, w = [], 0
            part.append(q)
            w += q.w + gap
        rows.append(part)
        if len(rows) <= n or n > len(items):
            return rows[::-1]                                # the rows go from the bottom up
        n += 1


def arrange(context):
    """Every button with its place, from the bottom up."""
    sc, s, k = context.scene, context.scene.ddm, scale()
    x0, x1 = room(context)
    f, pad, gap, H = 14 * k, 12 * k, 4 * k, 32 * k
    space = x1 - x0 - 12 * k
    p = prefs()
    if space < 200 or p and not p.bar:
        return []
    n = sum(p.level == "STOP" for p in s.problems)
    for names, edge in ((2, pad), (2, pad * .6), (3, pad), (1, pad), (0, pad)):            # all names, closer, in two rows, only the picked one, numbers only
        row = []
        for i, (a, t) in enumerate(steps(sc)):
            t = "%d  %s" % (i + 1, t) if names > 1 or names == 1 and s.step == a else str(i + 1)
            row.append(Item("STEP", a, t, wide(t, f) + 2 * edge, s.step == a, number="!" if n and a == "START" else ""))
        rows = split(row, space, gap) if names == 3 else [row]
        if len(rows) < 3 and all(sum(q.w + gap for q in r) < space for r in rows):
            break
    rows = [(r, H) for r in rows]
    if s.step == "PLAY":                                     # here the switches are the vehicles
        L = [Item("MINE", "", s.name, wide(s.name, f) + 34 * k, True)]
        if not len(s.crew) and s.kind == "wheeled":
            L.append(Item("MATE", "-1", "Ready trailer", wide("Ready trailer", f) + 34 * k, s.play_ready))
        for i, m in enumerate(s.crew):
            t = m.title()
            L.append(Item("MATE", str(i), t, wide(t, f) + 34 * k, m.on))
        L.append(Item("ADD", "", "+  Add a vehicle", wide("+  Add a vehicle", f) + 2 * pad))
        rows += [(r, H * .94) for r in split(L, space, gap)]
        rows.append(([Item("GO", "", "Start the playtest", wide("Start the playtest", f * 1.15) + 4 * pad)], H * 1.25))
    elif s.step == "STICKERS":
        from . import livery
        Q = livery.current(sc)
        L = [Item("STICK", str(i), "Sticker %d" % (i + 1), wide("Sticker %d" % (i + 1), f) + 2 * pad, i == Q.sticker) for i in range(len(Q.stickers))] if Q else []
        if L:
            t = "Move it with the mouse"
            L.append(Item("GO", "STICKER", t, wide(t, f * 1.15) + 2 * pad))
            rows += [(r, H * .94) for r in split(L, space, gap)]
    elif s.mod == "PAINT":
        L = [Item("LIVERY", str(i), q.title or "Paint %d" % (i + 1), wide(q.title or "Paint %d" % (i + 1), f) + 2 * pad, i == s.livery) for i, q in enumerate(s.liveries)] if s.step != "OUT" else []
        rows += [(r, H * .94) for r in split(L, space, gap)] if L else []
    else:
        on, g = layers(sc), f * .86
        t = "Close" if choosing else "Show / hide names and lines"
        L = [Item("CHOOSE", "", t, wide(t, g) + 18 * k)]
        if choosing:
            L = [Item("SEE", a, t, wide(t, g) + 32 * k, a in on) for a, t, _ in switches(sc)] + L
            a = "NEEDED" if s.step in remembered(s) or not s.show_lines else "ALL" if len(on) < len(switches(sc)) else "NOTHING"
            t = {"NEEDED": "As usual", "ALL": "Show all", "NOTHING": "Hide all"}[a]
            L.insert(-1, Item("SEE", a, t, wide(t, g) + 18 * k))
            if s.mod == "VEHICLE" and on & {"WHEEL", "RAM"}:
                t = "Colour through other parts"
                L.insert(-2, Item("SEE", "INSIGHT" if s.through else "THROUGH", t, wide(t, g) + 32 * k, s.through))
        rows += [(r, 25 * k) for r in split(L, space, gap)]
    L = sliders(sc)
    w = min(250 * k, space)
    if L and (space + gap) / len(L) - gap >= 170 * k:        # all in one row, if that leaves room for name and number
        w = min(w, (space + gap) / len(L) - gap)
    L = [Item("SLIDE", a, t, w, False, v, low, num) for a, t, v, low, num in L]
    each = max(1, int((space + gap + 1) // (w + gap)))
    rows += [(L[i:i + each], H) for i in range(0, len(L), each)]
    if L and s.step in ("MOVE", "WHEELS") or s.posing:
        t = "Try it out. Nothing is changed"
        L = [Item("NOTE", "", t, wide(t, f * .92) + 2 * pad)]
        if s.posing:
            L.append(Item("REST", "", "Put everything back", wide("Put everything back", f) + 2 * pad))
        rows.append((L if sum(q.w + gap for q in L) < space else L[-1:], H * .9))
    hud = next((r for r in context.area.regions if r.type == "HUD" and r.width > 1), None)
    y, out = 16 * k + (min(hud.height, 30 * k) + 4 * k if hud else 0), []          # above Blender's little box of the last action
    for row, h in rows:
        x = x0 + 6 * k + (space - sum(q.w + gap for q in row) + gap) / 2
        for q in row:
            q.x, q.y, q.h = x, y, h
            x += q.w + gap
        out += row
        y += h + 12 * k
    return out


def paint(items, hot, grab):
    k = scale()
    f, rows = 14 * k, {}
    for q in items:
        rows.setdefault(round(q.y), []).append(q)
    for L in rows.values():
        card(L[0].x - 6 * k, L[0].y - 5 * k, L[-1].x + L[-1].w - L[0].x + 12 * k, L[0].h + 10 * k, CARD, 9 * k)
    for q in items:
        over, mid = hot == (q.kind, q.key), q.y + q.h / 2
        if q.kind == "SLIDE":
            at = q.x + q.w * (q.value - q.low) / (1 - q.low)
            zero = q.x + q.w * -q.low / (1 - q.low)
            card(q.x, q.y, q.w, q.h, SOFT, 6 * k)
            if abs(at - zero) > 2:
                card(min(at, zero), q.y, abs(at - zero), q.h, (.80, .46, .06, 1), 6 * k)
            card(min(max(q.x, at - 2.5 * k), q.x + q.w - 5 * k), q.y, 5 * k, q.h, WHITE + (1,) if over or grab else ACCENT, 2 * k)
            t = q.text
            while len(t) > 3 and wide(t, f) > q.w * .68:
                t = t[:-1]
            write(q.x + 12 * k, mid - f * .36, t, f)
            write(q.x + q.w - 12 * k - wide(q.number, f), mid - f * .36, q.number, f)
        elif q.kind == "NOTE":
            write(q.x + 12 * k, mid - f * .33, q.text, f * .92, DIM)
        elif q.kind in ("SEE", "MATE", "MINE"):
            g, toggle = f * (.86 if q.kind == "SEE" else 1), q.kind != "SEE" or q.key in ALL or q.key in ("THROUGH", "INSIGHT")
            card(q.x, q.y, q.w, q.h, HOT if over and q.kind != "MINE" else SOFT if q.on or not toggle else OFF, 5 * k)
            if toggle:
                d = 9 * k
                card(q.x + 9 * k, mid - d / 2, d, d, GOOD if q.on else (.34, .37, .42, 1), d / 2)
            write(q.x + (23 * k if toggle else 9 * k), mid - g * .36, q.text, g, WHITE if q.on or over or not toggle else DIM)
        else:
            strong, g = q.on or q.kind in ("REST", "GO"), f * (1.15 if q.kind == "GO" else .86 if q.kind == "CHOOSE" else 1)
            card(q.x, q.y, q.w, q.h, ACCENT if strong else HOT if over else SOFT, 6 * k)
            write(q.x + (q.w - wide(q.text, g)) / 2, mid - g * .36, q.text, g, INK if strong else WHITE)
            if q.number:
                d = 9 * k
                card(q.x + q.w - d, q.y + q.h - d, d, d, RED, d / 2)


hot_name = ""                                                # the label under the mouse


def late(area):
    """Once more when the sidebar has just been opened."""
    try:
        for r in area.regions:
            if r.type == "UI" and r.width > 1:
                r.active_panel_category = "Item"
                r.tag_redraw()
    except (ReferenceError, TypeError, AttributeError):
        pass


def tab(context, name):
    """Brings this tab of the sidebar to the front."""
    context.space_data.show_region_ui = True
    for r in context.area.regions:
        if r.type == "UI":
            try:
                r.active_panel_category = name
            except (TypeError, AttributeError):              # the sidebar was closed until now and has no tabs yet
                pass
            r.tag_redraw()


class DDM_GT_dock(bpy.types.Gizmo):
    """All the buttons are one gizmo, so they can look the way we want."""
    bl_idname = "DDM_GT_dock"
    __slots__ = ("items", "hot", "grab", "down", "start", "drag", "hold")

    def setup(self):
        if not hasattr(self, "items"):
            self.items, self.hot, self.grab, self.down, self.start, self.drag = [], None, None, None, (0, 0), None

    def draw(self, context):
        self.items = arrange(context)
        paint(self.items, self.hot, self.grab)

    def under(self, x, y):
        return next((q for q in self.items if q.hit(x, y)), None)

    def test_select(self, context, location):
        global hot_name
        from . import overlay
        q = self.under(*location)
        hot = (q.kind, q.key) if q else None
        n = "" if q else overlay.under(context.region, *location) or ""
        if hot != self.hot or n != hot_name:
            self.hot, hot_name = hot, n
            context.area.tag_redraw()
        return 0 if q or n else -1

    def pick(self, context, name, more):
        """A label was clicked: selects the thing and shows its settings. With Shift it is added to the selection."""
        o = context.scene.objects.get(name)
        if o is None:
            return
        if more:
            o.select_set(True)
            context.view_layer.objects.active = o
        else:
            bpy.ops.ddm.goto(target=name, zoom=False)
        if o.ddm.role == "STICKER":
            from . import livery
            livery.current(context.scene).sticker = o.ddm.index
        from .points import NAMES
        m = o.ddm.partner
        if m is not None and (o.ddm.role in NAMES or o.ddm.role == "LAMP") and m.name in context.view_layer.objects and not more:
            m.hide_set(False)                                # a place and its model are moved together
            m.select_set(True)
        bpy.ops.ed.undo_push(message="Select")
        if menu_on():
            context.scene.ddm.tab = "PART"
            return
        tab(context, "Item")
        bpy.app.timers.register(lambda a=context.area: late(a), first_interval=.15)

    def slide(self, context, x):
        q, s = self.grab, context.scene.ddm
        t = q.low + (1 - q.low) * min(1, max(0, (x - q.x) / q.w))
        if q.low < 0 and abs(t) < .04:                       # catches the middle
            t = 0
        if q.key in ("*steer", "*ride", "*rock", "*roll"):
            setattr(s, "pose_" + q.key[1:], t * 100)
        elif q.key[0] == "@":
            from . import livery
            L = livery.current(context.scene)
            p = L.stickers[min(L.sticker, len(L.stickers) - 1)]
            setattr(p, q.key[1:], max(.05, round(t * 8, 2)) if q.key == "@width" else round(t, 3))
        else:
            o = context.scene.objects.get(q.key)
            if o:
                if q.low < 0 and (t < 0) != bool(o.ddm.pose_back):
                    o.ddm.pose = o.ddm.pose_back = 0
                setattr(o.ddm, "pose_back" if t < 0 else "pose", abs(t) * 100)
        context.area.tag_redraw()

    def invoke(self, context, event):
        from . import overlay
        x, y = event.mouse_region_x, event.mouse_region_y
        q = self.under(x, y)
        self.grab = q if q and q.kind == "SLIDE" else None
        self.down = (q, None if q else overlay.under(context.region, x, y), event.shift)
        self.start, self.drag = (x, y), None
        if self.grab:
            self.slide(context, x)
        return {"RUNNING_MODAL"}                             # what was clicked happens when the button is let go, else the model behind gets the click too

    def modal(self, context, event, tweak):
        if self.grab and event.type == "MOUSEMOVE":
            self.slide(context, event.mouse_region_x)
        elif event.type == "MOUSEMOVE" and self.down and self.down[1]:
            x, y = event.mouse_region_x, event.mouse_region_y
            if self.drag is None and math.hypot(x - self.start[0], y - self.start[1]) > 5 * scale():
                self.take(context)
            if self.drag:
                self.pull(context, x, y)
        return {"RUNNING_MODAL"}

    def take(self, context):
        """Starts to pull a cylinder's end or a hinge by its name. It stays in the plane its part turns in, so nothing slips sideways."""
        from .model import Vehicle, axis_of, up
        sc = context.scene
        o = sc.objects.get(self.down[1])
        if o is None or o.ddm.role not in ("RAM_A", "RAM_B", "HINGE"):
            return
        self.pick(context, o.name, False)
        n = axis_of(o) if o.ddm.role == "HINGE" else None
        if n is None:
            v = Vehicle(sc)
            r = v.ram(o if o.ddm.role == "RAM_A" else o.ddm.partner)
            n = axis_of(r.hinge) if r.hinge else None
        self.drag = o, o.matrix_basis.copy(), o.matrix_world.translation.copy(), n
        self.hold = None
        if o.ddm.role != "HINGE" and sc.ddm.ram_stop:
            from . import reach
            self.hold = reach.Pull(sc, o)

    def pull(self, context, x, y):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        from . import live
        from .shapes import attach, world_of
        o, _, at, n = self.drag
        r, r3 = context.region, context.region_data
        look = region_2d_to_vector_3d(r, r3, (r.width / 2, r.height / 2))
        if n is None or abs(n.dot(look)) < .2:               # seen edge-on that plane is useless: then along the screen
            n = look
        P = []
        for c in (self.start, (x, y)):
            a, d = region_2d_to_origin_3d(r, r3, c), region_2d_to_vector_3d(r, r3, c)
            if abs(d.dot(n)) < 1e-4:
                return
            P.append(a + d * ((at - a).dot(n) / d.dot(n)))
        M = world_of(o)
        M.translation = at + P[1] - P[0]
        if self.hold:
            M.translation = self.hold.at(M.translation)
        attach(o, o.parent, M)
        if self.hold:
            self.hold.put()
        context.view_layer.update()
        if not context.scene.ddm.posing:
            live.drag(context.scene)
        context.area.tag_redraw()

    def exit(self, context, cancel):
        if self.drag:
            from . import live
            if cancel:
                o, m, _, _ = self.drag
                o.matrix_basis = m
            else:
                bpy.ops.ed.undo_push(message="Move a point")
            live.mark()
        elif self.grab:
            if self.grab.key[0] == "@":
                bpy.ops.ed.undo_push(message="Slider")
        elif self.down and not cancel:
            q, name, shift = self.down
            if name:
                self.pick(context, name, shift)
            elif q:
                self.act(context, q)
        self.grab = self.down = self.drag = None
        context.area.tag_redraw()

    def act(self, context, q):
        if q.kind == "STEP":
            bpy.ops.ddm.step("EXEC_DEFAULT", True, to=q.key)
            context.scene.ddm.tab = "STEP"
            if context.space_data.show_region_ui and not menu_on():
                tab(context, "Dirt Digger")
        elif q.kind == "SEE":
            bpy.ops.ddm.see("EXEC_DEFAULT", True, what=q.key)
        elif q.kind == "CHOOSE":
            global choosing
            choosing = not choosing
        elif q.kind == "REST":
            bpy.ops.ddm.rest("EXEC_DEFAULT", True)
        elif q.kind == "MATE":
            bpy.ops.ddm.crew_edit("EXEC_DEFAULT", True, index=int(q.key), what="ON")
        elif q.kind == "ADD":
            bpy.ops.wm.call_menu(name="DDM_MT_crew")
        elif q.kind == "LIVERY":
            bpy.ops.ddm.paint_edit("EXEC_DEFAULT", True, what="PICK", index=int(q.key))
        elif q.kind == "STICK":
            bpy.ops.ddm.sticker_edit("EXEC_DEFAULT", True, what="PICK", index=int(q.key))
        elif q.kind == "GO" and q.key == "STICKER":
            bpy.ops.ddm.sticker_place("INVOKE_DEFAULT")
        elif q.kind == "GO":
            bpy.ops.ddm.playtest("INVOKE_DEFAULT")
        for a in context.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()


class DDM_GGT_dock(bpy.types.GizmoGroup):
    bl_idname = "DDM_GGT_dock"
    bl_label = "Dirt Digger buttons"
    bl_space_type, bl_region_type = "VIEW_3D", "WINDOW"
    bl_options = {"PERSISTENT", "SHOW_MODAL_ALL"}            # the buttons stay while a slider is pulled

    @classmethod
    def poll(cls, context):
        s = context.scene.ddm
        return s.active and not s.playtest

    def setup(self, context):
        self.gizmos.new(DDM_GT_dock.bl_idname).use_draw_modal = True


classes = (DDM_OT_see, DDM_OT_step, DDM_GT_dock, DDM_GGT_dock)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
