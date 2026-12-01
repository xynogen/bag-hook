# Bag hook — desk clamp

A desk-edge bag hook with a printed thumb screw. It clamps onto a 10–40 mm desk or
table top and holds a bag strap in a J-hook under the edge. All three parts are
printed in PLA, with no support and no bought hardware.

![Assembly on a 25 mm desk](docs/assembly.png)

## Parts

| Clamp | Screw | Nut |
|---|---|---|
| ![Clamp](docs/clamp.png) | ![Screw](docs/screw.png) | ![Nut](docs/nut.png) |
| 84 x 107 x 26 mm, prints lying on its side | Ø34 knurled knob, 52 mm thread | 20 mm square, 10 mm tall |

- **Clamp.** The top jaw sits on the desk, and the J-hook carries the strap.
  The lower jaw holds the nut in a square pocket, so the nut cannot spin. You turn
  only the knob.
- **Screw.** 14 mm thread, 3.5 mm pitch, 45° flanks, so it prints upright
  with no support. Diamond knurl on the knob, with a 45° chamfer on both edges.
- **Nut.** Square, so the pocket locks it. Lead-in chamfers at both ends.

## Print

All STLs are already in print orientation. Do not rotate them.

| Part | On the bed | Notes |
|---|---|---|
| Clamp | Lying on its side, J facing up | Layers run along the hook, so bending runs along the filament, not across layers |
| Screw | Standing, knob down | A brim helps if the top of the thread wobbles |
| Nut | Flat | — |

Settings used: Bambu Lab A1 mini, 0.4 mm nozzle, PLA, 0.2 mm layers.

- **Support: OFF.** The thread flanks are 45°, so tree support would grow
  inside the thread.
- **Walls: 4–5** on the clamp and screw. 15% infill is enough.

Print the nut and screw first and run the nut down the whole thread:

- Too tight: raise `FIT` (default 0.2 mm) in `build.FCMacro`.
- Too loose: lower `FIT` to 0.15.

Then print the clamp and check that the nut drops into its pocket and does not spin.
To adjust the pocket, change `NUT_POCKET` (0.15 mm per side).

## Assembly

1. Drop the nut into the pocket in the lower jaw from the open side.
2. Turn the screw up into the nut from below, knob down.
3. Slide the clamp onto the desk edge and tighten by hand. Snug is enough: see
   **Load** below.

## Load

Linear static FEA (CalculiX through FreeCAD FEM, `fea.py`). Inputs:

- **Material:** PLA, isotropic, E 2.3 GPa, yield 51 MPa. Source: the Prusament PLA
  datasheet, printed specimens.
- **Fixed:** the underside of the top jaw.
- **Load:** a 5 kg bag (49 N) pulling down on the hook seat.

![von Mises stress, 5 kg bag](docs/fea-bag.png)

| Case | Peak von Mises | Margin to yield |
|---|---|---|
| 5 kg bag only | 11.7 MPa | 4.3x |
| 5 kg bag + screw at 0.5 Nm (143 N) | 15.0 MPa | 3.4x |

- **Peak stress:** the inside corner where the top jaw meets the spine.
- **5 kg:** fine. Yield is near 20 kg in this model.
- **Recommended limit:** keep daily loads under 10 kg, because PLA creeps under a
  constant load.
- **Screw torque:** do not over-tighten. Preload bends the spine all the time.
  Finger-tight, about 0.2–0.45 Nm, is the useful range.
- **Ribs:** tried and removed. They cut deflection by only 11% and raised the peak
  stress to 24.5 MPa, because their ends made a new stress raiser.

The FEA is isotropic, so the weak layer bond and creep are not modelled. Real
strength depends on your print settings. Hang 5 kg for a few days before you trust it.

## Build

The design lives in code. `build.FCMacro` holds every dimension. It builds the
three parts, checks them, and exports to `out/`:

- `bag-hook-S.FCStd`
- `bag-hook-S-{clamp,screw,nut}.{step,stl}`
- `bag-hook-S-assembly.stl`

```sh
# Build and check. Needs FreeCAD 1.1 (Flatpak here); pass the macro by absolute path.
flatpak run --command=FreeCADCmd org.freecad.FreeCAD "$PWD/build.FCMacro"

# Preview PNG from any STL (pure Python, no packages). Second argument: elevation in degrees.
python3 render.py out/bag-hook-S-assembly.stl 75

# FEA (CalculiX). FEA_ONLY=bag runs the bag-only case; FEA_MESH=4 for a quick run.
flatpak run --env=FEA_ONLY=bag --env=FEA_MESH=4 --command=FreeCADCmd org.freecad.FreeCAD "$PWD/fea.py"
```

The build fails loudly if a check fails. It checks:

- each part is one valid solid, flat on the bed
- the clamp has its spine, jaws, screw slot, nut pocket and hook seat
- the knurl has its apexes and valleys
- at 10 mm and 40 mm desks: no overlap between screw, nut and clamp, the screw
  reaches the desk, the thread stays in the nut, and the knob clears the jaw
- every STL is a closed manifold

CI runs the same build on every push. A `v*` tag publishes the STLs as a release.

## Main parameters

At the top of `build.FCMacro`:

| Name | Value | What |
|---|---|---|
| `DESK` | 10–40 mm | Desk thickness range |
| `W` | 26 mm | Part width |
| `T` | 7 mm | Spine and jaw wall |
| `HOOK_R` | 15 mm | Inner hook radius (30 mm strap seat) |
| `D`, `P` | 14 mm, 3.5 mm | Thread diameter and pitch |
| `FIT` | 0.2 mm | Radial thread clearance |
| `NUT_POCKET` | 0.15 mm | Nut pocket clearance per side |
| `KNURL_N`, `KNURL_ROWS`, `KNURL_DEPTH` | 40, 8, 1.0 mm | Knob texture |
| `KNOB_CHAMFER` | 1.5 mm | Knob edge chamfer |

## Not validated

These are not tested yet:

- the thread fit and the nut-pocket fit (they depend on printer calibration)
- real strength and creep under a long-term load
- the grip of the knurl

## License

MIT, see [LICENSE](LICENSE).
