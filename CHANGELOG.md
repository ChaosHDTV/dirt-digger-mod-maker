# Changes

## 1.16.0 (beta)

Made for game 0.5.12 and modding kit 9.

- **Tracks that move:** "Make a moving track" on the Tracks step makes one steel or rubber link and shows it laid all the way round, with sprockets, idlers and rollers that turn. Your own link and wheels work too, and "Run the track" shows them moving. The check knows the game's limits (600 triangles a link, 12 to 120 links, 24 parts) and repairs what it can.
- **Tipping beds on tracked machines,** with tailgate, hoist and load.
- **Upper bodies that turn:** one button gives the selected part its hinge, motor and lever. Cab, bed, seat and the driver's view turn along.
- **New ready machine: tracked dumper** with a turning upper body and a tipping bed. The ready excavator and track loader have moving tracks now.
- **Finished tracked mods open and export whole.** Before, their moving links, turning wheels and bed were lost, and the game refused the exported mod.
- The engine power of tracked machines is written where the game's shop reads it too. Before, the shop took 55 kW for every one of them.
- The collision of a turning upper body is cut into slices, so it follows its shape better.

## 1.15.1 (beta)

- Projects (.blend) and shelf parts saved with 1.13.1 or older open correctly again. Since 1.14.0 their wheels came up as tailgates and their hinges as cylinder parts. Just open the file and save it again.
- New pictures in the guide, and pictures of the engine, keys, groups, collision, lights and wear pages.

## 1.15.0 (beta)

Made for game 0.5.8 and modding kit 9.

- **Collision blocks are easy to change:** an Edit collision mode, a block list, Fit, Wedge, Grow, Shrink, Split, Join and Turn, also with ramps lowered; the panel says how a ramp meets the deck, and Mirror now puts a block on the other ramp.
- **Groups:** left and right ramps, gates and cylinders are grouped and share one slider, angles, motor and lever, with "Same on the other side" for their blocks and "Make the other side".
- **All four kinds of machine:** wheeled, tracked, trailer and attachment can be made, opened, checked and exported, with new ready machines: excavator, compact track loader, digging bucket, semi tractor, flatbed semi and tipping semi.
- **New step Keys and functions (step 7):** every lever with the keys that really work in the game, change them by pressing keys, rename levers, and add functions (lights, sequences, tanks, service) and work stations. Tracks and Tool pages, coupler, bucket edges and fifth wheel are new too.
- **Fixed:** kingpins and lamp groups were lost, and a reversed lever direction could come out wrong.

- Opening a finished mod with big pictures no longer freezes Blender: the pictures are kept in short lines (one line of megabytes took minutes).

- **New step Engine and brakes (step 5):** one page for the engine (power, torque, fuel), the gearbox (every gear, reverse, low range, final drive or final drive from the top speed), the engine speeds and converter, the brakes and the steering. Choosing an engine fills all of it, every number can be changed, and the numbers of an opened mod show up as they are. Equipment moves to step 6; Colours, Collision and Playtest to steps 8 to 10.
- **Brakes apart from springs:** "Brakes from the weight" and "Parking brake" have their own switches; the springs keep theirs on step 4. The check now stops gears that don't get smaller and warns about engine speeds out of order.
- **Your quads stay quads:** opening a .blend now keeps your own quad and n-gon meshes on every part (only a part that doesn't match the exported shape stays in triangles, and the message names it). The export to the game is unchanged.
- **See the lights:** a "Lights" fold in step 6 and the playtest step. "Show the lights" makes the lamp lenses glow in the Material Preview view and draws soft beams from the lamp places (headlights, tail, reversing and work lights), a pool of light on the ground and a small glow at each lamp, with a choice of which kind. A "Night view" dims the 3D view so the lights stand out, and "Beam reach" makes all beams longer or shorter. A beacon is shown like a headlight, but orange, as the game does for now. Only a picture: the glowing copies never reach an export, the check or a saved file.
- **Beams are an approximation:** sizes and reach of the beams are not the game's values (head 20 m, tail 4 m, reversing and work 8 m, beacon 10 m at reach 1).
- **See the baked pictures:** opening a finished mod with pictures now shows them on the model in the Material Preview view: the machine's colour, roughness and normal pictures, the livery, wear and dirt, laid the way the game lays them (the model's own UV map is read from the file now). The "Pictures (baked textures)" fold has a "Show the baked pictures" button, a livery dropdown, "Wear in the viewport" and "Dirt in the viewport" sliders and a "Base picture" tick. After "Put the pictures into the mod" they show right away.
- **Only a picture:** the look swaps your paint materials for copies while it is on, and puts them back for the export, the model check, saving and the playtest build, so nothing of it reaches a mod.
- **UV maps go into the model:** when the pictures wrap by the model's UV map, the exported model now carries the UVs.

