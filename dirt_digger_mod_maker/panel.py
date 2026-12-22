# SPDX-License-Identifier: GPL-3.0-or-later
"""The side panel in the 3D view. It draws the very same menus as the sidebar (ui.py), but big and in the look of the buttons below, so no function can be missing."""
import math
import time
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import BoolProperty

from . import rules, view
from .view import ACCENT, DIM, GOOD, HOT, INK, OFF, SOFT, WHITE, card, wide, write

CARD = (.07, .08, .10, 1)                                    # solid: easier to read than see-through

BOX, EDGE = (.125, .14, .17, 1), (.22, .25, .30, 1)
MARK = {"ERROR": (1, .72, .15, 1), "CANCEL": (1, .30, .25, 1), "CHECKMARK": GOOD, "INFO": (.35, .65, 1, 1), "FORWARD": ACCENT}
STRIPS = ((.93, .36, .36), (.95, .59, .26), (.95, .83, .30), (.47, .80, .36), (.31, .72, .93), (.55, .47, .92), (.90, .47, .80), (.62, .46, .33))       # the group colours
ONLY_ICON = {"TRIA_DOWN": "\u25be", "TRIA_RIGHT": "\u25b8", "X": "\u00d7", "TRIA_UP": "\u25b2", "VIEWZOOM": "Show", "ADD": "+"}
TABS = (("STEP", "This step"), ("PART", "Selected"), ("BUILD", "Add"), ("VIEW", "Settings"))
WIDE = (300, 400, 520)                                        # what the double arrow at the top goes through


class Props:
    """Takes the settings of a button, like the thing Blender's layout.operator() gives back."""


class Leaf:
    def __init__(self, kind, text="", icon="NONE", **k):
        self.kind, self.text, self.icon, self.on, self.ok, self.big, self.alert = kind, str(text), icon, False, True, 1.0, False
        self.data = self.name = self.value = self.idname = self.props = self.colour = None
        self.x = self.y = self.w = self.h = 0
        self.lines, self.less, self.slider = [], 0, False
        self.__dict__.update(k)

    @property
    def id(self):
        return self.kind, self.text, self.name, self.idname, str(self.value), round(self.x), round(self.y0)

    def hit(self, x, y):
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h


class Paper:
    """The part of Blender's UILayout that ui.py uses."""
    def __init__(self, kind="col", align=False, columns=0):
        self.kind, self.align, self.columns, self.kids = kind, align, columns, []
        self.scale_y, self.scale_x, self.enabled, self.alert = 1.0, 1.0, True, False
        self.use_property_split = self.use_property_decorate = False

    def _add(self, k):
        self.kids.append(k)
        return k

    def column(self, align=False, **_):
        return self._add(Paper("col", align))

    def row(self, align=False, **_):
        return self._add(Paper("row", align))

    def box(self):
        return self._add(Paper("box"))

    def grid_flow(self, columns=2, align=False, **_):
        return self._add(Paper("grid", align, max(1, columns)))

    def separator(self, type="", **_):
        self._add(Leaf("LINE" if type == "LINE" else "GAP"))

    def label(self, text="", icon="NONE", **_):
        self._add(Leaf("LABEL", text, icon))

    def wrapped(self, text, icon="NONE", less=0):
        self._add(Leaf("TEXT", text, icon))
        return self

    def panel(self, idname, default_closed=False):
        head = self._add(Paper("head"))
        head.idname = idname
        head.open = opened.get(idname, not default_closed)
        return head, self.column() if head.open else None

    def operator(self, idname, text=None, icon="NONE", depress=False, icon_value=0, emboss=True, **_):
        o = operator(idname)
        p = Props()
        self._add(Leaf("OP", o.get_rna_type().name if text is None else text, icon, idname=idname, props=p, on=depress, ok=o.poll()))
        return p

    def picture(self, path, size=3.2):
        """A small picture, as many lines high as size says."""
        self._add(Leaf("PICTURE", "", path=path, size=size))

    def menu(self, idname, text=None, icon="NONE"):
        self._add(Leaf("MENU", text or getattr(bpy.types, idname).bl_label, icon, idname=idname))

    def prop_enum(self, data, name, value, text=None, icon="NONE"):
        it = data.bl_rna.properties[name].enum_items.get(value)
        if icon == "NONE" and it.icon.startswith("STRIP_COLOR_"):
            icon, text = it.icon, ""                         # a colour to pick: a square says it
        self._add(Leaf("PICK", text if text is not None else it.name, icon, data=data, name=name, value=value, on=getattr(data, name) == value))

    def prop(self, data, name, text=None, icon="NONE", slider=False, toggle=False, expand=False, **_):
        r = data.bl_rna.properties[name]
        t = r.name if text is None else text
        if r.type == "ENUM" and expand:
            q = self if self.kind == "row" else self.row(True)
            for it in r.enum_items:
                q.prop_enum(data, name, it.identifier)
            return
        x = getattr(data, name)
        if r.type == "BOOLEAN":
            self._add(Leaf("TOGGLE" if toggle else "TICK", t, icon, data=data, name=name, on=bool(x)))
        elif r.type in ("FLOAT", "INT") and not getattr(r, "is_array", False):
            self._add(Leaf("NUMBER", t, icon, data=data, name=name, value=x, slider=slider or sub(r) == "PERCENTAGE"))
        elif r.type == "ENUM":
            it = r.enum_items.get(x)
            self._add(Leaf("CHOICE", t, icon, data=data, name=name, value=it.name if it else str(x)))
        elif r.type == "FLOAT" and sub(r).startswith("COLOR"):
            self._add(Leaf("COLOUR", t, icon, data=data, name=name, colour=tuple(x)[:3]))
        else:
            self._add(Leaf("FIELD", t, icon, data=data, name=name, value=x.name if r.type == "POINTER" and x else x or ""))


