# Data contracts

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Coordinates are map km: Albers equal-area
times `MAP_SCALE` (12.5), origin top-left, y down. Per-cell arrays have length `grid.cols * grid.rows`, index
`row * cols + col` (pointy-top, odd-r, `pipeline/core/hexgrid.py` and `web/js/hex.js`). `null` means "no data", never `0`.

## Pipeline conventions

* Sources (`pipeline/sources/*.py`) are found automatically: a `Source` subclass with `info = SourceInfo(...)`. `process()` returns a dict with
  optional `vintage` and `_files` (raw files used; the Almanac cites only those). Downloads go through `Source.download()`.
* Builders (`pipeline/build/*.py`) are found automatically: `REQUIRES`, `PRODUCES`, `build()`, optional `check(web_dir)` returning
  `(PASS|NOTE|WARN|FAIL, message)` lines. A missing output is a NOTE.
* The `_world` interim holds `grid`, `projection`, `owner`, `county`, `county_samples`, `states` (COD-AB municipality codes), `counties` (zone codes),
  `zones` (zone numbers, same order), `water`, `cover`, `pct`, `elev`.
* Dates in `web/data` are ISO text. Money would be QAR (no builder writes money).

## world.json

`version 2`, `grid {radius, cols, rows}`, `width`, `height`, `margin`, `projection {min_x, max_y, margin, scale, lat1, lat2, lat0, lon0}`,
per-cell arrays `owner` (-1 water, -2 foreign land, >= 0 municipality index), `county` (zone index or -1), `elev`, `elev_max`, `water`
(0 land, 1 open sea, 2 coastal water, 3 lake: not used), `relief` (0 flat, 1 hills, 2 mountains), `cover` (fixed ids 0-11), `pct` (share of the
hex per cover group, 0-100), `tables`, `states` `[{fips, abbr, name, code}]`, `counties` `[{geoid, zone, name, name_ar, state, type}]`,
`rivers`, `lakes` and `spits` (all empty: the coast vector is `coast.json`). `counties` carry `short`, the display name shown on the map for a long official name.

## states.json, counties.json, cities.json, nation.json

* `states.json`: one entry per municipality in world order: `fips, abbr, name, population, population_year, census_population, census_year, area_km2, density, capitals, facts[{key, label, value, format}], zones[...], zones_year, zone_count`. `population` is the newest yearly figure (Labour Force Survey); `census_population` adds up to the census total. `area_km2` is the official area of the census 2020 municipality table (total 11,636.8154 km2).
* `counties.json`: `{vintage, fields[{key, label, format, unit, higher_is, source, description, level, group}], columns, rows}`, one row per zone in world order. Municipality-level columns repeat the municipality value.
* `cities.json`: towns sorted by population: `id, name, full, states, kind, capital, x, y, cell, scope, population, population_year, area_km2, density, growth, growth_years, zones, rule, footprint`. With `scope` "zones" the population is the census population of `zones`; with `scope` "municipality" it is the sum of the newest yearly figures of the municipalities in `states` (Doha: Doha and Al Rayyan). `growth` is the census change 2015-2020: over the zones with both counts, or over the official municipality totals for a `scope` "municipality" town. `area_km2` comes from the official tables (zones: census 2015, whole km2; municipalities: census 2020) and is `null` for a town of several municipalities (Doha), with `density` `null` too.
* `nation.json`: `{vintage, year, population_date, years, nation{population, census_population, municipalities_population}, stats[{key, label, value, format, color, icon, description, method}], home{x0,y0,x1,y1}, yields: [], industries: {}}`. `population` is the newest monthly total (`population_date` "YYYY-MM"). `home` is the opening view (Doha).

## lenses.json

`{vintage, groups, lenses[]}`. A lens: `id, group, name, short_name?, icon, emoji, unit, format (int|pct|float|years), scale (log|linear), domain, ramp, higher_is, source, description, note, method, values[]`.
`description` and `note` are the only text on the map surface (what it shows, the unit level). `method` goes to the Almanac. `values` has one entry per hex, `null` outside the lens's area.

## Optional files

* `energy.json` (builder `energy`): `version, iso3, techs, years, srcs, sources, vintage, coverage, plants {columns, rows}, national, recent, units, rules`. Rows are `[x, y, tech, mw, start, end, operating, src, name, cell, tz]`; `mw` is `null` when unknown. `national` is the Ember yearly series (capacity GW, share, TWh) and `recent` the newest 12 months of the monthly series (`null` when none). `units` sums the operating plants per municipality code. The two lenses `energy_capacity` and `energy_solar_wind` are added to `lenses.json` by the same builder. There is no `resources.json`.
* Removed: `resources.json` (the optional contract line is gone). Plants of 100 MW or more were its content.
* `infrastructure.json`: `roads [[cellA, cellB, class, name]]` (class 0 motorway and trunk, 1 primary and secondary), `rail [[cellA, cellB, tier]]` (tier 0 metro, 1 tram and light rail), `ports`, `airports`, `areas` (`{id, kind: airport|port|dock, name, rings, site}`), `lines` (`{kind: runway|pier|breakwater, pts}`), `road_lines` (`{cls 0|1, name, pts}`) and `rail_lines` (`{tier 0|1, name, pts}`) as true lines in map km that the browser draws instead of the hex links (so roads do not wave between hexes), `rules`, `vintage`, `sources`.
* `wonders.json`: landmarks with `rule`, `kind`, `motif`, `cell`, `ref`; the rules are in the file. Mosques are never listed.
* `coast.json`: `{vintage, sources, polygons: [[ring...]], rules}`; each ring is a flat `[x0, y0, x1, y1, ...]` in map km, from the OpenStreetMap land polygons. The browser paints land over sea hexes and sea over land hexes from it.
* `timeline.json` (residents per km2 and change since 2015, 2015-2025) and `builtup.json` (built-up share, 1975-2020): `{dates, labels, lens_dates, scale, cells, <lens id>: [[int|null]]}`; values are for `cells` only, as integers (`scale` divides them).
* `sources.json`: `[{id, title, publisher, homepage, license, description, used_for, vintage, files[{file, url, retrieved, sha256, bytes}]}]`.

## Motion layers

The motion engine (`web/js/ext/motion/`) and its contract are unchanged from the Poland fork: `app.motion.register({id, axis, range, ...})`. The year-axis time-lapse lenses are registered by `web/js/ext/timeline/index.js` (`population`, `builtup`).

## Browser

`window.__app` and the extension API are documented at the top of `web/js/main.js` and `web/js/app/api.js`. Extensions: `motion`, `advisors`, `zones` (zone outlines and names), `layers`, `timeline`, `timelapse`.
