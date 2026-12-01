"""Linear static FEA of the clamp, with and without ribs (CalculiX through FreeCAD FEM).

Solve headless (writes out/fea-<tag>/Mesh.frd):
    flatpak run --command=FreeCADCmd org.freecad.FreeCAD "$PWD/fea.py"
Then render in the GUI (MCP execute_file, or Macro > Execute): with the GUI up this
script only loads the .frd files and saves out/fea-<tag>.png.

Load case, clamp frame (+Y up, desk on +X), as the part hangs in use:
  - Anchor: top-jaw underside sits on the desk -> fixed.
  - Screw: preload pushes the nut-pocket floor DOWN (reaction of the screw on the desk).
  - Bag: strap pulls the hook seat DOWN.
Isotropic PLA, so the weak layer bond is NOT modelled; read results as a comparison.
"""
import os
import re

import FreeCAD as App

HERE = os.path.dirname(os.path.abspath(__file__))
ns = {"__file__": os.path.join(HERE, "build.FCMacro")}
exec(open(ns["__file__"]).read().replace("\nmain()\n", "\n"), ns)

PRELOAD = 143.0  # N. 0.5 Nm on the knob, K = 0.25 ASSUMED, d = 14 mm.
BAG = 5 * 9.81  # N. 5 kg bag.
# Prusament PLA TDS 2021-10, printed, horizontal: tensile yield 51 MPa, modulus 2.3 GPa.
E_MPA, NU, YIELD = 2300, 0.35, 51.0
MESH_MAX = float(os.environ.get("FEA_MESH", 2.5))  # mm. FEA_MESH=4 for a quick run.
TAGS = {"plain": False, "ribs": True}
ONLY = os.environ.get("FEA_ONLY")  # Solve one case: FEA_ONLY=ribs.


def faces(shape, test, n, what):
    fs = [f"Face{i + 1}" for i, f in enumerate(shape.Faces) if test(f)]
    assert len(fs) == n, f"{what}: found {len(fs)} faces, want {n}"
    return fs


def plane_at(f, axis, value, normal_sign):
    import Part

    if not isinstance(f.Surface, Part.Plane):
        return False
    c = f.CenterOfMass
    nrm = f.normalAt(*f.Surface.parameter(c))
    return abs(getattr(c, axis) - value) < 1e-3 and getattr(nrm, axis) * normal_sign > 0.99


def cload_y(inp):
    """Sum of all *CLOAD entries in Y (dof 2), from the written input deck."""
    total, on = 0.0, False
    for line in open(inp):
        if line.startswith("*CLOAD"):
            on = True
        elif line.startswith("**"):
            continue
        elif line.startswith("*"):
            on = False
        elif on and line.count(",") == 2:
            node, dof, val = line.split(",")
            if dof.strip() == "2":
                total += float(val)
    return total


