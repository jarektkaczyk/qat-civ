import { esc, compact, int } from "../format.js";
import { icon } from "./icon.js";
import { t } from "../i18n.js";

// The national figures in the top bar: nation.json "stats" ([{key, label, value, format, color, icon, description}]).
export function renderTopbar(nation) {
  const fmt = (s) => (s.value == null ? "-" : s.format === "compact" ? compact(s.value) : int(s.value));
  const items = (nation.stats || []).map((s) => `<span class="yield" title="${esc(`${t(s.label)}: ${t(s.description || "")}`)}" aria-label="${esc(`${t(s.label)}: ${fmt(s)}`)}">
      <span class="ico" style="color:${esc(s.color)}">${icon(s.icon, "\u2022", { size: 17 })}</span><span style="color:${esc(s.color)}">${esc(fmt(s))}</span><span class="lbl muted">${esc(t(s.label))}</span></span>`);
  const el = document.getElementById("yields");
  el.innerHTML = items.join("");
  const check = () => el.classList.toggle("clipped", el.scrollWidth > el.clientWidth + 1);
  if (typeof ResizeObserver === "function") new ResizeObserver(check).observe(el);
  check();
  watchBarOverflow(document.getElementById("topbar"));
}

// Phones scroll the whole bar sideways. Mark which ends have more to show (.more-l / .more-r) so CSS can fade them.
function watchBarOverflow(bar) {
  if (!bar || bar.dataset.overflowWatch) return;
  bar.dataset.overflowWatch = "1";
  let raf = 0;
  const update = () => {
    raf = 0;
    const max = bar.scrollWidth - bar.clientWidth;
    bar.classList.toggle("more-l", max > 1 && bar.scrollLeft > 1);
    bar.classList.toggle("more-r", max > 1 && bar.scrollLeft < max - 1);
  };
  const queue = () => { if (!raf) raf = requestAnimationFrame(update); };
  bar.addEventListener("scroll", queue, { passive: true });
  addEventListener("resize", queue);
  if (typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(queue);
    ro.observe(bar);
    for (const child of bar.children) ro.observe(child);
  }
  if (typeof MutationObserver === "function") new MutationObserver(queue).observe(bar, { childList: true, subtree: true });
  queue();
}
