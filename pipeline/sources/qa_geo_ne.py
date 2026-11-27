"""Natural Earth 1:10m outlines of the countries around Qatar (Saudi Arabia, Bahrain, the UAE, Iran, Oman, Kuwait)."""

from ..core.geo import QA_LAT, QA_LON, bbox_intersects, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

TAG = "v5.1.2"  # pinned release, so the content (and sha256) cannot change under the same URL
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
PAD = 1.0  # degrees around the map window, so outlines that cross its edge are kept whole
BBOX = (QA_LON[0] - PAD, QA_LAT[0] - PAD, QA_LON[1] + PAD, QA_LAT[1] + PAD)
FILE = "ne_10m_admin_0_countries"


class QaGeoNe(Source):
    info = SourceInfo(
        id="qa_geo_ne",
        title="Natural Earth 1:10m country outlines",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Outlines of the land around Qatar: Saudi Arabia, the UAE and Bahrain. They are shown under fog and "
        f"carry no claim lines. The file is pinned to the natural-earth-vector release {TAG}.",
        used_for=["Neighbouring land under fog", "Coast of Bahrain and Saudi Arabia"],
    )

    def _path(self):
        return f"{TAG}/{FILE}.geojson"

    def fetch(self, force=False):
        self.download(f"{BASE}/{FILE}.geojson", self._path(), force=force)

    def process(self):
        countries = []
        for f in load_geojson(self.raw_dir / self._path()):
            p = f["properties"]
            if p.get("ADM0_A3") == "QAT":
                continue  # Qatar itself is drawn from the national boundary file
            rings = [r for r in geojson_rings(f["geometry"]) if bbox_intersects(r, BBOX)]
            if rings:
                countries.append({"iso": p.get("ADM0_A3"), "name": p.get("ADMIN"), "rings": rings})
        print(f"    {len(countries)} countries in the window: {', '.join(c['name'] for c in countries)}")
        return {"vintage": f"Natural Earth {TAG} (1:10m)", "_files": [self._path()], "countries": countries}
