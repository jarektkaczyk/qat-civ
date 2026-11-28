import { css } from "../color.js";
import { esc } from "../format.js";
import { t, num, int } from "../i18n.js";
import { isCapital } from "../world.js";
import { factsHtml, popLine, growthSpan, showPanel, hidePanel } from "./infoPanel.js";

/**
 * ctx: {w, nation, onClose, onPedia, onState(stateIndex)}
 */
export function openCityPanel(city, ctx) {
  const { w } = ctx;
  const owner = city.cell != null ? w.raw.owner[city.cell] : -1;
  const col = css(w.stateColor[owner] || [190, 190, 190]);

  // The town's municipalities as links to their panels.
  const states = (city.states || [])
    .map((abbr) => ({ abbr, i: w.raw.states.findIndex((s) => s.abbr === abbr) }))
    .map(({ abbr, i }) => (i >= 0 && ctx.onState
      ? `<button class="chip" data-state="${i}" title="${esc(t("Open {name}", { name: w.raw.states[i].name }))}">${esc(abbr)}</button>`
      : `<span class="chip">${esc(abbr)}</span>`))
    .join("");

  // A city of several municipalities (Doha) has no area or density of its own: those rows are left out.
  const facts = [
    { label: "Area", value: city.area_km2, format: "float", unit: "km2" },
    { label: "Residents per km2", value: city.density, format: "int" },
  ].filter((f) => f.value != null);
  const zones = (city.zones || []).length;
  showPanel({
    kind: "city",
    stripe: col,
    title: city.name,
    kindLabel: city.kind === "city" ? t("Capital") : t("Town"),
    titleHtml: `${isCapital(city) ? `<span class="cap" title="${esc(t("Capital of Qatar"))}">\u2605</span> ` : ""}${esc(city.name)}`,
    sub: `${esc(city.full || "")}${states ? `<div class="chips">${states}</div>` : ""}`,
    headExtra: popLine(city, growthSpan(city)),
    sections: [
      facts.length && { title: t("At a glance"), html: factsHtml(facts) },
      zones && { title: t("Census zones"), html: `<p class="muted">${esc(t.plural(zones, { one: "{n} census zone: {list}", other: "{n} census zones: {list}" }, { n: int(zones), list: (city.zones || []).slice(0, 12).join(", ") + (zones > 12 ? ", ..." : "") }))}</p>` },
    ],
    foot: "",
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelectorAll("[data-state]").forEach((b) => (b.onclick = () => ctx.onState(+b.dataset.state)));
    },
  });
}

export const closeCityPanel = hidePanel;
