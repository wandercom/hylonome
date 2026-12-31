"""RFC 6901 array indices must identify one existing element in edits and B8 provenance."""

from copy import deepcopy

import pytest

from kinbase_design.findings import location
from tests.m4_kinbase_support import kinbase_seam, machine_fact, set_facts
from tests.support import pointer_value


@pytest.mark.parametrize("index", ["00", "０", "1", "-1", "+0", "-", ""])
def test_invalid_index_stops_at_the_owning_array(index):
    stops = [{"color": "#123456"}]
    assert location({"stops": stops}, f"/stops/{index}/color") == ("/stops", stops)


@pytest.mark.parametrize("index", ["010", "1０"])
def test_only_the_canonical_multi_digit_index_reaches_the_stop(index):
    stops = [{"color": f"#{i:06x}"} for i in range(11)]
    document = {"stops": stops}
    assert location(document, "/stops/10/color") == ("/stops/10/color", "#00000a")
    assert location(document, f"/stops/{index}/color") == ("/stops", stops)


def test_revision_refuses_padded_override_index_without_changing_language_or_history(library, lantern):
    from kinbase_design.language.revisions import history, revise
    from tests.test_m2_capture import tree_hashes

    lantern["overrides"] = [{"scope": "collection.items@md", "properties": {"grid-template-columns": "1fr"},
                             "reason": "Keep the collection in one column"}]
    library.write(lantern)
    path = "/overrides/0/properties/grid-template-columns"
    receipt = revise(library.library, "lantern", {path: "repeat(2, 1fr)"})
    assert receipt["accepted"] and receipt["changed"]
    assert pointer_value(library.read("lantern"), path) == "repeat(2, 1fr)"
    before = tree_hashes(library.path("lantern").parent)
    previous = history(library.library, "lantern")
    with pytest.raises(ValueError):
        revise(library.library, "lantern", {"/overrides/00/properties/grid-template-columns": "1fr"})
    assert tree_hashes(library.path("lantern").parent) == before
    assert history(library.library, "lantern") == previous


@pytest.fixture
def token_document():
    from tests.m1_support import token

    document = {"style": {}}
    token(document, "font", "body", "fontFamily", ["Pine", "serif"])
    token(document, "color", "texture", "gradient", [
        {"color": "#000000", "position": 0}, {"color": "#ffffff", "position": 1}])
    return document


def apply_standard(document, provenance, values):
    from kinbase_design.kinbase import apply_fixed, fixed_inputs

    fact = {"fixed": True, "current": {"fact_id": "fact-pine"}, "values": values}
    return apply_fixed(document, provenance, fixed_inputs({"facts": [fact]}))


@pytest.mark.parametrize("path,value", [
    ("/style/font/body/$value/01", "sans-serif"),
    ("/style/font/body/$value/１", "sans-serif"),
    ("/style/font/body/$value/+1", "sans-serif"),
    ("/style/font/body/$value/-1", "sans-serif"),
    ("/style/font/body/$value/2", "sans-serif"),
    ("/style/font/body/$value/-", "sans-serif"),
    ("/style/color/texture/$value/０/color", "#123456"),
    ("/style/color/texture/$value/00/color", "#123456"),
    ("/style/color/texture/$value/+0/color", "#123456"),
    ("/style/color/texture/$value/-1/color", "#123456"),
    ("/style/color/texture/$value/2/color", "#123456"),
])
def test_invalid_fixed_assignment_leaves_values_and_provenance_untouched(token_document, path, value):
    before = deepcopy(token_document)
    provenance = {}
    with pytest.raises(ValueError):
        apply_standard(token_document, provenance, {path: value})
    assert token_document == before
    assert provenance == {}


def test_existing_indices_keep_exact_values_and_source_locations(token_document):
    values = {"/style/font/body/$value/1": "sans-serif", "/style/color/texture/$value/0/color": "#123456"}
    document, provenance = apply_standard(token_document, {}, values)
    for path, value in values.items():
        assert pointer_value(document, path) == value
        assert location(document, path) == (path, value)
        assert provenance[path] == {"kind": "source", "artifact": "kinbase:fact-pine",
                                    "location": "/kinbase-design/values/" + path.replace("/", "~1")}


def test_numeric_dictionary_keys_and_escaped_members_are_literal():
    document = {"style": {"$extensions": {"ink/wash~": {"00": {"０": "Pine"}}}}}
    path = "/style/$extensions/ink~1wash~0/00/０"
    assert location(document, path) == (path, "Pine")
    updated, provenance = apply_standard(document, {}, {path: "Fir"})
    assert pointer_value(updated, path) == "Fir"
    assert provenance[path]["location"] == "/kinbase-design/values/~1style~1$extensions~1ink~01wash~00~100~1０"


def test_two_fixed_sources_cannot_publish_a_draft_through_aliased_stop_indices(library, kinbase_seam, monkeypatch):
    from kinbase_design import checks
    from tests.m2_support import read_json
    from tests.m3_support import candidate_directory
    from tests.test_m5_reapply_withdrawal import command

    monkeypatch.chdir(library.project)
    path = "/style/color/texture/$value/0/color"
    alias = "/style/color/texture/$value/00/color"
    first = machine_fact(values={path: "#123456"}, identity="fact-pine")
    set_facts(kinbase_seam, **{"design/brand": first})
    session = command(library, "generate", "start", "--brief", "A quiet reading room")["session"]
    candidate = command(library, "generate", "pair", session)["a"]
    root = candidate_directory(library, session, candidate)
    assert pointer_value(read_json(root / "working.json"), path) == "#123456"

    # Derive reads both standards again. An invalid assignment must stop it before rendering.
    def unexpected_check(*args, **kwargs):
        pytest.fail("Conflicting fixed values reached rendered checks")

    monkeypatch.setattr(checks, "check", unexpected_check)
    second = machine_fact(values={alias: "#654321"}, identity="fact-fir", scope="rhythm")
    set_facts(kinbase_seam, **{"design/rhythm": second})
    result = command(library, "generate", "derive", session, "--language", "pine", code=2)
    draft = library.workspace / "drafts" / "pine"
    assert not (draft / "working.json").exists()
    assert not (draft / "provenance.json").exists()
    assert result["error"].strip()
