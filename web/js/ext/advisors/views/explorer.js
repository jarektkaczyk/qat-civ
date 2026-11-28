// The Cartographer: any column of the census zones, municipalities or towns as a sortable table, linked to the map.
import { esc, fin } from "../core/util.js";
import { fmtCell, fmtValue } from "../core/fmt.js";
import { createTable } from "../core/table.js";
import { section, segmented, selectBox, sourcesHtml, frameBtn } from "../core/view.js";
import { rowsHighlight, focusRows } from "../core/data.js";
import { t } from "../../../i18n.js";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const levels = data.levels;
  let levelId = "zones";
  let fieldKey = "density";
  let table = null;
  const root = document.createElement("div");
  el.appendChild(root);

  const cur = () => levels[levelId];
  const field = () => cur().field(fieldKey) || cur().fields[0];

  function lensBtn() {
    const f = field();
    return f.lens ? `<button type="button" class="adv-mini" data-lens="${esc(f.lens)}">${esc(t("Show on the map"))}</button>` : "";
  }

  function draw() {
    root.innerHTML = "";
    const L = cur();
    if (!L.field(fieldKey)) fieldKey = L.fields.find((f) => f.key === "density")?.key || L.fields[0].key;
    const head = document.createElement("div");
    head.className = "adv-controls";
    root.appendChild(head);
    segmented(head, { label: t("Level"), value: levelId, options: Object.values(levels).map((l) => ({ value: l.id, label: l.label })), onChange: (v) => { levelId = v; draw(); } });
    selectBox(head, { label: t("Column"), value: fieldKey, options: L.fields.map((f) => ({ value: f.key, label: f.label })), onChange: (v) => { fieldKey = v; draw(); } });
    const f = field();
    const sec = section(root, { title: `${L.label}: ${f.label}`, note: f.description || "" });
    const host = document.createElement("div");
    sec.appendChild(host);
    const actions = document.createElement("div");
    actions.innerHTML = `${lensBtn()} ${frameBtn()}`;
    sec.appendChild(actions);
    const vals = L.rows.map((r) => L.value(r, f.key)).filter(fin);
    const max = vals.length ? Math.max(...vals.map(Math.abs)) : 1;
    table = createTable(host, {
      caption: L.label,
      search: t("Search"),
      rows: L.rows,
      rank: true,
      sort: { key: f.key, dir: "desc" },
      columns: [
        { key: "name", label: t("Name"), align: "l", value: (r) => r.name, text: (r) => r.name },
        { key: f.key, label: f.label, align: "r", width: "1fr", value: (r) => L.value(r, f.key), text: (r) => fmtCell(f.format, L.value(r, f.key), f.unit), bar: { max, color: "#c9a45c" } },
        ...(f.key !== "population" ? [{ key: "population", label: t("Residents"), align: "r", width: "0.8fr", value: (r) => L.value(r, "population"), text: (r) => fmtCell("int", L.value(r, "population")), hideBelow: 420 }] : []),
      ].filter((c) => c.key !== "population" || L.field("population")),
      onHover: (row) => (row ? link.hover(rowsHighlight(L, [row], { dim: true })) : link.hover(null)),
      onClick: (row) => {
        if (row.city) app.selectCity?.(row.city, { fly: true });
        else focusRows(app, [row]);
      },
    });
    root.appendChild(document.createRange().createContextualFragment(sourcesHtml(data, [].concat(f.source || []).filter(Boolean))));
    root.querySelector("[data-lens]")?.addEventListener("click", (e) => ctx.setLens(e.currentTarget.dataset.lens));
  }
  draw();
  return { destroy() { table?.destroy?.(); } };
}
