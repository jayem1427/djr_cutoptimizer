# Cut optimizer for CamCraft

A small window that sits next to CamCraft. It shows the feed of each operation now, the feed the optimizer proposes, and which limit decides it. It saves the changes to a **copy** of your job.

![CamCraft and the panel, placed side by side](images/camcraft/side-by-side.png)

It takes CamCraft's theme and text size, and changes with them. Feeds and sizes use the job's own unit, mm or inch. The limits are always metric.

## Before you cut

- **Only one real job has been checked, in 6061.** 7075 uses the same numbers and hasn't been checked. Other materials keep the feeds they have.
- **No part has been cut from a job this panel saved.** Start with a feed override you can turn down.
- **Thread mill numbers have never been cut.** The panel doesn't write them.
- **The force is calculated, not measured.** It assumes a steady cut and equal teeth, so corners, runout and a worn tool peak higher.
- **The feeds are only as good as the limits you type.** They are not read from your machine.

## Set it up once

You need Windows and three free programs:

1. **CamCraft**, unzipped somewhere on your computer.
2. **Python 3** from [python.org](https://www.python.org/downloads/). Tick *Add python.exe to PATH* in its installer.
3. **Node.js** from [nodejs.org](https://nodejs.org/).

Download `cut_optimizer_for_camcraft` from the release page and unzip it. Keep its files together.
That zip isn't published yet. Until it is, press *Code*, then *Download ZIP* on this repository's main page, and unzip that instead.

## Use it

**1. Save your job in CamCraft.** The panel reads the saved file, not the open window.

**2. Double-click `Cut optimizer for CamCraft.bat`.** You can also drop a job on it. The first time, it may ask where CamCraft is: choose `camcraft-cli.exe` in the CamCraft folder. Then choose your job.

![The list of recent jobs](images/camcraft/1-choose.png)

**3. Read the list.** Ticked operations will change. Gray ones keep their feed, and the line below says why.

![Each operation with its feed now and proposed](images/camcraft/2-list.png)

**4. Click an operation** to see its spindle speed, its ramp, and the force over one revolution of the tool. This is the graph of the Fusion panel: each hump is a tooth, the thin line is the cut now, the filled one is the proposed cut, and the dashed line is the limit. *Tight* means the peak is at 90 % of the limit or more. *Cut* and *Ramp* switch between the two moves.

![One operation opened](images/camcraft/3-detail.png)

**5. Fill in the radial cut of a contour.** CamCraft doesn't store how much a contour takes off the wall, so the panel can't guess it. The contour is then treated as a **finishing** pass. Leave it empty for a roughing contour. A very thin pass, such as 0.02 mm, is refused: its chip is too thin to cut at any feed the limits allow.

![A radial cut of 0.1 mm typed in for a bore finish](images/camcraft/4-radial-cut.png)

**6. Check your limits** at the bottom of the list. If you use the Fusion add-in, these are the limits you saved there, and a change here lasts until you close the window. Otherwise you get starting values: set your own, and the panel remembers them.

![The limits](images/camcraft/5-limits.png)

**7. Press *Save a copy*.** `part.cc` becomes `part.djr.cc`. Your job is not changed, and an older copy is never replaced. Only the numbers on screen are saved: if the job was saved again in CamCraft, the panel asks you to press *Read again* first.

![The message after saving](images/camcraft/6-saved.png)

**8. Open the copy in CamCraft, press Generate, and read the program before you cut.**

## What it covers

| Operation | What changes |
|---|---|
| Face, 2D Adaptive, adaptive 2D and 3D Pocket | Feed, spindle speed, and the feed, spindle speed and angle (1.5 deg) of a helical ramp |
| Helical Bore | Feed, stepdown and spindle speed |
| 2D Contour | Feed and spindle speed, once you type its radial cut |
| Drills, chamfers, ring pockets, thread mills | Nothing |

Stepover and depth stay as you set them, except a bore's stepdown.

## If something looks wrong

- **An operation says no feed fits your limits.** The whole operation is kept, so its feed now breaks one of them. The line below it says what to change. For a finishing contour, take more off the wall.
- **A number you typed has a red border.** It isn't a number above 0. Nothing is saved until you correct it.
- **An operation says its ramp has no feed of its own.** Set a ramp feed in CamCraft, save, and press *Read again*.
- **The ramp spindle speed is missing.** CamCraft 0.34.0 as released can't store one. The ramp then runs at the cutting speed, which can weld chips in aluminum. The panel says so on the operation. A CamCraft that can store one shows a *Ramp spindle* line too.
- **The colors are Dark instead of your theme.** Your theme is newer than the panel, or its file can't be read.
- **The flute count is wrong.** The panel trusts the tool's name ("3FL") over the stored number.
