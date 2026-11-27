"""JRC Global Human Settlement Layer GHS-BUILT-S R2023A: built-up surface per 3 arc-second pixel, 1975 to 2020."""

from __future__ import annotations

import io
import zipfile

from ..core.geo import QA_LAT, QA_LON
from ..core.source import Source, SourceInfo
from ._raster import read_window

BASE = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A"
TILE = "R7_C24"  # 10 x 10 degree tile that holds Qatar (lon 50-60 E, lat 19-29 N)
EPOCHS = [1975, 1980, 1985, 1990, 1995, 2000, 2005, 2010, 2015, 2020]


def zip_name(e):
    return f"GHS_BUILT_S_E{e}_GLOBE_R2023A_4326_3ss_V1_0_{TILE}.zip"


def url(e):
    return f"{BASE}/GHS_BUILT_S_E{e}_GLOBE_R2023A_4326_3ss/V1-0/tiles/{zip_name(e)}"


class QaGhsl(Source):
    info = SourceInfo(
        id="qa_ghsl",
        title="GHS-BUILT-S R2023A: built-up surface 1975-2020",
        publisher="European Commission, Joint Research Centre (GHSL)",
        homepage="https://ghsl.jrc.ec.europa.eu/ghs_buS2023.php",
        license="CC BY 4.0. Pesaresi, M., Politis, P. (2023): GHS-BUILT-S R2023A, European Commission, JRC, "
        "doi:10.2905/9F06F36F-4B11-47EC-ABB0-4F8B7B1D72EA",
        description="Built-up surface (square metres per pixel of 3 arc-seconds, about 90 m) for ten epochs from "
        "1975 to 2020, derived from Landsat and Sentinel-2 images. Each hex adds the pixels inside it.",
        used_for=["Built-up share and growth", "Built-up area over time"],
    )

    def fetch(self, force=False):
        for e in EPOCHS:
            self.download(url(e), zip_name(e), force=force, expect_binary=True)

    def process(self):
        out, geo = {}, None
        for e in EPOCHS:
            with zipfile.ZipFile(self.raw_dir / zip_name(e)) as zf:
                tif = next(n for n in zf.namelist() if n.endswith(".tif"))
                buf = zf.read(tif)
            # Tile origin 49.992 E, 29.0996 N, 0.000833 degree pixels: window over the map.
            x0 = 49.99208315771995
            y0 = 29.099583419121082
            step = 0.0008333333299795073
            c0, c1 = int((QA_LON[0] - x0) / step) - 2, int((QA_LON[1] - x0) / step) + 3
            r0, r1 = int((y0 - QA_LAT[1]) / step) - 2, int((y0 - QA_LAT[0]) / step) + 3
            w = read_window(buf, c0, r0, c1, r1)
            geo = geo or w["geo"]
            cells = [[r, c, v] for r, row in enumerate(w["rows"]) for c, v in enumerate(row) if v > 0]
            out[str(e)] = cells
            print(f"    {e}: {len(cells)} pixels, {sum(c[2] for c in cells) / 1e6:,.1f} km2 built up")
        return {"vintage": "GHS-BUILT-S R2023A, epochs 1975-2020 (4326, 3 arc-second)",
                "_files": [zip_name(e) for e in EPOCHS], "geo": geo, "epochs": out}
