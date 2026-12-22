"""The wear and dirt recipe, shared by the bake (background Blender) and the live preview (this session).
Only bpy and numpy. Imported as `recipe` by the step scripts (they put their own folder on sys.path) and as `.texsteps.recipe` by the add-on.

One node group "DDM Look" holds the two strengths (Value nodes `wear` and `dirt`). The per-face amounts are the FACE float attributes `ddm_wear` and `ddm_dirt`
(0..2, a missing attribute counts as 1: Cycles reads a missing attribute as 0, so whoever shows or bakes a mesh makes sure the attributes exist, filled with 1.0).
"""
import bpy

GROUP = "DDM Look"
ATTR = {"wear": "ddm_wear", "dirt": "ddm_dirt"}                 # the face amounts of the two classes (kept: they scale every type of their class)
TYPES = {"Chips": "wear", "Rust": "wear", "Scratches": "wear", "Fade": "wear", "Grime": "dirt", "Streaks": "dirt", "Joints": "dirt", "Oil": "dirt", "Soot": "dirt"}
AATTR = "ddm_a_"                                                # per-face amount of one type: FACE float ddm_a_<Type> (0..2, missing = 1)


def type_attr(t):
    return AATTR + t


def all_attrs(types=None):
    """{key: attribute name} of every per-face amount: wear, dirt (the classes) and a_<Type> for each type. The key is what amounts.npz uses after '<object>__'."""
    d = dict(ATTR)
    for t in (TYPES if types is None else types):
        d["a_" + t] = type_attr(t)
    return d


def look_group(create=True):
    """The node group with the strengths: Wear and Dirt (the classes) and one per type (made, or completed, when missing)."""
    g = bpy.data.node_groups.get(GROUP)
    if g is None and create:
        g = bpy.data.node_groups.new(GROUP, "ShaderNodeTree")
        g.nodes.new("NodeGroupOutput").location = (200, 0)
    if g is not None and create:
        have = {s.name for s in g.interface.items_tree}
        out = next(n for n in g.nodes if n.type == "GROUP_OUTPUT")
        for i, (nm, vname) in enumerate([("Wear", "wear"), ("Dirt", "dirt")] + [(t, "t_" + t) for t in TYPES]):
            if nm in have:
                continue
            g.interface.new_socket(nm, in_out="OUTPUT", socket_type="NodeSocketFloat")
            v = g.nodes.new("ShaderNodeValue")
            v.name, v.label = vname, vname
            v.location = (0, -120 * i)
            v.outputs[0].default_value = 1.0
            g.links.new(v.outputs[0], out.inputs[nm])
    return g


def strengths():
    g = look_group(False)
    if g is None:
        return None
    return float(g.nodes["wear"].outputs[0].default_value), float(g.nodes["dirt"].outputs[0].default_value)


def set_strengths(wear=None, dirt=None):
    g = look_group(wear is not None or dirt is not None)
    if g is None:
        return
    if wear is not None:
        g.nodes["wear"].outputs[0].default_value = float(wear)
    if dirt is not None:
        g.nodes["dirt"].outputs[0].default_value = float(dirt)


def set_types(values):
    """The global amount of each type ({type: number}, 1.0 where missing)."""
    g = look_group()
    for t in TYPES:
        g.nodes["t_" + t].outputs[0].default_value = float((values or {}).get(t, 1.0))


def set_material_amounts(tree, amounts):
    """The per-material amounts ({type: number}) of one look material built by build_look (its Value nodes mat_<Type>)."""
    for t in TYPES:
        n = tree.nodes.get("mat_" + t)
        if n is not None:
            n.outputs[0].default_value = float((amounts or {}).get(t, 1.0))


