# SPDX-License-Identifier: GPL-3.0-or-later
"""Which keys really work a lever in the game (kit 9, "Default keys", "The excavator's controls" and "levers"), in one place, so the menu, the labels
on the model and the playtest never say different things. Key names are the sheet's ("I", "Comma", "NumPadEight"); solve() needs no Blender."""
import re

from . import rules

# lever names that share a place in the table
GROUP = {n: g for g, ns in (("boom", "boom lift luff"), ("bucket", "bucket tilt crowd telescope extend"), ("tip", "tip bed body dump"), ("aux", "aux aux1"),
                            ("swing", "swing slew rotate"), ("stick", "stick arm hoist winch"), ("aux2", "aux2 outriggers jack")) for n in ns.split()}
# (plus, minus, controller) of the normal table
TABLE = {"boom": ("I", "K", "right_y"), "bucket": ("L", "J", "right_x"), "tip": ("R", "F", ("rb", "lb")), "aux": ("O", "U", ("rb", "lb")),
         "swing": ("Comma", "Period", "left_x"), "stick": ("Y", "H", "left_y"), "aux2": ("Home", "End", ("dpad_up", "dpad_down"))}
WORK = ("swing", "stick", "aux2")                            # these move in work mode only, when driving is held
SPARE = (("Insert", "Delete"), ("NumPadEight", "NumPadTwo"), ("NumPadSix", "NumPadFour"), ("NumPadNine", "NumPadThree"), ("NumPadSeven", "NumPadOne"))
# the excavator's table: the four arm rows by name, then three rows that fill up in order
ARM = {"swing": ("A", "D", "left_x", "Swing"), "stick": ("W", "S", "left_y", "Stick"), "boom": ("K", "I", "right_y", "Boom"), "bucket": ("L", "J", "right_x", "Bucket")}
MORE = (("R", "G", ("x", "b"), "Dozer blade / auxiliary"), ("O", "U", None, "Tiltrotator tilt"), ("Period", "Comma", None, "Tiltrotator rotate"))

SHOWN = {"Comma": ",", "Period": ".", "Slash": "/", "Semicolon": ";", "Apostrophe": "'", "LeftBracket": "[", "RightBracket": "]", "Backslash": "\\", "Hyphen": "-", "Equals": "=",
         "PageUp": "Page Up", "PageDown": "Page Down", "Add": "Num +", "Subtract": "Num -", "Multiply": "Num *", "Divide": "Num /", "Decimal": "Num ."}
DIGITS = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")
STICK_TEXT = {"left_x": "Left stick sideways", "left_y": "Left stick up / down", "right_x": "Right stick sideways", "right_y": "Right stick up / down"}
BUTTON_TEXT = {"rb": "RB", "lb": "LB", "y": "Y", "l3": "L3", "dpad_up": "D-pad up", "dpad_down": "D-pad down", "x": "X", "b": "B"}

