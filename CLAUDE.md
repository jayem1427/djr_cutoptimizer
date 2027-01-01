# CLAUDE.md: working on djr_cutoptimizer

A Fusion add-in (Python) that opens the djr_cutcalculator page in a palette, fills it from the selected CAM operation, and optimizes feeds and speeds. The owner runs a LemonTart CNC mill on LinuxCNC (Jianken JGD-80/1.5R24: 1.5 kW, 24,000 rpm, 400 Hz constant torque ≈ 0.6 N·m, 4.2 A, ER16), mostly cutting 6061. Read `README.md` for user-facing behaviour.

## Where things live

| What | Where |
|---|---|
| This repo | `jayem1427/djr_cutoptimizer`, branch `main`. The repo root **is** the add-in folder. |
| Model source | `jayem1427/cutcalculator` (`optimizer.js` and its Node tests) and `web/optimizer.js` here are the same file, `VERSION` 1.3.0. Change the model in one repo, copy it to the other in the same sitting (`tools/sync_web.py` copies calculator -> add-in), and keep both test files in step. `web/ramp.js` is owned here and copied to cutcalculator by the same script. `web/panel.html` is owned here. |
| Installed add-in | `%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns\djr_cutoptimizer\` |
| Limit profiles | `%APPDATA%\djr_cutoptimizer\limit_profiles.json` (Mac: `~/Library/Application Support/djr_cutoptimizer/`) |
| Material per setup | setup attribute group `djr_cutcalc`, name `material` |
| Sibling add-in | `jayem1427/djr_batchpost`. This repo copies its layout, `lib/fusionAddInUtils` and release tooling. |

**The folder must be named `djr_cutoptimizer`.** Fusion loads `<folder>/<folder>.py` and `<folder>.manifest`, and command IDs come from the folder name. The tests import the add-in as the package `djr_cutoptimizer` from the parent folder, so CI checks out into a folder of that name.

## Code map

```
djr_cutoptimizer.py / .manifest / .svg   entry point (run/stop), metadata, icon
config.py                                PLUGIN_VERSION, DEBUG
commands/commands.py                     registers OptimizerCommand
commands/optimizer/
  config.py          command and palette IDs, CAM workspace/panel IDs, attribute names
  palette_command.py toolbar button, palette, HTML bridge, read_selection, set_material (adsk)
  cam_mapping.py     PURE: parameter names, unit parsing, supported strategies, payload
  profiles.py        PURE: limit profiles JSON (atomic write)
web/panel.html       the compact panel the palette opens (owned here). Holds the material table
                     (kc1, mc, chip limits), deflection, per-op-type defaults and the bulk view.
