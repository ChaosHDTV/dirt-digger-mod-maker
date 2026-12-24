# Dirt Digger Mod Maker

Build trucks, tractors, trailers, semis, excavators, loaders, buckets, paints and building blocks for Dirt Digger inside Blender. No code, no text files.

## Install

1. In Blender: Edit, Preferences, Get Extensions. Click the small arrow at the top right and choose **Install from Disk**.
2. Pick **dirt_digger_mod_maker-1.16.0.zip**. Don't unpack it.
3. In the 3D view press <kbd>N</kbd>, click the tab **Dirt Digger** and start a vehicle. From then on the menu is right in the view.

## The quick way: start with a ready vehicle

Press **Start with a ready vehicle**, choose a type, colours, axles and bed size. It can be driven and exported at once. Change anything you like: it is ordinary Blender geometry.

Also on the list: a tracked excavator, a tracked dumper whose cab and bed turn all the way round, a compact track loader, a digging bucket, a semi tractor, and a flatbed or tipping semi trailer. They are ready for the game too (tracked machines and tools can't be test driven here). The semi trailers fit the semi tractor, and each bucket fits one of the two tracked machines: choose which with **For**.

![A ready tipper truck with its hinges, cylinder and wheels marked](1_start.jpg)

Orange is a hinge and how far it turns. Blue is a hydraulic cylinder. Green cylinders are driven wheels, grey ones just roll. Yellow is the middle of the weight.

The big buttons at the bottom of the view are the steps, the same as at the top of the panel. Every step shows only the markings it needs, step 1 shows all. **Show / hide names and lines** opens a row of switches for each kind, and every step remembers your choice. **As usual** undoes it.

## The menu

![The menu at the left of the view, with the wheels step open](11_menu.jpg)

| | |
|---|---|
| **The first tab** | has the name of the step you are in and holds its settings |
| **Selected** | only what belongs to the part you clicked |
| **Add** | new wheels, beds, hinges, cylinders, lights and other equipment |
| **Settings** | menu width, text size, left or right, what is shown on the model |

**Make the menu wider**: click the double arrow at the top of the menu. Each click goes one size up, then back to normal. Or pull the small grip at the menu's edge to any width.

The menu on the side changes your vehicle. The sliders at the bottom only try things out: steer, push the springs, tip the bed. **Put everything back** ends that.

Lines with a small triangle open and shut. Of the axles and the equipment only the one you picked is open. Pull a number sideways to change it, or click it to type. Scroll with the mouse wheel. The small arrows at the top fold the menu away. You can click every label on the model, too: it selects that part and opens its settings.

You prefer Blender's own sidebar? Turn off **Menu in the view** in Settings, under More.

## Build from scratch

Press **Build from scratch**. You get a frame. Then open **Add**.

![A bare frame, with everything you can add in the menu on the left](13_build.jpg)

- **Ready pieces**: wheels with an axle, tipping bed, fixed bed, flat deck, cab, box and tube. Type the sizes while you add them. It is all ordinary geometry you can change.
- **Rig my wheel**: model one wheel, select it, press the button. It is turned the right way, put on the ground and copied to the other side, and to more axles if you want.
- **Cylinder, click both ends**: click one spot on the frame and one on the moving part. The tube, the rod and the brackets are modelled for you. **Same, a pair** makes one on each side.
- **Click where it turns** puts the hinge there. **Model the hinge for me** adds the brackets and the pin.
- Brackets and hinges follow when you move something. To shape one by hand, press **Let me change the model myself**. From then on it stays as you leave it.
- **Dump area**: let it fit itself to the bed, or click the floor, the top edge, the rear edge and the front wall on the model.

### Seat, way out, tow ball, lights and the other places

Step 6 lists what your vehicle has. Buttons with a + add what is missing. Click one to open it. **Put a ready model here** adds a simple model: a seat, a tow ball, a lamp. **Use the model I selected** takes the piece you modelled and selected. After that the place moves with your model. A linked lamp is copied to the other side, unless it is one bar across the whole width. **Let go of its model** unties it again. The figure at the way out and the eyes are only there to help you, they don't go into the game.

### See the lights

To see how the lights will look, open **Lights** in step 6 (or in the playtest step) and press **Show the lights**. The lenses of the lamps glow (use the Material Preview view) and soft beams come out of the lamp places, with a small glow at each lamp. Pick under **Which** to look at only the headlights, tail lights, reversing lights, work lights or beacons, and tick **Show the beams** off to keep only the glow. **Beam reach** makes the beams longer or shorter, and **Night view** dims the 3D view so the lights stand out (it is put back when you switch it off or save). A lens glows red for a tail light, orange for a beacon and warm white for the others; a beacon is drawn like a headlight, only orange, because that is what the game does for now; a lens that is part of a big mesh with one material glows all over. The picture is only for looking: the beams are an approximation, not the game's values, and nothing of it goes into the mod.

![Headlights, tail lights and beacons shown on a semi tractor](42_lights.jpg)

## An example: dump truck and trailer

A quick example, built from an empty Blender file by clicking only: a three-axle truck with a tipping bed and its own pair of cylinders, and a two-axle tipping trailer. The first cylinder spot could not work and turned red; dragging the lower ends back made it fit. Both were driven fully loaded in the playtest, tipped and exported. Some parts are rough, because it was made fast to show the steps.

![The truck's own cylinders, tipping the bed and the tailgate with the slider](33_example_hydraulics.jpg)

![Truck and trailer fully loaded, driving at 24 km/h in the playtest](34_example_playtest.jpg)

## Your own model

1. The front must point along the red X axis. Sizes are in metres.
2. Press **Use my own model**.
3. Click the main body, then **Frame**.
4. Select all wheels with Shift, then **Wheel**. Join twin tyres into one object first.
5. Select the dump body, then **Tipping bed**, or **Fixed bed** if it should stand still. The flap is the **Tailgate**.
6. Follow the box at the top. It says what is missing and has a button that repairs it.

<img src="panel_top.png" alt="The box at the top of the panel" width="277">

![A vehicle made of plain blocks. The box at the top says what is still missing](2_own_model.jpg)

## Take pieces off, keep them, change the size

### Click a piece, make it a part

Step 2, **Click pieces on the model**. Whatever the mouse is on lights up: a mudguard, a tank, a lamp guard. Click it, click more if you like, then press <kbd>Enter</kbd> or **Cut out**. Small things that sit on a piece, like bolts, come along. <kbd>+</kbd> also takes what touches it, <kbd>-</kbd> goes back one step, <kbd>Esc</kbd> stops.

The pieces are an object of their own now. Move it, make it a moving part with a hinge, hang it on an axle, or use **Delete it** and **Put it back**. A model that is one single skin, like a scan, has no pieces to click.

![The front wheel of a truck lights up under the mouse](29_cut.jpg)

### Your parts shelf

Select what you want to keep: an axle, a single wheel, the frame, a bed, a cab, lamps, a tow point or winch, or a piece of your own like a toolbox. Open **My parts shelf** in the Add tab and press **Keep the selected part**. Give it a name and, if you like, your own group. Hinges, cylinders, lamps and collision are kept with it, and it gets a small picture. Open another vehicle and click its name there to put it on. A bed takes the place of the bed, a cab of the cab, a frame gives your frame a new look, a wheel gives the selected axle (or all wheels) a new look in their own size, and your own pieces go on the selected part. Rename, Move and Search keep a big collection tidy. Check afterwards that it fits and drive it in the playtest. The parts are files in Documents, Dirt Digger Mod Maker, Parts.

![The parts shelf: a toolbox of your own in the group My extras, with its picture, put on a trailer](30_shelf.jpg)

### Longer or shorter

In step 2 open **Longer or shorter**, choose the whole vehicle or only the bed, and type a length or use the buttons. Axles, hinges, cylinders, the dump area, collision and tie-down rings move along. Tanks, boxes, wheels and the cab keep their size.

Shorter only goes as far as there is free room. If it stops early, a tank or box is in the way: cut it out, delete it or move it, then try again. Vehicles that bend in the middle can't be changed this way.

![A truck made one metre longer](31_long.jpg)

### Make it lighter

The game takes 300,000 triangles. In step 11 open **Make it lighter**, choose how much to keep and press the button. Pieces nobody can see go first, then small and round things get simpler. No surface moves more than 8 mm, so it may keep more than you asked for. A big truck takes about half a minute. **Before** and **After** show the difference, **Put the old model back** undoes it.

![The menu with Before and After, and the truck](32_light.jpg)

## Hydraulics and moving parts

A bed, tailgate or moving part gets its hinge by itself. Select the hinge and move it with <kbd>G</kbd>, or change the angles in step 3.

A cylinder has two round ends. Move them where you want them, the tube and rod follow. The panel shows how much it pushes and how much it must push. With **Work out the size** on, it is always strong enough for a heaped load.

In step 3 you can **move it right on the model**: pull the big slider of the bed at the bottom of the view, and the cylinder, the tailgate and the numbers follow. Step 4 does the same for the steering and the springs, to see if a wheel touches anything. This is only to look at. Everything goes back by itself before it is checked, saved or exported.

<img src="panel_hinges.png" alt="Step 3 with a cylinder" width="277">

![The bed moved with the slider](3_movement.jpg)

### Fixed or tipping bed

A fixed bed has no hinge and no cylinder. It is part of the frame and still holds dirt. Switch with **Fixed** and **Tips** in step 3, or after a click on the bed. **Tips** adds the hinge and a cylinder for you, **Fixed** takes them away and keeps the tailgate shut.

![A flatbed truck with tie-down rings along both sides](28_fixed.jpg)

A fixed bed and a flat deck bring their **tie-down rings** along, in rows on both sides. Choose how many when you add them, 0 means none. For a bed of your own press **Add tie-down rings**.

### Tipping keys and the tailgate

The bed's **Tipping keys** choose how a trailer's bed is worked: **Move while held** (the default) moves it while the key is held and stops where you let go, like the yellow dump truck's hoist. **One press runs it** runs it to the end on one press, and a second press stops it (trailers only: a truck always works its bed on the lever). The tailgate's **Unlocked, it** says whether it **hangs free** and swings open from the first degree as the bed tips, or **stays shut until the tail opens**, that is until the bed has tipped past its opening angle. **Comes locked** makes it start locked, so the load stays in until the player unlocks it.

### Parts block each other

If a hook holds the tailgate, the tailgate stays shut until the hook has turned away. The spot that blocks is marked red. The slider, the playtest and the check at the top all use this, so you notice before you are in the game. Two parts that share a hinge may overlap, like in the game. The switch **Parts block each other** in step 3, under Options, turns it off.

![The tailgate can't open, the hook is marked red](12_blocked.jpg)

### Groups: two ramps as one

Left and right ramps, gates, legs and pairs of cylinders are grouped by themselves when they are mirror images. A group has one slider, one set of angles, motor and lever, and cylinders share size and mount. Tick **Own** on a member to leave that one alone, or press **Ungroup**. To group by hand, select two parts with Shift and press **Group the selected**: the last one clicked gives its values. **Make the other side** builds the partner of a single ramp or gate, with its hinge, cylinders and blocks. In the game everything on the same lever moves together.

![Two loading ramps as one group, with one slider](38_groups.jpg)

### Levers and keys

A cylinder, a hinge with a motor or a ramp is worked by a lever, and the lever's name puts it on its keys. Step 7, **Keys and functions**, shows every lever with the keys that will really work.

### Cylinders that fit themselves

Click a cylinder's name. Its two ends then say **drag me**: pull them where you want them. Tube, rod and brackets go along at once, the length and the stroke are worked out again, and the twin on the other side moves too. This also works while the bed is up.

![The lower end of the hoist was pulled forward, the cylinder fits itself](16_cylinder.jpg)

In step 3 the tube of every cylinder is tinted blue and its rod orange. The tint shows only where you can really see the part. To see it through other parts too, open **Show / hide names and lines** at the bottom and click **Colour through other parts**.

- **Cylinder fits itself when I move its ends** (step 3, under Options) switches this off. Then only the points move. **Fit the model to the points now** does it once.
- **Lower end** and **Rod end**, under **Look and brackets**: choose how each end is held, with a turning pin, a ball joint, or fixed. In the game a cylinder nearly always swings, so use **fixed** only when the other end moves in a straight line. The check warns you if it doesn't fit.
- Sizes: the tube, the rod, and bracket and pin for each end.
- If the cylinder slides out further than one tube and one rod can reach, it becomes a telescope by itself: the rod gets stages, and the tube runs on below its pin. **Stages** sets how many. The game moves one tube and one rod, so all stages come out together.
- An end stops where the cylinder couldn't work any more, and a red text says why. Switch **Only places where it can work** off to put it anywhere. What can't work is then drawn red and is an error in the check, with a button that moves it to the nearest good place.
- Opened a finished mod? Its own tube and rod are stretched to fit. **Model this cylinder new** swaps them for new ones with all the sizes. A bracket that is part of the frame's or bed's model stays where it was: take it away by hand.

![Turning pin, ball joint and fixed](17_mounts.jpg)

![A telescope that was modelled by itself](18_telescope.jpg)

![A cylinder that can't work is red and says why](19_red.jpg)

## Wheels

What counts as the wheel is tinted green on the model itself. An axle, a spring or a fender that is joined to it stays plain, because it does not count for the size. The axle you picked is tinted stronger, and thin lines round it show the tyre the game rolls on, with its radius and width. Press **Set up all wheels for me** in step 4 and all wheels are measured from your model. If an axle or fender is joined to the wheel, only the tyre counts.

![A truck with a green cylinder on each of its wheels](7_wheels.jpg)

The size follows when you change the wheel. To type your own numbers, click the wheel and take the tick off **Size from the model**. An opened mod keeps its numbers until you press the button.

![The front wheels. What counts as the wheel is tinted green](8_tyre.jpg)

## Axles

Step 4 has one line for every axle. Click it to open its settings: whether the engine drives it **Never**, only **In 4WD** or **Always**, and whether its wheels steer. **Copy axle** adds the same one once more, **Delete axle** takes it away.

If a wheel is crooked or off its middle it would wobble in the game. The axle then says **crooked!** and by how much, and **Straighten** puts it right. The white arrow shows which way the wheel rolls, and **Spin the wheels** turns them so you can see it.

**Tilts over bumps** lets the whole axle tip when one wheel climbs over something. **Tilt the axles** shows it, so you see whether a tyre hits the fender.

![The front axle tipped by 10 degrees](22_rock.jpg)

## Steering wheel

Select the steering wheel and press **Steering wheel** in step 2, or take the ready one under Add. It turns with the front wheels. The green line is the column it turns on. If it turns the wrong way round, use **Steering wheel turns the other way** in step 5, under Steering.

![A steering wheel with the green line of its column](21_steering.jpg)

## Suspension

**Move a whole axle.** Click an axle in step 4. **Move it with the mouse** slides it along the vehicle with its wheels, beam and springs. **Place (m)** does the same with a number. If the beam and springs are still part of the frame's mesh, the add-on takes them out first. **Copy axle** and **Delete axle** take all its parts along too.

The parts that go along are tinted yellow. To add another one, such as a mudguard, pick the axle first, then click the part on the model and press **Add**. The same button takes a part out again. Only parts that are objects of their own can be added.

In step 4 the axle you picked shows the room its springs have. Click another axle to see that one. An axle whose spring is too soft is marked red. The orange dashed ring is the tyre pushed right up, the blue one is the tyre hanging. White is where it stands now. Yellow is how far the full load sinks it, and it turns red when the spring hits its stop. Click a wheel to read the numbers.

![A wheel with its highest and lowest position and the numbers](9_springs.jpg)

Open **Springs and load**: **Wheels move up and down** is the room they have, **Sinks when full** or the two **softness** sliders are how far the springs give, **Damping** stops the bouncing. **Springs** at the bottom moves the wheels up and down so you see if they touch anything.

The dump area is shown as a green see-through box in step 6 and whenever it is selected. **See-through boxes** leaves only its edges.

![The dump area as a green box](20_dump.jpg)

## Engine and brakes

Step 5 holds every number of the engine, the gearbox, the brakes and the steering in one place. A trailer only has the brakes here. The numbers start from the engine you chose (or from the mod you opened) and every one of them can be changed.

| | |
|---|---|
| **Engine** | **Choose the engine for me** picks one from the weight and the bed, or you pick a preset yourself. Power (kW, with the horse power next to it), torque (Nm) and the fuel tank are yours to change. While **Choose the engine for me** is on, the numbers of this step are greyed out; switch it off to set them. |
| **Speed and gearbox** | The top speed, one slider for every gear (gear 1 is the strongest, each next gear is smaller), **Add a gear** and **Remove the last** (2 to 14 gears), the reverse gear, the low range and the final drive. With **Final drive from the top speed** on, the add-on works the final drive out so that the top gear reaches the top speed; take the tick off to type your own. **Reset to the preset's gears** puts the gears of the engine preset back. |
| **Engine speed** | Idle, the two speeds between which the engine pulls its hardest, the highest speed (all in rpm), the engine's friction and inertia, the air drag area, and under **Converter** the stall speed, stall ratio, coupling ratio and the speed (km/h) from which the converter locks up. Friction and inertia follow the torque as long as you leave them alone; once you type one, it is written as it stands. |
| **Brakes** | **Brakes from the weight** works the brakes out from the weight and the size of the wheels; the fields show the numbers it found. Take the tick off to type the front and rear brakes (Nm per axle). The parking brake is as strong as the stronger brake, or your own number. |
| **Steering** | How far the wheels turn, the steering ratio and the turns of the steering wheel (moved here from step 4). |

The check stops you when the gears don't get smaller one after the other, and warns when the engine speeds are not in order (idle, then the two peak speeds, then the highest). A mod you open shows its own numbers here, and keeps whatever the sheet had that this step has no field for.

![Step 5 with the engine, the gears and the brakes of a truck](36_engine.jpg)

## Keys and functions

Step 7. Attachments don't have it: they have no levers of their own.

**Controls like** picks which of the game's machines yours is driven as. An excavator needs **Excavator**. A machine that changes tools needs **Wheel loader** or **Pickup truck**: excavator controls have no quick coupler keys.

The list shows every lever by the part it moves, its keys, its controller buttons, and whether you hold the key or press once. No key does two things: a tipping body gets its keys first, then the others by name, and the rest go on spare keys. A lever with no key is marked red. Click a lever to change it: **Press new keys** (first the key that pushes, then the one that pulls), swap plus and minus, controller, one press, the name on the game's F4 panel, or back to the game's keys. **Rename the lever** changes its name everywhere it is used, and so also its keys.

A trailer has no driver. The towing machine tips its bed with Page Up and Page Down; everything else is worked from the work panel (;) or a work station.

**Functions** are things the machine does besides moving: **Lights** (a group of lamps with its own switch), **Sequence** (levers one after another, for example fold out and raise), **Fuel tank**, **Water tank** with a spray bar, and **Service**. **Work stations** are places on foot where Use opens the panel. Tick what a station shows; nothing ticked shows everything.

![Step 7: every lever of an excavator with its keys](37_keys.jpg)

## Tracked machines

For an excavator, a tracked dumper or a track loader, step 4 is **Tracks**. **Measure from the model** reads the parts with "track" or "belt" in their name (else the size of the frame) and places the four track ends. Move them with <kbd>G</kbd> and the numbers follow. Travel speeds and pulling force are on the same page. The game gives a machine at most 1.2 times its own weight as pull.

### Tracks that move

**Make a moving track** makes one link, steel or rubber, and shows it laid all the way round, as the game does. Sprockets, idlers and rollers that turn come with it. A standing track you had is hidden, not deleted. Slide **Run the track** to see it move.

![Step 4 of a tracked dumper: one link laid all the way round](35_tracks.jpg)

**Your own link:** model one link lying flat, forward is forward, its inner side up. Select it and press **The selected piece is my link**. It may have up to 600 triangles, with 12 to 120 links on each side. Change that one link and all the others follow. For your own sprocket, idler or roller press **The selected piece turns too**.

A machine may have 24 parts. The link and every turning wheel count as one each, so the page counts along. A left and a right roller can be one piece.

### Upper bodies that turn, and beds on tracks

Select the upper body and press **Upper body that turns all round** (steps 3 and 4). It gets its hinge, a motor and a lever. A cab or bed that stands on it turns along, and so does the driver's view. Set speed and strength of the motor at its hinge.

Since game 0.5.11 a tracked machine can carry a **tipping bed**, with a tailgate and a load, just like a truck. Mark your own as the bed or add one from the pieces.

![The tracked dumper with its upper body turned and its bed tipped](44_dumper.jpg)

For a digging machine, add the coupler (two pins or a quick plate) and the bucket edges in step 6.

> Tracked machines can't be test driven in Blender. Try them in the game.

## Buckets and other tools

An attachment has no wheels, engine or seat. Step 4 is **Tool**: choose bucket, forks or hook (only buckets dig for now), its width, weight and volume, and the machine it goes on. **Measure the bucket from the model** reads the inside, the edge and the tooth tips from your mesh, or from its outer box if that can't be read, and says which it did. Machine and tool need the same kind of coupler, with pins the same distance apart. In the game, switch the tool's mod on together with its machine's mod.

![A digging bucket and its measures](40_bucket.jpg)

## Semi tractors and semi trailers

A semi tractor has a **fifth wheel** (step 6) about 1.25 m above the ground. A semi trailer has a **kingpin** coupler at the same height and landing legs that hold its plate a little higher, so the tractor can back under it. Keep the trailer's front, lower than the plate, clear of the tractor's tail. The check says when a height is off.

![A semi tractor with its fifth wheel](41_semi.jpg)

## Pictures instead of flat colours

Game 0.5.6 can put baked pictures on a machine: a base, wear, dirt and up to six liveries. Step 8 has **Pictures (baked textures)**: add or replace a picture from a file, add a livery with a name, choose the mapping (the model's UV or boxes), and which paints get them. The check tells you about sizes the game refuses: a side must be a power of two from 4 to 4096, at most 48 MB a file. A mod you open keeps its pictures and writes them back.

**See the pictures on the model.** When you open a mod that has pictures (or after **Put the pictures into the mod**), the fold shows them right on the 3D model in the Material Preview view: the base, the livery you pick, then wear and dirt on top, the way the game lays them. **Show the baked pictures** switches it on and off (it puts the view into Material Preview; Solid view shows no pictures, and the line under the button says so), **Livery** picks which livery, the sliders **Wear in the viewport** and **Dirt in the viewport** change how much of them shows (1 is the amount in the sheet) and **Base picture** shows or hides the machine's own picture. It is only a picture for you: switch it off before you export (the export, the check and saving put your own materials back by themselves). An older mod without a UV map in its model can't show them.

## Paint and bake: make the pictures yourself

Step 8 has a fold **Paint and bake (make the pictures)**. It makes the picture layers for your vehicle without leaving Blender: a plain UV map, the shading baked into pictures, and the game's layers for the machine, a livery, wear and dirt. It runs in a second Blender in the background, so you can keep working, watch the progress bar, and stop it with **Cancel** or Esc.

### Say what each material is

The list shows every material of your parts with its **kind**: paint, steel, rubber, glass, wood and so on. Click a kind to change it. A kind marked <i>(guess)</i> is taken from the material's name, so pick one to be sure. To change several parts at once, pick a kind, select the parts and press **Give it to the selected**. For single faces, go into Edit Mode (Tab), select the faces and press **Give these faces another kind**: they get a material of that kind in a slot of their own.

### Steps

**See it before you bake.** The block <i>See it before you bake</i> has a **Preview on** button. It swaps your materials for look-alikes that show the wear and dirt of the bake right on the 3D model, in the Material Preview view (fast, studio light; edge chips and soft shadows look a little different from the bake: switch it off before you export). The **Wear** and **Dirt** sliders change the preview live, and so does one slider for each kind of wear and dirt: chips, rust, scratches, fade, grime, streaks, joints, oil and soot. You control each kind at three levels: **Wear and dirt, everywhere**, **This material** (the material of the active part, for that material alone) and **These faces / parts** (pick a kind or all, set the amount, select faces in Edit Mode or parts in Object Mode and press Apply; **Reset** takes it off). 0 is none, 1 as it is, 2 double; the final amount is everywhere x this material x these faces. The face amounts are stored on the mesh (<code>ddm_a_<kind></code>, and <code>ddm_wear</code> and <code>ddm_dirt</code> for a whole class; a face without one counts as 1) and the bake uses all three levels, so what you see is what is baked. A personal template folder can bring its own preview step: then the preview shows the template's own recipes, the sliders come from the template, and the three levels work with them too (the preview is made once, then loads at once). Preview off puts your own materials and view back; saving the file does that for you and shows the preview again afterwards.

![The built-in wear and dirt shown on a truck before baking](43_wear_preview.jpg)

Six steps run in this order: Prepare, Unwrap, Bake, Layers, Check and Pack into the mod. Each shows if it is done, out of date (the model, a kind or a setting changed) or failed, and has its own Run button. **Do all steps** runs only what is missing or out of date, one after the other, and stops at the first one that fails. **Wear** and **Dirt** set how strong those layers are, **Livery layer** makes the layer your paints go on, **Clean inside** keeps the cab and bed clean, and the picture size (512 to 4096) and samples trade sharpness against time. **Only the selected parts** bakes just those.

### The result

After the check you see if it looks good, works with warnings, or has problems (stretched or flipped surfaces), in plain words, and how much the most stretched surface is stretched. **Show the preview picture** opens the preview in an image editor and **Open the work folder** opens the folder with all files. **Put the pictures into the mod** keeps the pictures with your vehicle and puts the UV maps on its parts. They then show in the Pictures fold below, mapped by the model's UV. If the check found problems, the button **Pack anyway** asks you first.

### What to know

- The built-in look is plain and made by rules (procedural). It is a good start, not a finished paint job.
- You can have a personal template folder: set it in the add-on's preferences (Edit > Preferences > Add-ons > Dirt Digger Mod Maker > Personal template folder), or leave it empty and use <i>Documents / Dirt Digger Mod Maker / Templates</i>. A template can add kinds and replace any of Prepare, Unwrap, Bake and Layers. Check and Pack always stay the add-on's own.
- **A template folder runs its own scripts** on your computer, in the background Blender. Only point the preferences at a folder that is yours. The add-on asks you once per session before it runs one.
- The unwrap is plain: every part has its own space in the picture, and nothing is shared between parts or mirrored.
- Nothing is downloaded, and nothing is sent anywhere.

## Glass, mirrors, chrome and wear

Step 8 asks under **Surface** what a colour is in the game: paint, glass, mirror, chrome, rubber or lamp glass. You can also choose how much it wears and gets dirty. The game reads this from the colour's name, and the add-on writes the name for you.

## Loading ramps, winch and tie-down rings

Under **Add**, **Loading ramps** adds a pair that reaches the ground. In the playtest press <kbd>U</kbd>, in the game you press Use at the ramps. If a ramp would end in the air or in the ground, the check says so and repairs it.

![A trailer with two loading ramps, one half way down](23_ramps.jpg)

In step 6 you add a **Winch**, and **Tie-down rings** in rows along both sides. The game wants 4 to 16 rings. Places where you press Use need about a metre between them, or they take the key from each other. The check finds that and gives them room.

![A winch, rings and the support leg on a flat trailer](24_winch.jpg)

### See where Use works

In step 6 the places where the player presses Use on foot are drawn on the model, with their real sizes: a disc round every place, half the room the game needs between two places, so two discs only touch when the spacing is right and turn red when they are too close. The winch shows a ring as far as its rope reaches and a smaller one at 1.5 m, where the machine stops. A ramp shows the arc it swings and where its tip lands, with its length and slope. The tie-down rings show the four chains of an example load. The support leg shows its foot at rest, wound down and wound up. Point at one to read its numbers. Switch it with **Show where Use works** under **Show / hide names and lines**.

> The sizes come from the modding kit and from places seen in the game. The game doesn't publish how far Use reaches on foot, so the discs are "about" sizes. Winch and chains can't be tried in the Blender playtest. Please try them in the game.

### Deck, support leg and keys

**Machines can drive onto it** (step 6, under Load) tells the game that machines may be driven onto this trailer or flatbed. Left on **Let the game decide**, a vehicle with ramps or tie-down rings is a deck. A support leg can wind up as well as down (**Winds up by**), and **Make the leg a moving part** turns the selected leg model into a part that slides with it.

## Collision

Step 9 shows what the game can bump into, as coloured see-through boxes. Each part has its own colour. Turn off **See-through boxes** to see only the edges.

![The collision blocks of the bed and the chassis](10_solid.jpg)

Every part has blocks by itself. To change them, pick the part, then press **Change these blocks**. **Edit collision** shows only this part's blocks and lets you select nothing else, until you press **Done editing** or leave the step. You can lower a ramp with the slider and keep it down while you work: what is saved is always the block's place on its part.

With a block selected: **Fit** wraps it round the model again, **Wedge** slopes one end (for ramp tips and tops), **Grow** and **Shrink** change it by 2 cm on every side, **Split** cuts it in two, **Join** makes one block of several, **Turn** lays it the way the model lies. A box at the bottom left changes the amount. In Edit Mode you can make a block round the faces you selected.

With the ramps down the panel says how they meet the deck, such as "3 cm step up", and marks the joint on the model. With two ramps, **Same on the other side** keeps the other one the mirror image of what you change.

![Editing the collision of a loading ramp: Fit, Wedge, Grow, Split and the other tools](39_edit_collision.jpg)

## Playtest

You drive on a whole work site: a yard, a quarry, a haul road with a bridge, a forest track with mud and a ford, a mountain road with hairpins, and a crusher. The small map shows where you are.

![Loading under the silo in the quarry](4_playtest.jpg)

1. **Quarry**: stop with the bed under the silo. It fills by itself, also a trailer.
2. Haul the load over the bridge and through the yard.
3. **Crusher**: back up the ramp until the rubber bumper stops you, and tip. It counts the tonnes and the trips.

![Tipping into the hopper of the crusher](14_crusher.jpg)

**Forest track**, **Ford** and **Mountain road** show how your vehicle does off the road. Mud, gravel, concrete and water grip differently. Trees, walls and pillars stop you.

![On the forest track](15_forest.jpg)

The playtest starts in the plain **Solid** view. Under **Picture** in the menu you can switch to **Rendered**, with sun, sky and shadows. The first time, the view can stay grey for up to half a minute.

| | |
|---|---|
| <kbd>W S A D</kbd> | drive, or the arrow keys |
| <kbd>Space</kbd> | hand brake |
| <kbd>B</kbd> | hold it: dirt falls into the chosen bed, marked with > |
| <kbd>V</kbd> | choose another bed to load |
| <kbd>R</kbd> <kbd>F</kbd> | tip up, down: held, or one press all the way if you chose so |
| <kbd>I K</kbd> <kbd>L J</kbd> <kbd>O U</kbd> | other moving parts, on the keys of the lever (your own keys count) |
| <kbd>H</kbd> | hook a trailer on or off (Enter, if a lever uses H) |
| <kbd>Page Up</kbd> <kbd>Page Down</kbd> | tip the trailers: hold the key, the bed stops where you let go |
| <kbd>X</kbd> | differential lock: locked, every driven wheel turns at one speed, across the axles too |
| <kbd>Z</kbd> <kbd>N</kbd> <kbd>U</kbd> | tailgate lock, steering with all wheels or only the front or sideways, loading ramps |
| <kbd>G</kbd> <kbd>C</kbd> <kbd>F7</kbd> | drive mode 2H, 4H, 4L (4L only below 5 km/h). Camera: behind, driver, at the wheels, standing still. Lamps: off, head, head and work, work only |
| <kbd>1</kbd> to <kbd>9</kbd> | the stations of the track, also as buttons in the panel |
| <kbd>Backspace</kbd> <kbd>Esc</kbd> | back on the wheels, end |

The menu beside it has **Empty**, **Half** and **Full** for every vehicle, so you can load only the trailer or only the truck.

Nine test stations lie beside the yard: yard, bumps, slope 15 %, axle twister, holes and kerb, steep ramp 25 %, side slope, tipping edge, slalom. The bars at the bottom show how far every spring is pushed, and turn red when one hits its end. The text at the top tells you when the nose, the belly or the tail touches the ground.

![The camera at the wheels on the axle twister, with the bars of the springs](5_bumps.jpg)

> The playtest is an approximation. It uses your vehicle's real numbers for weight, springs, engine, brakes and hydraulics, but the game has its own physics. Always try the finished mod in the game.

## Several vehicles together

In step 10 press **Add a truck or trailer**. You can take vehicles that are open in this Blender, your finished mod zips (several with Ctrl) or ready ones. Opening another mod keeps the first one: each has its own scene, at the top right of the window.

Trailers are hooked on in the order of the list. Use the arrow to change it. The tick, or a click on the name at the bottom of the view, leaves one at home without taking it off the list.

A second trailer needs a tow point at the tail of the first one. Add it in step 6. The modding guide allows this, but try it in the game before you count on it.

<img src="panel_track.png" alt="The list of vehicles in step 10" width="277">

![Two trucks and two trailers in the yard. The text says why one trailer is not hooked on](6_trailer.jpg)

<kbd>Tab</kbd> switches to the next truck. <kbd>H</kbd> takes the last trailer off, or hooks on one that is close. <kbd>1</kbd> tidies up the yard. Vehicles pass through each other in the playtest. In the game they collide.

## Export

When nothing red is left, press **Export the mod zip**. **Put it into my game** writes it into the Mods folder instead, after asking you. Start the game again, it reads mods only at the start.

## Change a finished mod

**Open a mod zip** opens every kind of machine mod (trucks, tractors, trailers, tracked machines, attachments), paint mods and building blocks. Only share changed mods that are yours, or with permission.

### Open a .blend of a mod

If you model a vehicle the way the modding kit says (bodies, **PIN_**, **CYL_**, **WHL_**, **SEAT**, **WINCH_**, **TIE_** places and **UCX_** collision), press **Open a .blend** on the first page and pick the file. Nothing is changed in that file or in the one you have open: the vehicle is built in a new scene of its own. With the spec sheet next to it (**name.json**, the same name as the .blend) you get exactly what the kit's own exporter would make. Without one, the add-on works it out from the names and the model, and tells you that mass, springs, engine and hydraulics were worked out, and which of them to check. The front is found from the steered wheels and the seat; if it can't tell, it says so and you can choose which way the front faces.

## Paint mods: colours and stickers

A paint mod gives a vehicle new colours, and stickers on its paint. Open the vehicle and press **Paint mod for this vehicle** in step 1, or **New paint mod** on the first page. The vehicle itself stays as it is.

![A blue truck with stickers on it](25_paint.jpg)

1. **Paints**: choose the body and trim colour, how rough and how metallic. One mod holds up to 16 paints. Choose which machines get it.
2. **Stickers**: take a ready stripe, type a text or number, or press **My own picture**. Then move it over the vehicle with the mouse and click. Ctrl and the mouse wheel change the size.
3. **Export**, as with a vehicle.

A paint holds four stickers. One on both sides counts as two. The game prints only on painted parts. Big pictures are made smaller by themselves. Use only your own drawings, no real brands.

> The game decides by itself what is body and what is trim, so the colours in Blender are a close guess. If the paint doesn't show up in the game, open the console there and type **gp.mods.paint 1**.

## Building blocks

Press **New building blocks** on the first page. Add a block, wall, barrier, ramp, bridge, fence, post or steps, and change the sizes. The weight follows from size and material. One mod holds up to 64 pieces.

![A barrier, steps and a ramp with their sizes and weights](26_pieces.jpg)

**Selected model is a piece** turns anything you modelled into a building block. Its base and its collision are found by themselves, so an arch stays open underneath. Step 3 shows the collision. Press **Change them myself** if you want to shape it by hand.

![The collision of the steps as orange see-through blocks](27_hulls.jpg)

> If the pieces don't show up in the game, open the console there and type **gp.mods.blocks 1**.

## What the game doesn't do yet (version 0.5.12)

Forks and hooks don't lift anything yet; only buckets dig. The game's own machines can't take tools from a mod.
