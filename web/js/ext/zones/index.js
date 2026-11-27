// Census zone outlines and names: a static layer that draws a thin line wherever two neighbouring hexes belong to
// different census zones, and the zone's name (or number) inside it once the zone is big enough on screen.
// Zones come from world.json: `county[cell]` indexes `counties` ({geoid, zone, name, state}).
import { t } from "../../i18n.js";

const FONT = '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif';

export function install(app) {
  const { w } = app;
  const g = w.grid;
  const { owner, county, counties } = w.raw;
  const n = g.size;

  // Edges between hexes of different zones (both in Qatar). d = 0 E, 1 SE, 2 SW covers every pair once.
  const segs = [];
  for (let i = 0; i < n; i++) {
    const ci = county[i];
    if (owner[i] < 0 || ci < 0) continue;
    for (let d = 0; d < 3; d++) {
      const j = g.neighbour(i, d);
      if (j < 0 || owner[j] < 0 || county[j] === ci || county[j] < 0) continue;
      const [ax, ay] = g.corners[d], [bx, by] = g.corners[(d + 1) % 6];
      const cx = g.cx(i), cy = g.cy(i);
      segs.push(cx + ax, cy + ay, cx + bx, cy + by);
    }
  }

  // Label anchor per zone: the hex deepest inside it (farthest from a zone edge), and the zone's size in hexes.
  const dist = new Int16Array(n).fill(-1);
  const queue = new Int32Array(n);
  let qh = 0, qt = 0;
  const size = new Int32Array(counties.length);
  for (let i = 0; i < n; i++) {
    if (county[i] < 0) continue;
    size[county[i]]++;
    for (let d = 0; d < 6; d++) {
      const j = g.neighbour(i, d);
      if (j < 0 || county[j] !== county[i]) { dist[i] = 0; queue[qt++] = i; break; }
    }
  }
  while (qh < qt) {
    const i = queue[qh++];
    for (let d = 0; d < 6; d++) {
      const j = g.neighbour(i, d);
      if (j >= 0 && dist[j] < 0 && county[j] === county[i]) { dist[j] = dist[i] + 1; queue[qt++] = j; }
    }
  }
  const anchor = new Int32Array(counties.length).fill(-1);
  for (let i = 0; i < n; i++) {
    const c = county[i];
    if (c >= 0 && (anchor[c] < 0 || dist[i] > dist[anchor[c]])) anchor[c] = i;
  }
  const labels = [];
  counties.forEach((z, c) => {
    if (anchor[c] < 0) return;
    labels.push({ c, x: g.cx(anchor[c]), y: g.cy(anchor[c]), width: Math.max(1, dist[anchor[c]] + 1) * 2 * g.W * 0.9, size: size[c], zone: z });
  });

  const visible = () => true;
  app.registerStaticLayer({
    id: "zones", z: 52, minRpx: 3, visible, sig: () => "z",
    draw(ctx, vp, world, o) {
      const s = vp.s;
      const lens = !!o.lens;
      ctx.lineCap = "round";
      ctx.strokeStyle = lens ? "rgba(20,14,8,.55)" : "rgba(70,44,20,.5)";
      ctx.lineWidth = Math.max(0.7, Math.min(2.2, o.Rpx * 0.07)) / s;
      ctx.beginPath();
      for (let k = 0; k < segs.length; k += 4) {
        const x0 = segs[k], y0 = segs[k + 1], x1 = segs[k + 2], y1 = segs[k + 3];
        if (Math.max(x0, x1) < vp.x0 || Math.min(x0, x1) > vp.x1 || Math.max(y0, y1) < vp.y0 || Math.min(y0, y1) > vp.y1) continue;
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
      }
      ctx.stroke();
    },
  });

  app.registerStaticLayer({
    id: "zone-names", z: 58, minRpx: 7, visible, sig: () => "zn",
    draw(ctx, vp, world, o) {
      const s = vp.s;
      // Names, once a zone is wide enough on screen. Whole names only (the short display name of a long official
      // name); a label that does not fit its zone, or the visible map, is not drawn. No bare numbers.
      if (o.Rpx < 7) return;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineJoin = "round";
      const placed = [];
      // One label per name, at its largest piece; no "Zone 19" labels (a bare number is not a name); no label for the
      // airport zones (the airport is drawn as an area with its own name).
      const best = new Map();
      for (const L of labels) {
        const nm = L.zone.short || L.zone.name;
        if (/^Zone\s*\d*$/i.test(nm) || /airport/i.test(nm)) continue;
        if (!best.has(nm) || L.size > best.get(nm).size) best.set(nm, L);
      }
      const order = [...best.values()].sort((a, b) => b.size - a.size);
      for (const L of order) {
        const sx = (L.x - vp.x0) * s, sy = (L.y - vp.y0) * s;
        const widthPx = L.width * s;
        const text = L.zone.short || L.zone.name;
        let px = 15;
        ctx.font = `600 ${px}px ${FONT}`;
        let tw = ctx.measureText(text).width;
        if (tw > widthPx * 0.92) {
          px = Math.floor((15 * widthPx * 0.92) / tw);
          if (px < 9) continue;
          ctx.font = `600 ${px}px ${FONT}`;
          tw = ctx.measureText(text).width;
        }
        const hw = tw / 2 + 3, hh = px * 0.6;
        // would be cut by the edge of the screen (the cached map reaches 160 px further, so test the camera itself)
        const cv = app.cam.view(), ex = (L.x - cv.x0) * app.cam.scale, ey = (L.y - cv.y0) * app.cam.scale;
        if (ex - hw < 2 || ex + hw > app.cam.w - 2 || ey - hh < 46 || ey + hh > app.cam.h - 2) continue;
        if (placed.some((p) => sx - hw < p[2] && p[0] < sx + hw && sy - hh < p[3] && p[1] < sy + hh)) continue;
        placed.push([sx - hw, sy - hh, sx + hw, sy + hh]);
        ctx.save();
        ctx.translate(L.x, L.y);
        ctx.scale(1 / s, 1 / s);
        ctx.lineWidth = 3;
        ctx.strokeStyle = "rgba(25,18,10,.65)";
        ctx.fillStyle = "rgba(255,246,222,.92)";
        ctx.strokeText(text, 0, 0);
        ctx.fillText(text, 0, 0);
        ctx.restore();
      }
    },
  });
}