opened = {}                                                  # which folded parts are open


def operator(idname):
    a, b = idname.split(".")
    return getattr(getattr(bpy.ops, a), b)


def sub(r):
    """The kind of a number. Asking for it on a length makes Blender grumble in the console."""
    return r.subtype if r.type not in ("FLOAT", "INT") or r.unit == "NONE" else ""


def number(data, name):
    """A value the way Blender writes it."""
    r, x = data.bl_rna.properties[name], getattr(data, name)
    if name in ("pose_steer", "pose_ride", "pose_rock", "pose_roll"):
        return view.pose_text(name, x)
    if r.type == "INT":
        return str(x)
    if r.unit == "LENGTH":
        return "%.1f cm" % (x * 100) if abs(x) < .995 else "%.2f m" % x
    return "%.*f%s" % (min(2, r.precision), x, " %" if sub(r) == "PERCENTAGE" else "")


# ---------------------------------------------------------------- what is in it
def fill(context, tab):
    """The content of a tab as a Paper."""
    from . import ui
    l, s = Paper(), context.scene.ddm
    if s.playtest:
        ui.DDM_PT_playing.draw(SimpleNamespace(layout=l), context)
        return l
    if tab == "PART":
        ui.item(l, context)
    elif tab == "BUILD":
        ui.build_tools(l, context)
    elif tab == "VIEW":
        ui.what_you_see(l, context)
    else:
        p = view.prefs()
        if p and not p.bar:                                  # without the buttons below the steps are here
            g = l.grid_flow(columns=3, align=True)
            for i, (k, t) in enumerate(view.steps(context.scene)):
                g.prop_enum(s, "step", k, text="%d %s" % (i + 1, t))
        if s.posing and not view.bar_on():
            l.operator("ddm.rest", icon="LOOP_BACK")
        n = sum(q.level == "STOP" for q in s.problems)
        if n and s.step not in ("START", "OUT"):
            l.label(text="%d thing%s missing, see 1 Start" % (n, "" if n == 1 else "s"), icon="ERROR")
        for c in sorted((c for c in ui.classes if getattr(c, "bl_category", "") == "Dirt Digger" and c not in (ui.DDM_PT_steps, ui.DDM_PT_here)), key=lambda c: getattr(c, "bl_order", 0)):
            if c.when(context):
                if "HIDE_HEADER" in getattr(c, "bl_options", ()):
                    c.draw(SimpleNamespace(layout=l), context)
                else:
                    head, body = l.panel(c.__name__, "DEFAULT_CLOSED" in getattr(c, "bl_options", ()))
                    head.label(text=c.bl_label)
                    if body:
                        c.draw(SimpleNamespace(layout=body), context)
    return l


