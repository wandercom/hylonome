"""Site exceptions cover only the page or computed value named in the inventory (B23).

Pine and fern have identical unhooked padding. The v1 fixture requires the
same title color on white at both widths, even when the page changes it.
"""

import json

import pytest

from tests.m4_support import inventory_document
from tests.support import pointer_value
from tests.test_m6_verify import blocking, harbor, verify
from tests.test_verify_empty_space import WIDTHS, site

PINE = {"scope": "pine/page", "rule": "off-language-space", "reason": "Inset beside the map"}
FERN = {"scope": "fern/page", "rule": "off-language-space", "reason": "Inset beside the trail guide"}
TRAIL = {"scope": "trail-0/page", "rule": "contrast", "reason": "Map key"}
SHADES = range(160, 220, 5)
COMPACT = "rgb(18, 40, 60)"
WIDE = "rgb(38, 60, 80)"
TITLE = {"scope": COMPACT, "rule": "role-conformance", "reason": "Compact map heading"}


@pytest.fixture
def verify_pages(library, language, tmp_path):
    from PIL import Image

    from tests.m2_support import confined, png, read_json

    def run(pages, exceptions, code, *, reference=language["id"]):
        document = inventory_document()
        document["pages"] = [{"id": page.stem, "path": page.name} for page in pages]
        document["exceptions"] = exceptions
        inventory = tmp_path / "kinbase-design.inventory.json"
        inventory.write_text(json.dumps(document))
        out = tmp_path / "verified"
        extra = [arg for page in pages[1:] for arg in ("--page", page)]
        report = verify(library, reference, pages[0], *extra, "--inventory", inventory,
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
    assert_title_exceptions(verify_pages([page], [TITLE], code=1))


def assert_title_exceptions(report):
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


@pytest.mark.browser
@pytest.mark.parametrize("count", [2, 10], ids=["small-report", "full-site"])
def test_harbor_contrast_report_keeps_each_page_and_surface(verify_pages, harbor, tmp_path, count):
    # Unhooked text cites the whole language. Twelve surfaces on ten pages
    # would repeat that document 120 times in the indented report.
    shades = SHADES
    body = "".join(f'<p style="padding:8px;color:white;background:rgb({n},{n},{n})">Trail map</p>'
                   for n in shades)
    pages = [site(tmp_path, body, f"trail-{i}") for i in range(count)]
    report = verify_pages(pages, [TRAIL], code=1, reference=harbor["id"])
    assert report["accepted"] is False
    assert len(blocking(report, "contrast")) == (count - 1) * len(shades)
    for page in pages:
        issues = [f for f in report["findings"] if f["rule"] == "contrast" and f["page"] == page.stem]
        assert len(issues) == len(shades)
        assert len({f["measured"] for f in issues}) == len(shades)
        for finding in issues:
            assert finding["type"] == "violation" and finding["target"] == "page"
            assert finding["exception"] == ("inventory:/exceptions/0" if page == pages[0] else None)
            assert_harbor_observation(finding, report, harbor, count)
            assert_occurrences(finding, page.stem, WIDTHS)


def assert_harbor_observation(finding, report, harbor, count):
    assert finding["file"] == "languages/harbor/working.json" and finding["pointer"] == ""
    observed = finding["observed"]
    if count == 10:
        assert observed["$ref"].startswith("#/summary/")
        observed = pointer_value(report, observed["$ref"].removeprefix("#"))
    assert observed == harbor


@pytest.fixture
def worker_report(tmp_path, monkeypatch, capsys):
    from kinbase_design.checks.grouping import group_rendered
    from kinbase_design.findings import report
    from kinbase_design.storage import read_json, write_json
    from kinbase_design.verify import excepted, worker

    def run(rows, exceptions):
        # Supply the observations at the browser boundary. The worker must
        # select site grouping before the parent applies the inventory.
        def inspect(*args):
            return group_rendered(rows), {}

        pages = [{"id": name} for name in dict.fromkeys(row["page"] for row in rows)]
        job = tmp_path / "job.json"
        job.write_text(json.dumps({"document": {}, "vocabulary": {}, "pages": pages, "output": str(tmp_path),
                                   "widths": WIDTHS, "javascript": False, "preview": None}))
        monkeypatch.setattr(worker, "inspect", inspect)
        monkeypatch.setattr(worker.sys, "argv", ["worker", str(job)])
        assert worker.main() == 0
        rendered = json.loads(capsys.readouterr().out)
        inventory = tmp_path / "kinbase-design.inventory.json"
        inventory.write_text(json.dumps({"exceptions": exceptions}))
        excepted(rendered["findings"], inventory)
        path = tmp_path / "report.json"
        write_json(path, {**report("synthetic", rendered["findings"]), "summary": rendered["summary"]})
        return read_json(path)

    return run


@pytest.mark.parametrize("case, exceptions, pointers", [
    (test_harbor_contrast_report_keeps_each_page_and_surface, [TRAIL],
     {"trail-0": "inventory:/exceptions/0", "trail-1": None}),
    (test_harbor_contrast_report_keeps_each_page_and_surface, [TRAIL],
     {f"trail-{i}": "inventory:/exceptions/0" if i == 0 else None for i in range(10)}),
    (test_each_page_keeps_its_own_exception_and_both_screenshots, [FERN, PINE],
     {"pine": "inventory:/exceptions/1", "fern": "inventory:/exceptions/0"}),
    (test_only_pine_is_covered_in_either_page_order, [PINE], {"pine": "inventory:/exceptions/0", "fern": None}),
    (test_only_pine_is_covered_in_either_page_order, [PINE], {"fern": None, "pine": "inventory:/exceptions/0"}),
], ids=["small-report", "full-site", "both-insets", "pine-first", "fern-first"])
def test_report_cases_use_the_standard_browser_guard(case, exceptions, pointers, worker_report, harbor):
    from kinbase_design.checks.evaluate import Evaluation
    from kinbase_design.checks.grouping import group_rendered
    from kinbase_design.checks.math import contrast

    # Both Harbor page counts should use the same guard as pine and fern.
    markers = {mark.name for mark in case.pytestmark}
    assert "browser" in markers
    assert "browser_timeout" not in markers

    if case is test_harbor_contrast_report_keeps_each_page_and_surface:
        rule = "contrast"
        surfaces = [[n / 255] * 3 + [1] for n in SHADES]
        observations = [dict(measured=round(contrast([1, 1, 1, 1], surface), 2), threshold=4.5,
                             context={"surface": surface}) for surface in surfaces]
    else:
        rule = "off-language-space"
        padding = {"property": "padding", "value": "13px"}
        observations = [dict(measured={**padding, "element": "main"}, threshold="12px",
                             pointer="/style/space/action-block/$value", context=padding)]

    evaluation = Evaluation(harbor, {"constructs": {}})
    for width in WIDTHS:
        for page in pointers:
            for observation in observations:
                evaluation.add(rule, page, width, **observation)

    result = worker_report(evaluation.findings, exceptions)
    assert result["accepted"] is (None not in pointers.values())
    assert len(result["findings"]) == len(pointers) * len(observations)
    for page, pointer in pointers.items():
        for observation in observations:
            issues = [f for f in result["findings"] if f["page"] == page and f["measured"] == observation["measured"]]
            assert len(issues) == 1
            issue = issues[0]
            assert issue["rule"] == rule and issue["exception"] == pointer
            if rule == "contrast":
                assert_harbor_observation(issue, result, harbor, len(pointers))
            assert_occurrences(issue, page, WIDTHS)
    assert len(group_rendered(evaluation.findings)) == len(observations)


def test_worker_leaves_the_wide_title_blocking(worker_report):
    from kinbase_design.checks.grouping import group_rendered
    from tests.test_grouped_report_size import finding

    rows = [
        finding("{color.chain}", {"property": "color", "value": value}, rule="role-conformance", threshold="#123456",
                target="card.title", page="grove", width=width, screenshot=f"grove@{width}.png",
                exception=None, _context={"surface": [1, 1, 1, 1]})
        for width, value in ((320, COMPACT), (1280, WIDE))
    ]
    assert_title_exceptions(worker_report(rows, [TITLE]))
    preview = group_rendered(rows)
    assert len(preview) == 1
    assert_occurrences(preview[0], "grove", WIDTHS)


def test_only_matching_pages_and_colors_share_site_screenshots():
    from kinbase_design.checks.grouping import group_rendered, site_grouping
    from tests.test_grouped_report_size import finding

    # Both pages start alike on white. Only fern changes color at the wider width.
    rows = [
        finding("{color.chain}", {"property": "color", "value": value}, rule="role-conformance", threshold="#123456",
                target="card.title", page=page, width=width, screenshot=f"{page}@{width}.png",
                _context={"surface": [1, 1, 1, 1]})
        for page, width, value in (("pine", 320, COMPACT), ("fern", 320, COMPACT),
                                   ("pine", 1280, COMPACT), ("fern", 1280, WIDE))
    ]
    with site_grouping():
        groups = group_rendered(rows)
    assert len(groups) == 3
    by_scope = {(f["page"], f["measured"]["value"]): f for f in groups}
    assert_occurrences(by_scope["pine", COMPACT], "pine", WIDTHS)
    assert_occurrences(by_scope["fern", COMPACT], "fern", [320])
    assert_occurrences(by_scope["fern", WIDE], "fern", [1280])
    assert len(group_rendered(rows)) == 1


@pytest.mark.parametrize("surfaces, pages", [(2, 1), (80, 1), (80, 2)])
def test_unsplit_site_keeps_observations_inline(harbor, surfaces, pages):
    from kinbase_design.checks.grouping import group_rendered, share_site_observations, site_grouping
    from tests.test_grouped_report_size import finding

    # Even a large report can consist entirely of issues the preview
    # grouping already distinguished. No page or value has split here.
    rows = [finding(harbor, 1.0, page=f"trail-{n % pages}", target="page", _context={"surface": [n / 255] * 3 + [1]})
            for n in range(surfaces)]
    with site_grouping() as splits:
        groups = group_rendered(rows)
    summary = {}
    share_site_observations(groups, summary, splits)
    assert summary == {}
    assert [group["observed"] for group in groups] == [harbor] * surfaces
    assert groups == group_rendered(rows)


def test_large_site_shares_only_exact_observations_from_the_same_source(tmp_path):
    from kinbase_design.checks.grouping import group_rendered, share_site_observations, site_grouping
    from kinbase_design.findings import report
    from kinbase_design.storage import read_json, write_json
    from tests.test_grouped_report_size import finding

    text = "é" * 220_000
    value = {"text": text, "v": 1}
    rows = [finding(value, 1, page=f"trail-{i}") for i in range(10)]
    rows[-1]["observed"] = {"v": 1, "text": text}
    variants = [finding({"text": text, "v": True}, 2, page="trail-0"),
                finding(value, 3, page="trail-0", pointer="/other"),
                finding(value, 4, page="trail-0", file="other.json"),
                finding(None, 5, page="trail-0")]
    with site_grouping() as splits:
        groups = group_rendered([*rows, *variants])
    summary = {}
    share_site_observations(groups, summary, splits)
    path = tmp_path / "report.json"
    write_json(path, {**report("synthetic", groups), "summary": summary})
    saved = read_json(path)
    assert saved["summary"]["observations"] == [value]
    assert [f["page"] for f in saved["findings"]] == [row["page"] for row in rows]
    assert all(f["observed"] == {"$ref": "#/summary/observations/0"} for f in saved["findings"])
    assert all(row["observed"] == value for row in rows)
    evidence = saved["findings"][0]["evidence"]
    assert "observed" not in evidence[0]
    for item, original in zip(evidence[1:], variants, strict=True):
        assert (item["file"], item["pointer"]) == (original["file"], original["pointer"])
        assert json.dumps(item["observed"], sort_keys=True) == json.dumps(original["observed"], sort_keys=True)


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
