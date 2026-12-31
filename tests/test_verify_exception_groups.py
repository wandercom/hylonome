"""Site exceptions cover only the page or computed value named in the inventory (B23).

Pine and fern have identical unhooked padding. The v1 fixture requires the
same title color on white at both widths, even when the page changes it.
"""

import json

import pytest

from tests.m4_support import inventory_document
from tests.test_m6_verify import blocking, verify
from tests.test_verify_empty_space import WIDTHS, site

PINE = {"scope": "pine/page", "rule": "off-language-space", "reason": "Inset beside the map"}
FERN = {"scope": "fern/page", "rule": "off-language-space", "reason": "Inset beside the trail guide"}
COMPACT = "rgb(18, 40, 60)"
WIDE = "rgb(38, 60, 80)"


@pytest.fixture
def verify_pages(library, language, tmp_path):
    from PIL import Image

    from tests.m2_support import confined, png, read_json

    def run(pages, exceptions, code):
        document = inventory_document()
        document["pages"] = [{"id": page.stem, "path": page.name} for page in pages]
        document["exceptions"] = exceptions
        inventory = tmp_path / "kinbase-design.inventory.json"
        inventory.write_text(json.dumps(document))
        out = tmp_path / "verified"
        extra = [arg for page in pages[1:] for arg in ("--page", page)]
        report = verify(library, language["id"], pages[0], *extra, "--inventory", inventory,
                        "--out", out, "--no-javascript", code=code)
        assert read_json(confined(out, "report.json")) == report
        assert [item["id"] for item in report["checked"]["pages"]] == [page.stem for page in pages]
        assert report["checked"]["widths"] == list(WIDTHS)
        for page in pages:
            for width in WIDTHS:
                screenshot = confined(out, f"{page.stem}@{width}.png")
                png(screenshot)
                with Image.open(screenshot) as picture:
                    assert picture.width == width
        return report

    return run


def assert_occurrences(finding, name, widths):
    places = [(o["page"], o["width"], o["screenshot"]) for o in finding["occurrences"]]
    assert sorted(places) == [(name, width, f"{name}@{width}.png") for width in widths]
    assert (finding["page"], finding["width"], finding["screenshot"]) == places[0]


def verify_insets(verify_pages, tmp_path, order, exceptions, code):
    pages = [site(tmp_path, f'<main style="padding:13px">{name} trail</main>', name) for name in order]
    report = verify_pages(pages, exceptions, code)
    assert report["summary"]["hooked_text_elements"] == 0 < report["summary"]["text_elements"]
    insets = [f for f in report["findings"] if f["rule"] == "off-language-space"]
    assert sorted(f["page"] for f in insets) == ["fern", "pine"], insets
    for finding in insets:
        assert finding["type"] == "violation" and finding["target"] == "page"
        assert finding["measured"]["property"] == "padding" and finding["measured"]["value"] == "13px"
        assert_occurrences(finding, finding["page"], WIDTHS)
    return report, {f["page"]: f for f in insets}


@pytest.mark.browser
@pytest.mark.parametrize("order", [("pine", "fern"), ("fern", "pine")], ids=["pine-first", "fern-first"])
def test_only_pine_is_covered_in_either_page_order(verify_pages, tmp_path, order):
    report, insets = verify_insets(verify_pages, tmp_path, order, [PINE], code=1)
    assert report["accepted"] is False
    assert insets["pine"]["exception"] == "inventory:/exceptions/0"
    assert insets["fern"]["exception"] is None
    assert blocking(report) == [insets["fern"]]


@pytest.mark.browser
def test_each_page_keeps_its_own_exception_and_both_screenshots(verify_pages, tmp_path):
    # Inventory order is independent of the order in which the pages are checked.
    report, insets = verify_insets(verify_pages, tmp_path, ("pine", "fern"), [FERN, PINE], code=0)
    assert report["accepted"] is True and blocking(report) == []
    assert insets["pine"]["exception"] == "inventory:/exceptions/1"
    assert insets["fern"]["exception"] == "inventory:/exceptions/0"


@pytest.mark.browser
def test_exception_for_the_compact_title_color_leaves_the_wide_color_blocking(verify_pages, tmp_path):
    body = '<main><article data-kd-construct="card"><h2 data-kd-slot="card.title">Trail map</h2></article></main>'
    css = (f"<style>h2 {{margin:0; font:inherit; color:{COMPACT}}}"
           f"@media (min-width:1280px) {{h2 {{color:{WIDE}}}}}</style>")
    page = site(tmp_path, body, "grove", extra=css)
    exception = {"scope": COMPACT, "rule": "role-conformance", "reason": "Compact map heading"}
    report = verify_pages([page], [exception], code=1)
    assert report["accepted"] is False
    titles = [f for f in report["findings"] if f["rule"] == "role-conformance"]
    assert len(titles) == 2, titles
    compact, wide = sorted(titles, key=lambda f: f["width"])
    for finding, width, value in ((compact, 320, COMPACT), (wide, 1280, WIDE)):
        assert finding["type"] == "violation" and finding["target"] == "card.title"
        assert finding["threshold"] == "#123456"
        assert finding["measured"]["property"] == "color" and finding["measured"]["value"] == value
        assert_occurrences(finding, "grove", [width])
    assert compact["exception"] == "inventory:/exceptions/0"
    assert wide["exception"] is None
    assert blocking(report) == [wide]


@pytest.mark.browser
def test_equal_padding_and_gap_still_have_distinct_findings(verify_pages, tmp_path):
    body = ('<main style="display:grid; gap:13px"><p id="map" style="padding:13px">Map</p>'
            '<p id="key" style="padding:13px">Key</p></main>')
    page = site(tmp_path, body, "path")
    report = verify_pages([page], [], code=1)
    issues = blocking(report, "off-language-space")
    assert sorted(f["measured"]["property"] for f in issues) == ["gap", "padding"]
    for finding in issues:
        assert finding["target"] == "page" and finding["measured"]["value"] == "13px"
        assert_occurrences(finding, "path", WIDTHS)
    padding = next(f for f in issues if f["measured"]["property"] == "padding")
    assert {item["measured"]["element"] for item in padding["evidence"]} == {"p#map", "p#key"}


def test_preview_still_groups_different_pages_and_colors_as_evidence():
    from kinbase_design.checks.grouping import group_rendered
    from tests.test_grouped_report_size import finding

    observations = [
        finding("{color.chain}", {"property": "color", "value": value}, rule="role-conformance", threshold="#123456",
                target="card.title", page=page, width=width, screenshot=f"{page.removesuffix('.html')}@{width}.png")
        for page, width, value in (("index.html", 320, COMPACT), ("states.html", 1280, WIDE))
    ]
    grouped = group_rendered(observations)
    assert len(grouped) == 1
    assert [item["measured"]["value"] for item in grouped[0]["evidence"]] == [COMPACT, WIDE]
    assert [(o["page"], o["width"]) for o in grouped[0]["occurrences"]] == [("index.html", 320), ("states.html", 1280)]