# ---------------------------------------------------------------- where everything goes
class Book:
    """The panel of one 3D view."""
    def __init__(self):
        self.items, self.cards, self.tabs, self.tall, self.rect = [], [], [], 0, (0, 0, 0, 0)
        self.scroll, self.built, self.cost, self.key, self.hot, self.inner = {}, 0.0, 0.0, None, None, (0, 0)

    def build(self, context):
        t0 = time.perf_counter()
        s = context.scene.ddm
        k = view.scale()
        x, y, w, h = place(context)
        tab = "PLAY" if s.playtest else s.tab
        key = context.scene.name, tab, s.step, (x, y, w, h), k, context.object, s.posing
        if key == self.key and t0 - self.built < min(.4, self.cost * 5):       # while the view turns the old one is good enough
            later()
            return
        self.key, self.rect, self.k = key, (x, y, w, h), k
        self.items, self.cards = [], []
        self.f = 13 * k
        head = 44 * k
        l = fill(context, tab)
        pad = 10 * k
        top = y + h - head
        self.tall = self.lay(l, x + pad, top - 4 * k, w - 2 * pad - 5 * k, 1.0, True, False)
        self.inner = y + 6 * k, top
        room = self.inner[1] - self.inner[0]
        self.scroll[tab] = max(0, min(self.scroll.get(tab, 0), self.tall + 12 * k - room))
        self.tab = tab
        self.tabs = []
        if not s.playtest:
            names, g, b = dict(TABS, STEP=view.label(context.scene, s.step)), 4 * k, 24 * k
            p = view.prefs()
            end = [Leaf("WIDE", "\u2194")] * bool(p) + [Leaf("FOLD", "\u00ab" if side() == "LEFT" else "\u00bb")]        # wider, and fold it away
            room_ = w - 2 * pad - len(end) * (b + g) - (len(names) - 1) * g
            N = [wide(t, self.f * .92) + 12 * k for t in names.values()]
            z = x + pad
            for (a, t), e in zip(names.items(), N):
                q = Leaf("TAB", t, value=a, on=a == tab)
                e = e * room_ / sum(N)
                q.x, q.y, q.w, q.h, q.y0 = z, y + h - 36 * k, e, 28 * k, 0
                self.tabs.append(q)
                z += e + g
            for q in end:
                q.x, q.y, q.w, q.h, q.y0 = z, y + h - 36 * k, b, 28 * k, 0
                self.tabs.append(q)
                z += b + g
        self.built, self.cost = t0, time.perf_counter() - t0

    def lay(self, n, x, top, w, big, ok, alert):
        """Puts a node at a place, top down. Returns its height."""
        k, U = self.k, 25 * self.k
        if isinstance(n, Leaf):
            n.ok, n.alert, n.big = n.ok and ok, alert, big
            if n.kind == "TEXT":
                g = self.f * .96
                mark = 16 * k if n.icon in MARK else 0
                n.lines = fold(n.text, g, w - 4 * k - mark)
                h = len(n.lines) * g * 1.42 + 3 * k
            elif n.kind == "GAP":
                h = 6 * k
            elif n.kind == "LINE":
                h = 9 * k
            elif n.kind == "PICTURE":
                h = U * n.size
            else:
                h = U * (big if n.kind not in ("LABEL",) else min(big, 1.05))
            n.x, n.y, n.w, n.h, n.y0 = x, top - h, w, h, top
            self.items.append(n)
            return h
        big, ok, alert = big * n.scale_y, ok and n.enabled, alert or n.alert
        if not n.kids:
            return 0
        if n.kind == "head":
            c = Leaf("HEAD", " ".join(q.text for q in n.kids if isinstance(q, Leaf)), value=n.idname, on=n.open)
            c.x, c.y, c.w, c.h, c.y0 = x, top - U * 1.05, w, U * 1.05, top
            self.items.append(c)
            return c.h
        if n.kind == "box":
            p, i = 7 * k, len(self.cards)
            self.cards.append(None)
            h = self.stack(n.kids, x + p, top - p, w - 2 * p, big, ok, alert, 4 * k) + 2 * p
            self.cards[i] = (x, top - h, w, h, alert)
            return h
        if n.kind == "grid":
            g, each = 3 * k, (w - (n.columns - 1) * 3 * k) / n.columns
            y = 0
            for i in range(0, len(n.kids), n.columns):
                y += max(self.lay(q, x + j * (each + g), top - y, each, big, ok, alert) for j, q in enumerate(n.kids[i:i + n.columns])) + g
            return y - g
        if n.kind == "row":
            g = (2 if n.align else 5) * k
            fixed = {i: (U * 1.05 if q.kind != "TICK" else 20 * k) for i, q in enumerate(n.kids) if isinstance(q, Leaf) and not q.text and q.kind in ("OP", "TICK", "TOGGLE")}
            for i, q in enumerate(n.kids):
                if isinstance(q, Leaf) and q.kind == "PICTURE":
                    fixed[i] = U * q.size
            for i, q in enumerate(n.kids):
                if i in fixed and len(ONLY_ICON.get(q.icon, "")) > 1:
                    fixed[i] = wide(ONLY_ICON[q.icon], self.f) + 14 * k
            share = [0 if i in fixed else 1.0 for i in range(len(n.kids))]
            rest = w - sum(fixed.values()) - g * (len(n.kids) - 1)
            h = 0
            for i, q in enumerate(n.kids):
                e = fixed.get(i) or rest * share[i] / max(1, sum(share))
                h = max(h, self.lay(q, x, top, e, big, ok, alert))
                x += e + g
            return h
        return self.stack(n.kids, x, top, w, big, ok, alert, (2 if n.align else 5) * k)

    def stack(self, kids, x, top, w, big, ok, alert, gap):
        y = 0
        for q in kids:
            h = self.lay(q, x, top - y, w, big, ok, alert)
            y += h + gap if h else 0
        return max(0, y - gap)

    def under(self, x, y):
        """What is at this place of the view."""
        q = next((q for q in self.tabs if q.hit(x, y)), None)
        if q is None and self.inner[0] <= y <= self.inner[1]:
            d = self.scroll.get(self.tab, 0)
            q = next((q for q in self.items if q.kind not in ("LABEL", "TEXT", "GAP", "LINE") and q.hit(x, y - d)), None)
        return q

    def over(self, x, y):
        a, b, w, h = self.rect
        return a <= x <= a + w and b <= y <= b + h

    def edge(self, x, y):
        """The border between menu and view, where it can be pulled wider."""
        a, b, w, h = self.rect
        out = x - a - w if side() == "LEFT" else a - x
        return -3 * self.k <= out <= 9 * self.k and b <= y <= b + h

    def bar(self):
        """(x, low end, height, how many pixels of content one pixel stands for) of the scroll bar, or None."""
        a, b = self.inner
        room, tall = b - a, self.tall + 12 * self.k
        if tall <= room + 1:
            return None
        h = max(24 * self.k, room * room / tall)
        d = self.scroll.get(self.tab, 0) / (tall - room)
        x = self.rect[0] + self.rect[2] - 8 * self.k
        return x, b - h - d * (room - h), h, (tall - room) / max(1, room - h)

    def move(self, d):
        self.scroll[self.tab] = max(0, min(self.scroll.get(self.tab, 0) + d, self.tall + 12 * self.k - (self.inner[1] - self.inner[0])))

    # ---- painting
    def paint(self, context):
        import gpu
        x, y, w, h = self.rect
        k, f = self.k, self.f
        card(x, y, w, h, CARD, 10 * k)
        for q in self.tabs:
            over = self.hot == q.id
            g = f * .92
            card(q.x, q.y, q.w, q.h, ACCENT if q.on else HOT if over else SOFT, 6 * k)
            self.text(q.text, q.x, q.y, q.w, q.h, g, INK if q.on else WHITE, "mid")
        a, b = self.inner
        gpu.state.scissor_test_set(True)
        gpu.state.scissor_set(int(x), int(a), int(w), int(b - a))
        d = self.scroll.get(self.tab, 0)
        try:
            for c in self.cards:
                if c and c[1] + d < b and c[1] + c[3] + d > a:
                    card(c[0], c[1] + d, c[2], c[3], (.30, .10, .09, 1) if c[4] else BOX, 8 * k)
            for q in self.items:
                if q.y + d < b and q.y + q.h + d > a:
                    self.leaf(q, q.y + d)
        finally:
            gpu.state.scissor_test_set(False)
        z = x + w + 2 * k if side() == "LEFT" else x - 6 * k                        # the grip to pull it wider
        card(z, y + h / 2 - 26 * k, 4 * k, 52 * k, ACCENT if self.hot == "EDGE" else (.45, .49, .56, 1), 2 * k)
        s = self.bar()
        if s:
            card(s[0], s[1], 4 * k, s[2], HOT if self.hot == "BAR" else EDGE, 2 * k)

    def text(self, t, x, y, w, h, g, col, how="left"):
        n = len(t)
        while n > 2 and wide(t[:n], g) > w - 2:
            n -= 1
        t = t[:n].rstrip() + ("\u2026" if n < len(t) else "")
        write(x + (w - wide(t, g)) / 2 if how == "mid" else x + w - wide(t, g) if how == "right" else x, y + h / 2 - g * .36, t, g, col)

    def leaf(self, q, y):
        k, f, p = self.k, self.f, 9 * self.k
        over = self.hot == q.id and q.ok
        ink = WHITE if q.ok else (.42, .45, .50)
        x, w, h, r = q.x, q.w, q.h, 5 * k
        if q.kind in ("LABEL", "TEXT"):
            c = MARK.get(q.icon)
            e = 0
            if c:
                z = y + h - f * .9 if q.kind == "TEXT" else y + h / 2
                card(x + 2 * k, z - 4 * k, 8 * k, 8 * k, c, 4 * k)
                e = 16 * k
            col = (1, .72, .66) if q.alert else WHITE if q.kind == "LABEL" else (.80, .83, .88)
            if q.kind == "LABEL":
                self.text(q.text, x + 2 * k + e, y, w - e - 2 * k, h, f, col)
            else:
                g = f * .96
                for i, t in enumerate(q.lines):
                    write(x + 2 * k + e, y + h - (i + .9) * g * 1.42, t, g, col)
        elif q.kind == "LINE":
            card(x, y + h / 2, w, 1, EDGE, 0)
        elif q.kind == "PICTURE":
            draw_picture(q.path, x, y, w, h)
        elif q.kind == "HEAD":
            card(x, y, w, h, HOT if over else (.15, .165, .20, 1), r)
            self.text("\u25be" if q.on else "\u25b8", x + p, y, p * 1.4, h, f, DIM)
            self.text(q.text, x + p + 16 * k, y, w - 2 * p - 16 * k, h, f, WHITE)
        elif q.kind in ("OP", "MENU"):
            t = q.text or ONLY_ICON.get(q.icon, "\u2022")
            c = rules.COLOUR.get(getattr(q.props, "name", "")) if q.idname == "ddm.colour" else None
            card(x, y, w, h, ACCENT if q.on and q.ok else HOT if over else SOFT if q.ok else OFF, r)
            e = 0
            if q.icon.startswith("STRIP_COLOR_"):
                e = 17 * k
                card(x + p * .8, y + h / 2 - 5 * k, 10 * k, 10 * k, (*STRIPS[int(q.icon[-2:]) - 1], 1), 5 * k)
            if c:
                from .ui import srgb_of
                e = 17 * k
                card(x + p * .8, y + h / 2 - 6.5 * k, 13 * k, 13 * k, (.5, .5, .5, 1), 3 * k)
                card(x + p * .8 + k, y + h / 2 - 5.5 * k, 11 * k, 11 * k, (*srgb_of(c), 1), 2 * k)
            if q.kind == "MENU":
                self.text("\u25be", x, y, w - p, h, f, DIM, "right")
            g = f * (1.12 if h > 34 * k else 1)
            self.text(t, x + 5 * k + e, y, w - 10 * k - e, h, g, INK if q.on and q.ok else ink, "left" if e else "mid")
        elif q.kind in ("PICK", "TOGGLE"):
            card(x, y, w, h, (.80, .46, .06, 1) if q.on else HOT if over else SOFT, r)
            if q.icon.startswith("STRIP_COLOR_") and not q.text:
                card(x + w / 2 - 6 * k, y + h / 2 - 6 * k, 12 * k, 12 * k, (*STRIPS[int(q.icon[-2:]) - 1], 1), 4 * k)
            else:
                self.text(q.text or ONLY_ICON.get(q.icon, ""), x + 4 * k, y, w - 8 * k, h, f, WHITE if q.on or q.ok else ink, "mid")
        elif q.kind == "TICK":
            b = 15 * k
            card(x + 1 * k, y + (h - b) / 2, b, b, GOOD if q.on and q.ok else HOT if over else (.30, .33, .39, 1), 4 * k)
            if q.on:
                self.text("\u2713", x + 1 * k, y, b, h, f * .95, INK, "mid")
            self.text(q.text, x + b + 8 * k, y, w - b - 8 * k, h, f, ink)
        elif q.kind == "NUMBER":
            R = q.data.bl_rna.properties[q.name]
            card(x, y, w, h, HOT if over else (.105, .115, .14, 1), r)
            if q.slider:
                lo, hi = R.soft_min, R.soft_max
                v = getattr(q.data, q.name)
                e, z = [w * min(1, max(0, (a - lo) / (hi - lo))) for a in (v, max(lo, min(hi, 0)))]
                if abs(e - z) > 1:
                    card(x + min(e, z), y, abs(e - z), h, (.80, .46, .06, 1), r)
                card(x + min(w - 3 * k, max(0, e - 1.5 * k)), y, 3 * k, h, ACCENT, k)
            t = number(q.data, q.name)
            n = wide(t, f)
            self.text(t, x, y, w - p, h, f, ink, "right")
            self.text(q.text, x + p, y, w - n - 2.6 * p, h, f, ink if q.slider else DIM if q.ok else ink)
        else:                                                # CHOICE, FIELD, COLOUR
            card(x, y, w, h, HOT if over else (.105, .115, .14, 1), r)
            a = 0
            if q.text:
                a = min(w * .45, wide(q.text, f) + 2 * p)
                self.text(q.text, x + p, y, a - p, h, f, DIM)
            if q.kind == "COLOUR":
                card(x + a + 4 * k, y + 4 * k, w - a - 8 * k, h - 8 * k, (*(_srgb(c) for c in q.colour), 1), 3 * k)
                return
            m = 14 * k if q.kind == "CHOICE" else 0
            t = str(q.value) or ("\u2013" if q.text else "type here")
            self.text(t, x + a + p * .5, y, w - a - 1.2 * p - m, h, f, ink, "right" if q.text else "left")
            if m:
                self.text("\u25be", x, y, w - 6 * k, h, f, DIM, "right")


