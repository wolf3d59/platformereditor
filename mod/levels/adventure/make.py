#!/usr/bin/env python3
"""Builds Level/THE LONG NIGHT.json, one level of many joined sections (w1.py ... w8.py), and with --each also one
file per section for the test player.      python mod/levels/adventure/make.py [OUT_DIR] [--each]"""
import importlib, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import kit
NAME = "THE LONG NIGHT"
out = next((a for a in sys.argv[1:] if not a.startswith("--")), os.path.join(HERE, "..", "..", "..", "Level"))
S = []
for n in range(1, 9):
    if os.path.exists(os.path.join(HERE, f"w{n}.py")): S += importlib.import_module(f"w{n}").sections()
kit.write(S, os.path.join(out, NAME + ".json"))
for s in S: print(f"{s.name:9} {s.w:3}x{s.h}  {len(s.obj):3} things")
if "--each" in sys.argv:
    for s in S:
        if s.name.endswith("ROOM"): continue
        d = json.loads(json.dumps(json.load(open(os.path.join(out, NAME + ".json")))["MAIN" if s.name == "1-1" else s.name]))
        if "MARIO" not in d["OBJECTS"].values(): d["OBJECTS"][f"{s.start[0]},{s.start[1] - 1}"] = "MARIO"; d["MARKERS"].pop(f"{s.start[0]},{s.gy - 2}", None)
        json.dump({"MAIN": d}, open(os.path.join(out, "T" + s.name + ".json"), "w"))