def solve(tag, with_ribs, preload=PRELOAD):
    import ObjectsFem
    import Part
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    doc = App.newDocument(f"Fea_{tag}")
    s = ns["clamp"](with_ribs)
    part = doc.addObject("Part::Feature", "Clamp")
    part.Shape = s
    doc.recompute()

    J, GAP, NUT_FLOOR, HOOK_R = ns["J"], ns["GAP"], ns["NUT_FLOOR"], ns["HOOK_R"]
    fixed = faces(s, lambda f: plane_at(f, "y", GAP, -1) and f.CenterOfMass.x > 0, 1, "top-jaw underside")
    nut = faces(s, lambda f: plane_at(f, "y", -J + NUT_FLOOR, 1), 2, "nut-pocket floor (split by slot)")
    hook = faces(
        s, lambda f: isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - HOOK_R) < 1e-3, 1, "hook seat"
    )

    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    solver = an.addObject(ObjectsFem.makeSolverCalculiXCcxTools(doc, "CalculiX"))[0]
    solver.AnalysisType = "static"
    solver.GeometricalNonlinearity = "linear"
    mat = an.addObject(ObjectsFem.makeMaterialSolid(doc, "PLA"))[0]
    mat.Material = {
        "Name": "PLA (Prusament TDS, printed horizontal)",
        "YoungsModulus": f"{E_MPA} MPa",
        "PoissonRatio": str(NU),
        "Density": "1240 kg/m^3",
    }
    an.addObject(ObjectsFem.makeConstraintFixed(doc, "DeskContact"))[0].References = [(part, fixed)]
    loads = []
    cases = [("ScrewPreload", nut, preload), ("Bag", hook, BAG)]
    for nm, ref, f in [x for x in cases if x[2] > 0]:
        c = an.addObject(ObjectsFem.makeConstraintForce(doc, nm))[0]
        c.References = [(part, ref)]
        c.Force = f"{f} N"
        # Direction from a horizontal plane (the nut floor): its normal is the Y axis.
        # Without it FreeCAD 1.1 pushes along each face normal, which is wrong here.
        c.Direction = (part, [nut[0]])
        c.Reversed = True
        loads.append(c)
    mesh = an.addObject(ObjectsFem.makeMeshGmsh(doc, "Mesh"))[0]
    mesh.Shape = part
    mesh.ElementOrder = "2nd"
    mesh.CharacteristicLengthMax = f"{MESH_MAX} mm"
    doc.recompute()
    err = GmshTools(mesh).create_mesh()
    assert not err, f"gmsh: {err}"

    wd = os.path.join(HERE, "out", f"fea-{tag}")
    os.makedirs(wd, exist_ok=True)
    fea = ccxtools.FemToolsCcx(an, solver)
    fea.update_objects()
    fea.setup_working_dir(wd)
    fea.setup_ccx()
    msg = fea.check_prerequisites()
    assert not msg, msg
    fea.purge_results()
    fea.write_inp_file()
    want = -(preload + BAG)
    got = cload_y(fea.inp_file_name)
    if abs(got + want) < 1:  # Plane normal came out -Y: flip both loads.
        for c in loads:
            c.Reversed = False
        doc.recompute()
        fea.write_inp_file()
        got = cload_y(fea.inp_file_name)
    assert abs(got - want) < 0.5, f"loads sum {got:.1f} N in Y, want {want:.1f} N (all down)"
    fea.ccx_run()
    fea.load_results()
    r = [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")][0]
    # Equilibrium: the desk must push back up with the same total.
    dat = open(os.path.splitext(fea.inp_file_name)[0] + ".dat").read()
    rf = [float(x) for x in re.findall(r"total force.*?\n\s*([-\dE.+]+)\s+([-\dE.+]+)\s+([-\dE.+]+)", dat)[0]]
    assert abs(rf[1] + want) < 0.5, f"reaction {rf[1]:.1f} N in Y, want {-want:.1f} N"
    vm, dmax = max(r.vonMises), max(r.DisplacementLengths)
    # Where the peak is, ignoring nodes on the fixed face (ideal-clamp singularity).
    mesh_nodes = r.Mesh.FemMesh.Nodes
    fixed_y = GAP
    peak = max(
        (v, n) for v, n in zip(r.vonMises, r.NodeNumbers) if abs(mesh_nodes[n].y - fixed_y) > 1.0
    )
    p = mesh_nodes[peak[1]]
    print(f"PEAK {tag}: {peak[0]:.1f} MPa at x {p.x:.1f} y {p.y:.1f} z {p.z:.1f} (away from the fixed face)")
    print(
        f"FEA {tag}: loads {got:.1f} N, reaction {rf[1]:+.1f} N, nodes {len(r.NodeNumbers)}, "
        f"max von Mises {vm:.1f} MPa (SF {YIELD / vm:.1f} on {YIELD:g} MPa), "
        f"max displacement {dmax:.3f} mm, volume {s.Volume:.0f} mm^3"
    )
    App.closeDocument(doc.Name)
    return vm, dmax, s.Volume


def render(tag):
    import FreeCADGui as Gui
    import feminout.importCcxFrdResults as frd

    name = f"FeaView_{tag}"
    if name in App.listDocuments():
        App.closeDocument(name)
    doc = App.newDocument(name)
    import ObjectsFem

    an = ObjectsFem.makeAnalysis(doc, "Analysis")  # importFrd needs one to file results in.
    frd.importFrd(os.path.join(HERE, "out", f"fea-{tag}", "Mesh.frd"), analysis=an)
    doc.recompute()
    pipes = [o for o in doc.Objects if o.isDerivedFrom("Fem::FemPostPipeline")]
    for o in doc.Objects:
        if o.ViewObject:
            o.ViewObject.Visibility = False
    if pipes:
        vo = pipes[0].ViewObject
        vo.Visibility = True
        vo.DisplayMode = "Surface"
        vo.Field = "von Mises Stress"
    else:  # No VTK: colour the result mesh instead.
        r = [o for o in doc.Objects if o.isDerivedFrom("Fem::FemResultObject")][0]
        v = r.Mesh.ViewObject
        v.Visibility = True
        v.setNodeColorByScalars(r.NodeNumbers, r.vonMises)
    view = Gui.getDocument(name).ActiveView
    view.viewIsometric()
    view.fitAll()
    Gui.updateGui()
    out = os.path.join(HERE, "out", f"fea-{tag}.png")
    view.saveImage(out, 1400, 1000, "White")
    print(f"PNG {out}")


if App.GuiUp:
    for tag in TAGS:
        render(tag)
    if os.path.exists(os.path.join(HERE, "out", "fea-bag", "Mesh.frd")):
        render("bag")
else:
    for tag, ribs in TAGS.items():
        if ONLY in (None, tag):
            solve(tag, ribs)
    if ONLY == "bag":  # Bag only, no screw preload: for the kg limit (linear, so it scales).
        solve("bag", False, preload=0.0)