def _srgb(x):
    from .ui import srgb
    return srgb(x)


_tex = {}                                                    # {file: its picture for the graphics card, or False}


def _load(path):
    """Reads a picture for the graphics card. Not while a window is drawn: Blender doesn't allow new images then."""
    import gpu
    im = bpy.data.images.load(path, check_existing=False)
    try:
        im.colorspace_settings.name = "Non-Color"
        w, h = im.size
        px = np.empty(w * h * 4, "f4")
        im.pixels.foreach_get(px)
        return gpu.types.GPUTexture((w, h), format="RGBA16F", data=gpu.types.Buffer("FLOAT", w * h * 4, px.tolist()))
    finally:
        bpy.data.images.remove(im)


_wanted = []


def _fetch():
    """Loads the pictures the menu asked for, then draws the 3D views again."""
    while _wanted:
        path = _wanted.pop()
        try:
            _tex[path] = _load(path)
        except Exception:
            _tex[path] = False
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()
    return None


def texture(path):
    t = _tex.get(path)
    if t is None:                                            # asked for: loaded right after this drawing
        if len(_tex) > 200:
            _tex.clear()
        if path not in _wanted:
            _wanted.append(path)
            if not bpy.app.timers.is_registered(_fetch):
                bpy.app.timers.register(_fetch, first_interval=.01)
        return False
    return t


