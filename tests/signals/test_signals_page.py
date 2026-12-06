import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from signals import page
from signals.data import SEAL_DATE

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"


def _series() -> pd.DataFrame:
    idx = pd.date_range("2018-01-01", "2025-11-30", freq="D")
    up = np.linspace(100.0, 400.0, len(idx))
    return pd.DataFrame({"book": up, "btc": up[::-1] + 50, "rand_p10": up * 0.8, "rand_p50": up * 0.9,
                         "rand_p90": up * 1.1}, index=idx)


def _dates_after_seal(html: str) -> list[str]:
    iso = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", html)
    named = [pd.Timestamp(f"{y}-{m}-{d}").date().isoformat()
             for d, m, y in re.findall(rf"\b(\d{{1,2}}) ({MONTHS})[a-z]* (\d{{4}})\b", html)]
    return [d for d in iso + named if pd.Timestamp(d) > SEAL_DATE]


@pytest.mark.parametrize("series", [None, _series()], ids=["reports-only", "with-curves"])
def test_page_renders_from_committed_reports_without_post_seal_dates(series):
    html = page.render(page.REPORTS, series)
    assert _dates_after_seal(html) == []
    assert "Lower risk than holding Bitcoin in our tests; <em>coin picks not yet proven better than random.</em>" in html
    assert html.count("Lower risk than holding Bitcoin in our tests; coin picks not yet proven better than random.") == 1
    assert "0.99" in html and "−31.1%" in html and "38% of Bitcoin" in html and "0.73" in html
    assert "a third" not in html and "Timing proven" not in html and "timing does the work" not in html
    assert "close × volume" in html and "normal volume" not in html
    assert ("The median path of the random books has a worst drawdown of" in html) == (series is not None)
    assert "stays sealed" in html and "Dec 2025 to Dec 2026" in html
    assert "#fff" not in html.lower() and "#000" not in html
    assert re.findall(r'(?:src|href)="(https?://[^"]+)"', html) == [
        "https://fonts.googleapis.com",
        "https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap"]
    assert ('id="eq"' in html) == (series is not None)


def test_entries_table_uses_checks_json_values():
    html = page.render(page.REPORTS)
    checks = json.loads((page.REPORTS / "checks.json").read_text())
    by = {e["label"].split()[0]: e for e in checks["entries"]}
    sect = html.split("Entries or exits")[1].split("Robustness")[0]
    cells = re.findall(r"<td[^>]* class=n>([^<]+)</td>", sect)
    for key in ("breakout", "random", "fill"):
        assert f"{by[key]['sharpe']:.2f}" in cells
    assert f"{checks['entries'][0]['btc_sharpe']:.2f}" in cells
    assert [f"{by[k]['sharpe']:.2f}" for k in ("breakout", "random", "fill")] == ["1.24", "0.86", "0.25"]


def test_chart_data_stays_inside_the_seal():
    data = page.chart_data(_series())
    assert data["dates"][0] == "2018-01-01" and data["dates"][-1] == "2025-11-30"
    assert len(data["dates"]) == len(data["eq"]["book"]) == len(data["dd"]["book"])
    late = _series().reindex(pd.date_range("2018-01-01", "2025-12-05", freq="D")).ffill()
    with pytest.raises(ValueError):
        page.checked(late)


def test_page_never_unseals():
    src = Path(page.__file__).read_text()
    assert "unseal=True" not in src and "unseal = True" not in src
