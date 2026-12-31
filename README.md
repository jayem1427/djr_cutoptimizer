# DJR Cut Optimizer

A Fusion add-in that picks **feeds, speeds, stepover and stepdown** for your CAM operations. It gives the **highest removal rate** that stays inside limits you set: peak cutting force, how sharply the force rises as each flute enters the cut, chip thickness, tool deflection and your machine's limits.

Click an operation in the Manufacture browser, and a compact panel shows the current cut next to the best one inside your limits. Shift-select several operations (or a whole setup), mark each as rough, wall finish or floor finish, and **Apply** writes the suggested feeds and speeds to all of them.

**No Fusion?** The same model runs in your browser as a standalone calculator: **[jayem1427.github.io/cutcalculator](https://jayem1427.github.io/cutcalculator/)**. Enter a tool and a cut, set your limits, and press Optimize.

> **Status: v0.10.0. Apply works in Fusion on a roughing operation** (checked on Windows). Finish passes, Revert and the other operation types are tested against a fake Fusion API only, and some CAM parameter names aren't verified on real operations yet. Apply reads every value back and puts an operation back if anything doesn't match, and **Revert** undoes the last Apply. Try it on a copy of a document first. See [Status](#status).

| One operation | All selected |
|---|---|
| ![The panel for one operation: operation, limits, current vs optimized, force curve](docs/images/panel-operation.png) | ![The bulk view: one row per operation with removal rate now, best, gain and limiting factor](docs/images/panel-bulk.png) |

<sub>Renderings of the panel at Fusion's panel size, with a sample setup (a 3/8" 3-flute tool in 6061, limits for a 1.5 kW spindle). They aren't Fusion screenshots.</sub>

## Install

1. Download **`djr_cutoptimizer-vX.Y.Z.zip`** from the [latest release](https://github.com/jayem1427/djr_cutoptimizer/releases/latest) (not the "Source code" zips) and unzip it. You get a folder named `djr_cutoptimizer`. Don't rename it.
2. Copy the folder into Fusion's add-ins folder:
   - **Windows:** `%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns\`
   - **Mac:** `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/`
3. Restart Fusion, or open **Utilities → Add-Ins → Scripts and Add-Ins** (Shift+S), select **djr_cutoptimizer**, click **Run**, and tick **Run on startup**.

To upgrade, replace the folder, then **Stop** and **Run** the add-in (or restart Fusion). Coming from v0.4.0 or earlier, restart Fusion once; older versions keep their code loaded through Stop/Run. Your limits live outside the folder and carry over.

## Use

1. In **Manufacture**, click **Optimize feeds & speeds** in the **Actions** panel. The panel opens on the right.
2. Click an operation in the CAM browser. The **Operation** section at the top names what you're optimizing: tool number, operation, strategy, tool Ø, flutes, helix, stickout and setup. **Results** opens with the removal-rate gain in large type (×2.10; amber when the result is slower than now), then the current cut next to the best one inside your limits: feeds, speeds, removal rate, spindle power and torque at the motor, peak force, slope, deflection and, on roughing with a helical ramp, the helix ramp feed and descent. Short bars beside peak force, force slope and deflection show how much of each limit the optimized cut uses. **Force over one revolution** graphs both cuts. It re-optimizes whenever you click another operation or change a limit.
3. Read the **verdict** under the table. Its headline names what limits the cut and the gain ("Limited by cutting force. 2.1× faster"). Below it, short lines come in up to three groups, and an empty group is left out:
   - **Act on this:** the current cut is over a limit, the ramp's chip is thin or rubbing, its helix leaves a post and buries the tool in a trench, it runs over the max ramp speed, a ramp deeper than the tool is wide, a ramp no helix fits (left as it is, with the reason), runout wider than the ramp's chip window, a flute count that disagrees with the tool description, a stepover or chip sitting on its roughing floor.
   - **Ramp:** the angle, helix diameter, depth per turn, chip, side force and how much faster or slower it descends. On a bore this group is called **Bore**: the helix, the hole, the depth per turn, the chip and the descent.
   - **Assumed:** a guessed helix, stickout, ramp angle or helix diameter, and a material not saved on the setup yet.

   **Bores** are detected from the operation, so there is no Rough / Wall finish / Floor finish choice: a bore is always optimized as a roughing pass. A bore whose *Finishing Passes* is off gets it switched on by Apply (*Bore finish pass*, 0.2 mm when blank; 0 leaves the bore as it is): the helix leaves that much on the wall and one full-depth circle cuts the hole to size, at the same feed and rpm. The card shows the hole Ø Fusion reports for the selected hole; type another to override it for that operation. See *Bore* under How it works.
4. **No result** means no cut fits your limits with what you keep fixed. The verdict says what to change: the stepdown that works when there is one ("A stepdown of 6.60 mm or less works"), which limit to raise, or which **Keep** box to untick.
5. **Bulk:** Shift- or Ctrl-click several operations, or click a whole setup, and open **All selected**. Each row shows the pass type, the removal rate now and the best, the gain, and what limits it. Operations the model doesn't cover say why, and one with no result says which stepdown works. Click a row to open it.
6. The first time for each setup, pick the stock **material** and click **Save to setup**. It's saved on the setup, and the footer confirms it.
7. Check the tool's **helix** and **stickout** under Operation. Fusion tools often lack them; values marked *assumed* are guesses (helix 45°, stickout 1.25 × flute length). Enter them once per tool. The **flute count** comes from the tool library, so make sure the tool is set up correctly there. A warning appears when the tool's description states another count.
8. Set each operation's **pass**: **Rough**, **Wall finish** or **Floor finish** (see below).
9. Click **Apply** (or **Apply to N ops** in bulk). With nothing to warn about, click again within 4 s to confirm. Otherwise a box above the footer lists what will be overwritten and stays until you press **Confirm** or **Cancel** (see *The confirm step*). Spindle speed and cutting feed are written and the toolpaths regenerate. A box then lists every parameter written, old value → new value.
10. Apply greys out until there's something new to write: change a limit, the pass or the selection. While it is grey, the footer says why ("Apply is off: Fusion already holds these values"). **Revert** puts the last Apply back. If the document or the operation changed since the panel read it, nothing is written and the panel says so.

Tools and geometry are still assigned by hand in Fusion; the add-in only sets feeds, speeds and finishing stock.

**What stays fixed:** an adaptive keeps its stepdown, and a contour or slot keeps its stepover. A slot's stepover is always the tool diameter. Bulk keeps both. Untick **Keep stepover** / **Keep stepdown** to let the optimizer change them; Apply then writes them too. The verdict says which were kept, and shows the free cut when it is at least 10% faster.

**Real depth** (adaptives and pockets): type the depth that is really cut when the stock is shallower than the stepdown. It is used for the maths; Fusion is not changed.

### Rough and finish passes

| Pass | Engagement | Deflection limit | Apply also sets |
|---|---|---|---|
| **Rough** | as above | Max tool deflection (1% of Ø when blank) | nothing else; stock to leave is unchanged |
| **Wall finish** | fixed: stepover = the radial stock the roughing leaves | Finish deflection (0.01 mm) | stock to leave **0 radial, 0.05 mm axial**: stays off the floor |
| **Floor finish** | fixed: stepdown = the axial stock the roughing leaves | Finish deflection (0.01 mm) | stock to leave **0.05 mm radial, 0 axial**: stays off the walls |

- **Defaults.** A contour starts as a wall finish. An operation named with "rough", "floor", "wall" or "finish" follows its name. Everything else starts as rough. The choice is remembered per operation.
- **Finish engagement.** The roughing stock comes from the *selected* rough operations in the same setup, so select the roughing along with the finishing. If none is selected, the operation's own stepover/stepdown is used; type the real engagement under *Current* if that's wrong.
- The 0.05 mm is **Finish clearance**, and 0.01 mm is **Finish deflection**, both under *More limits*.

### Tool presets

Under **Tool preset** (one operation at a time), **Save** stores the optimized cut as a preset on the operation's tool: spindle speed, cutting feed, ramp spindle speed and ramp feed, stepover and stepdown. The name fills in from the material and pass until you type your own. Saving under a name that already exists updates that preset.

- **Use it on this operation** (on by default) makes the operation use the new preset.
- **Also add it to my tool library** adds the same preset to that tool in your local and cloud tool libraries, matched by the tool's id, so every new operation with that tool can start from it. A tool that only exists in the document is left alone, and the panel says so.

The operation card shows which preset an operation uses.

### What Apply changes

- Spindle speed and cutting feed, rounded down to whole rpm and mm/min.
- For rough passes, stepover/stepdown when you let the optimizer change them or typed them under *Current*.
- For finish passes, the stock-to-leave checkbox and the radial and axial stock.
- On roughing passes with a helical ramp: the ramp feed, ramp spindle speed and ramp angle (see *Helix ramp* below).
- On a bore: spindle speed, cutting feed and, when the optimizer changes it and *Use Ramp Angle* is ticked in the bore, the ramp angle (`plungeAngle`). Never the stock to leave, the finishing passes or the hole.
- Not plunge, lead-in/out or other feeds.

Every value is read back after it's written. If Fusion refuses one, or it reads back differently, that operation goes back exactly as it was and the panel says why; the rest still apply. An operation is never half-changed.

A gain below ×1 is shown in amber. It usually means the current cut is over your limits, so the safe cut is slower; the verdict's *Act on this* group names the limits it is over.

### The confirm step

The first click on Apply arms it. When there is something you may have set on purpose, a box above the footer names it per operation and waits for **Confirm** or **Cancel**:

- **Stock to leave** on a finish pass that differs from the finishing rule, or is negative. The box shows the current and the new values and offers **Keep stock to leave**, which writes feeds and speeds only.
- **Linked parameters.** A parameter driven by a formula or another parameter is named ("Ramp feed is linked to tool_feedPlunge and will become a fixed number").
- **Flute count.** When the tool description and the tool library disagree, the box says which count the feeds are for.
- **Set the ramp helix just under the tool** (ticked). Offered when an entry ramp's helix is wider than 0.95 × (Ø − 2 × corner radius) or its minimum is under half the tool. Apply then also writes the helical ramp diameter and the minimum ramp diameter (0.5 × Ø), so the hole is as wide as one spiral makes it with no post left in the middle. Untick it to keep your helix; the ramp feed is then worked out for that one. It needs a centre-cutting end mill.

### After Apply, and Revert

The box lists each operation with every parameter written as old value → new value and the limit that binds. **Copy report** puts the same table on the clipboard as plain text; if the palette refuses the clipboard, the text is shown selected so you can copy it by hand.

**Revert** restores every value the last Apply changed and reads each one back. A value that Fusion refused, or that reads back differently, is named with what it holds now. Revert only works in the document the Apply was made in, and only until the add-in stops.

Successes ("Applied to 3 ops", "Saved limits", "Material saved") appear in the footer. The amber message box is for problems only.

## Limits

The **Limits** section starts with **Machine**, **Profile** and **Material**, then the two limits you set most, then the **Keep** boxes. Everything else is under **More limits**, grouped as Machine, Cut, Ramp and Finish. Hover a row for the same explanation as below.

### Machine presets

**Machine** fills in typical limits for a class of machine. It sets only the fields in the table below (and ticks *Limit spindle power*); material, chip, ramp and finish limits stay as they are. Change any of them afterwards and the machine shows as "(modified)"; *Save as…* keeps the result as your own profile. The choice is saved with your limits.

| Machine | Max rpm | Power kW | Torque N·m | Max feed mm/min | Accel mm/s² | Stiffness N/µm | Feed reached | Runout mm | Max force N | Force rise N/deg |
|---|---|---|---|---|---|---|---|---|---|---|
| Light hobby mill (benchtop, ~0.8 kW, ER11) | 24,000 | 0.8 | 0.3 | 2,500 | 400 | 1.5 | 50% | 0.01 | 30 | 2 |
| Belt-drive router (belts and V-wheels, trim router) | 24,000 | 0.7 | 0.25 | 5,000 | 800 | 0.2 | 60% | 0.02 | 15 | 1 |
| Milo (Millennium Machines v1.5, leadscrews, 1.5 kW) | 24,000 | 1.5 | 0.6 | 2,000 | 200 | 2 | 65% | 0.01 | 40 | 2.5 |
| PrintNC (steel-tube ballscrew router, 2.2 kW ER20) | 24,000 | 2.2 | 0.88 | 8,000 | 1,500 | 3 | 70% | 0.01 | 50 | 3 |
| Pro hobby mill (steel or epoxy-granite, rails, ER20) | 24,000 | 1.5 | 0.6 | 6,000 | 1,500 | 5 | 70% | 0.005 | 80 | 3 |
| Benchtop VMC (Tormach 770MX / 1100MX class, BT30) | 10,000 | 1.5 | 6 | 7,600 | 750 | 10 | 80% | 0.005 | 200 | 6 |
| Light VMC (Haas Mini Mill class) | 8,000 | 7.5 | 61 | 16,500 | 3,000 | 20 | 85% | 0.005 | 400 | 10 |
| Large VMC (Haas VF-2, DMG Mori CMX class, 40 taper) | 8,100 | 22 | 120 | 25,000 | 5,000 | 50 | 90% | 0.005 | 1,500 | 25 |

**Where the numbers come from.** Published: Milo's feed and acceleration (its default RepRapFirmware config) and kit spindle; Tormach's feed and acceleration; the Haas and DMG power, torque, rpm and feed; Haas's 0.005 mm spindle-taper runout limit. Measured by owners: belt-drive routers at 0.04 to 0.35 N/µm, and trim routers at 0.04 to 0.15 mm runout on stock collets (the preset's 0.02 mm assumes a precision collet and is still optimistic). Everything else is an estimate: no stiffness is published for Milo, PrintNC, benchtop mills or any VMC, the hobby torque figures are power divided by top speed, and PrintNC's feed and acceleration depend on the build. Choosing **Custom** again puts back the limits you had before picking a machine.

**These are starting points, not measurements.** Power, torque and feed follow typical specifications. Stiffness, max force and force rise are order-of-magnitude estimates, and builds of the same machine differ a lot. Replace them with your own figures:

- **Runout:** put an indicator on a tool shank in the collet, turn the spindle by hand, and type the total movement under *Tool runout (TIR)*.
- **Stiffness:** click **Measure…** under *Machine stiffness*. Put a tool shank in the collet and a dial indicator between the table and the shank, pull the shank sideways with a luggage scale, and enter the pull (kg) and the movement (mm). Stiffness = pull × 9.81 ÷ movement in µm, so 5 kg over 0.02 mm is 2.45 N/µm. Do X and Y and use the softer one. The figure includes the shank's own bend, so measure close to the collet. Machine flex adds to the tool's deflection in every deflection limit: at 3 N/µm a 30 N cut moves the machine 0.01 mm, the whole default finish budget.

| Limit | Default | What it means |
|---|---|---|
| Max force | 30 N | Peak tangential force over one revolution (not the average). |
| Force rise per degree (chatter) | 2.5 N/° | Steepest rise in force per degree of rotation, shown as *Force slope* in Results. It doesn't depend on rpm. Lower means gentler flute entry and less chatter. |
| Keep stepover / Keep stepdown | by operation type | Ticked, the optimizer leaves that value alone and Apply doesn't write it. See *What stays fixed*. |

**More limits: Machine**

| Limit | Default | What it means |
|---|---|---|
| Max spindle speed | 24,000 rpm | Top speed of your spindle. The optimizer runs as fast as this and the cutting-speed window allow. |
| Spindle power | 1.5 kW | Used when *Limit spindle power* is ticked. Compared at the motor: cutting power ÷ efficiency. Leave margin: about 1.3 kW for a 1.5 kW spindle. |
| Max spindle torque | 0.6 N·m | Motor torque the spindle can deliver (cutting torque ÷ efficiency). A VFD spindle has constant torque up to rated speed, so this is the real ceiling whenever a cut runs below max rpm. Blank turns it off. |
| Spindle efficiency | 0.8 | Share of the motor's power and torque that reaches the cut. |
| Limit spindle power | off | Ticked, the cut may not need more than *Spindle power* at the motor. |
| Max feed | none | **Set this** to what your machine can really do. With thin stepovers the model allows very high feeds, and the panel warns you when that happens. |
| Max acceleration | none | X/Y acceleration limit, in mm/s². A helical ramp of centre diameter D<sub>h</sub> is fed no faster than √(a·D<sub>h</sub>/2), and a helix too tight to keep *Min ramp chip* at that feed is skipped. Blank = no cap. |
| Machine stiffness | none | Stiffness of the machine at the tool, in N/µm. Deflection becomes tool deflection + force ÷ stiffness. Blank = the tool only. |
| Tool runout (TIR) | none | Runout of the tool in the collet, in mm. One tooth cuts that much more per tooth and one that much less, so the max chip must hold at f<sub>z</sub> + TIR and the min chip at f<sub>z</sub> − TIR. When 2 × TIR is wider than the gap between max chip and min ramp chip, the ramp keeps the thick tooth at the max chip and says the thin one falls under the min ramp chip. Blank = ignored. |
| Feed actually reached | none | Share of the programmed feed your machine really reaches on adaptive paths (acceleration and jerk slow every arc). The min chip must hold at that feed, so the cut doesn't rub where the machine slows down. Blank = full feed. |

**More limits: Cut**

| Limit | Default | What it means |
|---|---|---|
| Force calibration | 1 when blank | Measured load ÷ the panel's force, 0.3 to 5. Multiplies the material's cutting force everywhere: cuts, ramps, bores and graphs. |
| Max stepover | 40% of Ø | The largest stepover the optimizer may choose; it doesn't touch a stepover you keep, or slots. On adaptives it also stays under Fusion's own cap (optimal load + load deviation ≤ 99% of Ø). Without it, generous force limits let the optimizer pick near full-width cuts. |
| Max tool deflection | 1% of Ø when blank | Tool deflection at the peak force (see *How it works*). The blank default, 1% of the tool diameter (0.04 mm on a 4 mm tool, 0.06 mm on 6 mm), is a common roughing rule: at 4×D stickout it keeps the bending stress near 13% of carbide's rupture strength, far from fatigue. It mostly holds back small tools on long stickouts. Type a value to replace it. |
| Min / Max cutting speed | none | The cutting (surface) speed window at the tool's edge, in m/min. The max caps the rpm on large tools. |
| Min chip thickness | **auto** | Average chip h<sub>m</sub> below which the edge rubs. Blank uses the material table below; the value in use is shown in grey. |
| Max chip thickness | **auto** | Max chip thickness h<sub>ex</sub>. Blank uses the material table below × tool Ø; the value in use is shown in grey. |
| Helix angle if unknown | 45° | Used for a tool with no helix angle in Fusion and none typed on the card. It moves the force peak and the force rise, so enter the real angle per tool. |
| Min rough stepover | 5% of Ø when blank | Smallest stepover a roughing pass may be given. When force binds, the optimizer takes depth off instead of going thinner. Not applied to a stepover you keep. 0 = off. |
| Min rough chip | 40% of max chip when blank | Thinnest chip (h<sub>ex</sub>) a roughing pass may take. When force binds, the optimizer takes depth off instead. 0 = off. |

**More limits: Ramp**

| Limit | Default | What it means |
|---|---|---|
| Max ramp angle | 1.5° when blank | Steepest helix angle you allow, on entry ramps and bores. Every helix gets 1.5°, or this when it is lower. An angle Fusion won't let the panel write stays as it is. |
| Min ramp chip | 65% of the max chip when blank | Thinnest chip (feed per tooth) the side teeth may take on a helix. Thinner chips rub, heat aluminium and weld it to the flutes. |
| Bore finish pass | 0.2 mm when blank; 0 = leave the bore's finishing pass as it is | Stock the roughing helix of a bore leaves on the wall for Fusion's finishing pass, a full-depth circle. Without it the helix sets the hole size and whatever the tool was pushed off stays on the wall. A bore that already has a finishing pass keeps its own stepover. |
| Max ramp speed | the material's when blank: 244 m/min for aluminium, none otherwise; 0 = no cap | Fastest cutting speed on a helix. It sets the ramp spindle speed of an entry ramp and the spindle speed of a bore. |

*Ramp at cutting speed* (off): entry ramps and bores run at the cutting speed instead of *Max ramp speed* when every other helix rule still passes there. It saves the spindle speed changes. Welded ramps on the test machine happened at 24,000 rpm, so watch the chips.

**More limits: Finish**

| Limit | Default | What it means |
|---|---|---|
| Finish deflection | 0.01 mm | Deflection limit for wall and floor finish passes (the tighter of this and Max tool deflection wins). |
| Finish clearance | 0.05 mm | Stock a wall finish leaves on the floor, and a floor finish leaves on the walls. |

Your working limits are saved automatically. Save named sets (per machine, material or tool) with **Profile → Save as** at the top of Limits.

### Chip thickness by material

Used when **Max chip thickness** / **Min chip thickness** are blank. For solid carbide end mills, max chip is a fraction of tool diameter. These are typical starting values from vendor chip-load charts, not a standard; check your tool maker's chart. For aluminium, 0.008 × D matches the common chart: 0.001" per tooth at 1/8" up to 0.004" at 1/2" ([Penn feeds and speeds guide](https://medesign.seas.upenn.edu/index.php/Guides/FeedsAndSpeeds)). Harder materials scale down in line with charts such as [Harvey Tool's](https://harveytool.com/resources/general-machining-guidelines) and [Amana's](https://www.amanatool.com/pub/media/productattachments/AlTiN-Mini-End-Mills-Speed-Chart-v4.pdf). Min chip is the typical rubbing threshold. It's higher for stainless and superalloys, which work-harden when the edge rubs.

| Material | k<sub>c1</sub> (N/mm²) | m<sub>c</sub> | Max chip | 1/4" tool | Min chip |
|---|---|---|---|---|---|
| Aluminium (wrought) | 480 | 0.25 | 0.008 × D | 0.051 mm | 0.005 mm |
| Aluminium (cast) | 345 | 0.25 | 0.007 × D | 0.044 mm | 0.005 mm |
| Brass / bronze | 550 | 0.25 | 0.006 × D | 0.038 mm | 0.005 mm |
| Copper | 900 | 0.25 | 0.005 × D | 0.032 mm | 0.008 mm |
| Grey cast iron | 1020 | 0.25 | 0.006 × D | 0.038 mm | 0.010 mm |
| Nodular cast iron | 1350 | 0.25 | 0.005 × D | 0.032 mm | 0.010 mm |
| Structural steel | 1780 | 0.21 | 0.005 × D | 0.032 mm | 0.010 mm |
| Carbon steel | 2000 | 0.21 | 0.005 × D | 0.032 mm | 0.010 mm |
| Alloy steel | 2260 | 0.20 | 0.004 × D | 0.025 mm | 0.010 mm |
| Tool steel (hardened) | 2900 | 0.20 | 0.0025 × D | 0.016 mm | 0.010 mm |
| Stainless (austenitic) | 2000 | 0.21 | 0.004 × D | 0.025 mm | 0.015 mm |
| Stainless (martensitic) | 2400 | 0.21 | 0.004 × D | 0.025 mm | 0.012 mm |
| Titanium alloy | 1500 | 0.25 | 0.003 × D | 0.019 mm | 0.012 mm |
| Nickel superalloy | 2650 | 0.25 | 0.003 × D | 0.019 mm | 0.015 mm |
| Plastic | 180 | 0.22 | 0.010 × D | 0.064 mm | 0.020 mm |

Wrought aluminium k<sub>c1</sub> 480 comes from loads measured on the LemonTart in 6061: clearing cuts took about 1.3 to 1.75 times the force that Sandvik's 295 predicts, and 480 is 1.63 times. Helical ramps measured higher still and wall finishing about 0.9 times, so it is a shop value and not an exact fit. The web calculator uses the same value. The other values are uncalibrated reference values (cast aluminium is scaled from the 295).

## How it works

The model is Sandvik Coromant's specific-cutting-force model, shared with [djr_cutcalculator](https://jayem1427.github.io/cutcalculator/) ([source](https://github.com/jayem1427/cutcalculator)) through `web/optimizer.js`.

| Quantity | Formula |
|---|---|
| Average chip | h<sub>m</sub> = f<sub>z</sub>·sin κ<sub>r</sub>·(2a<sub>e</sub>/D) / φ, φ = arccos(1 − 2a<sub>e</sub>/D) |
| Max chip | h<sub>ex</sub> = f<sub>z</sub>·sin φ for a<sub>e</sub> < D/2, else f<sub>z</sub> |
| Specific force | k<sub>c</sub> = k<sub>c1</sub>·h<sub>m</sub><sup>−m<sub>c</sub></sup> |
| Force curve | exact integral of k<sub>c</sub>·f<sub>z</sub>·sin θ along each helical flute, sampled every 0.1° |
| Spindle power | P = a<sub>e</sub>·a<sub>p</sub>·v<sub>f</sub>·k<sub>c</sub> / (60·10⁶·η) kW, η = spindle efficiency |
| Spindle torque | M = P·30·10³ / (π·n) N·m (at the motor) |
| Deflection | δ = F<sub>peak</sub>·L³ / (3·E·I), I = π(0.8·D)⁴/64, E = 600 GPa (carbide), L = stickout |

**The force graph** is the tangential force on the tool through one revolution, 0–360° left to right, 0 N at the bottom, a grid line every 90°. The blue line is the optimized cut, the grey line the current cut, and the amber dashed line your force limit. Nothing is filtered or smoothed. It is the exact integral rather than the older sliced approximation, which added sawtooth spikes. Light, deep cuts at a smooth depth look nearly flat; that's real, not smoothing.

**Deflection** uses the peak force, not the mean force the calculator used, so it's the worst case through the revolution. A deflection limit becomes the force it allows at the tool's stickout.

**The optimizer:**

1. runs the spindle as fast as the rpm and cutting-speed limits allow;
2. for each stepover × stepdown on a grid, computes one force curve and solves for the largest feed per tooth every limit allows (force, slope, power and torque all scale exactly with f<sub>z</sub><sup>1−m<sub>c</sub></sup>);
3. refines around the best point and re-checks it on a 0.05° force curve;
4. snaps the depth just under a whole multiple of the flute pitch πD/(z·tan β) when that's within 1% of the best. Force is nearly constant there, but only *just under*: go even 0.02 mm deeper and the full slope comes back.

**Helix ramp.** Adaptives and pockets enter with a helical ramp at their own feed, often a slow tool-library default. Each turn of the helix (diameter Ø<sub>h</sub>, angle α) descends p = π·Ø<sub>h</sub>·tan α, and the tool cuts full width, so the ramp is optimized as a slot of depth p under the same limits at the cutting rpm. The chip is set by the tool centre's feed per tooth, whatever the helix diameter (between two teeth the whole tool moves by the centre feed), so the slot's feed is the ramp feed Fusion programs. Fusion shrinks the helix down to *Minimum ramp diameter* when there isn't room, so the feed is worked out at both diameters and the slower one wins (the wider helix cuts a deeper lap). The helix gets 1.5° (or *Max ramp angle* when lower) and the slowest feed that keeps *Min ramp chip*: the lightest cut, not the fastest; one lap may not cut deeper than half the tool diameter. The feed can come out above the cutting feed when the minimum chip needs it. A current ramp whose chip is under that is flagged as a weld risk. If the angle or diameter can't be read, 2° and Ø<sub>h</sub> = D are assumed and the panel says so.

**Helix model (v0.11).** A helix is the one move where the end teeth cut metal: they remove (tool area ÷ swept area) of it, (Ø ÷ hole Ø)² when no post is left (26% on the default helix, 40% in a Ø10 bore with a 1/4" tool). Each end tooth takes a chip of f<sub>z</sub>·sin α. At 1.5° that is under 1 µm with a 1/4" tool, thinner than the edge is sharp, so the end face rubs. The panel shows the number and does not limit its thickness (v0.11 to v0.13 held entry ramps to 4 µm, which forced about 5° and several times the side force). 

**End teeth (v0.18).** Power and torque of a helix are the slot's times (V / V<sub>slot</sub>) · (1 − s + s · (sin α · π/2)<sup>−mc</sup>), where s is the end teeth's share of the metal and the last term is what their thinner chip costs. That is 1.32 on the default ramp helix and 1.61 in a Ø10 bore with a 1/4" tool. They add no side force, because it cancels round a turn. Push along the spindle is 0.65 · z · R · h · k<sub>c</sub>(h); the 0.65 is fitted to three logged helixes and is a rough figure.

Three rules on top of the slot model:

| Rule | Value | From |
|---|---|---|
| Speed | at most *Max ramp speed* (244 m/min in aluminium) | The same charts list ramps and slots at 800 SFM, 80% of their side-milling speed; Helical says 70% of max rpm for a slot one diameter deep. |
| Load | 75% of the force, torque and power limits | Kept for recut chips: logged helixes used 1.1 to 1.5 times the power modelled here. |
| Helix (entry ramps) | 0.95 × (Ø − 2 × corner radius), minimum 0.5 × Ø | IMCO: entry hole = 2 × tool − 2 × corner radius; Sandvik: 2 × Ø is the widest hole one spiral makes without a core; it is Fusion's own default. A wider helix leaves a post and the tool cuts a ring slot its own width. When the load limits can't carry that helix, 0.8, 0.65 and 0.5 × Ø are tried. |

1.5° is a machinist's rule (1 to 1.5°), shallower than the 3 to 5° IMCO gives for its aluminium end mills. A ramp no helix fits is left as it is and the verdict says which limit to raise. A ramp deeper than the tool is wide is flagged (tool makers list full-width cuts at up to one diameter deep): use Multiple Depths. The rules assume a sharp, centre-cutting tool with air or mist reaching the cut; none of the sources gives a dry recipe, and the two welded ramps this model was built on are its only shop data (`tests/web_ramp.test.js`).

**Bore.** Fusion cuts a bore as one helix down to the bottom of the hole, at the cutting feed and spindle speed (the ramp feed and ramp spindle speed are not used; the finishing pass also runs at the cutting feed). Each turn drops (rough bored Ø) × tan(the bore's angle), so the angle of the tool-centre helix is not the number typed in Fusion: the model works on the real helix angle and the panel shows and writes Fusion's. The tool centre runs on a helix of Ø<sub>h</sub> = hole Ø − D (less twice the radial stock to leave and twice the finishing pass's stepover, when those are on) at the bore's ramp angle, and the tool cuts full width, so a bore is modelled like the helix ramp above: a slot as deep as one turn drops, inside the same limits, with *Min ramp chip*, *Max ramp angle*, runout, acceleration and the half-D lap cap. Like an entry ramp a bore gets the lightest cut, not the fastest: a 1.5° helix (less when *Max ramp angle* is lower) and the slowest feed that keeps the *Min ramp chip*. A helix wider than the tool is refused because it leaves a post. The spindle runs at *Max ramp speed*, and when *Max acceleration* caps the feed round a small helix the spindle slows to keep the chip above the minimum. The removal rate is the descent (feed × tan α) times the hole's area, or the area of the ring once the hole is wider than 2 D. A helix narrower than the tool (a hole under 2 D) is flagged for centre cutting. When *Use Ramp Angle* is off, the bore runs on Fusion's *Pitch* (`threadPitch`), which is read as the angle it makes on this helix and never written. With *Multiple Passes* on, Fusion cuts several helixes, each a stepover wider; the result is the first, full-width one and the panel says so. All of this was measured in Fusion 2707 by posting test bores with every feed set differently. The hole Ø is Fusion's *Hole Top Diameter* for the selected hole; with several holes of different sizes in one bore, type the one to optimize for.

## Known limitations

- Ramp power reads about 1.1 to 1.5 times low against spindle current on the logged helixes. The amps to watts step is itself uncertain by about 25%.
- **Planning values only.** Check every new cut conservatively.
- Adaptive toolpaths go above the nominal engagement in corners. The optimizer uses the nominal optimal load, so leave margin on the force limit.
- Forces are tangential only. The resultant force is typically 1.1–1.3× higher.
- Very thin stepovers allow very high feeds. Set **Max feed** to your machine's real limit.
- Drilling, circular milling, threading, chamfering, engraving and 3D finishing are refused, because the side-milling model doesn't cover them. So is a contour cut with a chamfer mill, drill or other tool that isn't an end mill.
- A bore's finishing passes aren't optimized separately: they run at the roughing feed and rpm. The depth of the hole isn't read, so the chip-evacuation warning doesn't fire on bores.

## Status

| | |
|---|---|
| Checked in Fusion (Windows) | The toolbar button and the panel load (v0.3), and the v0.5 panel shows a tool's flute count from the tool library. Reading a real 3D Adaptive roughing operation, and Apply on it in v0.4.1: spindle speed, feed and stepover were written, read back and the toolpath regenerated. |
| Parameter names | **Verified** against a dump of 28 real operations (Fusion 2706): adaptive, 2D adaptive, contour, pocket, face, bore, chamfer. See [docs/cam_params](docs/cam_params/README.md) for every name and unit the add-in uses. No slot operation has been dumped yet. |
| Verified by tests | The model and optimizer against the Sandvik and HSM reference cuts and the helical-ramp helpers (Node tests). Python tests, including payloads built from the real dump, against a fake Fusion API: reading operations (bores included), expanding setups, skipping unsupported operations, storing the material, limit profiles, and no crash with no document, no CAM data or nothing selected. For Apply, they also cover the write plan for each pass type, read-back checks, rollback when Fusion refuses a value or a parameter is locked, partial bulk applies, and Revert. The panel itself is driven by a fake Fusion bridge in headless Chrome (`tests/panel_apply_check.py`, 58 checks, run by hand): the confirm box, the payload sent to Fusion, the written report and Copy report, Revert, bulk, the flute warning, single-depth operations and bores (no pass picker, the angle written only with Use Ramp Angle on, a typed hole Ø). |
| Not run in Fusion yet | Bores (v0.9): reading one and Apply writing its rpm, feed and `plungeAngle`, checked only against the fake API. The parameter names match all 7 bores in the Fusion 2706 dump. Writing (as opposed to reading) the finish stock, ramp feed and ramp rpm; tool presets (the API calls are from Autodesk's reference: `Tool.presets.add`, `DocumentToolLibrary.update`, `Operation.toolPreset`, `ToolLibraries.updateToolLibrary`); Revert and its read-back; bulk Apply; the confirm box's options (Keep stock to leave, setting the ramp helix); the v0.5.1 panel background fix (#6). Every write is read back, and an operation that doesn't match is put back as it was. |

**After a Fusion update, or for a strategy not dumped yet:** run the `djr_dump_cam_params` script from the release (Scripts tab → **+** → the unzipped folder → **Run**) and add its output to `docs/cam_params/`.

## Roadmap

- **Next.** Calibrate the model against spindle-current logs; scale plunge and lead-in feeds; show cycle time before and after.
- **Later.** Assign tools and geometry automatically, and a hook into [djr_batchpost](https://github.com/jayem1427/djr_batchpost) to optimize and then post.

## Development

`web/panel.html` is the panel and lives here. `web/optimizer.js` is shared with [jayem1427/cutcalculator](https://github.com/jayem1427/cutcalculator), and the two copies are the same file (`VERSION` 1.3.0). Change the model in one repo and copy it to the other; `tools/sync_web.py --check` and the `WebCopy::test_in_sync_with_calculator` test fail when they differ.

```bash
python tools/sync_web.py            # copy optimizer.js from ../cutcalculator
python -m pytest                    # add-in tests (stdlib unittest; pytest optional)
node --test tests/web_optimizer.test.js tests/web_ramp.test.js
python tests/panel_apply_check.py   # the panel in headless Chrome (needs Playwright); also
                                    # panel_safety_check, panel_kept_check and panel_fuzz_check
python tools/build_release.py       # dist/djr_cutoptimizer-vX.Y.Z.zip
```

To release, bump `"version"` in `djr_cutoptimizer.manifest`, `PLUGIN_VERSION` in `config.py` and `const VERSION` in `web/panel.html`, then add a `## vX.Y.Z — date` section to `CHANGELOG.md`. Push to `main` and push a tag `vX.Y.Z`. The Release workflow runs the tests, builds both zips and publishes the release.

The images in `docs/images/` are renderings of `web/panel.html` in headless Chrome, at 460 × 820 in dark mode, with a fake Fusion bridge feeding sample operations. They predate the current Results layout (large gain, limit bars, grouped verdict) and the grouped *More limits*.

## Credits and license

MIT. See [LICENSE](LICENSE). The model derives from [joevenzon/cutcalculator](https://github.com/joevenzon/cutcalculator) (MIT) via djr_cutcalculator. The add-in's structure follows [djr_batchpost](https://github.com/jayem1427/djr_batchpost).
