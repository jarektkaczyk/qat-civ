# qat-civ: Qatar, the Civ way

**Live map:** [softonsofa.com/qat-civ](https://softonsofa.com/qat-civ/)

![Qatar, the Civ way: painted terrain, Doha with its census zones, Lusail and Hamad International Airport, roads, the Doha Metro and town banners](docs/images/hero.jpg)

A visualizer (not a game) that draws the **real** Qatar, the Civ way. The map opens on Doha with its census zones; zoom out for the peninsula. Hex terrain comes from elevation and land-cover data. Roads, the Doha Metro and tram, ports, airports, power plants and landmarks sit on the tiles. Every number traces back to a public source in the in-app **Almanac**.

## What is on the map

- **The map.** The whole peninsula, the islands and the coast drawn from OpenStreetMap land polygons, with the Qetaifan islands, Lusail, Hamad International Airport and Hamad Port recognisable at close zoom.
- **Doha and the towns.** 11 towns, 8 municipalities and 87 census zones. The national figure is the newest monthly total, the municipalities show their 2025 figures and the zones the 2020 census.
- **Lenses.** 25 lenses in five groups: people (density, women per 100 men, non-Qatari residents, median age), homes (apartments, villas, buildings under construction, sewer connections, household size), power and water (electricity and water use, business establishments), growth (population, electricity use and built-up land over time) and land and climate (built-up share, days of 45 C or more, summer highs, elevation, roads, farmland, tree cover).
- **Layers.** Roads, the Doha Metro and tram, ports and airports, and landmarks (19: stadiums of the 2022 World Cup, forts, museums and archaeological sites), plus 15 power plants and solar parks.
- **Animations.** Population from 2015 to 2025 and built-up land from 1975 to 2020.
- **Advisor.** The Cartographer turns any column of zones, municipalities or towns into a table linked to the map.

## Quick start

You need [uv](https://docs.astral.sh/uv/) (Python 3.11+). Nothing else.

```bash
uv run python -m pipeline serve --port 5979        # http://127.0.0.1:5979
```

The built data (`web/data/`) is included. `web/` is a static site: plain ES modules and Canvas 2D, no framework, no build step.

To rebuild the data from the publishers:

```bash
uv run python -m pipeline all                      # download (cached in data/raw/), process, build, check
uv run python -m unittest discover -s tests
```

The pipeline is standard-library Python. Sources live in `pipeline/sources/`, builders in `pipeline/build/`, and the shape of every data file in `docs/DATA_CONTRACTS.md`. The download of the national census files needs the intermediate certificate listed in `pipeline/core/`.

## Data sources

14 public sources, none needing an API key. The Almanac (Sources page) and `web/data/sources.json` give each one's publisher, licence, vintage and files. Main publishers:

| Publisher | Used for |
|---|---|
| Planning and Statistics Authority (PSA), National Planning Council, national data portal | Monthly population, municipality population, censuses 2015 and 2020 by zone, housing, electricity and water use, establishments |
| OCHA, from PSA outlines | Zone and municipality boundaries |
| OpenStreetMap contributors (HOT, Overpass, FOSSGIS) | Coast, roads, metro and tram, ports, airports, landmarks |
| WorldPop, European Commission JRC (GHSL) | Modelled population, built-up land |
| ESA WorldCover, NOAA ETOPO 2022, Natural Earth | Land cover, relief, neighbours |
| Copernicus ERA5-Land (via Open-Meteo) | Summer heat |
| World Resources Institute (GPPD), KAHRAMAA | Power plants, utility use |

## Reading the map honestly

- **Positions are schematic.** Each hex shows the place it covers.
- **Missing data stays missing.** It is null, never 0.
- **Selections are rules.** Landmarks and resources are picked by rules published in the data files and shown in the app.

## Licence and credits

A fork of pol-civ by Jarek Tkaczyk (https://softonsofa.com/pol-civ/), itself a fork of usaciv by Andrej Karpathy (MIT).

The code is MIT-licensed (see [LICENSE](LICENSE)). The licence covers the code only. The data belong to their publishers and are used under their terms: PSA tables under the Council's terms and CC BY 4.0 (data.gov.qa); OpenStreetMap data (c) OpenStreetMap contributors under the ODbL, so the derived coast, road and metro data in `web/data/` stay under the ODbL; WorldPop, GHSL, ESA WorldCover and WRI are CC BY 4.0; OCHA data are CC BY-IGO; ERA5-Land is CC BY 4.0 ("Generated using Copernicus Climate Change Service information").
