// The advisors' data model: "levels" (zones, municipalities, towns) of rows with typed fields, plus the links between
// rows and the hex map (row -> highlight cells, bounding box).
//
//   level = {id, label, noun, rows: [row], fields: [field], field(key), value(row, key)}
//   row   = {key, name, sub, full, level, cells, box, v: {fieldKey: value}}
//   field = {key, label, format, unit, source (an id or a list of ids), description, lens?, group}
import { frameBox } from "./frame.js";
import { t } from "../../../i18n.js";

const fin = Number.isFinite;

export function buildData(app) {
  const { cities = [], states = [], nation = {}, counties, lenses } = app.data;
  const w = app.w;
  const grid = w.grid;
  const owner = w.raw.owner;
  const countyOf = w.raw.county || [];
  const n = grid.size;
  const lensIds = new Set((lenses?.lenses || []).map((l) => l.id));
  // counties.json metric -> lens id (the lens that colours the same figure)
  const LENS_OF = {
    density: "density", women_per_100_men: "women_per_100_men", growth: "growth", apartment_share: "apartments",
    villa_share: "villas", construction_share: "construction", sewage_share: "sewer", electricity_gwh_km2: "electricity",
    water_dam3_km2: "water", electricity_growth: "electricity_growth", non_qatari_share: "non_qatari", median_age: "age",
    household_size: "household", establishments_per_1000: "establishments",
  };

  const stateCells = new Map(), zoneCells = new Map();
  for (let i = 0; i < n; i++) {
    if (!(owner[i] >= 0)) continue;
    if (!stateCells.has(owner[i])) stateCells.set(owner[i], []);
    stateCells.get(owner[i]).push(i);
    const c = countyOf[i];
    if (c >= 0) {
      if (!zoneCells.has(c)) zoneCells.set(c, []);
      zoneCells.get(c).push(i);
    }
  }
  const boxOf = (cells) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const i of cells) {
      const x = grid.cx(i), y = grid.cy(i);
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    return { x0: x0 - grid.R, y0: y0 - grid.R, x1: x1 + grid.R, y1: y1 + grid.R };
  };

  const F = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || t("People") });
  const level = (id, label, noun, rows, fields) => {
    const byKey = new Map(fields.map((f) => [f.key, f]));
    return { id, label, noun, rows, fields, field: (k) => byKey.get(k), value: (row, k) => row.v[k] ?? null, byKey: new Map(rows.map((r) => [r.key, r])) };
  };

  // --- zones (counties.json) -------------------------------------------------------------------------------------
  const cols = counties?.columns || [];
  const col = Object.fromEntries(cols.map((k, j) => [k, j]));
  const stateName = new Map(states.map((s) => [s.abbr, s.name]));
  const zoneFields = (counties?.fields || []).map((f) => F(f.key, t(f.label), f.format, { unit: f.unit, source: f.source, description: f.description, lens: lensIds.has(LENS_OF[f.key]) ? LENS_OF[f.key] : null, group: t(f.group || "People") }));
  const zoneRows = (counties?.rows || []).map((r, i) => {
    const v = {};
    for (const f of zoneFields) v[f.key] = r[col[f.key]] ?? null;
    const cells = zoneCells.get(i) || [];
    return { key: r[col.geoid], name: r[col.name], sub: stateName.get(r[col.state]) || r[col.state], full: `${t("Zone {n}", { n: r[col.zone] })} ${r[col.name]}, ${stateName.get(r[col.state]) || r[col.state]}`, level: "zones", ref: i, cells, box: cells.length ? boxOf(cells) : null, v };
  }).filter((r) => r.cells.length);

  // --- municipalities --------------------------------------------------------------------------------------------
  const stateFields = [
    F("population", t("Residents, {year}", { year: String(states[0]?.population_year ?? "") }), "int", { unit: t("people"), source: "qa_portal" }),
    F("census_population", t("Residents, census 2020"), "int", { unit: t("people"), source: "qa_census2020" }),
    F("area_km2", t("Area"), "float", { unit: "km2", source: "qa_portal" }),
    F("density", t("Residents per km2, {year}", { year: String(states[0]?.population_year ?? "") }), "int", { unit: t("people per km2"), source: "qa_portal" }),
    F("non_qatari_share", t("Non-Qatari residents (aged 10+), 2020"), "pct", { source: "qa_census2020", lens: "non_qatari" }),
    F("median_age", t("Median age, 2020"), "float", { unit: t("years"), source: "qa_census2020", lens: "age" }),
    F("household_size", t("People per household, 2020"), "float", { source: "qa_census2020", lens: "household" }),
    F("establishments", t("Establishments per 1,000 residents, 2020"), "float", { source: "qa_census2020", lens: "establishments" }),
  ];
  const stateRows = states.map((s, i) => {
    const f = Object.fromEntries((s.facts || []).map((x) => [x.key, x.value]));
    const cells = stateCells.get(i) || [];
    return { key: s.abbr, name: s.name, sub: t("Municipality"), full: s.name, level: "states", ref: i, cells, box: cells.length ? boxOf(cells) : null,
      v: { population: s.population, census_population: s.census_population, area_km2: s.area_km2, density: s.density, non_qatari_share: f.non_qatari_share ?? null, median_age: f.median_age ?? null, household_size: f.household_size ?? null, establishments: f.establishments ?? null } };
  });

  // --- towns -----------------------------------------------------------------------------------------------------
  const townFields = [
    // A town's population is the census 2020 count of its zones, or the newest yearly figure of its municipalities.
    F("population", t("Residents"), "int", { unit: t("people"), source: ["qa_census2020", "qa_portal"] }),
    F("population_year", t("Year of the figure"), "text", {}),
    F("area_km2", t("Area"), "float", { unit: "km2", source: "qa_portal" }),
    F("density", t("Residents per km2"), "int", { unit: t("people per km2"), source: "qa_portal" }),
    F("growth", t("Population change 2015-2020"), "signed", { source: "qa_portal", lens: "growth" }),
  ];
  const townRows = cities.map((c) => ({ key: c.id, name: c.name, sub: c.full, full: c.full, level: "towns", ref: c.id, cells: c.footprint || [c.cell], box: boxOf(c.footprint?.length ? c.footprint : [c.cell]), city: c,
    v: { population: c.population, population_year: c.population_year == null ? null : String(c.population_year), area_km2: c.area_km2, density: c.density, growth: c.growth } }));

  const levels = {
    zones: level("zones", t("Census zones"), t("zone"), zoneRows, zoneFields),
    states: level("states", t("Municipalities"), t("municipality"), stateRows, stateFields),
    towns: level("towns", t("Towns"), t("town"), townRows, townFields),
  };
  return { levels, nation, get sources() { return app.data.sources || []; }, source: (id) => (app.data.sources || []).find((x) => x.id === id), app };
}

/** A map highlight for some rows of a level. */
export function rowsHighlight(level, rows, opts = {}) {
  const cells = new Set();
  for (const r of rows) for (const c of r.cells || []) cells.add(c);
  return { cells, dimOthers: !!opts.dim, color: opts.color, label: opts.label || (rows.length === 1 ? rows[0].name : "") };
}

export const focusRows = (app, rows) => {
  const b = rows.filter((r) => r.box).reduce((a, r) => (a ? { x0: Math.min(a.x0, r.box.x0), y0: Math.min(a.y0, r.box.y0), x1: Math.max(a.x1, r.box.x1), y1: Math.max(a.y1, r.box.y1) } : { ...r.box }), null);
  if (b) frameBox(app, b);
};
export const extendData = (d) => d;
