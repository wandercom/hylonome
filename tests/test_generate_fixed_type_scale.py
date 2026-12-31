"""B17: measure the resolved type scale without rewriting authoritative inputs."""

from contextlib import nullcontext
from functools import partial, partialmethod
import json
import subprocess

import pytest

from kinbase_design.generate.derive import facts
from kinbase_design.generate.theory import language
from kinbase_design.ingest.reporting import measured
from kinbase_design.vocabulary import load
from tests import m3_support
from tests.conftest import browser_phase_guard
from tests.m1_support import findings
from tests.m2_support import assert_provenance, assert_valid_draft, provenance_at, read_json
from tests.m4_kinbase_support import kinbase_seam, machine_fact, set_facts
from tests.support import LibraryCase, pointer_value

ALL_REM = {"/style/type/body/$value": "1rem", "/style/type/subtitle/$value": "1.25rem",
           "/style/type/title/$value": "1.5625rem"}


@pytest.fixture
def library(library, monkeypatch):
    # start supplies its own deadline and assert_valid_draft creates a separate LibraryCase.
    monkeypatch.setattr(m3_support, "generate", partial(m3_support.generate, timeout=None))
    monkeypatch.setattr(LibraryCase, "cli", partialmethod(LibraryCase.cli, timeout=None))
    return library


