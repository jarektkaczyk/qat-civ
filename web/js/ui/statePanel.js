import { css } from "../color.js";
import { esc, popShort } from "../format.js";
import { isCapital } from "../world.js";
import { t, int } from "../i18n.js";
import { factsHtml, popLine, showPanel } from "./infoPanel.js";

/**
 * Opens the panel for state `idx` (a municipality: index into world.json states / states.json).
 * ctx: {w, nation, states (states.json or null), cities, onClose, onPedia, onCity(city)}
 */
export function openStatePanel(idx, ctx) {
  const { w } = ctx;
  const geo = w.raw.states[idx] || {};
  let st = ctx.states?.[idx];
  if (st && geo.fips && st.fips && st.fips !== geo.fips) st = ctx.states.find((s) => s.fips === geo.fips);
  st = st || { ...geo };
  const name = st.name || geo.name || t("Municipality");
  const abbr = st.abbr || geo.abbr || "";

  const cities = (ctx.cities || []).filter((c) => (c.states || []).includes(abbr)).slice(0, 8);
  const cityRows = cities.length
    ? `<div class="city-list">${cities
        .map((c) => `<button class="city-row" data-city="${esc(c.id)}" title="${esc(c.full || c.name)}">
            <span class="cr-name">${isCapital(c) ? "\u2605 " : ""}${esc(c.name)}</span>
            <span class="cr-pop">${popShort(c.population)}${c.population_year ? ` <span class="muted">${esc(String(c.population_year))}</span>` : ""}</span><span class="cr-go" aria-hidden="true">\u203a</span></button>`)
        .join("")}</div>`
    : `<p class="muted">${esc(t("No towns in this municipality's data."))}</p>`;
  const zones = (st.zones || [])
    .map((z) => `<div class="stat-row"><span class="sl">${esc(t("Zone {n}", { n: z.zone }))} \u00b7 ${esc(z.name)}</span><span><b>${z.population == null ? "-" : int(z.population)}</b></span></div>`)
    .join("");
  const facts = [
    { label: "Area", value: st.area_km2, format: "float", unit: "km2" },
    { label: "Residents per km2", value: st.density, format: "int" },
    ...(st.facts || []),
  ];
  showPanel({
    kind: "state",
    stripe: css(w.stateColor[idx] || [190, 190, 190]),
    title: name,
    sub: `${esc((st.capitals || []).map((c) => c.name).join(", ") || abbr)}`,
    headExtra: st.population != null ? popLine(st) : "",
    sections: [
      { title: t("At a glance"), html: factsHtml(facts) },
      zones && { title: st.zones_year ? t("Largest census zones in {year}", { year: String(st.zones_year) }) : t("Largest census zones"), html: zones },
      { title: t("Towns"), html: cityRows },
    ],
    foot: "",
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelectorAll("[data-city]").forEach((b) => {
        b.onclick = () => {
          const c = ctx.cities.find((x) => x.id === b.dataset.city);
          if (c) ctx.onCity(c);
        };
      });
    },
  });
}