# ---------------------------------------------------------------- tiny node helpers
class NB:
    def __init__(self, nt, eevee=False):
        self.nt, self.n, self.l = nt, nt.nodes, nt.links
        self.cache = {}
        self.eevee = eevee                                       # the live preview (EEVEE has no Bevel node): edges from ambient occlusion and noise

    def new(self, t, **kw):
        n = self.n.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, sock)
        elif isinstance(v, (tuple, list)):
            sock.default_value = tuple(v) + (1.0,) * (len(sock.default_value) - len(v))
        else:
            sock.default_value = v

    def math(self, op, a, b_=None, clamp=False):
        n = self.new("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.put(n.inputs[0], a)
        if b_ is not None:
            self.put(n.inputs[1], b_)
        return n.outputs[0]

    def rng(self, v, lo, hi, to_lo=0.0, to_hi=1.0):
        n = self.new("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP", clamp=True)
        self.put(n.inputs["Value"], v)
        self.put(n.inputs["From Min"], lo)
        self.put(n.inputs["From Max"], hi)
        self.put(n.inputs["To Min"], to_lo)
        self.put(n.inputs["To Max"], to_hi)
        return n.outputs["Result"]

    def noise(self, scale, detail=4.0, rough=0.55, stretch=None, seed=0.0):
        tc = self.new("ShaderNodeTexCoord").outputs["Object"]
        v = tc
        off = self.new("ShaderNodeVectorMath", operation="ADD")
        self.l.new(tc, off.inputs[0])
        off.inputs[1].default_value = (seed, seed * 1.7, seed * 0.6)
        v = off.outputs[0]
        if stretch:
            mp = self.new("ShaderNodeVectorMath", operation="MULTIPLY")
            self.l.new(v, mp.inputs[0])
            mp.inputs[1].default_value = stretch
            v = mp.outputs[0]
        n = self.new("ShaderNodeTexNoise", noise_dimensions="3D")
        self.l.new(v, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        return n.outputs["Fac"]

    def edge(self, radius=0.02):
        if self.eevee:
            a = self.new("ShaderNodeAmbientOcclusion", samples=6, inside=True, only_local=False)
            a.inputs["Distance"].default_value = max(radius * 2.5, 0.04)
            e = self.rng(self.math("SUBTRACT", 1.0, a.outputs["AO"]), 0.15, 0.7)
            n = self.rng(self.noise(30.0, 3.0, seed=11.0), 0.3, 0.7)
            return self.math("MULTIPLY", e, self.math("ADD", n, 0.35), clamp=True)
        bv = self.new("ShaderNodeBevel", samples=6)
        bv.inputs["Radius"].default_value = radius
        g = self.new("ShaderNodeNewGeometry")
        d = self.new("ShaderNodeVectorMath", operation="DOT_PRODUCT")
        self.l.new(bv.outputs["Normal"], d.inputs[0])
        self.l.new(g.outputs["True Normal"], d.inputs[1])
        return self.rng(self.math("SUBTRACT", 1.0, d.outputs["Value"]), 0.003, 0.25)

    def ao(self, dist=0.3):
        a = self.new("ShaderNodeAmbientOcclusion", samples=6, inside=False, only_local=False)
        a.inputs["Distance"].default_value = dist
        return a.outputs["AO"]

    def up(self):
        g = self.new("ShaderNodeNewGeometry")
        s = self.new("ShaderNodeSeparateXYZ")
        self.l.new(g.outputs["Normal"], s.inputs[0])
        return s.outputs["Z"]

    def height(self):
        g = self.new("ShaderNodeNewGeometry")
        s = self.new("ShaderNodeSeparateXYZ")
        self.l.new(g.outputs["Position"], s.inputs[0])
        return s.outputs["Z"]

    def mix(self, fac, c0, c1):
        n = self.new("ShaderNodeMix", data_type="RGBA", blend_type="MIX")
        self.put(n.inputs["Factor"], fac)
        self.put(n.inputs[6], c0)
        self.put(n.inputs[7], c1)
        return n.outputs[2]

    def mixf(self, fac, a, c):
        n = self.new("ShaderNodeMix", data_type="FLOAT")
        self.put(n.inputs["Factor"], fac)
        self.put(n.inputs[2], a)
        self.put(n.inputs[3], c)
        return n.outputs[0]

    def vec(self, r, g, bl):
        n = self.new("ShaderNodeCombineXYZ")
        self.put(n.inputs[0], r)
        self.put(n.inputs[1], g)
        self.put(n.inputs[2], bl)
        return n.outputs[0]


# ---------------------------------------------------------------- wear and dirt: layers by type, each scaled by global x material x face
def _attr(nb, name):
    key = "A:" + name
    if key not in nb.cache:
        nb.cache[key] = nb.new("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name=name).outputs["Fac"]
    return nb.cache[key]


def amount(nb, t, m):
    """The strength of one type: its global amount x the material's x the face's own x the class's (group strength and face amount)."""
    if "G" not in nb.cache:
        g = nb.new("ShaderNodeGroup")
        g.node_tree = look_group()
        nb.cache["G"] = g
    g = nb.cache["G"]
    cls = TYPES[t]
    if "C:" + cls not in nb.cache:
        nb.cache["C:" + cls] = nb.math("MULTIPLY", g.outputs[cls.capitalize()], _attr(nb, ATTR[cls]))
    mv = nb.new("ShaderNodeValue")
    mv.name = "mat_" + t
    mv.outputs[0].default_value = float(((m or {}).get("amounts") or {}).get(t, 1.0))
    x = nb.math("MULTIPLY", g.outputs[t], mv.outputs[0])
    x = nb.math("MULTIPLY", x, _attr(nb, type_attr(t)))
    return nb.math("MULTIPLY", x, nb.cache["C:" + cls])


def _over(nb, layers, grey=(0.3, 0.3, 0.3)):
    """[(alpha, colour)] bottom first -> (alpha, colour) of the pile (premultiplied 'over' with the colour taken out again)."""
    if not layers:
        return 0.0, grey
    tot, pc = 0.0, (0.0, 0.0, 0.0)
    for a, c in layers:
        pc = nb.mix(a, pc, c)
        tot = nb.math("ADD", tot, nb.math("MULTIPLY", a, nb.math("SUBTRACT", 1.0, tot)), clamp=True)
    sc = nb.new("ShaderNodeVectorMath", operation="SCALE")
    nb.l.new(pc, sc.inputs[0])
    nb.l.new(nb.math("DIVIDE", 1.0, nb.math("MAXIMUM", tot, 0.001)), sc.inputs[3])
    return tot, sc.outputs[0]


def wear(nb, k, m, amt=True):
    """(alpha, colour, roughness, metallic) of the wear layer: Fade, Scratches, Chips and Rust piled up, each scaled by its amount."""
    layers, r, mt = _wear_layers(nb, k, m)
    if amt:
        layers = [(t, nb.math("MULTIPLY", a, amount(nb, t, m), clamp=True), c) for t, a, c in layers]
    a, c = _over(nb, [(a, c) for t, a, c in layers])
    return a, c, r, mt


def _wear_layers(nb, k, m):
    cls = k["class"]
    M = lambda a, b: nb.math("MULTIPLY", a, b)
    A = lambda a, b: nb.math("ADD", a, b)
    R = nb.rng
    fade_core = lambda: M(R(nb.up(), 0.3, 0.95), R(nb.noise(3.0, 4.0, seed=13.0), 0.3, 0.7))
    stretch = lambda: R(nb.noise(6.0, 3.0, 0.5, stretch=(1.0, 1.0, 55.0), seed=2.0), 0.58, 0.66)
    if cls == "paint":
        e = nb.edge(0.02)
        gc = nb.mix(nb.noise(40.0, 2.0, seed=3.0), (0.20, 0.19, 0.18), (0.42, 0.41, 0.39))
        chip = M(A(e, 0.12), R(nb.noise(22.0, 5.0, 0.6, seed=1.0), 0.42, 0.58))
        rust = M(M(R(nb.noise(18.0, 5.0, seed=12.0), 0.5, 0.62), A(e, 0.1)), 0.8)
        return [("Fade", M(fade_core(), 0.5), (0.62, 0.62, 0.60)), ("Scratches", M(stretch(), 0.45), gc), ("Chips", chip, gc), ("Rust", rust, _rust_col(nb, 5.0))], 0.6, 0.85
    if cls in ("steel", "light_metal"):
        e = nb.edge(0.025)
        low = R(nb.ao(0.35), 0.9, 0.2)
        n = R(nb.noise(4.0 if cls == "steel" else 7.0, 7.0, 0.6, seed=4.0), 0.40, 0.62)
        a = nb.math("MULTIPLY", n, nb.math("ADD", M(e, 1.2), nb.math("ADD", low, 0.22), clamp=True), clamp=True)
        chips = M(M(e, R(nb.noise(26.0, 4.0, seed=14.0), 0.45, 0.6)), 0.8)
        scr = M(stretch(), 0.4)
        if cls == "steel":
            return [("Fade", M(fade_core(), 0.3), (0.40, 0.38, 0.35)), ("Scratches", scr, (0.6, 0.6, 0.58)), ("Chips", chips, (0.55, 0.55, 0.53)), ("Rust", a, _rust_col(nb, 5.0))], 0.9, 0.05
        return [("Scratches", scr, (0.7, 0.7, 0.68)), ("Chips", chips, (0.7, 0.7, 0.68)), ("Rust", M(a, 0.6), nb.mix(nb.noise(18.0, 3.0, seed=5.0), (0.50, 0.50, 0.48), (0.68, 0.68, 0.66)))], 0.7, 0.4
    if cls in ("rubber", "cloth", "plastic"):
        amt = {"rubber": 0.5, "cloth": 0.3, "plastic": 0.35}[cls]
        a = M(R(nb.noise(9.0, 5.0, seed=6.0), 0.35, 0.8), amt)
        if cls == "plastic":
            a = nb.math("ADD", a, M(stretch(), 0.3), clamp=True)
        col = {"rubber": (0.22, 0.22, 0.21), "cloth": (0.17, 0.165, 0.15), "plastic": (0.38, 0.38, 0.38)}[cls]
        return [("Fade", M(fade_core(), 0.3), col), ("Scratches", a, col)], 0.95 if cls != "plastic" else 0.7, 0.0
    if cls == "wood":
        a = M(R(nb.noise(5.0, 6.0, 0.6, stretch=(1.0, 1.0, 0.12), seed=7.0), 0.3, 0.75), 0.6)
        col = nb.mix(nb.noise(12.0, 3.0, seed=8.0), (0.38, 0.36, 0.33), (0.52, 0.50, 0.46))
        return [("Fade", M(fade_core(), 0.3), (0.5, 0.5, 0.46)), ("Scratches", a, col)], 0.9, 0.0
    return [], m["rough"], m["metal"]


def _rust_col(nb, seed):
    return nb.mix(nb.noise(18.0, 4.0, seed=seed), (0.20, 0.065, 0.025), (0.46, 0.21, 0.07))


def dirt(nb, k, m, amt=True):
    """(alpha, colour) of the dirt layer: Grime, Streaks, Joints, Oil and Soot piled up, each scaled by its amount."""
    layers = _dirt_layers(nb, k, m)
    if amt:
        layers = [(t, nb.math("MULTIPLY", a, amount(nb, t, m), clamp=True), c) for t, a, c in layers]
    return _over(nb, [(a, c) for t, a, c in layers])


def _dirt_layers(nb, k, m):
    M = lambda a, b: nb.math("MULTIPLY", a, b)
    R = nb.rng
    up = R(nb.up(), 0.25, 0.95)
    crev = R(nb.math("SUBTRACT", 1.0, nb.ao(0.6)), 0.2, 0.75)
    low = R(nb.height(), 0.9, 0.05)
    n = R(nb.noise(5.0, 6.0, 0.6, seed=9.0), 0.25, 0.7)
    base = nb.math("ADD", nb.math("ADD", M(up, 0.5), M(crev, 0.6)), M(low, 0.55))
    grime = nb.math("MULTIPLY", base, nb.math("ADD", n, 0.35), clamp=True)
    gcol = nb.mix(low, nb.mix(nb.noise(30.0, 3.0, seed=10.0), (0.36, 0.30, 0.23), (0.46, 0.40, 0.32)), (0.17, 0.12, 0.08))
    side = R(nb.math("ABSOLUTE", nb.up()), 0.6, 0.25)
    streaks = M(M(side, R(nb.noise(30.0, 3.0, 0.5, stretch=(1.0, 1.0, 0.05), seed=16.0), 0.45, 0.62)), 0.7)
    joints = M(M(R(nb.ao(0.12), 0.8, 0.35), R(nb.noise(6.0, 5.0, seed=17.0), 0.2, 0.6)), 0.8)
    oil = M(M(R(nb.height(), 0.6, 0.1), R(nb.noise(4.6, 6.0, seed=12.7), 0.5, 0.6)), 0.8)
    soot = M(M(R(nb.height(), 1.2, 2.6), R(nb.noise(3.0, 5.0, seed=18.0), 0.25, 0.6)), 0.6)
    return [("Grime", grime, gcol), ("Streaks", streaks, (0.15, 0.12, 0.09)), ("Joints", joints, (0.03, 0.025, 0.02)), ("Oil", oil, (0.015, 0.012, 0.01)), ("Soot", soot, (0.012, 0.012, 0.012))]


# ---------------------------------------------------------------- the look: what the live preview shows
def build_look(mat, k, m, src=None, eevee=False):
    """Fills `mat` with an emission-free node tree: base Principled (kind colour, roughness, metal) plus the wear and dirt layers of this kind.
    k: the kind's table entry, m: {"colour", "rough", "metal"}. src: the original material's Principled node, whose other settings (alpha, emission ...) are copied."""
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    nb = NB(nt, eevee)
    out = nb.new("ShaderNodeOutputMaterial")
    pb = nb.new("ShaderNodeBsdfPrincipled")
    nb.l.new(pb.outputs["BSDF"], out.inputs["Surface"])
    if src is not None:
        for i in src.inputs:
            if i.name in ("Base Color", "Roughness", "Metallic") or i.is_linked or not hasattr(i, "default_value"):
                continue
            j = pb.inputs.get(i.name)
            if j is not None and not j.is_linked:
                try:
                    j.default_value = i.default_value if not hasattr(i.default_value, "__len__") else tuple(i.default_value)
                except (TypeError, ValueError, AttributeError):
                    pass
    col = tuple(m["colour"][:3]) + (1.0,)
    r, mt = m["rough"], m["metal"]
    if k["class"] in ("paint", "steel", "light_metal", "rubber", "cloth", "plastic", "wood"):
        aw, cw, rw, mw = wear(nb, k, m)
        ad, cd = dirt(nb, k, m)
        c1 = nb.mix(aw, col, cw)
        r1 = nb.mixf(aw, r, rw)
        m1 = nb.mixf(aw, mt, mw)
        c2 = nb.mix(ad, c1, cd)
        r2 = nb.mixf(ad, r1, 0.95)
        m2 = nb.mixf(ad, m1, 0.0)
        nb.put(pb.inputs["Base Color"], c2)
        nb.put(pb.inputs["Roughness"], r2)
        nb.put(pb.inputs["Metallic"], m2)
    else:
        nb.put(pb.inputs["Base Color"], col)
        nb.put(pb.inputs["Roughness"], r)
        nb.put(pb.inputs["Metallic"], mt)
    return mat
