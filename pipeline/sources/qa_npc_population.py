"""Monthly total population of Qatar from the National Planning Council's statistical indicators.

The Council's "Statistical Key Indicators" page reads a public list ("Statistical Indicators") through the site's own
REST interface. The rows of type "Population" give the total population inside the State of Qatar at the end of each
month. Some values use a dot as the thousands separator ("2.972.215", "3.143,854"): the digits are the figure.
"""

from __future__ import annotations

import json
import re

from ..core.source import Source, SourceInfo

URL = ("https://www.npc.qa/en/statistics/_api/web/lists/GetByTitle('Statistical%20Indicators')/items"
       "?$select=Title,Month,Year,IndicatorType,Value&$top=5000")
FILE = "statistical_indicators.json"
PAGE = "https://www.npc.qa/en/statistics/pages/allIndicators.aspx?Indicator=population"


def figure(text) -> int | None:
    """An integer from a published value with any thousands separator; None when there are no digits."""
    digits = re.sub(r"\D", "", str(text or ""))
    return int(digits) if digits else None


def monthly(items: list[dict]) -> list[dict]:
    """[{month: "YYYY-MM", population}] of the total population, oldest first (one row per month)."""
    out = {}
    for r in items:
        if (r.get("IndicatorType") or "").strip() != "Population":
            continue
        y, m, v = str(r.get("Year") or "").strip(), str(r.get("Month") or "").strip(), figure(r.get("Value"))
        if not (y.isdigit() and m.isdigit()) or v is None:
            continue
        out[f"{int(y):04d}-{int(m):02d}"] = v
    return [{"month": k, "population": out[k]} for k in sorted(out)]


class QaNpcPopulation(Source):
    info = SourceInfo(
        id="qa_npc_population",
        title="Total population inside the State of Qatar, monthly",
        publisher="National Planning Council (Qatar), Statistical Key Indicators",
        homepage=PAGE,
        license="Published official statistics. The Council's terms of use apply.",
        description="Total population inside the State of Qatar at the end of each month, as published on the "
        "Council's Statistical Key Indicators page.",
        used_for=["National population in the top bar"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, headers={"Accept": "application/json;odata=nometadata"})

    def process(self):
        items = json.loads((self.raw_dir / FILE).read_text(encoding="utf-8"))["value"]
        rows = monthly(items)
        if not rows:
            raise ValueError("no population rows in the NPC indicator list")
        last = rows[-1]
        print(f"    {len(rows)} months, {rows[0]['month']} to {last['month']}; newest {last['population']:,}")
        return {
            "vintage": f"Monthly total population, {rows[0]['month']} to {last['month']}",
            "_files": [FILE],
            "months": rows,
            "latest": last,
        }