def draw_picture(path, x, y, w, h):
    """The small picture of a part of the shelf. Without it there is just the frame."""
    card(x, y, w, h, EDGE, 4 * view.scale())
    t = texture(path)
    if not t:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    sh = gpu.shader.from_builtin("IMAGE")
    e = 2
    b = batch_for_shader(sh, "TRI_FAN", {"pos": ((x + e, y + e), (x + w - e, y + e), (x + w - e, y + h - e), (x + e, y + h - e)), "texCoord": ((0, 0), (1, 0), (1, 1), (0, 1))})
    gpu.state.blend_set("ALPHA")
    sh.bind()
    sh.uniform_sampler("image", t)
    b.draw(sh)


def fold(t, size, w):
    out, line = [], ""
    for a in t.split():
        n = (line + " " + a).strip()
        if line and wide(n, size) > w:
            out.append(line)
            line = a
        else:
            line = n
    return out + [line]


_waits = False


def later():
    """One more picture soon, so the panel is never left with old numbers."""
    global _waits
    if _waits:
        return

    def go():
        global _waits
        _waits = False
        view.redraw()
    _waits = True
    bpy.app.timers.register(go, first_interval=.3)


books = {}


def book(region):
    return books.setdefault(region.as_pointer(), Book())


def side():
    p = view.prefs()
    return p.side if p else "LEFT"


