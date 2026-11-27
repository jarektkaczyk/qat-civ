"""Time-lapse files for the motion clock: timeline.json (residents per km2 and change since 2015, WorldPop 2015 to
2025) and builtup.json (built-up share of the hex, GHSL 1975 to 2020). Values are stored for Qatari land hexes only, as
integers: density x 10, change x 10, share x 1000."""

from __future__ import annotations

import json
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "_grids", "lenses.json"]
PRODUCES = ["timeline.json", "builtup.json"]


def build() -> None:
    world = load_interim("_world")
    grids = load_interim("_grids")
    owner = world["owner"]
    cells = [i for i in range(len(owner)) if owner[i] >= 0]
    km2 = grids["hex_km2"]
    years = sorted(grids["pop"])
    pop = grids["pop"]
    dens = [[round(pop[y][i] / km2 * 10) for i in cells] for y in years]
    chg = [[round((pop[y][i] - pop[years[0]][i]) / km2 * 10) for i in cells] for y in years]
    wp = load_interim_payload("qa_worldpop")
    web = Path(__file__).resolve().parents[2] / "web" / "data"
    lenses = json.loads((web / "lenses.json").read_text())
    dom = {l["id"]: l["domain"] for l in lenses["lenses"]}
    dates = [f"{y}-12-31" for y in years]
    write_web("timeline.json", {
        "version": 1, "vintage": wp.get("vintage"), "sources": ["qa_worldpop"], "dates": dates, "labels": years,
        "lens_dates": {"pop_density": dates[-1], "pop_change": dates[-1]},
        "scale": {"pop_density": 10, "pop_change": 10}, "domains": {k: dom[k] for k in ("pop_density", "pop_change")},
        "cells": cells, "pop_density": dens, "pop_change": chg,
        "rules": ["Modelled residents per km2 of each hex for every year 2015 to 2025 (WorldPop Global2 R2025A, constrained, adjusted to national totals). The change lens is the difference from 2015."],
    })
    gh = load_interim_payload("qa_ghsl")
    epochs = sorted(grids["built_m2"], key=int)
    hexm2 = km2 * 1e6
    share = [[round(min(1.0, grids["built_m2"][e][i] / hexm2) * 1000) for i in cells] for e in epochs]
    bdates = [f"{e}-12-31" for e in epochs]
    write_web("builtup.json", {
        "version": 1, "vintage": gh.get("vintage"), "sources": ["qa_ghsl"], "dates": bdates, "labels": epochs,
        "lens_dates": {"builtup_time": bdates[-1]}, "scale": {"builtup_time": 1000}, "domains": {"builtup_time": dom["builtup_time"]},
        "cells": cells, "builtup_time": share,
        "rules": ["Share of each hex covered by buildings and paving in every fifth year from 1975 to 2020 (GHS-BUILT-S R2023A). Early epochs are less reliable in desert areas: built-up surface is detected from satellite images."],
    })
    print(f"    {len(years)} population years, {len(epochs)} built-up epochs, {len(cells)} cells")


def check(web_dir):
    out = []
    for name, key in (("timeline.json", "pop_density"), ("builtup.json", "builtup_time")):
        p = Path(web_dir) / name
        if not p.exists():
            out.append(("NOTE", f"{name} missing (optional)"))
            continue
        d = json.loads(p.read_text())
        n, cells = len(d["dates"]), d["cells"]
        arr = d[key]
        if len(arr) != n or any(len(a) != len(cells) for a in arr):
            out.append(("FAIL", f"{name}: {key} needs one array per date, one value per cell"))
        elif d["lens_dates"].get(key) not in d["dates"]:
            out.append(("FAIL", f"{name}: lens date is not among the dates"))
        else:
            out.append(("PASS", f"{name}: {n} dates x {len(cells)} cells"))
    return out
