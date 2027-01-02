# camcraft: feeds for a CamCraft job

Sets the feeds and speeds of a CamCraft job from this add-in's model, without Fusion.

**Most people want the panel:** double-click `Cut optimizer for CamCraft.bat`. The [guide](../docs/camcraft-guide.md) shows each step.

![CamCraft in its Dark theme, with the panel beside it: one operation open, its feed and ramp now and proposed, and the force over one revolution](../docs/images/camcraft/look-dark.png)

The panel takes CamCraft's own theme and text size:

| SolidCraft 95 | Blueprint | Amber Phosphor |
|---|---|---|
| ![CamCraft and the panel in SolidCraft 95](../docs/images/camcraft/look-solidcraft-95.png) | ![CamCraft and the panel in Blueprint](../docs/images/camcraft/look-blueprint.png) | ![CamCraft and the panel in Amber Phosphor](../docs/images/camcraft/look-amber-phosphor.png) |

The panel is a window of its own, placed beside CamCraft in these pictures. The job's toolpaths aren't generated yet, so CamCraft lists them as issues.

The rest of this page is the command line. Both read the same `propose()` in `camcraft_feeds.py`, so they show the same numbers.

    python camcraft/camcraft_feeds.py JOB.cc                      # table: now, proposed, which limit governs
    python camcraft/camcraft_feeds.py JOB.cc --apply              # writes JOB.djr.cc; JOB.cc is not changed
    python camcraft/camcraft_feeds.py JOB.cc --apply --in-place
    python camcraft/camcraft_feeds.py --ui --apply                # the open CamCraft window (each write asks for a click)
    --only OP2                only operations whose name contains the text
    --ae "bore finish=0.02"   radial cut of a contour, in mm (a contour does not state it)
    --no-ramp-rpm             leave the ramp spindle speed alone (automatic for a CamCraft without one, such as 0.34.0 as released)
    --thread                  also write the thread mill values
    --experimental-caps       the stress cap and the stock-based rough deflection cap

It reads the job through `camcraft-cli mcp` (`CAMCRAFT_CLI` names the build), runs `web/optimizer.js` and
`web/ramp.js` under Node with the limits the panel saved (`%APPDATA%\djr_cutoptimizer\limit_profiles.json`,
read only), and writes with `edit_operation`. Needs Python 3 and Node. It is not part of the released add-in zip.

`camcraft_panel.py` serves `panel/` to this computer only. `panel/app_prefs.py` reads the theme and text size from CamCraft's
`prefs.json` and `view.json` (or SolidCraft's `app.ron` with `--follow solidcraft`) and never writes them. The built-in themes live
inside those programs, so `panel/themes.json` is a copy; `tools/sync_camcraft_themes.py` renews it.

`calc.js` repeats rules that live in `web/panel.html` (material rows, `effLimits`, `rampLimits`, `rampAt`,
`optimizeBore`). When one of those changes, change it here too.

Covered: Face, adaptive 2D Adaptive / 2D Pocket / 3D Pocket (feed, speed, helix ramp feed and ramp speed),
helical Bore (the gentle helix: feed, stepdown, speed), 2D Contour when `--ae` gives its radial cut.
Kept and marked "NOT from the optimizer": drills, chamfers, offset-ring pockets, contours with no `--ae`.

The thread mill has no model in the add-in. This tool works one out as a side cut (the widest radial bite
of the passes inside the hole, over half the thread length, at the finish deflection limit). It is shown
on every run and written only with `--thread`. It has not been cut.

Limits:
- When one move of an operation has no feed inside the limits, nothing of that operation is written.
- The Fusion panel's *Ramp at cutting speed* and its per-tool helix and stickout values are not used here.
- The flute count comes from the tool's name ("3FL", "3 FLUTE") when it has one.
- The stick-out is taken as 1.25 x the flute length, as the panel does when it has none.
- A contour gets no credit for chip thinning, as in the Fusion panel, so a very thin pass is refused.
- CamCraft can refuse what this writes, such as a feed above the one stored on the tool.
- Checked against a real job only for 6061. `--ui` reads the open window; writing through it is not tested. Regenerate after applying and read the
  posted program before cutting.
