# Dirt Digger Mod Maker

Make trucks, trailers, excavators, loaders, buckets, paints and building blocks for **Dirt Digger** in Blender. No code, no text files.

> **Unofficial fan tool.** Not made or supported by the makers of Dirt Digger. This is a beta: keep a copy of your work and always try your mod in the game.

![A truck in Blender with the add-on's menu](docs/11_menu.jpg)

## What it does

- **Start with a ready vehicle**, build one from single pieces, use your own model, open a finished mod zip, or **open a mod's .blend** made the modding kit's way.
- **All four kinds of machine:** wheeled, tracked, trailer and attachment, with ready excavator, tracked dumper, track loader, bucket, semi tractor and semi trailers.
- **Tracks that move:** one link is laid all the way round and runs with its sprockets, idlers and rollers. Take a ready one or your own. Tipping beds on tracks and upper bodies that turn all the way round work too.
- **Keys and functions:** see the keys every lever really gets in the game, change them by pressing keys, add lights, sequences, tanks and work stations.
- **Hydraulics:** hinges, cylinders that model and size themselves, tailgates, cranes, loading ramps. What can't work turns red and says why.
- **Wheels and axles:** found and measured by themselves, with steering, drive, springs and tilting axles you can try on the model.
- **Engine and brakes:** power, torque, every gear, engine speeds, brakes and steering on one page, worked out for you or typed by hand.
- **Equipment:** seat, camera, exit point, dump area, tow points, lights, winch, tie-down rings, with the places where the player presses **Use** drawn at their real sizes. **Show the lights** lets the lamps glow and shines soft beams.
- **Groups:** a pair of ramps, gates or cylinders moves and changes as one.
- **Collision** is made automatically. Change it block by block with Fit, Wedge, Grow, Split and Join, also while a ramp is down.
- **Playtest in Blender:** drive, load, tip and pull trailers through a quarry, a forest and a test track.
- **Cut pieces** off a model with a click, keep your own parts in a **collection** (axles, wheels, frames, beds, lamps or your own pieces, with pictures and groups), make a vehicle **longer or shorter**, or make a heavy model **lighter**.
- **Paint and bake:** see wear and dirt on the model, set them for the whole vehicle, one material or single faces, and bake them into the pictures the game uses.
- **Paint mods** with colours and stickers, and **building blocks**.
- **Export** a mod zip, checked against the game's limits first.

![Tipping into the crusher in the playtest](docs/14_crusher.jpg)

**A quick example**, built from an empty file by clicking only: a dump truck with its own cylinders and a tipping trailer, loaded and driven in the playtest. See [the guide](docs/GUIDE.md#an-example-dump-truck-and-trailer).

![Truck and trailer fully loaded in the playtest](docs/34_example_playtest.jpg)

![Editing the collision of a loading ramp](docs/39_edit_collision.jpg)

![Wear and dirt shown on the model before baking](docs/43_wear_preview.jpg)

## Install

You need Blender 5.1 or newer.

1. Download `dirt_digger_mod_maker-1.16.0.zip` from the **Releases** page. Don't unpack it. The green Code button gives you the source, not the add-on. No release there yet? Then build the zip yourself, see [For developers](#for-developers).
2. In Blender: Edit > Preferences > Get Extensions, the small arrow at the top right, **Install from Disk**.
3. In the 3D view press `N`, click the tab **Dirt Digger** and start a vehicle.

**[Read the guide with pictures](docs/GUIDE.md)**: every step from the first vehicle to the export, the playtest keys, paint mods and building blocks. The same guide as a web page is `docs/index.html` in the download.

## Good to know

- Made for game version 0.5.12 and modding kit 9. A game update can change what is allowed.
- The playtest is an approximation. The game has its own physics.
- Vehicles that bend in the middle can't be made longer or shorter.
- A model that is one single skin, like a scan, has no pieces to click.
- Only open and share mods that are yours, or that you are allowed to change.

## Found a problem?

Open an issue and say what you clicked, what happened, and which Blender version you use. A picture helps. Only attach a mod if it is yours.

## For developers

Build the zip:

```
blender --factory-startup --command extension build --source-dir dirt_digger_mod_maker --output-dir .
```

Run a test that needs nothing else:

```
blender -b --factory-startup --python-exit-code 1 -P tests/test_all.py -- physics
```

These parts of `test_all.py` run on their own: `physics`, `pull`, `stage`, `make`, `fixes`, `import`. All others, and the `t_*.py` tests, need files that are not in this repository: finished vehicle mods (folder in `DDM_MODS`), the official modding kit's `tools/check_pack.py` and an extra rule checker called `check_game.py` (folder in `DDM_PROJECT`). Without them those tests fail.

The limits of the game are in `dirt_digger_mod_maker/rules.py`.

## Licence

[GPL 3.0 or later](LICENSE). You may use, change and share the add-on. If you share a changed version, it has to stay under the same licence, with its source.

The mods you make with it are yours. Dirt Digger and its name belong to their owners.