# Blender's event names for the sheet's key names
EVENTS = {c: c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
EVENTS.update({n: n.upper() for n in DIGITS})
EVENTS.update({"NumPad" + n: "NUMPAD_%d" % i for i, n in enumerate(DIGITS)})
EVENTS.update({"Insert": "INSERT", "Delete": "DEL", "Home": "HOME", "End": "END", "Up": "UP_ARROW", "Down": "DOWN_ARROW", "Left": "LEFT_ARROW", "Right": "RIGHT_ARROW", "Comma": "COMMA", "Period": "PERIOD",
               "Slash": "SLASH", "Semicolon": "SEMI_COLON", "Apostrophe": "QUOTE", "LeftBracket": "LEFT_BRACKET", "RightBracket": "RIGHT_BRACKET", "Backslash": "BACK_SLASH", "Hyphen": "MINUS", "Equals": "EQUAL",
               "Add": "NUMPAD_PLUS", "Subtract": "NUMPAD_MINUS", "Multiply": "NUMPAD_ASTERIX", "Divide": "NUMPAD_SLASH", "Decimal": "NUMPAD_PERIOD", "PageUp": "PAGE_UP", "PageDown": "PAGE_DOWN"})
NAMED = {e: n for n, e in EVENTS.items()}


def shown(name):
    """A key as it is printed on the keyboard."""
    if name.startswith("NumPad") and name[6:] in DIGITS:
        return "Num %d" % DIGITS.index(name[6:])
    if name in DIGITS:
        return str(DIGITS.index(name))
    return SHOWN.get(name, name)


def refused(name):
    """Why a sheet can't give a lever this key, in plain words. "" if it can."""
    if name in rules.LEVER_TAKEN:
        return "%s belongs to the machine itself (driving, gears, work mode, lights ...). Take another key" % shown("Space" if name == "SpaceBar" else name)
    if name not in rules.LEVER_KEYS:
        return "%s is not a key the game knows for a lever. Take a letter, Insert, Delete, Home, End, an arrow, a number pad key ..." % (shown(name) or "That")
    return ""


def pad_text(pad):
    if pad is None or pad == "none":
        return "No controller buttons"
    if isinstance(pad, str):
        return "View + Y" if pad == "view_y" else STICK_TEXT.get(pad, pad)
    return " / ".join(BUTTON_TEXT.get(b, b) for b in pad)


def text(e):
    """The keys of one solved lever as one line."""
    if e["plus"]:
        return "%s / %s" % (shown(e["plus"]), shown(e["minus"]))
    return {"panel": "work panel (;)", "use": "Use on foot"}.get(e["where"], "no key")


def excavator(kind, controls):
    return kind == "tracked" and (controls or "excavator") in rules.EXCAVATOR_CONTROLS


def _own(o):
    """(keys or None, pad or None) a "levers" entry gives of its own."""
    k, p = o.get("keys"), o.get("pad")
    keys = tuple(k) if isinstance(k, (list, tuple)) and len(k) == 2 and all(x in EVENTS for x in k) else None
    if isinstance(p, (list, tuple)) and len(p) == 2:
        p = tuple(p)
    elif p not in ("left_x", "left_y", "right_x", "right_y", "none"):
        p = None
    return keys, p


def solve(names, kind="wheeled", controls="", levers=None, body=None, ramps=()):
    """{lever: {plus, minus, where, pad, mode, label, work, row, lost, clash}} for the lever names a machine has.
    levers: the sheet's "levers". body: the lever that tips a body (it goes first). ramps: levers that only Use on foot moves.
    where: "key" the table's, "spare", "own" (from "levers"), "panel" (a trailer's work panel), "use" (ramps), "none"."""
    S = {str(k).lower(): o for k, o in (levers or {}).items() if isinstance(o, dict)}
    wanted = [n for n in dict.fromkeys(names) if n != "steer"]
    order = sorted(wanted, key=lambda n: (n != body, n))
    out = {}
    for n in order:
        o = S.get(n.lower(), {})
        out[n] = dict(plus=None, minus=None, where="none", pad=None, mode="press" if o.get("mode") == "press" else "hold", label=str(o.get("label") or n)[:32],
                      work=False, row="", lost="", clash="")

    def put(n, plus, minus, where, pad=None, work=False, row=""):
        out[n].update(plus=plus, minus=minus, where=where, pad=pad, work=work, row=row)

    moved = [n for n in order if n not in ramps]
    for n in order:
        if n in ramps:
            out[n]["where"] = "use"
    if kind == "trailer":                                    # no driver of its own: the body on Page Up / Down, the rest on the work panel
        for n in moved:
            if n == body or GROUP.get(n) == "tip":
                put(n, "PageUp", "PageDown", "key", "view_y")
            else:
                out[n]["where"] = "panel"
        return out

    own = {}
    for n in moved:
        keys, pad = _own(S.get(n.lower(), {}))
        if keys or pad:
            own[n] = keys, pad
    holder = {}                                              # key -> the lever whose "levers" entry has it
    for n, (keys, _) in own.items():
        for k in keys or ():
            if k in holder:
                out[n]["clash"], out[holder[k]]["clash"] = holder[k], n
            holder[k] = n
    spare = [p for p in SPARE if not set(p) & set(holder)]

    def to_spare(n, lost=""):
        out[n]["lost"] = lost
        if spare:
            put(n, *spare.pop(0), "spare")

    if excavator(kind, controls):
        taken, rest = {}, []
        for n in moved:
            g = GROUP.get(n)
            if g in ARM and g not in taken:
                taken[g] = n
                if n not in own:
                    plus, minus, pad, row = ARM[g]
                    lost = next((holder[k] for k in (plus, minus) if k in holder), "")
                    if lost:
                        to_spare(n, lost)
                    else:
                        put(n, plus, minus, "key", pad, row=row)
            elif n not in own:
                rest.append(n)
        rest.sort(key=lambda n: (0 if n == "blade" else 1 if GROUP.get(n) == "aux" else 2 if GROUP.get(n) == "aux2" else 3, n))
        rows = list(MORE)
        for n in rest:
            row = rows.pop(0) if rows else None
            if row is None:
                to_spare(n)
                continue
            lost = next((holder[k] for k in row[:2] if k in holder), "")
            if lost:
                to_spare(n, lost)
            else:
                put(n, row[0], row[1], "key", row[2], row=row[3])
    else:
        used = {}
        for n in moved:
            if n in own:
                continue
            g = GROUP.get(n)
            if g:
                plus, minus, pad = TABLE[g]
                lost = used.get(g) or next((holder[k] for k in (plus, minus) if k in holder), "")
                if lost:
                    to_spare(n, lost)
                else:
                    used[g] = n
                    put(n, plus, minus, "key", pad, g in WORK)
            elif re.fullmatch(r"aux\d+", n):
                to_spare(n)
        tips = any(GROUP.get(n) == "tip" or n == body for n in moved)
        for n in moved:
            if tips and GROUP.get(n) == "aux" and out[n]["where"] == "key":
                out[n]["pad"] = None

    for n, (keys, pad) in own.items():
        base = TABLE.get(GROUP.get(n))
        if excavator(kind, controls) and GROUP.get(n) in ARM:
            base = ARM[GROUP[n]][:3]
        if not keys and base and not (set(base[:2]) & set(holder)):
            keys = base[:2]                                  # what is left out keeps the table's
        if pad is None and base:
            pad = base[2]
        work = not excavator(kind, controls) and (pad in ("left_x", "left_y") or isinstance(pad, tuple) and any(b.startswith("dpad") for b in pad))
        if not excavator(kind, controls) and GROUP.get(n) in WORK:
            work = True
        out[n].update(plus=keys[0] if keys else None, minus=keys[1] if keys else None, pad=pad, where="own" if keys or pad != "none" else "none", work=work)
    return out


# ---------------------------------------------------------------- out of a scene
def ram_lever(a):
    """The lever that works a cylinder: the own name, what the opened mod said, else the list."""
    from .model import extra
    return (a.ddm.lever_own.strip() or str(extra(a).get("lever") or "") or a.ddm.lever)


def motor_lever(h):
    from .model import extra
    m = extra(h).get("motor")
    if h.ddm.motor:
        return h.ddm.motor_lever.strip() or "tip"
    return str(m.get("lever") or "") if isinstance(m, dict) else ""


def machine_levers(v):
    """{lever: {"cylinders": [RAM_A objects], "motors": [hinges], "parts": [moved objects], "ramp": only ramps}}, steering left out."""
    from .model import v_owner
    out = {}

    def add(n, key, o, part):
        e = out.setdefault(n, {"cylinders": [], "motors": [], "parts": [], "ramp": True})
        e[key].append(o)
        if part is not None and part not in e["parts"]:
            e["parts"].append(part)
        if part is None or not part.ddm.ramp:
            e["ramp"] = False

    for a in v.role("RAM_A"):
        b = a.ddm.partner
        ends = [v_owner(v, b) if b is not None else None, v_owner(v, a)]
        part = next((p for p in ends if p is not None and v.hinge(p) is not None), None)
        n = ram_lever(a)
        if n != "steer":
            add(n, "cylinders", a, part)
    for h in v.role("HINGE"):
        part = h.ddm.target
        n = motor_lever(h) or ("ramps" if part is not None and part.ddm.ramp else "")
        if n and n != "steer" and part is not None:
            add(n, "motors", h, part)
    return out


def body_lever(v, found=None):
    """The lever that tips the body, or None."""
    bed = v.bed()
    if bed is None or bed is v.frame or v.hinge(bed) is None:
        return None
    found = machine_levers(v) if found is None else found
    on = [n for n, e in found.items() if bed in e["parts"]]
    return next((n for n in on if n != "bucket"), on[0] if on else None)


def sheet_levers(s):
    """The sheet's "levers" out of the scene's settings."""
    from . import build
    return {d.name.strip(): build.lever_sheet(d) for d in s.levers if d.name.strip()}


def for_scene(scene, v=None):
    """(what the machine has, what keys it gets)."""
    from .model import Vehicle
    v = v or Vehicle(scene)
    s = scene.ddm
    found = machine_levers(v)
    body = body_lever(v, found) if rules.has_bed(s.kind) else None
    solved = solve(list(found), "wheeled" if s.kind == "attachment" else s.kind, s.controls, sheet_levers(s), body,
                   [n for n, e in found.items() if e["ramp"]])
    return found, solved


def plain(found, n):
    """What a lever moves, in the words of the parts' names."""
    names = []
    for p in found.get(n, {}).get("parts", []):
        t = re.sub(r"\.\d+$", "", p.name).replace("_", " ").strip()
        t = re.sub(r"\s*\b(?i:left|right)$|(?<=[a-z])[LR]$", "", t).strip() or t
        if t not in names:
            names.append(t)
    return ", ".join(names[:3]) or n
