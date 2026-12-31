# Changelog

## v0.18.0 — 2026-12-31

**Ramps and bores now count the end teeth.** Their power and torque read about 1.3 times higher on the default ramp helix and 1.6 times on a Ø10 bore with a 1/4" tool. Ramp feeds change only when spindle power or torque limits the ramp, which is rare at 1.5°.

- The bottom of the tool cuts a quarter to a third of the metal on a helix, in a chip about 1 µm thick, and thin chips cost more power per mm³.
- The card shows the ramp's power and the push along the spindle. Side force is unchanged: the end teeth's side forces cancel round a turn.
- Checked against three helixes logged on December 22 and 28 (6061, 1/4" 3-flute). Side force and spindle push match within the noise. Power still reads 1.1 to 1.5 times low, probably recut chips, so helixes keep to 75% of your limits.
- The power figures come from spindle amps with a rough motor model, and the push is fitted to those same logs. A test cut in air and then in metal is the next step.
- The [web calculator](https://jayem1427.github.io/cutcalculator/) now has the same K<sub>c1</sub> 480 and the same ramp solver (`web/ramp.js` is shared).

## v0.17.0 — 2026-12-31

**Wrought aluminium now uses K<sub>c1</sub> 480 instead of 295.** Forces, torque, power and deflection read 1.63 times higher for the same cut. **Cuts that force, torque, power or deflection limit get slower; cuts limited by chip thickness, feed or rpm stay the same.**

- 295 was matched to Sandvik's calculator. In 6061 on the LemonTart, clearing cuts measured about 1.3 to 1.75 times that ([#23](https://github.com/jayem1427/djr_cutoptimizer/issues/23)).
- It is one value for every cut. Helical ramps measured higher still (2 to 4 times the old figure), and wall finishing about 0.9 times, so finishing now reads high.
- **Leave *Force calibration* at 1.** If you set it to correct the old value, set it back, or the correction counts twice.
- Cast aluminium, the other materials and the web calculator are unchanged.

## v0.16.0 — 2026-12-31

A safety release, plus three small additions. With valid inputs the numbers are the same as v0.15.0, apart from rare cases where the best cut failed its final check and the next best one is now used. **Checked by tests, headless Chrome and about 37,000 random panel steps against a simulated Fusion, not yet in real Fusion.**

### Fixed: Apply ([#25](https://github.com/jayem1427/djr_cutoptimizer/issues/25))
- Apply, Revert and Save preset refuse to write to another document, or to an operation whose tool, stepover, stepdown or other inputs changed after the panel read it. Reread and apply again.
- One operation that can't be written no longer stops the rest. A failed regeneration and a failed Revert are reported, and Revert can be tried again.
- A preset that Fusion doesn't keep is no longer reported as saved.
- Contours cut with a chamfer mill, spot drill, thread mill or similar are refused: the model only covers end mills.
- A second click within half a second of arming Apply no longer confirms it.
- In bulk, Apply waits until every row is worked out.

### Fixed: the panel ([#26](https://github.com/jayem1427/djr_cutoptimizer/issues/26), [#27](https://github.com/jayem1427/djr_cutoptimizer/issues/27))
- Typed stepovers, stepdowns and pass types belong to one operation of one document, and are dropped when Fusion's own value changes. **Ones typed in older versions are forgotten once.**
- A typed flute count that differs from the library is shown on the card and in the verdict.
- Something that isn't a number is refused with a message and the old value stays. Before, it could count as "no limit". `24,000` and `0,05` are both read correctly.
- A limit left blank stays blank after a restart. A blank efficiency means 0.8, not 1.
- A stepover wider than the tool is never written, and a stepdown past the flutes is flagged.

### Fixed: the model (optimizer 1.3.0, shared with cutcalculator)
- Impossible inputs give a clear refusal instead of numbers. The "a stepdown of X mm works" hint is checked before it is shown.

### New
- **Kept vs free** ([#24](https://github.com/jayem1427/djr_cutoptimizer/issues/24)): the verdict says which of stepover and stepdown were kept, and what the cut would be with them free when that is at least 10% faster. The bulk list shows the gap, biggest first.
- **Real depth** on adaptive and pocket cards, for stock shallower than the stepdown. It is used for the maths only; Fusion's stepdown isn't changed.
- **Force calibration** ([#23](https://github.com/jayem1427/djr_cutoptimizer/issues/23)): measured load ÷ the panel's force, 1 when blank.
- **Ramp at cutting speed** ([#22](https://github.com/jayem1427/djr_cutoptimizer/issues/22)), off by default: ramps and bores run at the cutting speed when every other helix rule still passes.
- When deflection limits the cut and the stickout is assumed, the verdict asks for the real stickout.

## v0.15.0 — 2026-12-22

**Open Ø is removed from bores.** Every bore is worked out as cut from solid. Other results are the same as v0.14.0.

## v0.14.0 — 2026-12-22

**Entry ramps follow the same gentle rule as bores.** An adaptive's or pocket's helical entry gets 1.5° and the slowest feed that keeps the *Min ramp chip*. Before, it got the fastest descent that fit, about 5° in aluminium. **Results change for every helical entry ramp**: side force drops and the ramp takes longer. The helix still moves under the tool, so no post is left.

- 1.5° is a machinist's rule (1 to 1.5°), not a model result. *Max ramp angle* still wins when it is lower.
- **Removed: *Min end-tooth chip*** and the angle search built on it. The panel still shows what the end teeth take, about 0.9 µm with a 1/4" 3-flute, but nothing holds it up: air or coolant has to reach the cut.
- The verdict shows the ramp's side force before and after, and says when a ramp gets slower.
- A ramp now also keeps the average chip over *Min chip thickness*. With *Max acceleration* set, a few small bores that were refused for that now get a cut at a slower spindle; other bores are unchanged from v0.13.0.

**Not modelled.** Heat and chip packing. Not cut on the machine yet.

## v0.13.0 — 2026-12-22

**Bores are gentle now, not fast.** A bore cut from solid gets a 1.5° helix and the slowest feed that still gives the side teeth the *Min ramp chip*. Before, it got the fastest descent that fit, about 5° in aluminium. A Ø10 bore with a 1/4" 3-flute goes from F1864 at 0.89 mm a turn (31 N side force) to F1212 at 0.27 mm a turn (7 N), and takes about five times as long. **Results change for every bore.**

- **1.5° is a machinist's rule (1 to 1.5°), not a model result.** It replaces *Min end-tooth chip* on bores: that rule is what forced 5° and the side force with it. The end teeth now take about 0.9 µm a tooth, which v0.11 called ploughing; the panel shows the number. A November job on this machine ramped at 1.2° with the spindle near idle current. Entry ramps are unchanged and still follow *Min end-tooth chip*.
- **Open Ø** on a bore's card, for a hole that is already there (pre-drilled, or a re-cut): type its narrowest width. The tool then only shaves the wall, at a feed set by the ring it takes (F753 for Ø8.4 opened to Ø10). It is never saved, it is forgotten when the selection changes, and the panel, the bulk list and the confirm box say the cut is only for an open hole.
- **A helix wider than the tool is refused** (a hole over about 2 × the tool): it leaves a post in the middle and cuts a trench its own width. Rough those as a pocket or 2D adaptive.
- *Max ramp angle* still wins when it is under 1.5°. With *Use Ramp Angle* off the angle is left alone. Bores show side force before and after instead of a removal-rate gain.

**Not modelled.** Heat, chip packing and the finish circle's force. Not cut on the machine yet.

## v0.12.0 — 2026-12-22

**Bores get a finishing pass.** A bore whose *Finishing Passes* is off is now switched on by Apply: the roughing helix leaves 0.2 mm on the wall and Fusion's finishing pass, one full-depth circle, cuts the hole to size. Before, the helix alone set the hole size, and whatever the tool was pushed off stayed on the wall: four Ø10 counterbores cut with a 1/4" tool came out 10 × 8.4 mm. **Results change for every bore without a finishing pass**: the helix is narrower by twice the finishing stepover, so its angle changes with it.

- New limit *Bore finish pass* (under Ramp): the stepover to leave, blank = 0.2 mm, 0 = leave the bore's finishing pass as it is. A bore that already has a finishing pass keeps its own stepover.
- The verdict says *Finish pass switched on* under *Act on this* and lists the finish circle's chip, which is thicker than the stepover suggests because the tool wraps further round inside a hole. A finish circle whose chip is under the min chip is flagged.
- Apply ticks `doFinishingPasses` and then writes `finishingStepover` (Fusion greys the stepover out until the box is ticked); Revert puts both back. A stepover over a quarter of the tool diameter is refused.

**Not modelled.** The finish circle's force and deflection: Fusion does not report the hole depth to the add-in. It runs at the bore's feed and spindle speed. Checked by the Python tests and the panel in headless Chrome; the finishing circle's path was read from a Fusion 2707 post.

## v0.11.3 — 2026-12-22

**The ramp angle follows the end teeth.** With *Max ramp angle* blank, the ceiling is still the material's (5° in wrought aluminium), but a tool whose max chip can't feed the end teeth at that angle now gets the angle it needs, one 0.25° step spare, up to 10°. A 1/8 in 2-flute in 6061 needs 9.1°: its bores and ramps were refused in v0.11.0 and now come out at 9.5° (about 20 N). A number typed in *Max ramp angle* is never exceeded. **Results change** only for tools that were refused before; a 1/4 in tool needs 4.5° and stays at 5°. Checked by the Node tests and the panel in headless Chrome.

## v0.11.2 — 2026-12-22

*Max ramp force* is removed again: results are the same as v0.11.0. A flat force cap pushed every ramp onto the narrowest helix, which puts more of the cut on the end teeth, and refused bores over about 1.7 × the tool. Force was not what welded the ramps this model was built after.

## v0.11.1 — 2026-12-22

Added a *Max ramp force* limit (40 N at 1/4 in, scaled by diameter squared). Withdrawn in v0.11.2; don't use this version.

## v0.11.0 — 2026-12-21

A helix model for entry ramps and bores, built after two ramps welded a 1/4" 3-flute tool in 6061 and the second one snapped it. **Results change for every helical ramp and bore**, most of all in aluminium. Checked by the Node and Python tests and the panel in headless Chrome; the values it gives were written to one Fusion 2707 document by hand, not through Apply.

**What was wrong.** Both ramps passed the old model. It treated a helix as a slot one lap deep and checked the side teeth's chip only. On a helix the end teeth cut too, and each takes a chip only as thick as the tool goes down between two teeth: 0.8 µm on the first ramp (2°, 0.021 mm per tooth) and 1.7 µm on the second (3°, 0.033 mm), under what a carbide edge can cut. They ploughed. The helix was Ø15 for a Ø6.35 tool, which leaves a post and buries the tool in a ring slot its own width, at 479 m/min, twice the speed tool makers list for a ramp.

**Four new rules (see *Helix model* in the README for the sources).**

- **Min end-tooth chip** (new limit; 0.004 mm in aluminium and copper when blank, off for other materials). The feed per tooth must reach it at the angle tried, so shallow, slow ramps are no longer feasible in aluminium.
- **Max ramp speed** (new limit; 244 m/min in aluminium when blank). An entry ramp gets its own ramp spindle speed (12,231 rpm on a 1/4" tool) and a bore runs at it throughout. Apply writes `tool_rampSpindleSpeed`; **check that your post writes an S word for the ramp**, or the ramp runs at the cutting rpm with half the chip.
- **75% of the force, torque and power limits** on any helix, since the force model does not see the end teeth.
- **The helix itself.** For an entry ramp the panel now picks the diameter: 0.95 × (Ø − 2 × corner radius), with the minimum at half the tool, and Apply writes `helicalRampDiameter` and `minimumRampDiameter`. The confirm box lists the change with a ticked *Set the ramp helix just under the tool*; untick it to keep yours. If your limits can't carry that helix at an angle that feeds the end teeth, narrower ones are tried. This replaces *Widen the ramp helix*, which went the other way (2 × Ø) and is gone.

**Other changes to results.** *Max ramp angle* blank means the material's value: 5° in wrought aluminium (was 3°), 3° otherwise. *Min ramp chip* blank is 65% of the max chip (was 50%). The ramp feed is worked out at the ramp's own spindle speed.

**The verdict says what is wrong with the ramp you have:** end teeth ploughing (with the chip in µm), a helix that leaves a post or a thin pin, a ramp over the max ramp speed, a ramp deeper than the tool is wide. A ramp no helix fits is left alone and listed under *Act on this* with the limit that stops it. The *Centre cutting* warnings are gone: the model now puts the helix under the tool on purpose and says under *Assumed* that it needs a centre-cutting, sharp tool with air or mist on the cut.

**Apply.** `rampDia` and `rampMinDia` replace `widenRamp` in the apply item. The minimum is written before a narrower helix and after a wider one, and a minimum above the helix, or a helix over 4 × Ø, is refused. The tool's corner radius (`tool_cornerRadius`) is read.

**A ramp the model leaves alone keeps its chip.** When Apply changes the spindle speed and no ramp fits, the ramp's own spindle speed is held where it was, or, on an operation with no ramp spindle speed, its feed is scaled with the new rpm. Before, a faster spindle thinned the chip of the ramp that was left behind. An operation with no ramp spindle speed gets a ramp fed for the cutting rpm and a line saying it runs over the max ramp speed.

**Bores this model refuses.** A bore wider than about 3 × the tool can't feed its end teeth inside the half-diameter-per-lap cap, and a small tool may need more than the 5° ceiling (a 1/8" 2-flute needs 9.1°): the verdict says which, and what to change.

**Not covered.** Whether chips get out of a deep hole, the coating (TiAlN and AlTiN weld aluminium), a worn edge, and whether coolant reaches the cut. No tool maker publishes a dry ramp recipe; these rules are their flood-coolant numbers with margin, and two failures are the only shop data behind them.

**Chip evacuation warning on bores.** A bore whose tool fills more than half the hole, in a hole Fusion does not report as through, now gets the same *Chip evacuation* line a deep ramp does, with the gap round the tool. Checked in headless Chrome, not yet in Fusion.

## v0.10.0 — 2026-12-21

Machine presets, shorter verdicts with chip load, and a bore model corrected against Fusion. The bore geometry was measured in Fusion 2707; the panel itself was checked in headless Chrome.

**Machine presets.** A **Machine** dropdown at the top of Limits fills in typical limits for a class of machine: Light hobby mill, Belt-drive router, Milo, PrintNC, Pro hobby mill, Benchtop VMC, Light VMC, Large VMC. It sets max spindle speed, spindle power and torque, max feed, max acceleration, machine stiffness, feed actually reached, tool runout, max force and force rise per degree, and ticks *Limit spindle power*. Material, chip, ramp and finish limits are left alone. Editing one of those fields shows the machine as "(modified)". The choice is saved with the working limits and with a saved profile. Choosing *Custom* again puts back the limits from before. Some figures are published (Milo's 2,000 mm/min and 200 mm/s² from its firmware config, the Tormach, Haas and DMG spindle and feed data) and the rest are estimates, stiffness above all; the README says which. When runout takes most of a small tool's chip window and nothing fits, the refusal now names the runout and the preset it came from.

**Shorter verdicts, chip load in the table.** The verdict is one short line per point, with the reason on hover. The results table shows *Chip load* (feed per tooth) and *Chip thickness* for the current and optimized cut.

**Bore fixes (change results).** With *Use Ramp Angle* off the bore is modelled on Fusion's pitch instead of an assumed 2°. The roughing helix leaves the finishing pass's stepover on the wall. With *Multiple Passes* the first, full-width helix is the one optimized. The angle is written only when *Use Ramp Angle* reads as on. When *Max acceleration* caps the feed round a small helix, the spindle slows to keep the chip instead of refusing the bore.

**Bore pitch measured in Fusion (changes results).** Test bores posted from Fusion 2707 show each turn of the helix drops (rough bored Ø) × tan(angle), not π × helix Ø × tan(angle) as v0.9.0 assumed, so v0.9.0 modelled a bore's slot 1.5 to 3 times too deep and proposed angles that were too shallow. The model now uses the real helix angle and shows and writes Fusion's. The same tests confirmed that the helix runs at the cutting feed and spindle speed (not the ramp ones), that the roughing helix leaves the finishing stepover, and that *Pitch* is mm per turn.

**Model in sync with the web calculator.** `web/optimizer.js` and cutcalculator's `optimizer.js` are the same 1.2.0 file again, and the sync test passes.

**Measure the machine stiffness.** *Measure…* under *Machine stiffness* opens a push-test calculator: enter the sideways pull on a tool shank (kg) and how far an indicator moved (mm), and *Use* fills in the N/µm figure.

## v0.9.1 — 2026-12-21

**Max tool deflection defaults to 1% of the tool diameter (changes results).** Blank used to mean no deflection limit on roughing, so a small tool on a long stickout could be given a cut that bends it 0.2 mm or more. Blank now means 1% of Ø: 0.04 mm on a 4 mm tool, 0.06 mm on 6 mm, shown in grey in the field like the chip limits. It is a common roughing rule and keeps the bending stress near 13% of carbide's rupture strength at 4×D stickout, far from fatigue. It mostly holds back small tools: a 3 mm tool at 15 mm stickout is capped near 26 N, while a 3/8" tool isn't touched below about 1,000 N. Finish passes still use *Finish deflection* (0.01 mm) when that is tighter. Type a value to use your own; a saved limits profile with a value keeps it.

## v0.9.0 — 2026-12-20

Bore operations. Bores were refused; now they are optimized and Apply writes them. Checked against the fake-Fusion tests and the panel in headless Chrome, not yet in Fusion.

**Bores are detected, not picked.** A bore has no Rough / Wall finish / Floor finish choice, in the card or the bulk table (which shows "Bore"): it is always optimized as roughing. For a finishing pass, tick *Finishing Passes* in the bore in Fusion; the verdict notes that it runs at the same feed and rpm.

**Same model as the helical ramp.** Fusion cuts a bore as one helix to the bottom of the hole. The tool centre runs on a helix of Ø hole − D (less twice the radial stock to leave, when that is on), cutting full width, so it is optimized as the ramp is: a slot one helix lap deep, inside your limits, with *Min ramp chip*, *Max ramp angle*, runout, *Max acceleration* and the half-diameter lap cap. Unlike an entry ramp it may run up to *Max spindle speed*. The angle that descends fastest inside your limits wins.

**Removal rate is the hole's.** Descent (feed × tan angle) times the area of the hole, or of the ring once the hole is wider than twice the tool. The table's stepover is the tool diameter and its stepdown the depth per turn; both are read-only on a bore.

**What Apply writes.** Spindle speed, cutting feed and, when the angle changes and *Use Ramp Angle* is ticked in the bore, `plungeAngle`. Never the stock to leave, the finishing passes or the hole. With *Use Ramp Angle* off, the bore runs on a pitch: 2° is assumed for the model and said under *Assumed*, and the angle is left alone. A tool preset saved from a bore holds rpm and feed only.

**Hole Ø on the card.** Read from Fusion's *Hole Top Diameter* (stored in mm, unlike other lengths). Type another to override it for that operation, for example when one bore cuts holes of several sizes; it is saved with the operation's other overrides. A hole no wider than the tool is refused with a reason.

**Warnings.** The verdict flags a current chip under *Min ramp chip*, and a helix narrower than the tool (a hole under 2 D), where the tool's centre cuts at almost no surface speed.

**Internal:** the ramp's limit setup (min ramp chip, runout, acceleration) is one function, `rampLimits`, shared by ramps and bores.

## v0.8.0 — 2026-12-20

Thicker chips and a clearer panel. **Results change:** roughing floors, no chip-thinning credit on pockets and contours, the corrected ramp chip, the ramp angle picked from your limits, and helix 45° when unknown. Three new optional machine limits (runout, stiffness, acceleration), a report of what Apply wrote, a checked Revert, and a verdict that reads as a headline. Apply on a roughing operation is the only part checked in Fusion; the rest is covered by the fake-Fusion tests and the panel in headless Chrome.

### Clearer panel

Presentation, wording and docs only: this part changes no results. Checked in headless Chrome with real operation payloads, not in Fusion.

**The verdict is a headline and short lines.** The paragraph of up to 15 sentences under Results is now one headline, what limits the cut and the gain ("Limited by cutting force. 2.1× faster"), then short lines in three groups: *Act on this* (the current cut is over a limit, a thin or rubbing ramp, chip evacuation, centre cutting, runout, a flute count that disagrees), *Ramp* (angle, helix, chip, descent) and *Assumed* (helix, stickout, ramp angle or diameter, a material not saved yet). An empty group is not shown. The centre-cutting line says that Apply's confirm offers to widen the helix, when it does.

**The gain is large, above the table.** ×2.10 with "faster than now" and the removal rate now → best. It is amber when the result is slower. The removal-rate row is highlighted, and short bars beside peak force, force slope and deflection show how much of each limit the optimized cut uses. The gain and the bars were computed before but hidden.

**"No result" says what to change.** One operation now gets the short reason the bulk table had, plus what to change: the stepdown that works ("A stepdown of 6.60 mm or less works"), which limit to raise, or which *Keep* box to untick. The model's full sentence stays underneath as the detail. In bulk, a row with no result names the stepdown that works and opens on a click.

**A result on a roughing floor is flagged.** When the stepover sits on *Min rough stepover* or the chip on *Min rough chip*, the verdict says so and suggests unticking *Keep stepdown*; with no *Max feed* set it also asks for one. This replaces the old "2% floor" hint, which could no longer fire.

**More limits is grouped.** Machine, Cut, Ramp and Finish, in that order. *Profile* moved to the top of Limits, above *Material*. *Max chip* and *Min chip* moved into Cut.

**Every limit has a tooltip, and some have plainer names.** *Max force slope* is *Force rise per degree (chatter)*, *Feed reached* is *Feed actually reached*, *Max spindle* is *Max spindle speed*, *Efficiency* is *Spindle efficiency*, *Limit power* is *Limit spindle power*, *Max deflection* is *Max tool deflection*, *Min/Max surface speed* is *Min/Max cutting speed*, *Max chip* and *Min chip* are *Max chip thickness* and *Min chip thickness*, *Helix if unknown* is *Helix angle if unknown*, *Runout (TIR)* is *Tool runout (TIR)*. Saved limit profiles are not affected: the stored names are the same.

**The footer says why Apply is grey.** The reason was only in the button's tooltip. It now shows in the footer line: "Apply is off: Fusion already holds these values. Change a limit, the pass or the selection."

**Successes no longer look like warnings.** "Saved limits" and "Material saved" used the amber box with a warning icon. They now show in the footer in green, like Apply and Revert. The amber box is for problems; notes such as "Showing the first N operations" are neutral. A success message is cleared when you select another operation.

**Fixed: the bulk table's Best column** used a colour that was never defined. It is bold, like the optimized column for one operation.

### Five model guards

Five guards against thin chips and optimistic limits. Blank fields keep the old behaviour, except the roughing floors, which are on by default.

**Roughing floors (changes results).** A rough pass no longer gets a stepover under 5 % of the tool diameter or a chip under 40 % of *Max chip*. Before, a force-limited rough cut slid down to a 2 % stepover: a 3/8" adaptive at full flute depth came back with a 0.19 mm stepover and a chip at 19 % of the chart value. Now the optimizer takes depth off instead. If the stepdown is kept and no cut holds both floors, the result says so and names the stepdown that works (9.92 mm for that 3/8" tool at 30 N). Two new fields under *More limits*, *Min rough stepover* and *Min rough chip*, change the floors; 0 turns one off. Finish passes are not affected. A kept stepover is left as it is.

**No chip-thinning credit on pockets and contours (changes results).** The feed per tooth used to go up to max chip ÷ sin φ on every path. That is right for an adaptive, which holds its engagement, and wrong for a 2D pocket or contour, whose corners and first pass cut much wider than the stepover. On those the feed per tooth now stops at *Max chip*. A pocket also has to hold the force limit at full width (stepover = tool diameter) at the chosen depth, so pockets come out shallower; the limit then reads *cutting force at full width*.

**Runout (TIR).** New optional limit, in mm. With runout one tooth takes that much more per tooth and one that much less, so the max chip is checked at feed per tooth + runout and the min chip (and the min ramp chip) at feed per tooth − runout. Blank = ignored.

**Machine stiffness.** New optional limit, in N/µm. Deflection was the carbide tool alone; with a stiffness set it is tool deflection + force ÷ stiffness, in the deflection shown and in the deflection limits. Blank = tool only.

**Runout wider than the ramp chip window.** When 2 × runout is more than the gap between *Max chip* and *Min ramp chip*, no ramp feed can satisfy both teeth. The ramp is no longer skipped: the thick tooth is held at the max chip, and the verdict says the thin tooth falls under the min ramp chip and that less runout is the only fix.

**Max acceleration.** New optional limit, in mm/s². Going round a helix of centre diameter Dh at feed v takes v² ÷ (Dh/2) of acceleration, so the ramp feed is capped at √(a·Dh/2). A helix so tight that the capped feed thins the chip under *Min ramp chip* is infeasible at that angle and diameter, and the reason names the acceleration limit. Blank = no cap.

### Apply and Revert

None of these changes has run in Fusion yet; they are covered by the fake-Fusion tests and a headless run of the panel.

**Apply shows what it wrote.** After Apply a box above the footer lists, per operation, every parameter written as old value → new value. The old value is the expression Fusion held just before the write; when that was in other units or a formula, its value in mm, mm/min or rpm is added.

**Copy report.** The box has a *Copy report* button: a plain-text table of operation, tool, parameter, old -> new and the binding limit. If the palette refuses the clipboard, the text is shown selected so it can be copied by hand.

**The confirm step says what it will overwrite.** When a finish pass would change stock to leave that differs from the finishing rule, or is negative, the confirm names the current and the new values per operation and offers *Keep stock to leave*, which writes feeds and speeds only. A parameter driven by a formula or another parameter is named too ("Ramp feed is linked to tool_feedPlunge and will become a fixed number"). A confirm with something to say no longer times out after 4 s; it stays until Confirm or Cancel.

**Two operations with the same name in one setup both show.** Operations were keyed by setup and name, so a second "Finish" was dropped and Apply could reach the wrong one. They are now keyed by setup, name and Fusion's operation id (their position among the same-named operations when Fusion gives no id). An id that could mean two operations finds neither. Pass and geometry overrides saved under the old key move to the new one the first time the operation is read.

**Revert is checked.** Every parameter is read back after it is restored. One that Fusion refused, or that reads back differently, is named with what it holds now, and Revert no longer reports success for it. A failed Apply that could not be put back completely says so too. Revert is refused in any document but the one the Apply was made in, and stays available for when you switch back.

**Single-depth operations.** A 2D adaptive or pocket with Multiple Depths off has no stepdown to read. The payload marks it single depth and the panel says "Single-depth operation: enter the cut depth under Current" in place of "No result: Stepdown unknown". The depth you enter is saved per operation with the other overrides, is always kept, and is never written to Fusion. The depth is not derived from the top and bottom heights.

**Widen the ramp helix (opt-in).** When an operation's minimum ramp diameter is under the tool diameter, the confirm offers "Also widen the ramp helix to Ø 2×D (minimum Ø 1.25×D)", unticked. Ticked, Apply writes `helicalRampDiameter` (left alone when already that wide) and `minimumRampDiameter`, with a ramp feed recalculated for the wider helix, and lists them with the other parameters. Apply stays available on such an operation even when its feeds are already in Fusion.

**Flute count warning.** When a tool description states a flute count ("3 FLUTE", "3-FLUTE", "3FL") that differs from the count in the tool library, the card and the bulk row show a warning and the confirm repeats it. The library count is still the one used; type the real count on the card to override it.

**Fixed: a width or depth typed under Current was sent to Fusion** even when the operation has no stepover or stepdown parameter to hold it, so Apply refused the whole operation.

### Ramp angle, ramp chip and helix

**Fixed: the ramp chip was overstated.** The ramp model multiplied the feed by (Ø helix + D) ÷ Ø helix, the feed-at-the-wall correction. That converts a feed stated at the contour; it doesn't change the chip. A helical ramp cuts full width from solid, and between two teeth the whole tool moves by the centre feed per tooth, so that is the thickest chip at any helix diameter (a tooth-path simulation in the tests checks it). Ramp feeds were 1.4 to 2.6 times too slow and the reported "chip at the wall" too big by the same factor, so *Min ramp chip* passed ramps thinner than it claimed. Ramp feeds now come out faster, and the chip shown is the real one.

**The cutting-feed cap can't thin the ramp chip.** The ramp feed is held to the cutting feed, except where that would put the chip under *Min ramp chip*; then the feed that just makes the minimum is used.

**Helix if unknown is 45° (was 35°).** Aluminium-specific 2- and 3-flute endmills are mostly 45°. It only applies to tools with no helix angle in Fusion and no value typed on the card, and a saved limits profile keeps its own value. The guess moves the force peak and slope either way, so enter the real helix per tool.

Lessons from a 1/4" 3-flute ramp that welded aluminium on its first helix (2°, 0.030 mm chip at the wall, 9.9 mm deep).

**The optimizer picks the ramp angle.** Angles from 0.5° up to *Max ramp angle* are tried and the one that descends fastest inside your force, slope, power, torque and chip limits wins. A steeper ramp now comes down to the max; before, the angle could only go up, so a tool default of 2° went through untouched. Blank *Max ramp angle* now means 3°, a typical tool-maker figure: the end teeth only clear the floor up to their end clearance angle, which no force model sees.

**One helix lap cuts at most half the tool diameter deep.** Steeper angles that would cut deeper are infeasible, so chips have less to climb out of.

**Min ramp chip.** New limit under *More limits*: the thinnest chip (feed per tooth) a helical ramp may take. Blank = half the material's max chip (0.025 mm for a 1/4" tool in wrought aluminium). The ramp feed is optimized to stay above it, and a current ramp under it is flagged: thin chips rub, heat the aluminium and weld it to the flutes.

**Chip evacuation and centre-cutting warnings.** The verdict warns when one ramp goes deeper than the tool is wide (blow air or MQL down the hole, use a larger helix, or predrill), and when the helix is narrower than the tool, so its centre cuts at almost no surface speed. The depth comes from the operation's stepdown; a single-depth 2D adaptive doesn't carry one, so enter it.

## v0.7.0 — 2026-11-27

Lessons from a slow 3D adaptive (R2, a 3/8" 3-flute in 6061), where the helical ramp took 3.4 of the op's 5 minutes.

**Ramp descent.** Results has a new *Ramp descent* row: how fast the helical ramp goes down (ramp feed × tan of the ramp angle), now and optimized. A ramp fed at 275 mm/min at 1.2° descends under 6 mm/min, which is easy to miss when you only look at the feed. The verdict says how many times faster the optimized ramp goes down.

**Max ramp angle.** New limit under *More limits*, blank by default. Set it to the steepest helical ramp your tool maker allows (2–3° is common for aluminium end mills) and the panel tries every angle from the operation's own up to it, in 0.25° steps, and keeps the one that descends fastest inside your limits. Apply writes `rampAngle` along with the ramp feed. It never suggests a shallower angle than the operation has, and leaves the angle alone when Fusion has it greyed out.

**The smallest helix is checked too.** Fusion shrinks the helix from *Helical ramp diameter* down to *Minimum ramp diameter* when there isn't room, and on a small helix the cutting edge on the wall moves much faster than the programmed feed (2.6× for a 6 mm helix with a 9.5 mm tool). The ramp feed is now worked out at both diameters and the slower one wins, so a cramped ramp can't overload the edge.

**Max feed caps the ramp's programmed feed, not the edge's.** Max feed is what the axes can do, which is the tool-centre feed Fusion programs. The ramp used to cap the edge feed at Max feed, which on a small helix made the ramp feed two to three times slower than it needed to be.

**Rubbing ramps are flagged.** If the current ramp's chip at the wall is under your Min chip, its *Helix ramp feed* turns red and the verdict says so.

**Feed reached.** New limit under *More limits*, blank by default. Acceleration and jerk limits mean a machine rarely reaches the programmed feed on an adaptive path: every arc and direction change slows it, and the chip gets thinner there. Enter the share of the programmed feed your machine really reaches (for example 50 %) and the optimizer requires the min chip at that feed, so the cut doesn't rub where the machine slows down. The helical ramp is one smooth curve the machine holds at full feed, so it isn't affected.

## v0.6.0 — 2026-11-26

**Tool presets.** A new *Tool preset* section under Results saves the optimized cut as a preset on the operation's tool: spindle speed, cutting feed, ramp spindle speed and ramp feed, stepover and stepdown. New operations with that tool can start from it. The name fills in from material and pass (for example "djr · Aluminium (wrought) · Rough") until you type your own, and saving under an existing name updates that preset. *Use it on this operation* (on by default) assigns it. *Also add it to my tool library* adds the same preset to that tool in your local and cloud tool libraries. The operation card now shows which preset an operation uses.

**Parameter names verified against real Fusion data.** The `djr_dump_cam_params` output from a real document (Fusion 2706) is now in `docs/cam_params`, and a test runs on it. Several guesses were wrong:
- **Finish passes couldn't set stock to leave.** The parameters are `stockToLeave` (radial), `verticalStockToLeave` (axial) and `useStockToLeave`, not `radialStockToLeave`/`axialStockToLeave`. Wall and floor finish Apply now writes them.
- **Feeds written as expressions read 10× too high.** Fusion stores feeds in mm/min, not cm/min. This hit ramp and plunge feeds like `tool_feedPlunge`.
- **Feeds written as `900mmpm` read 10× too high.** That unit wasn't recognised. `inpm` is now recognised too, and so are numbers with a trailing point (`16000.`, `62.in/min`).
- **The ramp diameter wasn't found.** It's `helicalRampDiameter`. The ramp angle is stored in degrees, not radians. The helix ramp now uses the operation's real angle and diameter instead of assuming 2° and Ø<sub>tool</sub>.
- **Single-pass 2D contours** reported their switched-off "multiple stepovers" value as the stepover, and 0 as the stepdown. Fields Fusion has switched off are now ignored, so the panel asks for the engagement or takes it from the roughing.

## v0.5.2 — 2026-11-25

**Fixed: "Optimal Load … should not exceed 99% of the tool diameter."** With *Keep stepover* off, the optimizer could pick a stepover up to the full tool diameter. On an adaptive, Fusion refuses to generate when the optimal load plus the load deviation is over 99% of the diameter. The panel now reads the operation's load deviation and never suggests more than that allows: 0.99·D − deviation, or 0.99·D ÷ (1 + ratio) when the deviation is written as a fraction of the optimal load. If the deviation can't be read, it assumes 20% of the diameter. Apply also refuses to write an optimal load over the cap, so a stale panel can't cause it either.

If an operation already shows the error, use **Revert** (in the same Fusion session), or reselect it and Apply again.

**Max stepover.** New limit under More limits, 40% of the tool diameter by default. The optimizer used to search all the way to a full-width cut, and with generous force and slope limits it picked one, which isn't how anyone runs an adaptive. It doesn't apply to a stepover you keep, or to slots.

**Helix ramp feed.** Adaptives and pockets enter with a helical ramp at their own ramp feed and ramp spindle speed, which usually come from the tool library and are often far too slow. The panel now works out a ramp feed inside the same limits and Apply writes it, with the ramp spindle speed set to the cutting rpm. Each turn of the helix descends π·Ø<sub>helix</sub>·tan(angle), and the tool cuts full width, so the ramp is modelled as a slot that deep. The feed is the tool centre's, so it's scaled by Ø<sub>helix</sub> ÷ (Ø<sub>helix</sub> + Ø<sub>tool</sub>) because the outer wall moves faster, and it's never above the cutting feed. Results shows it as *Helix ramp feed*. If the operation doesn't give the ramp angle or diameter, 2° and a helix as wide as the tool are assumed, and the panel says so. Profile and zig-zag ramps are left alone.

**Apply greys out once it's done.** After a successful Apply the panel reads the operations back, and Apply stays disabled (grey, not faded blue) while Fusion already holds exactly what it would write. Change a limit, the pass or the selection and it lights up again. Revert stays available.

**Spindle defaults** now match a 1.5 kW, 24,000 rpm constant-torque spindle (Jianken JGD-80/1.5R24): 1.5 kW, 0.6 N·m, efficiency 0.8. The old 0.89 N·m was the torque of a 2.2 kW spindle. Saved working limits and profiles keep their own values, so check yours under More limits.

## v0.5.1 — 2026-11-25

**Fixed: panel half light, half dark (#6).** On some systems, after Apply the lower part of the panel (Results, the force graph, Revert) lost its dark background, leaving light text on Fusion's light gray. Every part of the panel now paints its own background, and the panel repaints itself after Apply, Revert, a selection change, and when it's shown, focused or resized.

**Fixed: version label.** The panel footer said v0.4.1. It now shows the add-in's version, and the release check fails if they disagree.

**Spindle power and torque in Results.** The panel already calculated cutting power and torque but never showed them. Results now has *Spindle power* (at the motor: net ÷ efficiency, kW) and *Spindle torque* (N·m) for both the current and optimized cut. With *Limit power* on, a current cut over your spindle power gets ⚠.

**Spindle torque limit.** New *Max spindle torque* field under More limits, defaulting to 0.89 N·m, the LemonTart spindle's rating. The optimizer never suggests a cut that needs more motor torque (cutting torque ÷ efficiency) than that, and a current cut over it gets ⚠. VFD spindles have constant torque up to their rated speed, so this is the real ceiling whenever a cut runs below max rpm. Shared model: optimizer.js 1.1.0.

## v0.5.0 — 2026-11-24

**Native Fusion look.** The panel now looks like a Fusion command dialog, in the dark blue theme: collapsible Operation, Limits, Results and Force sections, label-on-the-left rows, square fields with units inside, a plain current-vs-optimized table, and a primary Apply button. The cards, pills, badges and meters are gone (#3).

**Flute count (#1).** The flute count is read from the tool library's own record (`Tool.toJson()`), then from the tool's parameters, and shown as an editable field on the operation. The library is trusted: if it's wrong, fix the tool in Fusion's Tool Library (issue #1 turned out to be a tool entered as 1 flute). A missing flute count no longer silently becomes 2; Apply skips that op until you enter one.

**Force graph.** It has axes in newtons and degrees, a grid every 90°, current and optimized lines, and the force limit as a dashed line. The fill is gone. Current values over a limit are marked with ⚠ in the table.

**New icon.** Three force humps under a limit line, with a simplified 16 px version (#2).

## v0.4.1 — 2026-11-24

**Fixed.** After an update, Stop/Run in Fusion loaded the new panel but kept running the old Python code, so Apply answered "unknown action apply" and nothing changed. The add-in now clears its cached modules when it starts and stops, so Stop/Run picks up an update. If you're coming from v0.4.0 or earlier, restart Fusion once.

The panel now explains a mismatch like that instead of showing "unknown action".

## v0.4.0 — 2026-11-23

**Apply.** Select operations, mark each one Rough, Wall finish or Floor finish, and write the suggested feeds and speeds back to them in one go.

### New
- **Apply / Apply to N ops** writes spindle speed and cutting feed to the operation, then regenerates the toolpaths. Click once to arm it, then again within 4 s to confirm. It covers the current operation in *This operation* and every optimized row in *All selected*.
- **Pass type per operation:** Rough, Wall finish or Floor finish. It's on the card and in a new *Pass* column in the bulk table. The default comes from the operation: a contour is a wall finish; a name containing "floor", "wall", "rough" or "finish" decides it; everything else is rough.
- **Finishing rule.** Apply sets stock to leave on finish passes. A wall finish gets 0 radial and **0.05 mm axial**, so it stays off the floor. A floor finish gets **0.05 mm radial** and 0 axial, so it stays off the walls. The 0.05 mm is *Finish clearance* under More limits.
- **Finish passes keep their engagement** and only optimize rpm and feed, under a tighter **Finish deflection** limit (0.01 mm by default). A wall finish's stepover defaults to the radial stock that the selected roughing ops in the same setup leave. A floor finish's stepdown defaults to their axial stock. Type over either under *Current*.
- **Revert** puts back every value the last Apply changed, then regenerates.

### Safety
- Each write is read back. If Fusion refuses a value or it reads back differently, that operation is put back exactly as it was, and the panel says why. The other operations still apply.
- An operation is never half-applied. If the stock-to-leave parameters or a stepover/stepdown being written can't be found, nothing on that operation changes.
- Rough passes write stepover/stepdown only when the optimizer was allowed to change them (Keep unticked) or you typed a value under *Current*. Ramp, plunge and lead feeds aren't touched.
- rpm and feed are rounded **down**, so a written value is never over a limit.

### Changed
- Apply and Revert results show in the footer, so the panel doesn't start scrolling. Problems still show in the message box.

## v0.3.0 — 2026-11-23

Chip limits by material, tool deflection, and the force graph back in its familiar style. The full calculator is gone from the add-in.

### New
- **Chip thickness limits by material.** Max chip and Min chip fill in from a table per material (max chip as a fraction of tool diameter, e.g. 0.008 × D for aluminium; min chip as the rubbing threshold). The values show greyed as *auto*; type a value to override. See the README for the table and its sources.
- **Tool deflection** for the current and optimized cut, from the peak force and the tool's stickout, plus an optional **Max deflection** limit (More limits).
- **Stickout on the card,** read from the tool or assumed (1.25 × flute length) until you enter it.
- A hint when the optimizer runs the stepover down to its 2% floor with no max feed set.

### Changed
- **The force graph matches the calculator's style again:** the optimized cut as a filled curve, the current cut as a grey line, 0 N at the bottom, a grid line every 90°, the force limit dashed, and a taller plot. Nothing is filtered; it's the exact force curve sampled every 0.1°.
- **Removed the full calculator** from the add-in. The panel is the only page now, and only `optimizer.js` is copied from djr_cutcalculator.
- Bulk view: the *Limited by* column uses short names (force, slope, max chip, …).

## v0.2.0 — 2026-11-23

A compact panel made for Fusion, which follows what you select. The full calculator is one click away.

### New
- **Compact panel, no scrolling.** The operation card at the top names what you're optimizing: tool number, operation, strategy, tool Ø and flutes, helix, and setup. Below it are the key limits, a current-vs-optimized table with the removal-rate gain, and a small force curve.
- **Follows the CAM browser selection.** Click an operation and the panel updates and re-optimizes on its own. Clicking into the panel keeps what's shown.
- **Bulk: select several operations or a whole setup.** The *All selected* tab lists every operation with its removal rate now, the best inside your limits, the gain and what limits it. Operations the model doesn't cover say why. Bulk keeps each operation's stepover and stepdown by default. Click a row to open that operation.
- **Sensible defaults per operation type.** An adaptive keeps its stepdown, a contour or slot keeps its stepover, and a slot's stepover is always the tool diameter. Untick *Keep stepover* or *Keep stepdown* to free them.
- **Current stepover and stepdown are editable,** for when Fusion's values can't be read.
- **Helix per tool:** enter it once on the card. Tools without one use *Helix if unknown* (default 35°) and are marked "assumed".
- **Material per setup:** pick it and press *Confirm*. It's saved on every setup in the selection.
- Working limits are saved automatically, and named limit profiles live under *More limits*.
- A gain below ×1 shows in amber: the current cut is over your limits, so the safe cut is slower.
- The full calculator (with the stepover × depth map) has a link back to the compact panel.

## v0.1.1 — 2026-11-23

### Fixed
- On Windows the panel showed “This site can’t be reached” (`ERR_INVALID_URL`, `file:///C:/%5CUsers%5C…`). The page path is now passed to Fusion with forward slashes.

## v0.1.0 — 2026-11-20

First release: read-only. Select an operation, open the optimizer, and get the stepover, depth, feed and speed that give the highest removal rate inside your limits.

> Not yet tested in a real Fusion session, and the Fusion parameter names it reads are unverified. Treat it as a preview and check the numbers it reads against the operation.

### New
- **Optimize feeds & speeds** button in the Manufacture **Actions** panel. It opens the djr_cutcalculator in a docked panel and fills it from the selected operation's tool and cutting data.
- **Optimizer:** maximizes removal rate under limits on peak cutting force, force slope (N/°), feed rate, depth, chip thickness, cutting speed and spindle power. Stepover or depth can be locked.
- **Stepover × depth map** of removal rate, showing which limit fails where and the smooth depths just under each flute pitch. Click a cell to use it.
- **Limit profiles** are saved to your app-data folder, so they survive add-in upgrades.
- **Material per setup:** asked once and stored on the setup.
- Drilling, boring, threading, chamfering, engraving and 3D finishing operations are refused with a reason.
- **`djr_dump_cam_params`** script (separate zip): lists every operation and tool parameter, for verifying the names the add-in reads.