def shown(context):
    p, s = view.prefs(), context.scene.ddm
    return (s.active or s.playtest) and (p is None or p.menu) and context.region is not None


def bounds(context):
    """(left, right, low, high) of the view that Blender's own bars leave free."""
    a = context.area
    r = {q.type: q for q in a.regions if q.width > 1 and q.height > 1}
    me = context.region
    left = r["TOOLS"].width if "TOOLS" in r else 0
    right = me.width - (r["UI"].width if "UI" in r else 0)
    high = min([q.y - me.y for q in (r.get("HEADER"), r.get("TOOL_HEADER")) if q is not None and q.y > me.y + me.height / 2] + [me.height])
    return left, right, 0, high


def width(context):
    """Pixels the panel takes from the view."""
    if not shown(context):
        return 0
    p = view.prefs()
    a, b, _, _ = bounds(context)
    if p and p.folded and not context.scene.ddm.playtest:
        return 0
    return min((p.wide if p else 300) * view.scale(), (b - a) * .62)


def place(context):
    """(x, y, width, height) of the panel."""
    k = view.scale()
    a, b, lo, hi = bounds(context)
    w = width(context)
    left = side() == "LEFT"
    top = hi - (58 * k if left and context.space_data.overlay.show_text else 8 * k) if left else hi - 8 * k - 250 * bpy.context.preferences.system.ui_scale * bool(context.space_data.show_gizmo_navigate)
    return (a + 8 * k if left else b - w - 8 * k), lo + 10 * k, w, max(120 * k, top - lo - 10 * k)


# ---------------------------------------------------------------- using it
editing = None                                               # (data, name, text) in the little window


