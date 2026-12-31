"""Offline Figma text measurements through snapshot, draft and evidence export."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from kinbase_design.artifacts.bundle import metadata, read_member
from kinbase_design.design_evidence import export
from kinbase_design.figma import snapshot, tokens_from
from tests.support import LibraryCase, pointer_value
from tests.test_content_evidence_export import SyntheticFigma, records


FAMILY_AND_SIZE = [("dimension", "20px"), ("fontFamily", ["Reed Sans"])]


def text_node(node_id, **style):
    return {"id": node_id, "type": "TEXT", "style": {"fontFamily": "Reed Sans", "fontSize": 20, **style}}


def pull(workspace, *nodes, version="31"):
    api = SyntheticFigma(version=version)
    api.file["document"]["children"] = list(nodes)
    result = snapshot(workspace, "quartz", version, api)
    artifact = result["artifact"]
    tokens = json.loads(read_member(workspace, artifact, "tokens.json"))
    assert result["observed_token_groups"] == len(tokens) == len(nodes)
    assert {group["$extensions"]["figma"]["nodeId"] for group in tokens.values()} == {node["id"] for node in nodes}
    return artifact, tokens


def measurements(group):
    return sorted((token["$type"], token["$value"]) for name, token in group.items() if not name.startswith("$"))


def test_snapshot_keeps_weight_beside_family_and_size(tmp_path):
    artifact, tokens = pull(tmp_path, text_node("4:2", fontWeight=650))
    group, = tokens.values()
    assert measurements(group) == [*FAMILY_AND_SIZE, ("fontWeight", 650)]
    details = metadata(tmp_path, artifact)["details"]
    assert details["source"] == {"provider": "figma", "file_key": "quartz", "version": "31"}
    assert details["authority"] == "observation-only"


def test_weight_alone_is_one_observed_node_without_inferred_styles(tmp_path):
    _, tokens = pull(tmp_path, {"id": "7:4", "type": "TEXT", "style": {"fontWeight": 375}})
    group, = tokens.values()
    assert measurements(group) == [("fontWeight", 375)]


@pytest.mark.parametrize("weight_first", [True, False], ids=["weight-first", "weight-last"])
def test_weight_only_entry_preserves_other_measurements_for_the_same_node(tmp_path, weight_first):
    title = text_node("4:2")
    title["name"] = "Heading"
    title["fills"] = [{"type": "SOLID", "color": {"r": 0, "g": 0.5, "b": 1}}]
    weight = {"id": "4:2", "type": "TEXT", "style": {"fontWeight": 650}}
    api = SyntheticFigma(version="31")
    api.file["document"]["children"] = [weight, title] if weight_first else [title, weight]
    result = snapshot(tmp_path, "quartz", "31", api)
    assert result["observed_token_groups"] == 1
    group, = json.loads(read_member(tmp_path, result["artifact"], "tokens.json")).values()
    assert measurements(group) == [("color", "#0080ffff"), *FAMILY_AND_SIZE, ("fontWeight", 650)]
    assert group["$extensions"]["figma"] == {"nodeId": "4:2", "name": "Heading"}


@pytest.fixture
def draft_library(library, monkeypatch):
    # draft passes an explicit timeout and validates through a second LibraryCase.
    cli = LibraryCase.cli

    def untimed_cli(case, *args, **kwargs):
        if case.workspace == library.workspace:
            kwargs["timeout"] = None
        return cli(case, *args, **kwargs)

    monkeypatch.setattr(LibraryCase, "cli", untimed_cli)
    return library


@pytest.mark.parametrize("delayed", [None, "draft", "validate"], ids=["control", "slow-draft", "slow-validate"])
def test_draft_preserves_node_specific_weights_and_source_locations(draft_library, monkeypatch, delayed):
    from tests.m2_support import draft, provenance_at, read_json, token_values

    def run_command(command, **kwargs):
        # Model each CLI step outlasting a deadline without sleeping or timing it.
        if delayed in command and str(draft_library.workspace) in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.run(command, **kwargs)

    if delayed:
        monkeypatch.setattr("tests.support.subprocess", SimpleNamespace(run=run_command))
    expected = {"8:1": 400, "8:2": 700}
    artifact, tokens = pull(draft_library.workspace, text_node("8:1", fontWeight=400),
                            text_node("8:2", fontWeight=700))
    root, document, _ = draft(draft_library, [artifact], "quartz")
    provenance = read_json(root / "provenance.json")
    for key, group in tokens.items():
        node_id = group["$extensions"]["figma"]["nodeId"]
        assert document["style"][key] == group
        names = [name for name, kind, _ in token_values(group) if kind == "fontWeight"]
        assert len(names) == 1, (node_id, group)
        pointer = f"/{key}/{names[0]}/$value"
        assert pointer_value(tokens, pointer) == expected[node_id]
        origin = provenance_at(provenance, "/style" + pointer)
        assert origin["kind"] == "source"
        assert origin["artifact"] == artifact
        assert origin["location"] == "member:tokens.json#" + pointer


def test_weight_edit_replaces_one_node_observation(tmp_path):
    observations = []
    for version, weight in (("31", 400), ("32", 620)):
        artifact, _ = pull(tmp_path, text_node("4:2", fontWeight=weight), version=version)
        out = tmp_path / f"observations-{version}.jsonl"
        receipt = export(tmp_path, artifact, out)
        assert receipt["status"] == "prepared-not-submitted"
        assert receipt["authority"] == "machine-observation-only"
        record, = records(out)
        assert record["author_kind"] == "agent"
        source = record["source"]
        assert source["evidence_kind"] == "node-values"
        assert source["file_key"] == "quartz" and source["node_id"] == "4:2"
        assert source["version"] == version and source["digest"] == artifact
        values = json.loads(record["statement"].split(": ", 1)[1])
        assert measurements(values) == [*FAMILY_AND_SIZE, ("fontWeight", weight)]
        observations.append(record)
    before, after = observations
    assert before["id"] == after["id"]
    assert before["statement"] != after["statement"]


def test_mixed_snapshot_keeps_only_the_supported_weight(tmp_path):
    _, tokens = pull(tmp_path, text_node("9:1", fontWeight=550), text_node("9:2", fontWeight=True),
                     text_node("9:3", fontWeight=1001))
    assert {group["$extensions"]["figma"]["nodeId"]: measurements(group) for group in tokens.values()} == {
        "9:1": [*FAMILY_AND_SIZE, ("fontWeight", 550)],
        "9:2": FAMILY_AND_SIZE,
        "9:3": FAMILY_AND_SIZE,
    }


@pytest.mark.parametrize("weight", [1, 437.5, 1000])
def test_supported_weight_is_numeric_and_unrounded(weight):
    tokens = tokens_from(text_node("4:2", fontWeight=weight))
    assert tokens.keys() == tokens_from(text_node("4:2")).keys()
    group, = tokens.values()
    values = measurements(group)
    assert values == [*FAMILY_AND_SIZE, ("fontWeight", weight)]
    value, = [value for kind, value in values if kind == "fontWeight"]
    assert type(value) in (int, float)


@pytest.mark.parametrize("style", [
    {}, {"fontWeight": None}, {"fontWeight": "550"}, {"fontWeight": True}, {"fontWeight": 0}, {"fontWeight": 1001},
], ids=["missing", "null", "string", "boolean", "below-minimum", "above-maximum"])
def test_missing_or_invalid_weight_leaves_other_measurements_intact(style):
    group, = tokens_from(text_node("4:2", **style)).values()
    assert measurements(group) == FAMILY_AND_SIZE
