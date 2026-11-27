// Shared building blocks for the town and municipality panels (both render into #city-panel).
import { compact, esc, int, pct } from "../format.js";
import { icon } from "./icon.js";
import { t, num } from "../i18n.js";

const panelEl = () => document.getElementById("city-panel");

const FORMATS = {
  pct: (v) => pct(v, v < 0.1 ? 1 : 0),
  years: (v) => t.plural(v, { one: "{n} yr", other: "{n} yrs" }, { n: num(v, 1) }),
  float: (v) => num(v, 1),
  int: (v) => int(v),
};

/** Rows of {label, value, format, unit} (null values are shown as a dash). */
export function factsHtml(facts) {
  return (facts || [])
    .map((f) => `<div class="stat-row"><span class="sl">${esc(t(f.label))}</span><span><b>${
      f.value == null ? "\u2013" : (FORMATS[f.format] || FORMATS.int)(f.value)}</b>${f.unit ? `<span class="cmp">${esc(t(f.unit))}</span>` : ""}</span></div>`)
    .join("");
}

// " \u00b7 +3.4% 2015-2025" from growth / growth_years, empty when growth is missing (null means "not measured").
export function growthSpan(o) {
  if (!Number.isFinite(o?.growth)) return "";
  const yrs = Array.isArray(o.growth_years) && o.growth_years.length === 2 ? o.growth_years : null;
  const p = (g) => `${g >= 0 ? "+" : "\u2212"}${num(Math.abs(g * 100), 1)}%`;
  const period = yrs ? `${yrs[0]}\u2013${yrs[1]}` : t("the last few years");
  const tip = t("Modelled population change {period}: {change}", { period, change: p(o.growth) });
  return ` \u00b7 <span class="growth ${o.growth >= 0 ? "good" : "bad"}" title="${esc(tip)}">${p(o.growth)}${
    yrs ? ` <span class="since">${esc(period)}</span>` : ""}</span>`;
}

// The count stays bold: the plural text keeps its {n} and the number goes in after escaping.
const boldCount = (text, v) => esc(text).replace("{n}", `<b>${int(v)}</b>`);
export const popLine = (o, extra = "") =>
  `<div class="cp-pop">${icon("pop", "\u{1F465}", { size: 16 })} ${boldCount(t.plural(o.population, { one: "{n} resident", other: "{n} residents" }, { n: "{n}" }), o.population)}${
    o.population_year ? ` <span class="muted">${esc(t("in {year}", { year: String(o.population_year) }))}</span>` : ""}${extra}</div>`;

/**
 * Fill and show the panel.
 * spec: {kind: "city"|"state", stripe, title, sub, headExtra, sections: [{title, html}], foot, onClose, onPedia, wire(panel)}
 */
export function showPanel(spec) {
  const panel = panelEl();
  panel.dataset.kind = spec.kind;
  const kindLabel = spec.kindLabel || (spec.kind === "state" ? t("Municipality") : t("Town"));
  panel.setAttribute("aria-label", `${kindLabel}: ${spec.title}`);
  panel.innerHTML = `
    <div class="sheet-grip" aria-hidden="true"></div>
    <div class="cp-head">
      <div class="stripe" style="background:${spec.stripe}"></div>
      <button class="icon-btn cp-close" aria-label="${esc(t("Close panel (Esc)"))}" title="${esc(t("Close (Esc)"))}">${icon("close", "\u2715", { size: 13 })}</button>
      <div class="cp-kind">${esc(kindLabel)}</div>
      <h2 class="cp-name">${spec.titleHtml ?? esc(spec.title)}</h2>
      ${spec.sub ? `<div class="cp-full">${spec.sub}</div>` : ""}
      ${spec.headExtra || ""}
    </div>
    ${spec.sections.filter(Boolean).map((s) => `<section class="cp-section"><h3>${esc(s.title)}</h3>${s.html}</section>`).join("")}
    <div class="cp-foot">${spec.foot || ""} <a href="#" data-pedia>${esc(t("Almanac"))}</a></div>`;
  panel.hidden = false;
  panel.scrollTop = 0;
  panel.classList.remove("dragging-sheet");
  panel.style.transform = "";
  document.body.classList.add("panel-open");
  panel.querySelector(".cp-close").onclick = spec.onClose;
  panel.querySelector("[data-pedia]").onclick = (e) => {
    e.preventDefault();
    spec.onPedia?.();
  };
  spec.wire?.(panel);
}

export function hidePanel() {
  const panel = panelEl();
  panel.hidden = true;
  panel.innerHTML = "";
  delete panel.dataset.kind;
  document.body.classList.remove("panel-open");
}

// Bottom-sheet swipe-down to close (mobile). Installed once.
export function installSheetSwipe(onClose) {
  const panel = panelEl();
  let start = null;
  panel.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" || !matchMedia("(max-width: 700px)").matches) return;
    // Only from the grip/head, or anywhere while the sheet is scrolled to the top.
    const fromHead = e.target.closest(".sheet-grip, .cp-head");
    if (!fromHead && panel.scrollTop > 0) return;
    if (e.target.closest("button, a, input")) return;
    start = { y: e.clientY, id: e.pointerId, dy: 0, head: !!fromHead };
  });
  panel.addEventListener("pointermove", (e) => {
    if (!start || e.pointerId !== start.id) return;
    start.dy = Math.max(0, e.clientY - start.y);
    if (start.dy > 6 && (start.head || panel.scrollTop <= 0)) {
      panel.classList.add("dragging-sheet");
      panel.style.transform = `translateY(${start.dy}px)`;
    }
  });
  const end = (e) => {
    if (!start || e.pointerId !== start.id) return;
    const dy = start.dy;
    start = null;
    panel.classList.remove("dragging-sheet");
    panel.style.transform = "";
    if (dy > 80) onClose();
  };
  panel.addEventListener("pointerup", end);
  panel.addEventListener("pointercancel", end);
}