class DDM_OT_value(bpy.types.Operator):
    """Types a value"""
    bl_idname = "ddm.value"
    bl_label = "Type it in"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        if editing is None:
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, width=300, title=editing[2] or "Type it in", confirm_text="Done")

    def draw(self, context):
        l = self.layout
        try:
            d, n, _ = editing
            l.scale_y = 1.3
            if sub(d.bl_rna.properties[n]).startswith("COLOR"):
                l.template_color_picker(d, n, value_slider=True)
                l.prop(d, n, text="")
            else:
                l.activate_init = True
                l.prop(d, n, text="")
        except ReferenceError:
            l.label(text="It is gone")

    def execute(self, context):
        bpy.ops.ed.undo_push(message=editing[2] or "Value")
        view.redraw()
        return {"FINISHED"}

    def cancel(self, context):
        self.execute(context)                                # the value was set while typing, so undo has to know


class DDM_OT_scroll(bpy.types.Operator):
    """Scrolls the panel under the mouse"""
    bl_idname = "ddm.scroll"
    bl_label = "Scroll the Dirt Digger panel"
    bl_options = {"INTERNAL"}
    down: BoolProperty()

    def invoke(self, context, event):
        if context.region is None or context.region.type != "WINDOW" or context.area.type != "VIEW_3D" or not getattr(context.scene, "ddm", None) or not width(context):
            return {"PASS_THROUGH"}
        b = book(context.region)
        if not b.over(event.mouse_region_x, event.mouse_region_y):
            return {"PASS_THROUGH"}
        b.move((60 if self.down else -60) * view.scale())
        context.area.tag_redraw()
        return {"FINISHED"}


class DDM_GT_side(bpy.types.Gizmo):
    """The whole panel is one gizmo."""
    bl_idname = "DDM_GT_side"
    __slots__ = ("grab", "start", "moved")

    def setup(self):
        if not hasattr(self, "grab"):
            self.grab, self.start, self.moved = None, None, False

    def draw(self, context):
        if not shown(context):
            return
        p, b = view.prefs(), book(context.region)
        if p and p.folded and not context.scene.ddm.playtest:
            k = view.scale()
            x0, x1, _, hi = bounds(context)
            w, h = wide("Menu", 14 * k) + 28 * k, 32 * k
            q = Leaf("FOLD", "Menu")
            q.x, q.y, q.w, q.h, q.y0 = (x0 + 8 * k if side() == "LEFT" else x1 - w - 8 * k), hi - 66 * k - h if side() == "LEFT" else hi - 270 * k, w, h, 0
            b.tabs, b.items, b.rect, b.key, b.inner = [q], [], (q.x, q.y, w, h), None, (0, 0)
            card(q.x, q.y, w, h, HOT if b.hot == q.id else CARD, 7 * k)
            write(q.x + 14 * k, q.y + h / 2 - 14 * k * .36, "Menu", 14 * k)
            return
        b.build(context)
        b.paint(context)

    def test_select(self, context, location):
        if not shown(context):
            return -1
        b = book(context.region)
        x, y = location
        q = b.under(x, y)
        hot = q.id if q else None
        s = b.bar() if b.items else None
        edge = bool(b.items) and b.edge(x, y)
        if edge:
            hot = "EDGE"
        elif q is None and s and s[0] - 4 <= x <= s[0] + 10:
            hot = "BAR"
        if hot != b.hot:
            b.hot = hot
            context.area.tag_redraw()
            context.window.cursor_set("MOVE_X" if edge else "DEFAULT")
        return 0 if edge or b.over(x, y) else -1

    def invoke(self, context, event):
        b = book(context.region)
        x, y = event.mouse_region_x, event.mouse_region_y
        q = b.under(x, y)
        self.moved, self.start = False, (x, y, b.scroll.get(getattr(b, "tab", ""), 0))
        if b.items and b.edge(x, y):
            self.grab = "EDGE"
        elif q is None:
            s = b.bar() if b.items else None
            self.grab = ("BAR", s[3]) if s and s[0] - 4 <= x <= s[0] + 10 else "PAGE"
        else:
            self.grab = q if q.ok else None
            if q.kind == "NUMBER" and q.ok:
                self.start = x, y, getattr(q.data, q.name)
        return {"RUNNING_MODAL"}

    def modal(self, context, event, tweak):
        if event.type != "MOUSEMOVE" or self.grab is None:
            return {"RUNNING_MODAL"}
        b, q = book(context.region), self.grab
        dx, dy = event.mouse_region_x - self.start[0], event.mouse_region_y - self.start[1]
        if abs(dx) + abs(dy) > 4 * view.scale():
            self.moved = True
        if not self.moved:
            return {"RUNNING_MODAL"}
        if q == "EDGE":
            p = view.prefs()
            a = b.rect
            if p:
                p.wide = (event.mouse_region_x - a[0] if side() == "LEFT" else a[0] + a[2] - event.mouse_region_x) / view.scale()
        elif q == "PAGE" or isinstance(q, Leaf) and q.kind != "NUMBER":        # pull the page itself, also when a button was caught
            b.scroll[b.tab] = self.start[2] if q == "PAGE" else b.scroll.get(b.tab, 0)
            if q == "PAGE":
                b.move(dy)
        elif isinstance(q, tuple):
            b.scroll[b.tab] = self.start[2]
            b.move(-dy * q[1])
        else:
            self.pull(q, dx, event)
        b.key = None
        context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def pull(self, q, dx, event):
        """Changes a number by pulling, like in Blender's own fields."""
        try:
            R = q.data.bl_rna.properties[q.name]
            lo, hi = R.soft_min, R.soft_max
            if q.slider:
                x = lo + (hi - lo) * min(1, max(0, (event.mouse_region_x - q.x) / q.w))
                if lo < 0 < hi and abs(x) < (hi - lo) * .03:
                    x = 0
            else:
                step = R.step / 100 if R.type == "FLOAT" else R.step
                if R.unit == "LENGTH":
                    step = max(.002, min(.05, abs(self.start[2]) * .02))
                x = self.start[2] + round(dx / (6 * view.scale())) * step * (.1 if event.shift else 1)
                x = min(R.hard_max, max(R.hard_min, x))
            setattr(q.data, q.name, int(round(x)) if R.type == "INT" else x)
        except ReferenceError:
            self.grab = None

    def exit(self, context, cancel):
        q, self.grab = self.grab, None
        b = book(context.region)
        b.key = None
        context.area.tag_redraw()
        if cancel or not isinstance(q, Leaf):
            return
        if self.moved:
            if q.kind == "NUMBER" and not q.name.startswith("pose"):
                bpy.ops.ed.undo_push(message=q.text or "Value")
            return
        try:
            press(context, q)
        except ReferenceError:
            pass                                             # what it belonged to was deleted just now
        view.redraw()


