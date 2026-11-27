// Airports and ports drawn as areas: the aerodrome polygon with its runways (Hamad International, the former Doha
// International), the port areas (Hamad Port, Mesaieed, Ras Laffan with its docks, piers and breakwaters). Data:
// infrastructure.json `areas` and `lines`, in map km. They follow the "Ports & airports" switch of the Map menu.
function pathOf(rings) {
  const p = new Path2D();
  for (const r of rings) {
    p.moveTo(r[0], r[1]);
    for (let k = 2; k < r.length; k += 2) p.lineTo(r[k], r[k + 1]);
    p.closePath();
  }
  return p;
}

export function install(app) {
  let areas = [], lines = [], roadLines = [], railLines = [];
  const prep = (d) => {
    roadLines = d?.road_lines || [];
    railLines = d?.rail_lines || [];
    if (app.mapArt?.model && (roadLines.length || railLines.length)) app.mapArt.model.vector = true;  // the hex-link roads stand down
    areas = (d?.areas || []).map((a) => {
      const xs = a.rings.flatMap((r) => r.filter((_, k) => k % 2 === 0)), ys = a.rings.flatMap((r) => r.filter((_, k) => k % 2 === 1));
      return { ...a, path: pathOf(a.rings), bbox: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] };
    });
    lines = d?.lines || [];
    app.invalidate();
  };
  const ready = () => app.data.infrastructure !== undefined ? Promise.resolve(app.data.infrastructure) : app.loadData("infrastructure");
  ready().then(prep, () => {});
  const on = () => app.mapArt?.on?.hubs !== false;
  const inView = (b, vp) => !(b[2] < vp.x0 || b[0] > vp.x1 || b[3] < vp.y0 || b[1] > vp.y1);

  const strokeLine = (ctx, p) => {
    ctx.moveTo(p[0], p[1]);
    for (let k = 2; k < p.length; k += 2) ctx.lineTo(p[k], p[k + 1]);
  };
  const lineBox = (p) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let k = 0; k < p.length; k += 2) { if (p[k] < x0) x0 = p[k]; if (p[k] > x1) x1 = p[k]; if (p[k + 1] < y0) y0 = p[k + 1]; if (p[k + 1] > y1) y1 = p[k + 1]; }
    return [x0, y0, x1, y1];
  };
  // Roads as true lines: a dark casing, then the surface; class 0 (motorway, trunk) wider than class 1.
  app.registerStaticLayer({
    id: "road-lines", z: 55, minRpx: 2,
    visible: () => app.mapArt?.on?.roads !== false && roadLines.length > 0,
    sig: () => `r${roadLines.length}${app.mapArt?.on?.roads === false ? 0 : 1}`,
    draw(ctx, vp, w, o) {
      const s = vp.s;
      ctx.globalAlpha = o.lens ? 0.55 : 1;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const cls of [1, 0]) {
        const wpx = cls === 0 ? Math.max(1.2, Math.min(7, o.Rpx * 0.16)) : Math.max(0.7, Math.min(4.5, o.Rpx * 0.09));
        const casing = new Path2D(), surface = new Path2D();
        for (const L of roadLines) {
          if (L.cls !== cls) continue;
          const b = L.box || (L.box = lineBox(L.pts));
          if (b[2] < vp.x0 || b[0] > vp.x1 || b[3] < vp.y0 || b[1] > vp.y1) continue;
          const p = new Path2D();
          strokeLine(p, L.pts);
          casing.addPath(p);
        }
        ctx.strokeStyle = "rgba(70,58,40,.75)";
        ctx.lineWidth = (wpx + 1.6) / s;
        ctx.stroke(casing);
        ctx.strokeStyle = cls === 0 ? "#f0e6c8" : "#e4d8b6";
        ctx.lineWidth = wpx / s;
        ctx.stroke(casing);
      }
      ctx.globalAlpha = 1;
    },
  });
  // The Doha Metro (tier 0) and the trams (tier 1): a dark bed, a steel line and a pale dash for the sleepers.
  app.registerStaticLayer({
    id: "rail-lines", z: 56, minRpx: 2,
    visible: () => app.mapArt?.on?.rail !== false && railLines.length > 0,
    sig: () => `l${railLines.length}${app.mapArt?.on?.rail === false ? 0 : 1}`,
    draw(ctx, vp, w, o) {
      const s = vp.s;
      ctx.globalAlpha = o.lens ? 0.7 : 1;
      ctx.lineCap = "butt";
      ctx.lineJoin = "round";
      for (const tier of [1, 0]) {
        const wpx = tier === 0 ? Math.max(1.4, Math.min(6, o.Rpx * 0.12)) : Math.max(1, Math.min(4, o.Rpx * 0.08));
        const path = new Path2D();
        for (const L of railLines) {
          if (L.tier !== tier) continue;
          const b = L.box || (L.box = lineBox(L.pts));
          if (b[2] < vp.x0 || b[0] > vp.x1 || b[3] < vp.y0 || b[1] > vp.y1) continue;
          const p = new Path2D();
          strokeLine(p, L.pts);
          path.addPath(p);
        }
        ctx.strokeStyle = "rgba(30,34,40,.9)";
        ctx.lineWidth = (wpx + 1.8) / s;
        ctx.stroke(path);
        ctx.strokeStyle = tier === 0 ? "#b44a3c" : "#4a8f9c";
        ctx.lineWidth = wpx / s;
        ctx.stroke(path);
        if (o.Rpx > 10) {
          ctx.strokeStyle = "rgba(255,255,255,.75)";
          ctx.lineWidth = Math.max(0.6, wpx * 0.3) / s;
          ctx.setLineDash([6 / s, 6 / s]);
          ctx.stroke(path);
          ctx.setLineDash([]);
        }
      }
      ctx.globalAlpha = 1;
    },
  });

  app.registerStaticLayer({
    id: "site-areas", z: 56.5, minRpx: 3.5,
    visible: () => on() && (areas.length > 0 || lines.length > 0),
    sig: () => `a${areas.length}${on() ? 1 : 0}`,
    draw(ctx, vp, w, o) {
      const s = vp.s;
      ctx.lineJoin = "round";
      ctx.lineCap = "butt";
      for (const a of areas) {
        if (!inView(a.bbox, vp)) continue;
        if (a.kind === "airport") {
          ctx.fillStyle = "rgba(150,150,156,.55)";
          ctx.fill(a.path, "evenodd");
          ctx.strokeStyle = "rgba(60,60,66,.8)";
        } else if (a.kind === "dock") {
          ctx.fillStyle = "rgba(34,80,110,.85)";
          ctx.fill(a.path, "evenodd");
          ctx.strokeStyle = "rgba(220,225,230,.7)";
        } else {
          ctx.fillStyle = "rgba(96,108,122,.28)";
          ctx.fill(a.path, "evenodd");
          ctx.strokeStyle = "rgba(48,58,70,.85)";
        }
        ctx.lineWidth = Math.max(1, Math.min(2.2, o.Rpx * 0.08)) / s;
        ctx.stroke(a.path);
      }
      for (const L of lines) {
        const p = L.pts;
        if (!p || p.length < 4) continue;
        const run = (width, color, dash) => {
          ctx.beginPath();
          ctx.moveTo(p[0], p[1]);
          for (let k = 2; k < p.length; k += 2) ctx.lineTo(p[k], p[k + 1]);
          ctx.setLineDash(dash || []);
          ctx.lineWidth = width / s;
          ctx.strokeStyle = color;
          ctx.stroke();
          ctx.setLineDash([]);
        };
        const x = p[0], y = p[1];
        if (x < vp.x0 - 200 || x > vp.x1 + 200 || y < vp.y0 - 200 || y > vp.y1 + 200) continue;
        if (L.kind === "runway") {
          const wpx = Math.max(2.5, 0.75 * s);  // a runway is about 60 m wide
          run(wpx + 2, "rgba(40,40,44,.9)");
          run(wpx, "#6c6c72");
          run(Math.max(0.8, wpx * 0.08), "rgba(245,245,240,.9)", [10 / s, 8 / s]);
        } else {
          run(Math.max(1.5, 0.45 * s), "rgba(200,204,208,.95)");
        }
      }
    },
  });
}