- **Paint and bake** (step 8): give each material a kind (paint, steel, rubber, glass ...), also for single faces, and make the picture layers in a background Blender: unwrap, bake, layers, check, then put them into the mod. Progress bar, Cancel/Esc, a preview picture and the check's verdict in plain words.
- **Personal template folder** (new preference, optional): can add kinds and replace the unwrap, bake and layers steps. It runs its own scripts, so the add-on asks first, once per session.
- **See it before you bake:** a live preview of the bake's wear and dirt on the 3D model in the Material Preview view (Preview on/off), with the Wear and Dirt sliders live. Nine kinds of wear and dirt (chips, rust, scratches, fade, grime, streaks, joints, oil, soot) each have a slider for everywhere, one per material, and per-face or per-part amounts (face values `ddm_a_<kind>`, plus `ddm_wear` and `ddm_dirt` for a whole class, 0 to 2) that the bake honours: final amount = everywhere x this material x these faces. Your own materials come back when it is switched off and around saving.
- **A template can bring its own preview:** a template step `preview` writes its materials and a small description (`preview.json`: the group node, the wear inputs with their class wear or dirt, the sliders). The add-on shows them in the live view, builds the sliders from it, makes every input follow the three levels of amounts, and the bake with that template honours them too. It is made once and kept; the add-on asks first, like for any template step.
- **Material Preview, not Rendered:** the preview no longer touches the render engine or Cycles settings. for the preview and the bake, so both look the same.
- The model check says when the pictures are older than the model, and when a material's kind is only guessed.
- **Template hooks, documented:** a template folder may hold `ddm_template.json` (name, version, kinds, an optional `blender` path, `rows_top_first`) and the step scripts `prepare`, `unwrap`, `bake` and `layers`; every step writes the same files as the built-in one. The built-in bake is plain and procedural; the add-on ships no one's private recipes.
- The picture check counts only faces that can be seen and are wide enough, and a lone flipped face is a warning.

## 1.14.0 (beta)

Made for game 0.5.6 and modding kit 7.

- **Open a .blend of a mod** straight from the first page. A model made the kit's way (bodies, `PIN_`, `CYL_`, `WHL_`, `WINCH_`, `TIE_` places, `UCX_` collision) opens with its hinges, cylinders, wheels and places. With its spec sheet next to it, you get what the kit's own exporter makes. Without one, the add-on works it out from the names and the model and says what it guessed.
- **Where Use works:** the places where the player presses Use are drawn with their sizes: a disc per place (red when two are too close), the winch's reach and its 1.5 m stop, where the ramps swing and land, the tie-down chains and the support leg's foot.
- **Baked pictures** (base, wear, dirt, liveries): a mod you open keeps its pictures, and a new Pictures fold in step 6 adds and checks them against the game's limits.
- **Tipping keys** (move while held, or one press) and the **tailgate** (hangs free, or stays shut until the tail opens, or comes locked).
- **Winding support leg** (winds up as well as down) with a leg that moves as a part, **keys of your own** for levers, **roll** of an articulated machine's frames and the **deck** flag for trailers.
- Playtest: drive mode 2H, 4H and 4L, the diff lock across all driven axles, tipping on held keys, the lever keys of the kit's table, F7 lamp modes, and a simple roll of the rear frame.
- Lamps are checked to shine the right way.

## 1.13.1 (beta)

- Steering wheels are made the modding kit's way again, with their up along the column towards the driver. Game 0.5.6 turns them correctly; the turned-round workaround for 0.5.5 is no longer the default.
- "Steering wheel turns the other way" is still there for a wheel that turns wrong. A finished mod you open keeps its steering wheel as it was built.

## 1.13.0 (beta)

- My parts shelf is now a collection. Keep frames, single wheels, lamps, tow points and winches, and your own pieces (a toolbox, a bull bar, a part from another file), as well as axles, beds and cabs.
- Every part gets a small picture and a group. Use the usual groups or type your own, then rename, move or search your parts.
- A frame from the shelf starts a new vehicle, or gives your frame a new look. A wheel gives the wheels of an axle a new look in their own size.
- New headlights, tail lights or reversing lights replace the old ones.
- Tie-down rings keep their distance from the ramps too, and the distances between support leg, winch, ramps and tow point follow the latest game tests.

## 1.12.1 (beta)

- A truck with a big bed now gets an engine that can pull it when it is full.
- Playtest: a fully loaded truck and trailer pull away. Parts only touch the ground where they really are, and the driven axles no longer spin against each other.
- The ready support leg is drawn folded up, so it no longer drags along the ground.
- The label at a cylinder shows how far the rod is out, not the whole length.

## 1.12.0 (beta)

First public version.

- Click pieces on the model and cut them out as parts of their own.
- My parts shelf: keep a bed, cab, axle or crane and put it on another vehicle.
- Make a vehicle or only its bed longer or shorter.
- Make a heavy model lighter, with a before and after view.
