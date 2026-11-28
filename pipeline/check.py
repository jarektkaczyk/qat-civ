"""Validate web/data/*.json against docs/DATA_CONTRACTS.md and report data quality.

    uv run python -m pipeline check

Part 1 checks each file's shape: required keys, types, per-cell array lengths
and value ranges, cross references (lens sources, resource types, state order).
Part 2 is a data-quality report: the census population adds up, towns stand on land and
share no hex, and every lens has values on most Qatari hexes.

Every line is PASS, WARN or FAIL (NOTE for information). The exit code is 1 if
anything FAILed. WARN thresholds are the constants below.

Part 3 runs builder-level checks: any module in pipeline/build/ may define

    def check(web_dir: Path) -> list[tuple[str, str]]   # [(level, message)], level in PASS/NOTE/WARN/FAIL

to validate the files it PRODUCES, so a new builder never has to edit this file. It is discovered
automatically (see run_builder_checks); a missing output should be reported as a NOTE (or WARN), not a FAIL,
unless the file is required. A check that raises is reported as a FAIL with the error.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from .core.paths import INTERIM, WEB_DATA

SPARSE_LENSES = {"pop_density", "pop_change", "builtup", "builtup_time", "builtup_growth", "roads", "farmland", "trees"}  # gridded: empty hexes are empty land
LENS_NULL_WARN = 0.35  # share of Qatari land hexes with a null lens value (zone tables skip some zones)
CENSUS_TOTAL = 2846118  # residents counted on the census night of December 2020 (Census 2020 table 1)

REQUIRED = ["world.json", "cities.json", "states.json", "nation.json", "lenses.json", "sources.json", "counties.json"]
OPTIONAL = ["resources.json", "infrastructure.json", "wonders.json", "timeline.json", "trains.json"]

WATER_IDS = range(0, 4)
RELIEF_IDS = range(0, 4)
COVER_KEYS = [
    "none", "forest_deciduous", "forest_evergreen", "forest_mixed", "scrub", "grassland",
    "pasture", "cropland", "wetland", "urban", "barren", "ice",
]
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
LENS_FORMATS = {"int", "pct", "float", "minutes", "years", "category"}
LENS_SCALES = {"log", "linear"}
HIGHER_IS = {"good", "bad", "neutral"}
RESOURCE_CATEGORIES = {"energy", "mineral", "agri"}
COLOR = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?([0-9a-fA-F]{2})?$")
COUNTY_FORMATS = (LENS_FORMATS - {"category"}) | {"text", "signed"}


# ---------------------------------------------------------------- reporting


class Report:
    """Collects PASS/WARN/FAIL/NOTE lines and prints them as they come."""

    def __init__(self, quiet: bool = False):
        self.lines: list[tuple[str, str]] = []
        self.quiet = quiet

    def _add(self, level: str, msg: str) -> None:
        self.lines.append((level, msg))
        if not self.quiet:
            print(f"  {level:4}  {msg}")

    def ok(self, msg):
        self._add("PASS", msg)

    def warn(self, msg):
        self._add("WARN", msg)

    def fail(self, msg):
        self._add("FAIL", msg)

    def note(self, msg):
        self._add("NOTE", msg)

    def section(self, title):
        if not self.quiet:
            print(f"\n[{title}]")

    def count(self, level: str) -> int:
        return sum(1 for lv, _ in self.lines if lv == level)

    @property
    def failed(self) -> bool:
        return self.count("FAIL") > 0


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _sample(items, n=5) -> str:
    items = list(items)
    more = f" ... (+{len(items) - n})" if len(items) > n else ""
    return ", ".join(str(x) for x in items[:n]) + more


def need_keys(r: Report, what: str, obj, keys) -> bool:
    """FAIL (once per object kind) if `obj` is not a dict or lacks keys. Returns True if all present."""
    if not isinstance(obj, dict):
        r.fail(f"{what}: expected an object, got {type(obj).__name__}")
        return False
    missing = [k for k in keys if k not in obj]
    if missing:
        r.fail(f"{what}: missing {', '.join(missing)}")
        return False
    return True


def check_cells(r: Report, name: str, arr, n: int, lo=None, hi=None, *, kind="int") -> bool:
    """A per-cell array: length n, every value an int (or number) within [lo, hi]."""
    if not isinstance(arr, list) or len(arr) != n:
        got = len(arr) if isinstance(arr, list) else type(arr).__name__
        r.fail(f"{name}: expected {n} values, got {got}")
        return False
    test = is_int if kind == "int" else is_num
    bad = [i for i, v in enumerate(arr) if not test(v) or (lo is not None and v < lo) or (hi is not None and v > hi)]
    if bad:
        r.fail(f"{name}: {len(bad)} values not {kind} in [{lo}, {hi}] (cells {_sample(bad)}; e.g. {arr[bad[0]]!r})")
        return False
    return True


# ---------------------------------------------------------------- validators


def check_world(r: Report, w) -> dict | None:
    """Validate world.json. Returns a small context (n, owner, states, ...) for the other checks, or None."""
    if not isinstance(w, dict):
        r.fail("world.json: not an object")
        return None
    fails_before = r.count("FAIL")
    if w.get("version") != 2:
        r.fail(f"world.json: version is {w.get('version')!r}, expected 2 (still v1?)")
    if not need_keys(r, "world.json grid", w.get("grid"), ["radius", "cols", "rows"]):
        return None
    g = w["grid"]
    if not (is_num(g["radius"]) and g["radius"] > 0 and is_int(g["cols"]) and is_int(g["rows"]) and g["cols"] > 0 and g["rows"] > 0):
        r.fail(f"world.json grid: bad values {g}")
        return None
    n = g["cols"] * g["rows"]
    need_keys(r, "world.json", w, ["width", "height", "margin", "owner", "county", "elev", "water", "relief", "cover", "pct", "tables", "states", "counties", "rivers", "lakes", "spits"])
    for k in ("width", "height", "margin"):
        if k in w and not is_num(w[k]):
            r.fail(f"world.json {k}: not a number ({w[k]!r})")

    states, counties = w.get("states") or [], w.get("counties") or []
    if not all(isinstance(s, dict) and {"fips", "abbr", "name"} <= s.keys() for s in states):
        r.fail("world.json states: every entry needs fips, abbr, name")
    if not all(isinstance(c, dict) and {"geoid", "name"} <= c.keys() for c in counties):
        r.fail("world.json counties: every entry needs geoid, name")

    ok = True
    owner = w.get("owner")
    ok &= check_cells(r, "world.json owner", owner, n, -2, len(states) - 1)
    ok &= check_cells(r, "world.json county", w.get("county"), n, -1, len(counties) - 1)
    ok &= check_cells(r, "world.json elev", w.get("elev"), n)
    if "elev_max" in w:
        ok &= check_cells(r, "world.json elev_max", w["elev_max"], n, 0, 9000)
    water = w.get("water")
    if "water" in w:
        ok &= check_cells(r, "world.json water", water, n, 0, 3)
    if "relief" in w:
        ok &= check_cells(r, "world.json relief", w["relief"], n, 0, 3)
    if "cover" in w:
        ok &= check_cells(r, "world.json cover", w["cover"], n, 0, len(COVER_KEYS) - 1)
    owner_ok = isinstance(owner, list) and len(owner) == n and all(is_int(v) for v in owner)

    if owner_ok and isinstance(water, list) and len(water) == n:
        wet_land = sum(1 for o, wt in zip(owner, water) if o != -1 and wt != 0)
        dry_water = sum(1 for o, wt in zip(owner, water) if o == -1 and wt == 0)
        if wet_land or dry_water:
            r.warn(f"world.json: owner/water disagree on {wet_land} land cells with water>0 and {dry_water} water cells with water=0")
        if isinstance(w.get("relief"), list) and len(w["relief"]) == n:
            bad = sum(1 for wt, rl in zip(water, w["relief"]) if is_int(wt) and wt != 0 and rl != 0)
            if bad:
                r.fail(f"world.json relief: {bad} water cells have relief != 0")
        elev = w.get("elev")
        if isinstance(elev, list) and len(elev) == n:
            high = [i for i, (wt, e) in enumerate(zip(water, elev)) if is_int(wt) and wt != 0 and is_num(e) and e > 0]
            if high:
                r.fail(f"world.json elev: {len(high)} water cells have elev > 0 (water elev is mean depth, <= 0; cells {_sample(high)})")

    pct = w.get("pct")
    if "pct" in w:
        if need_keys(r, "world.json pct", pct, PCT_KEYS):
            for k in PCT_KEYS:
                ok &= check_cells(r, f"world.json pct.{k}", pct[k], n, 0, 100)
            if owner_ok and all(isinstance(pct[k], list) and len(pct[k]) == n for k in PCT_KEYS):
                over = [i for i in range(n) if sum(pct[k][i] or 0 for k in PCT_KEYS if is_num(pct[k][i])) > 100 + len(PCT_KEYS)]
                outside = [i for i in range(n) if owner[i] < 0 and any(pct[k][i] for k in PCT_KEYS)]
                if over:
                    r.fail(f"world.json pct: {len(over)} cells sum above 100% (cells {_sample(over)})")
                if outside:
                    r.fail(f"world.json pct: {len(outside)} non-Qatari cells have non-zero land-cover shares (must be 0)")

    tables = w.get("tables")
    if "tables" in w and need_keys(r, "world.json tables", tables, ["water", "relief", "cover"]):
        for t, ids in (("water", WATER_IDS), ("relief", RELIEF_IDS)):
            got = sorted(e.get("id") for e in tables[t] if isinstance(e, dict))
            if got != list(ids) or not all("name" in e for e in tables[t]):
                r.fail(f"world.json tables.{t}: expected ids {list(ids)} with names, got {got}")
        bad = [e for e in tables["cover"] if not isinstance(e, dict) or not is_int(e.get("id")) or not 0 <= e["id"] < len(COVER_KEYS)
               or e.get("key") != COVER_KEYS[e["id"]] or "name" not in e or (e["id"] and not COLOR.match(str(e.get("color", ""))))]
        if bad:
            r.fail(f"world.json tables.cover: {len(bad)} entries don't match the fixed cover ids/keys or lack name/color: {_sample(bad, 2)}")

    rivers = w.get("rivers") or []
    bad = [i for i, rv in enumerate(rivers) if not isinstance(rv, dict) or not {"name", "rank", "pts"} <= rv.keys()
           or not is_int(rv["rank"]) or not isinstance(rv["pts"], list) or len(rv["pts"]) < 4 or len(rv["pts"]) % 2 or not all(is_num(v) for v in rv["pts"])]
    if bad:
        r.fail(f"world.json rivers: {len(bad)} malformed (need name, int rank, pts=[x0,y0,x1,y1,...])")

    if ok and r.count("FAIL") == fails_before:
        r.ok(f"world.json: {g['cols']}x{g['rows']} grid, {len(states)} municipalities, {len(counties)} zones")
    return {
        "n": n, "grid": g, "owner": owner if owner_ok else None, "states": states, "counties": counties,
        "width": w.get("width"), "height": w.get("height"), "rivers": rivers,
    }



def check_nation(r: Report, nat) -> None:
    if not need_keys(r, "nation.json", nat, ["vintage", "year", "nation", "stats", "home"]):
        return
    stats = nat["stats"]
    bad = [s for s in stats if not isinstance(s, dict) or not {"key", "label", "value", "format", "description"} <= s.keys()]
    if bad:
        r.fail(f"nation.json stats: {len(bad)} entries lack key, label, value, format or description")
    census = nat["nation"].get("census_population")
    pop = nat["nation"].get("population")
    if census != CENSUS_TOTAL:
        r.fail(f"nation.json: census population {census} is not the census total {CENSUS_TOTAL}")
    elif not isinstance(pop, int) or pop <= 0 or not nat.get("population_date"):
        r.fail("nation.json: no dated national population")
    else:
        r.ok(f"nation.json: {len(stats)} stats, population {pop:,} ({nat['population_date']}), census {census:,}")


def check_cities(r: Report, cities, ctx) -> set | None:
    if not isinstance(cities, list):
        r.fail("cities.json: expected a list")
        return None
    need = ["id", "name", "full", "states", "kind", "x", "y", "cell", "population", "area_km2", "zones"]
    bad = [c.get("id") for c in cities if not need_keys(r, f"city {c.get('id')}", c, need)]
    cells = [c.get("cell") for c in cities if isinstance(c, dict)]
    if len(set(cells)) != len(cells):
        r.warn("cities.json: two towns share a banner hex")
    if ctx and ctx.get("owner"):
        off = [c["id"] for c in cities if isinstance(c.get("cell"), int) and not (0 <= c["cell"] < ctx["n"] and ctx["owner"][c["cell"]] >= 0)]
        if off:
            r.fail(f"cities.json: towns not on Qatari land: {_sample(off)}")
    nulls = [c["id"] for c in cities if c.get("population") is None]
    if nulls:
        r.fail(f"cities.json: towns without population: {_sample(nulls)}")
    if not bad:
        r.ok(f"cities.json: {len(cities)} towns, {sum(c['population'] for c in cities):,} residents in them")
    return {c["id"] for c in cities if isinstance(c, dict) and "id" in c}


def check_states(r: Report, states, ctx) -> None:
    if not isinstance(states, list):
        r.fail("states.json: expected a list")
        return
    ok = True
    for k, s in enumerate(states):
        ok &= need_keys(r, f"states.json[{k}]", s, ["fips", "abbr", "name", "population", "area_km2"])
    if ctx and len(states) != len(ctx["states"]):
        r.fail(f"states.json: {len(states)} entries but world.json has {len(ctx['states'])} states")
        ok = False
    total = sum(s.get("census_population") or 0 for s in states if isinstance(s, dict))
    if total != CENSUS_TOTAL:
        r.fail(f"states.json: municipalities add up to {total} in the census, not the census total {CENSUS_TOTAL}")
        ok = False
    undated = [s.get("abbr") for s in states if isinstance(s, dict) and not s.get("population_year")]
    if undated:
        r.fail(f"states.json: municipalities without a population year: {_sample(undated)}")
        ok = False
    if ok:
        newest = sum(s.get("population") or 0 for s in states)
        r.ok(f"states.json: {len(states)} municipalities add up to {total:,} (census) and {newest:,} "
             f"({states[0].get('population_year')})")


def check_lenses(r: Report, doc, ctx, source_ids) -> None:
    if not need_keys(r, "lenses.json", doc, ["vintage", "groups", "lenses"]):
        return
    n = ctx["n"] if ctx else None
    groups = {g["id"] for g in doc["groups"]}
    ids = set()
    bad = 0
    for l in doc["lenses"]:
        if not need_keys(r, f"lens {l.get('id')}", l, ["id", "group", "name", "unit", "format", "scale", "domain", "ramp", "source", "description", "values", "method", "note"]):
            bad += 1
            continue
        if l["id"] in ids:
            r.fail(f"lens {l['id']}: duplicate id")
        ids.add(l["id"])
        if l["group"] not in groups:
            r.fail(f"lens {l['id']}: unknown group {l['group']}")
        if l["format"] not in LENS_FORMATS or l["scale"] not in LENS_SCALES:
            r.fail(f"lens {l['id']}: bad format or scale")
        if source_ids is not None and l["source"] not in source_ids:
            r.fail(f"lens {l['id']}: source {l['source']} is not in sources.json")
        if not (isinstance(l["ramp"], list) and len(l["ramp"]) >= 2 and all(COLOR.match(str(c)) for c in l["ramp"])):
            r.fail(f"lens {l['id']}: bad ramp")
        if n and (not isinstance(l["values"], list) or len(l["values"]) != n):
            r.fail(f"lens {l['id']}: values must have one entry per hex")
        elif ctx and ctx.get("owner"):
            land = [i for i in range(n) if ctx["owner"][i] >= 0]
            nulls = sum(1 for i in land if l["values"][i] is None)
            if l["id"] not in SPARSE_LENSES and nulls / max(1, len(land)) > LENS_NULL_WARN:
                r.warn(f"lens {l['id']}: {nulls / len(land):.0%} of Qatari hexes have no value")
            off = [i for i in range(n) if ctx["owner"][i] < 0 and l["values"][i] is not None and not l["id"].startswith(("hot", "summer", "elevation"))]
            if off:
                r.fail(f"lens {l['id']}: {len(off)} hexes outside Qatar have values")
    if not bad:
        r.ok(f"lenses.json: {len(doc['lenses'])} lenses in {len(groups)} groups")


def check_counties(r: Report, doc, ctx) -> None:
    if not need_keys(r, "counties.json", doc, ["vintage", "fields", "columns", "rows"]):
        return
    cols = doc["columns"]
    if ctx and len(doc["rows"]) != len(ctx["counties"]):
        r.fail(f"counties.json: {len(doc['rows'])} rows but world.json has {len(ctx['counties'])} zones")
    if any(len(row) != len(cols) for row in doc["rows"]):
        r.fail("counties.json: a row does not match the columns")
    keys = {f["key"] for f in doc["fields"]}
    missing = [k for k in keys if k not in cols]
    if missing:
        r.fail(f"counties.json: fields without a column: {_sample(missing)}")
    bad = [f["key"] for f in doc["fields"] if f.get("format") not in COUNTY_FORMATS]
    if bad:
        r.fail(f"counties.json: bad formats for {_sample(bad)}")
    if "population" in cols:
        k = cols.index("population")
        total = sum(row[k] or 0 for row in doc["rows"])
        if total != CENSUS_TOTAL:
            r.fail(f"counties.json: zones add up to {total}, not the census total {CENSUS_TOTAL}")
        else:
            r.ok(f"counties.json: {len(doc['rows'])} zones add up to {total:,} residents")


def check_resources(r: Report, doc, ctx, source_ids) -> None:
    if not need_keys(r, "resources.json", doc, ["version", "types", "items", "rules"]):
        return
    ids = {t["id"] for t in doc["types"]}
    for it in doc["items"]:
        if it["type"] not in ids:
            r.fail(f"resources.json: item {it['id']} has unknown type {it['type']}")
        if not (isinstance(it.get("cell"), int) and ctx and 0 <= it["cell"] < ctx["n"] and ctx["owner"][it["cell"]] >= 0):
            r.fail(f"resources.json: item {it['id']} is not on Qatari land")
        if it.get("value") is None:
            r.fail(f"resources.json: item {it['id']} has no value")
    for t in doc["types"]:
        if source_ids is not None and t["source"] not in source_ids:
            r.fail(f"resources.json: type {t['id']} cites {t['source']}, which is not in sources.json")
    r.ok(f"resources.json: {len(doc['items'])} items of {len(doc['types'])} types")


def check_sources(r: Report, doc) -> set | None:
    if not isinstance(doc, list):
        r.fail("sources.json: expected a list")
        return None
    ids = set()
    for s in doc:
        if not need_keys(r, f"source {s.get('id')}", s, ["id", "title", "publisher", "homepage", "license", "description", "vintage", "files"]):
            continue
        ids.add(s["id"])
        if not s["files"]:
            r.warn(f"source {s['id']}: no files recorded")
        for f in s["files"]:
            if not re.fullmatch(r"[0-9a-f]{64}", f.get("sha256", "")):
                r.fail(f"source {s['id']}: file {f.get('file')} has no sha256")
    r.ok(f"sources.json: {len(ids)} sources")
    return ids


def quality(r: Report, ctx, docs) -> None:
    """Data quality: the lens hexes carry the census density, towns and zones agree."""
    cities, counties = docs.get("cities.json"), docs.get("counties.json")
    if isinstance(cities, list) and isinstance(counties, dict) and "population" in counties["columns"]:
        k = counties["columns"].index("population")
        zone_pop = {row[counties["columns"].index("zone")]: row[k] for row in counties["rows"]}
        states = docs.get("states.json") or []
        muni_pop = {s.get("abbr"): s.get("population") for s in states if isinstance(s, dict)}
        for c in cities:
            if c.get("scope") == "municipality":
                parts = [muni_pop.get(a) for a in c.get("states") or []]
                want = sum(parts) if parts and None not in parts else None
                if want != c["population"]:
                    r.fail(f"town {c['id']}: population {c['population']} differs from its municipality ({want})")
                continue
            tot = sum(zone_pop.get(z) or 0 for z in c.get("zones", []))
            if tot != c["population"]:
                r.fail(f"town {c['id']}: population {c['population']} differs from its zones ({tot})")
        r.ok("towns: population equals the sum of their census zones, or their municipality's figure")
    if ctx and ctx.get("owner"):
        land = sum(1 for o in ctx["owner"] if o >= 0)
        states = docs.get("states.json") or []
        official = sum(s.get("area_km2") or 0 for s in states if isinstance(s, dict))
        r.note(f"{land} land hexes of Qatar ({land * 0.4157:.0f} km2 of hexes; the 8 municipalities cover "
               f"{official:,.0f} km2 in the census 2020 table of the National Planning Council)")


def _load(r: Report, web_dir: Path, name: str, required: bool):
    p = web_dir / name
    if not p.exists():
        (r.fail if required else r.note)(f"{name}: missing" + ("" if required else " (optional, skipped)"))
        return None
    try:
        return json.loads(p.read_text())
    except ValueError as exc:
        r.fail(f"{name}: invalid JSON ({exc})")
        return None


LEVELS = ("PASS", "NOTE", "WARN", "FAIL")


def builder_checks() -> list[tuple[str, object]]:
    """(builder module name, check function) for every pipeline/build module that defines check(web_dir).

    Helpers without build() count too, so a module can check a file another builder writes.
    """
    import importlib
    import pkgutil

    from . import build as build_pkg

    out = []
    for m in sorted(pkgutil.iter_modules(build_pkg.__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"{build_pkg.__name__}.{m.name}")
        fn = getattr(mod, "check", None)
        if callable(fn):
            out.append((m.name, fn))
    return out


def run_builder_checks(r: Report, web_dir: Path, checks=None) -> None:
    """Run each builder's check(web_dir) and add its lines to the report (prefixed with the builder name)."""
    checks = builder_checks() if checks is None else checks
    if not checks:
        return
    r.section("builder checks")
    for name, fn in checks:
        try:
            lines = fn(web_dir) or []
        except Exception as exc:  # a broken check must not hide the rest of the report
            r.fail(f"{name}: check() raised {type(exc).__name__}: {exc}")
            continue
        for item in lines:
            try:
                level, msg = item
            except (TypeError, ValueError):
                r.fail(f"{name}: check() returned {item!r}, expected (level, message)")
                continue
            level = str(level).upper()
            if level not in LEVELS:
                r.fail(f"{name}: unknown level {level!r} for: {msg}")
                continue
            r._add(level, f"{name}: {msg}")



