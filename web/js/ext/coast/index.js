// The coast as OpenStreetMap maps it today, drawn over the hexes at close zoom. Reclaimed land (The Pearl, Gewan Island,
// the Qetaifan islands, Lusail, Hamad International Airport, Hamad Port) is narrower than a hex, so the hex map alone would
// lose it or show it as water. coast.json holds the land polygons in map km: land is painted over the sea hexes, and sea
// over the land hexes, wherever the polygons say so.
const SEA = "#2f7aa0";
const LAND = "#d9c9a2";
const LAND_LENS = "#b9b1a1";

function ringPath(polygons) {
  const p = new Path2D();
  for (const rings of polygons) {
    for (const r of rings) {
      p.moveTo(r[0], r[1]);
      for (let k = 2; k < r.length; k += 2) p.lineTo(r[k], r[k + 1]);
      p.closePath();
    }
  }
  return p;
}

export function install(app) {
  const { w } = app;
  const g = w.grid;
  let land = null;
  const addHex = (p, i, f) => {
    const x = g.cx(i), y = g.cy(i);
    p.moveTo(x + g.corners[0][0] * f, y + g.corners[0][1] * f);
    for (let k = 1; k < 6; k++) p.lineTo(x + g.corners[k][0] * f, y + g.corners[k][1] * f);
    p.closePath();
  };
  app.loadData("coast").then((d) => {
    if (d && Array.isArray(d.polygons)) {
      land = ringPath(d.polygons);
      app.invalidate();
    }
  }, () => {});

  app.registerStaticLayer({
    id: "coast", z: 51, minRpx: 5,
    visible: () => !!land,
    sig: () => (land ? "c1" : "c0"),
    draw(ctx, vp, world, o) {
      const s = vp.s;
      const { r0, r1, c0, c1 } = g.range(vp.x0, vp.y0, vp.x1, vp.y1);
      const seaHexes = new Path2D(), landHexes = new Path2D();
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          const i = r * g.cols + c;
          if (w.water[i]) addHex(seaHexes, i, 1.04);
          else addHex(landHexes, i, 1.04);
        }
      }
      // sea parts of land hexes
      ctx.save();
      ctx.clip(landHexes);
      const sea = new Path2D();
      sea.rect(vp.x0 - 10, vp.y0 - 10, vp.x1 - vp.x0 + 20, vp.y1 - vp.y0 + 20);
      sea.addPath(land);
      ctx.fillStyle = SEA;
      ctx.fill(sea, "evenodd");
      ctx.restore();
      // land parts of sea hexes
      ctx.save();
      ctx.clip(seaHexes);
      ctx.fillStyle = o.lens ? LAND_LENS : LAND;
      ctx.fill(land, "evenodd");
      ctx.restore();
      // the shore line over both
      ctx.lineJoin = "round";
      ctx.strokeStyle = "rgba(246,238,208,.85)";
      ctx.lineWidth = Math.max(1.6, Math.min(3, o.Rpx * 0.1)) / s;
      ctx.stroke(land);
      ctx.strokeStyle = "rgba(70,48,24,.6)";
      ctx.lineWidth = Math.max(0.7, Math.min(1.4, o.Rpx * 0.05)) / s;
      ctx.stroke(land);
    },
  });
}