web/optimizer.js     the model (the same file as cutcalculator's; see above)
web/ramp.js          PURE helical-ramp helpers (RampPlan), owned here
camcraft/            feeds for a CamCraft job: camcraft_feeds.py (command line and propose()), calc.js,
                     camcraft_panel.py + panel/ (the window; docs/camcraft-guide.md). Separate release zip.
docs/images/         README renderings of panel.html (headless Chrome, fake bridge, sample ops)
scripts/djr_dump_cam_params/  Fusion script that dumps every op/tool parameter
tools/               build_release.py, release_intro.md + release_install.md (release notes), sync_web.py
tests/               test_addin.py (stdlib unittest with a fake adsk), web_optimizer.test.js and web_ramp.test.js (Node),
                     panel_apply_check.py (the panel in headless Chrome with a fake bridge; Playwright, run by hand)
```

## Bridge

- JS → Python: `adsk.fusionSendData(action, json)` → `palette.incomingFromHTML`; the handler sets `args.returnData`, which the JS receives as a Promise result.
- Python → JS: `palette.sendInfoToHTML(action, json)` → `window.fusionJavaScriptHandler.handle(action, data)`.
- Actions from the page: `ready`/`readOps` (every selected op; setups, folders and patterns expand), `getLimits`, `saveLimits`, `setMaterial` (`{material, setups}`), `apply` (`{items:[{id, n, vf, pass, ae?, ap?, rampVf?, rampN?, rampAngle?, boreAngle?, boreFinish?, keepStock?, rampDia?, rampMinDia?}], clearance}`; answers `{ok, applied, failed, generating, canRevert, reason, results:[{id, ok, reason?, written:[{name, old, oldValue?, unit?, new}]}]}`), `revert` (answers `{ok, reverted, failed, generating, reason, results:[{id, operation, ok, written, problems}]}`), `savePreset` (`{id, name, values:{n, vf, rampN?, rampVf?, ae?, ap?}, assign, library}`). To the page: `selectionChanged` (pushed from `ui.activeSelectionChanged` while the palette is visible; an empty selection is ignored), `fusionStatus`.
- Each op payload carries `src` (the parameter each of n/vf/ae/ap was read from; `ae` is null for slots), `stock` ({radial, axial} mm), `stockSrc` ({radial, axial, flag}), `ramp` ({vf, n, angle, dia, minDia, type}) and `rampSrc` ({vf, n, angle}; angle is null when greyed out). Apply writes back to exactly those names. It also carries `id` (setup, name and Fusion's operation id), `rampDiaSrc` ({dia, minDia}), `linked` (parameter name → the expression that drives it), `stockOn`, `singleDepth`, `toolDesc` and, when the description states another flute count, `fluteMismatch` ({stored, described}).
- **Stepover caps:** `op.aeMax` (adaptives) = Fusion's limit, optimal load + load deviation ≤ 99 % of D (`max_optimal_load`; 0.2·D deviation assumed if unreadable). The panel's optimizer gets min(D, Max stepover % × D, aeMax), and `plan_writes` refuses an optimal load over aeMax.
- **Helix model** (`rampAt`, `helixAngle`, `rampLimits`, `helixRules`, `rampCut`/`rampCutAt`, `helixPlan` in panel.html; `rampAt` and the pure helpers in `web/ramp.js`): entry ramps and bores alike are a slot of depth π·Dh·tan(angle) inside `RampPlan.LOAD_FRAC` (75 %) of the force, torque and power limits, at `RampPlan.HELIX_ANGLE` (1.5°, the owner's shop rule, not a model result; *Max ramp angle* `rampMax` wins when lower; an angle that can't be written stays). The feed is the slowest that clears *Min ramp chip* (`rampChipMin`, blank = 0.65·hexMax) and *Min chip thickness*: the lightest cut, not the fastest. The end-tooth chip, fz·sin(angle), is shown and not limited. Power and torque include the end teeth (`RampPlan.loadFactor`, independent of feed; `withEnds`), side force doesn't (it cancels round a turn), and `endPush` is the push along the spindle, fitted to three logged helixes. The 75 % is kept for recut chips: logs read 1.1 to 1.5 times the modelled power. The spindle is capped at *Max ramp speed* (`rampVc`, blank = the material's `rampVc`): an entry ramp gets its own `rampN` (only when the op has a ramp spindle speed parameter), a bore runs at it. One lap may cut at most 0.5·D. `helixPlan` moves an entry ramp's helix to `RampPlan.helixFor` (0.95·(D − 2r), minimum 0.5·D) and Apply writes it (`rampDia`, `rampMinDia`) unless the confirm box's *Set the ramp helix* is unticked (`rampCut(…, keep)`); `helixSteps` are the narrower fallbacks. Checked at the helix and at the minimum Fusion may shrink it to, slower wins. `currentRamp` flags what the programmed ramp breaks (`shape` post/pin, `fast`, thin chip). 2° and Dh = D assumed when unread; non-helical `rampType` is skipped. Rough passes only. Sources for the numbers: README, *Helix model*. Don't loosen a rule without new shop data: two welded ramps are in `tests/web_ramp.test.js`.
- **Bores** (`optimizeBore` in panel.html): always cut from solid, on the helix model above; a helix wider than the tool is refused.
- **Bore finish pass** (`boreFinishPlan`, `RampPlan.finishChip`; limit `boreFinish`, blank = 0.2 mm, 0 = off): a bore with `doFinishingPasses` off and a writable `bore.finishSrc` ({flag, stepover}) is optimized with that stepover left on the wall, and Apply sends `boreFinish` (plan_writes ticks the flag, then writes the stepover). A bore that already finishes keeps its stepover. Fusion's finishing pass is one full-depth circle at the cutting feed (read from a 2707 post); its force isn't modelled because the hole depth isn't in the payload.
- **Feed reached** (`feedReach`, %): `effLimits` raises hmMin to hmMin·100/pct so the min chip holds where the planner slows down; `hmMinBase` keeps the raw value for the ramp.
- **Tool presets** (`save_preset`): finds the op's tool in `cam.documentToolLibrary` by `toJson()` guid (else `op.tool`), `tool.presets.itemsByName(name)` (case-insensitive) or `presets.add()`, writes `cam_mapping.preset_writes` (preset params `tool_spindleSpeed`, `tool_feedCutting`, `tool_rampSpindleSpeed`, `tool_feedRamp`, `tool_stepover`, `tool_stepdown`), commits with `documentToolLibrary.update(tool)`, then optionally `op.toolPreset = …` and, for `library`, the same preset on the guid-matched tool in local and cloud libraries via `CAMManager.get().libraryManager.toolLibraries` + `updateToolLibrary(url, lib)`. All from Autodesk's API reference; **not yet run in Fusion**. Each op payload carries `preset` (the op's preset name).
- **Document and fingerprint:** each op payload carries `doc` and `fp` (`cam_mapping`'s fingerprint of the values the answer depends on). Apply and savePreset send them back; Python refuses with `wrongDocument` or a changed-op reason. A new input that changes the answer must go into the fingerprint.
- **Overrides:** `geom:`/`pass:` keys are `<doc>␞<op key>`; `geom` holds `ae`, `ap`, `hole`, `depth` and `was` (Fusion's value when typed; a different one drops the override). `depth` is `realDepth`: the ap of the maths, counts as kept, never written. `z:` is `{z, lib}`. Newest 200 kept.
- **Number fields** all go through `parseNum` (blank = undefined, junk = NaN and refused); `num(id)` reads the last committed value, not what is half typed.
- **`freeCut`** runs after the main results in `run()`; a freed stepdown is capped at the current one. `kcal` multiplies kc1 in `toolOf`. `rampAtCut` is stored like `usePow`; `rampCut`/`optimizeBore` wrap the `*Fit` functions.
- **Damaged profiles** are set aside as `limit_profiles.bad-<n>.json`.
- **Apply state:** `pending(p)` compares what Apply would write (rounded as Python writes it, plus finish stock and ramp) with what Fusion holds; Apply is disabled when nothing differs, (the helix change counts). `renderApply` puts the reason it is disabled in the button's title and in the footer line (`applyWhy`, painted by `paintStatus`).
- **Confirm box** (`confirmHtml`, `#applybox`): the first click arms Apply. With nothing to say it disarms after 4 s; otherwise the box lists, per op, stock to leave a finish pass would overwrite (`stockChange`, with *Keep stock to leave* → `keepStock`), linked parameters, a flute mismatch, and the helix change with a ticked *Set the ramp helix just under the tool* (`helixPlan` → `rampDia`/`rampMinDia`), and stays until Confirm or Cancel. After Apply or Revert the same box shows the report (`reportHtml`, `reportText` for *Copy report*).
- **Where messages go:** `setStatus` (footer, green) for successes: Apply, Revert, saved limits, saved material. `setMsg(t)` (`#msg`, amber with a warning icon) for problems only; `setMsg(t, "info")` for neutral notes.
- **Verdict** (`#verdict`, built in `renderOne` with `verdictHtml`): one headline (binding limit and gain), plain lines for finish and snap notes, then the groups *Act on this*, *Ramp* and *Assumed*; an empty group is left out. A refusal goes through `failHtml`: a headline, *What to change* (the "A stepdown of X mm or less works" part of the model's reason, the limit to raise via `LIMIT_FIELD`, the Keep box to untick) and the model's sentence as the detail. `panel_apply_check.py` expects the single-depth message as the verdict's whole text.
- **Apply** (`OptimizerCommand.apply`): re-reads each op, calls the pure `cam_mapping.plan_writes`, writes each parameter by expression (a boolean flag by `value.value`), and reads it back with `write_matches`. Any failure restores that op from its snapshot. Changed ops regenerate in one `cam.generateToolpath(ObjectCollection)`. Each result lists what was written with the expression Fusion held before. The snapshots of the last apply are kept in memory for `revert`; they're lost when the add-in stops. `revert` reads every restored parameter back, names the ones that did not return, and is refused in any document but the one the Apply was made in.
- **Passes:** `rough` / `wall` / `floor`. Finish passes lock ae and ap, use `min(deflMax, deflFinish)`, and write stock to leave: wall = 0 radial / clearance axial; floor = clearance radial / 0 axial. The panel stores the pass in overrides as `pass:<op id>` (only when it differs from `defaultPass`). A finish op's engagement defaults to the max stock the selected rough ops in the same setup leave.
- Limit profiles: names starting `__` are internal. `__working` holds the panel's working limits and per-tool overrides (helix by tool key, `so:` stickout, `geom:` current stepover/stepdown, `pass:` pass type).
- The full calculator page was removed from the add-in in v0.3.0 at the owner's request; don't bring it back.
- Python sends metric (mm, rpm, mm/min); the page switches to metric on load.
- Fusion keeps one Python process per session. `djr_cutoptimizer.py` drops the add-in's cached modules (matched by file path) on import and on `stop`, so Stop/Run loads updated code. Keep that, or updates need a full Fusion restart.
- The page detects Fusion lazily (`hasFusion()` at init and again after 800 ms), because `window.adsk` may be injected late.

## Testing

```bash
python -m pytest                        # or: python -m unittest discover -s tests -v (WebCopy::test_in_sync_with_calculator needs ../cutcalculator)
node --test tests/web_optimizer.test.js tests/web_ramp.test.js
python tests/panel_safety_check.py      # stale values, inputs, fingerprints
python tests/panel_kept_check.py        # kept vs free, real depth, calibration, ramp switch
python tests/panel_fuzz_check.py        # random steps through the panel and the real Python handlers
python tests/panel_apply_check.py       # needs Playwright; drives the panel with a fake bridge
python tools/build_release.py --check
python tools/sync_web.py --check        # only with ../cutcalculator checked out
```

None of this replaces a real Fusion run. Be explicit about what was verified in Fusion versus only in tests.

## Releasing

1. Bump `"version"` in `djr_cutoptimizer.manifest`, `PLUGIN_VERSION` in `config.py` **and** `const VERSION` in `web/panel.html` (`build_release.py --check` enforces all three).
2. Add `## vX.Y.Z — date` to `CHANGELOG.md`. The release notes are `tools/release_intro.md` (summary and screenshots pinned to the tag), then that body as "What's new", then `tools/release_install.md` (install and quick start).
3. Push to `main`, then `git tag vX.Y.Z && git push origin vX.Y.Z`. `.github/workflows/release.yml` tests, builds `djr_cutoptimizer-vX.Y.Z.zip` and `djr_dump_cam_params-vX.Y.Z.zip`, and publishes the release. A tag that doesn't match the version fails on purpose.

## Next work (from the original handoff)

1. **Parameter names are verified** (v0.6.0) against a Fusion 2706 dump of 28 operations: see `docs/cam_params/README.md` and the `RealFusionDump` tests. Internal units: length cm, feed mm/min, angle degrees. Fields Fusion has switched off carry `editable=False` in `params_to_dict` and are ignored for ae/ap. Still undumped: a slot. Claude can run the dump itself through computer use when the owner's PC is linked (Scripts and Add-Ins → + → script folder → Run; the folder picker only allows navigating by clicks).
2. **Finish Apply in Fusion.** Rough Apply works in Fusion (v0.4.1, 3D Adaptive: rpm, feed and `optimalLoad` written and read back, toolpath regenerated). Still untried for real: wall/floor finish stock to leave, Revert, pocket/contour/slot, bulk. Also check that the feed per tooth follows the cutting feed.
3. **Later:** run tool presets and finish-stock writes for real in Fusion; scale plunge and lead feeds; auto-assign tools and geometry (the owner assigns them by hand for now); djr_batchpost integration.

## Model notes (don't relearn these)

- Force slope near a whole flute pitch is one-sided: smooth just *below* m·pitch, full entry slope immediately above. `robustSlope` takes the worst within ±0.05 mm, and the optimizer snaps to `m·pitch − tol`.
- With no max chip thickness, kc's chip-thinning reward pushes toward thick chips; v0.3 fills max chip from the material table. With no max feed, thin stepovers allow very high feeds; the panel hints to set Max feed.
- Wrought aluminium `kc1` is 480 in `panel.html` (owner's choice, 2026-12-31, from the measured loads in #23) and in cutcalculator (he asked for the two to match, 2026-12-31). Keep both material tables the same. 295 was the Sandvik match; the calculator's Sandvik example keeps it as a Custom material. `kcal` multiplies on top, so it stays at 1 unless new measurements say otherwise.
- Deflection uses the PEAK force (the calculator used the mean). A deflection limit is converted to an equivalent force cap per op (`effLimits`).
- Don't copy FSWizard's data or methods (EULA).