def say(context, text):
    context.window_manager.popup_menu(lambda m, c: [m.layout.label(text=t) for t in text.strip().splitlines()], title="Dirt Digger", icon="INFO")


def press(context, q):
    """What a click does."""
    global editing
    s, wm = context.scene.ddm, context.window_manager
    if q.kind == "TAB":
        s.tab = q.value
    elif q.kind == "FOLD":
        p = view.prefs()
        if p:
            p.folded = not p.folded
    elif q.kind == "WIDE":
        p = view.prefs()
        if p:
            p.wide = next((n for n in WIDE if n > p.wide + 5), WIDE[0])
    elif q.kind == "HEAD":
        opened[q.value] = not q.on
    elif q.kind == "OP":
        try:
            operator(q.idname)("INVOKE_DEFAULT", True, **vars(q.props))
        except RuntimeError as e:                            # the button said why it can't
            say(context, str(e).replace("Error: ", ""))
    elif q.kind == "MENU":
        bpy.ops.wm.call_menu(name=q.idname)
    elif q.kind in ("TICK", "TOGGLE"):
        setattr(q.data, q.name, not getattr(q.data, q.name))
        bpy.ops.ed.undo_push(message=q.text or "Switch")
    elif q.kind == "PICK":
        setattr(q.data, q.name, q.value)
        bpy.ops.ed.undo_push(message=q.text)
    elif q.kind == "CHOICE":
        d, n = q.data, q.name
        wm.popup_menu(lambda m, c: m.layout.column().props_enum(d, n), title=q.text or d.bl_rna.properties[n].name)
    else:
        editing = (q.data, q.name, q.text)
        bpy.ops.ddm.value("INVOKE_DEFAULT")


class DDM_GGT_side(bpy.types.GizmoGroup):
    bl_idname = "DDM_GGT_side"
    bl_label = "Dirt Digger panel"
    bl_space_type, bl_region_type = "VIEW_3D", "WINDOW"
    bl_options = {"PERSISTENT", "SHOW_MODAL_ALL"}

    @classmethod
    def poll(cls, context):
        p = view.prefs()
        return (context.scene.ddm.active or context.scene.ddm.playtest) and (p is None or p.menu)

    def setup(self, context):
        self.gizmos.new(DDM_GT_side.bl_idname).use_draw_modal = True


classes = (DDM_OT_value, DDM_OT_scroll, DDM_GT_side, DDM_GGT_side)
_keys = []


def register():
    for c in classes:
        bpy.utils.register_class(c)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="3D View", space_type="VIEW_3D")
        for t, d in (("WHEELUPMOUSE", False), ("WHEELDOWNMOUSE", True)):
            i = km.keymap_items.new("ddm.scroll", t, "PRESS", head=True)
            i.properties.down = d
            _keys.append((km, i))


def unregister():
    for km, i in _keys:
        km.keymap_items.remove(i)
    _keys.clear()
    books.clear()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
