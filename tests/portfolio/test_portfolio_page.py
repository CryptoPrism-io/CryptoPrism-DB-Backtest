import re

from portfolio.page import main, render


def test_page_renders_from_committed_reports(tmp_path):
    out = tmp_path / "index.html"
    main(["--out", str(out)])
    page = out.read_text()
    assert page == render()
    assert page.count('role="tab"') == 4
    for tab in ("run2", "run1b", "run1", "comparison"):
        assert f'id="{tab}"' in page
    assert "Does the Prism Score make sense?" in page
    for cid in ("eq-run2", "dd-run2", "eq-run1b", "dd-run1"):
        assert f'id="{cid}"' in page
    assert "Weeks with no grades" in page
    assert "asset_class.py" in page
    # self-contained: the font stylesheet is the only external file
    assert re.findall(r'(?:src|href)="(https?://[^"]+)"', page) == [
        "https://fonts.googleapis.com",
        "https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap"]
    assert "#fff" not in page.lower() and "#000" not in page
