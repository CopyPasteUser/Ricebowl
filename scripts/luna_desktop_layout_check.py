#!/usr/bin/env python3
"""Single-model invariant checks for the native Luna desktop, read from the
real RicePlate trace ("layout icons=... files=...") and the private saved
layout file. Used by smoke_luna_desktop_pointer.sh.

  check LOG SAVED [--prev FILE --moved SLOT[,SLOT]] [--save FILE]
      every drawn icon/file is on the 112x96 grid, no two share a cell, the
      saved layout equals what is drawn, and (with --prev) nothing but the
      moved slots changed since the previous snapshot.
  center LOG SLOT      pointer position over the icon in that slot
  fileat LOG N         pointer position over file N
  free LOG             pointer position over a free cell (right side)
"""
import json
import re
import sys

ORIGIN, STEP = (8, 8), (112, 96)
ICON = (104, 88)


def last_layout(path):
    line = None
    with open(path, errors="replace") as handle:
        for text in handle:
            if " desktop layout icons=" in text:
                line = text
    if line is None:
        sys.exit("no layout trace in log")
    icons = {}
    for match in re.finditer(r"\((\d+), (None|Some\(\((\d+), (\d+)\)\))\)", line.split("files=")[0]):
        slot = int(match.group(1))
        icons[slot] = None if match.group(2) == "None" else (int(match.group(3)), int(match.group(4)))
    files = []
    for match in re.finditer(r"None|Some\(\((\d+), (\d+)\)\)", line.split("files=")[1]):
        files.append(None if match.group(0) == "None" else (int(match.group(1)), int(match.group(2))))
    return icons, files


def on_grid(cell):
    return (cell[0] - ORIGIN[0]) % STEP[0] == 0 and (cell[1] - ORIGIN[1]) % STEP[1] == 0 \
        and cell[0] >= ORIGIN[0] and cell[1] >= ORIGIN[1]


def centre(cell):
    return f"{cell[0] + ICON[0] // 2} {cell[1] + ICON[1] // 2}"


def main():
    command, log = sys.argv[1], sys.argv[2]
    icons, files = last_layout(log)
    drawn = [c for c in list(icons.values()) + files if c is not None]
    if command == "center":
        print(centre(icons[int(sys.argv[3])]))
    elif command == "fileat":
        print(centre(files[int(sys.argv[3])]))
    elif command == "free":
        for col in range(8, -1, -1):
            for row in range(0, 4):
                cell = (ORIGIN[0] + col * STEP[0], ORIGIN[1] + row * STEP[1])
                if cell not in drawn:
                    print(centre(cell))
                    return
        sys.exit("no free cell")
    elif command == "check":
        saved_path = sys.argv[3]
        args = sys.argv[4:]
        for cell in drawn:
            assert on_grid(cell), ("off-grid", cell, icons, files)
        assert len(set(drawn)) == len(drawn), ("two items on one cell", icons, files)
        saved = json.load(open(saved_path))
        for out in saved.get("outputs", {}).values():
            for slot, cell in icons.items():
                if cell is not None:
                    assert (out[slot]["x"], out[slot]["y"]) == cell, \
                        ("saved differs from drawn", slot, out[slot], cell)
        if "--prev" in args:
            prev = json.load(open(args[args.index("--prev") + 1]))
            moved = set(args[args.index("--moved") + 1].split(","))
            flat = lambda cell: None if cell is None else list(cell)
            for slot, cell in icons.items():
                if str(slot) not in moved:
                    assert prev["icons"][str(slot)] == flat(cell), ("icon jumped", slot, prev, icons)
            for number, cell in enumerate(files):
                if number < len(prev["files"]) and ("f%d" % number) not in moved:
                    assert prev["files"][number] == flat(cell), ("file jumped", number, prev, files)
        if "--save" in args:
            json.dump({"icons": {str(k): v for k, v in icons.items()}, "files": files},
                      open(args[args.index("--save") + 1], "w"))
        print("layout ok:", icons, files)


main()