def run(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM, quiet: bool = False, builder_checks_=None) -> Report:
    """Run every check and return the report.

    builder_checks_: None = discover the builder check() functions (part 3); a list of (name, fn) to run those
    instead; [] to skip part 3.
    """
    r = Report(quiet)
    r.section("contracts (docs/DATA_CONTRACTS.md)")
    docs = {name: _load(r, web_dir, name, True) for name in REQUIRED}
    docs.update({name: _load(r, web_dir, name, False) for name in OPTIONAL})
    ctx = check_world(r, docs["world.json"]) if docs["world.json"] is not None else None
    source_ids = check_sources(r, docs["sources.json"]) if docs["sources.json"] is not None else None
    if docs["nation.json"] is not None:
        check_nation(r, docs["nation.json"])
    if docs["cities.json"] is not None:
        check_cities(r, docs["cities.json"], ctx)
    if docs["states.json"] is not None:
        check_states(r, docs["states.json"], ctx)
    if docs["lenses.json"] is not None:
        check_lenses(r, docs["lenses.json"], ctx, source_ids)
    if docs["counties.json"] is not None:
        check_counties(r, docs["counties.json"], ctx)
    if docs["resources.json"] is not None:
        check_resources(r, docs["resources.json"], ctx, source_ids)
    r.section("data quality")
    quality(r, ctx, docs)
    run_builder_checks(r, web_dir, builder_checks_)
    return r


def main(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM) -> int:
    r = run(web_dir, interim_dir)
    print(f"\ncheck: {r.count('PASS')} pass, {r.count('WARN')} warn, {r.count('FAIL')} fail")
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
