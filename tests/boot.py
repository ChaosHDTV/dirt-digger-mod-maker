"""Loads the add-on straight from its folder for tests (blender -b --factory-startup -P test.py)."""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJECT = os.environ.get("DDM_PROJECT") or os.path.dirname(ROOT)      # where tools/check_pack.py from the modding kit lies
MODS = os.environ.get("DDM_MODS") or PROJECT                # finished mods to test with; a private copy keeps them still
OUT = os.environ.get("DDM_OUT") or os.path.join(ROOT, "tests", "out")
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, ROOT)
A = importlib.import_module("dirt_digger_mod_maker")
A.register()


def official(path):
    """The kit's own checker in a separate Python. (passed, its words)"""
    import subprocess
    r = subprocess.run([sys.executable if "python" in os.path.basename(sys.executable).lower() else "python", os.path.join(PROJECT, "tools", "check_pack.py"), path], capture_output=True, text=True, encoding="utf-8")
    return r.returncode == 0, r.stdout + r.stderr


def game_rules(path):
    import subprocess
    r = subprocess.run(["python", os.path.join(PROJECT, "check_game.py"), path], capture_output=True, text=True, encoding="utf-8", cwd=PROJECT)
    return "GAME CHECK PASS" in r.stdout, r.stdout + r.stderr