@pytest.fixture
def cli_timeouts(monkeypatch):
    run = subprocess.run
    timeouts = []

    def record_timeout(*args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", record_timeout)
    return timeouts


def fixed_session(library, kinbase_seam, values):
    standard = machine_fact(values=values, identity="fact-reading-type")
    set_facts(kinbase_seam, **{"design/brand": standard})
    # The casual brief seeds a different scale from the fixed 16, 20, 25 example.
    return m3_support.start(library, "A casual reading room")


def assert_fixed_values(document, provenance, values):
    for pointer, value in values.items():
        assert pointer_value(document, pointer) == value
        assert provenance_at(provenance, pointer) == {
            "kind": "source", "artifact": "kinbase:fact-reading-type",
            "location": "/kinbase-design/values/" + pointer.replace("~", "~0").replace("/", "~1")}


@pytest.fixture
def fixed_scale(library, kinbase_seam):
    def measure(body, subtitle, title, extra=None):
        values = {"/style/type/body/$value": body, "/style/type/subtitle/$value": subtitle,
                  "/style/type/title/$value": title}
        if extra:
            values.update(extra)
        _, root, seeds = fixed_session(library, kinbase_seam, values)
        resources = read_json(root / "session.json")["resources"]
        document, provenance, _ = language("reading", load(library.library), seeds, resources)
        result = facts(document, seeds)
        scale = measured(document, result)["type_scale"]
        assert_fixed_values(document, provenance, values)
        assert scale["base_px"] == result["type_base_px"]
        assert scale["sizes_px"] == result["type_scale"]
        return result

    return measure


def test_fixed_rem_body_sets_the_base_in_pixels(fixed_scale):
    result = fixed_scale("1.125rem", "24px", "30px")
    assert result["type_base_px"] == 18
    assert result["type_scale"] == [18, 24, 30]
    assert result["type_scale_ratios"] == pytest.approx([24 / 18, 1.25], abs=0.00005)


def test_fixed_dimension_object_uses_successive_size_ratios(fixed_scale):
    result = fixed_scale("16px", {"value": 1.375, "unit": "rem"}, "33px")
    assert result["type_scale"] == [16, 22, 33]
    assert result["type_scale_ratios"] == [1.375, 1.5]


def test_all_rem_sizes_are_measurable(fixed_scale):
    result = fixed_scale("1rem", "1.25rem", "1.5625rem")
    assert result["type_scale"] == [16, 20, 25]
    assert result["type_scale_ratios"] == [1.25, 1.25]


def test_equivalent_pixel_literals_keep_the_same_scale(fixed_scale):
    result = fixed_scale("016.00px", "20.0px", "25px")
    assert result["type_base_px"] == 16
    assert result["type_scale"] == [16, 20, 25]
    assert result["type_scale_ratios"] == [1.25, 1.25]


def test_equivalent_px_and_rem_sizes_share_one_step(fixed_scale):
    result = fixed_scale("16px", "1rem", "24px")
    assert result["type_scale"] == [16, 24]
    assert result["type_scale_ratios"] == [1.5]


def test_one_distinct_size_has_no_successive_ratios(fixed_scale):
    result = fixed_scale("16px", "1rem", {"value": 16, "unit": "px"})
    assert result["type_scale"] == [16]
    assert result["type_scale_ratios"] == []


def test_distinct_fractional_sizes_are_not_merged(fixed_scale):
    result = fixed_scale("16px", "1.05rem", "21px")
    assert result["type_scale"] == [16, 16.8, 21]
    assert result["type_scale_ratios"] == [1.05, 1.25]


def test_fixed_title_alias_keeps_its_target_and_source(fixed_scale):
    result = fixed_scale("16px", "20px", "{type.headline}", {
        "/style/type/headline": {"$type": "dimension", "$value": "2rem"}})
    assert result["type_scale"] == [16, 20, 32]
    assert result["type_scale_ratios"] == [1.25, 1.6]


def test_body_stays_the_base_when_the_subtitle_is_smaller(fixed_scale):
    result = fixed_scale("20px", "16px", "30px")
    assert result["type_base_px"] == 20
    assert result["type_scale"] == [16, 20, 30]
    assert result["type_scale_ratios"] == [1.25, 1.5]


def draft_summary(library, values):
    root = library.workspace / "drafts" / "reading"
    summary = read_json(root / "summary.json")
    document, provenance = read_json(root / "working.json"), read_json(root / "provenance.json")
    assert summary["draft"] == "reading"
    assert document["id"] == "reading"
    assert_valid_draft(library, document, root)
    assert_provenance(document, provenance)
    assert_fixed_values(document, provenance, values)
    return root, summary


def assert_chromium_unavailable(root, summary, error):
    message = summary["generation"]["error"]
    assert message.startswith("Rendered checks unavailable: Chromium is unavailable or cannot start:")
    assert error["error"] == message + "; draft retained at drafts/reading"
    assert summary["checks_complete"] is False
    assert summary["generation"]["check_status"] == "unavailable"
    assert summary["accepted"] is False
    missing, = findings(summary, "generate-checks", kind="missing")
    assert missing["file"] == "drafts/reading/state.json"
    assert missing["pointer"] == "/generation/check_status"
    assert missing["observed"] == pointer_value(read_json(root / "state.json"), missing["pointer"]) == "unavailable"
    assert missing["message"] == message
    assert missing["expected"].strip()


def retained_summary(library, kinbase_seam, tmp_path, values):
    session, _, _ = fixed_session(library, kinbase_seam, values)
    empty_installation = tmp_path / "empty-playwright-installation"
    empty_installation.mkdir()
    error = library.json("generate", "derive", session, "--language", "reading", code=2,
                         env={"PLAYWRIGHT_BROWSERS_PATH": str(empty_installation)}, cwd=library.project)
    assert "draft retained" in error["error"]
    root, summary = draft_summary(library, values)
    assert_chromium_unavailable(root, summary, error)
    return summary


def test_unavailable_chromium_retains_the_fixed_title_alias(library, kinbase_seam, tmp_path):
    values = {"/style/type/body/$value": "16px", "/style/type/subtitle/$value": "20px",
              "/style/type/title/$value": "{type.headline}",
              "/style/type/headline": {"$type": "dimension", "$value": "2rem"}}
    summary = retained_summary(library, kinbase_seam, tmp_path, values)
    assert summary["measured"]["type_scale"]["sizes_px"] == [16, 20, 32]
    assert summary["facts"]["type_scale_ratios"] == [1.25, 1.6]


def assert_all_rem_summary(summary):
    assert summary["measured"]["type_scale"]["base_px"] == 16
    assert summary["measured"]["type_scale"]["sizes_px"] == [16, 20, 25]
    assert summary["facts"]["type_base_px"] == 16
    assert summary["facts"]["type_scale"] == [16, 20, 25]
    assert summary["facts"]["type_scale_ratios"] == [1.25, 1.25]


def test_unavailable_chromium_retains_the_all_rem_summary(library, kinbase_seam, tmp_path):
    summary = retained_summary(library, kinbase_seam, tmp_path, ALL_REM)
    assert_all_rem_summary(summary)


def test_retained_summary_runs_without_cli_deadlines(library, kinbase_seam, tmp_path, cli_timeouts):
    values = {"/style/type/body/$value": "1.125rem", "/style/type/subtitle/$value": "24px",
              "/style/type/title/$value": "30px"}
    summary = retained_summary(library, kinbase_seam, tmp_path, values)
    assert summary["measured"]["type_scale"]["base_px"] == 18
    assert summary["measured"]["type_scale"]["sizes_px"] == [18, 24, 30]
    assert summary["facts"]["type_scale_ratios"] == pytest.approx([24 / 18, 1.25], abs=0.00005)
    assert cli_timeouts and all(timeout is None for timeout in cli_timeouts), cli_timeouts


def test_all_rem_sizes_reach_the_checked_draft_summary(library, kinbase_seam, request, cli_timeouts):
    session, _, _ = fixed_session(library, kinbase_seam, ALL_REM)
    # Derive attempts the real check. A Chromium startup failure still writes a reviewable draft.
    result = library.cli("generate", "derive", session, "--language", "reading", code=(0, 2), cwd=library.project)
    root, summary = draft_summary(library, ALL_REM)
    assert_all_rem_summary(summary)
    output = json.loads(result.stdout)
    if result.returncode == 0:
        assert output == summary
        assert summary["checks_complete"] is True
        assert summary["generation"]["check_status"] == "complete"
        assert summary["accepted"] is True
        report = read_json(root / "checks" / "report.json")
        assert report["version"] == summary["version"]
        assert report["checked"]["pages"]
    else:
        assert_chromium_unavailable(root, summary, output)
    assert cli_timeouts and all(timeout is None for timeout in cli_timeouts), cli_timeouts
    assert request.node.get_closest_marker("browser") is None
    assert request.node.get_closest_marker("browser_timeout") is None


@pytest.mark.parametrize("case", [
    test_all_rem_sizes_reach_the_checked_draft_summary,
    test_unavailable_chromium_retains_the_all_rem_summary,
])
def test_all_rem_summaries_have_no_phase_deadline(request, case):
    # Check the real guard even if a browser marker would deselect the case.
    item = pytest.Function.from_parent(request.node.parent, name=case.__name__)
    for phase in ("setup", "call", "teardown"):
        assert isinstance(browser_phase_guard(item, phase), nullcontext)
