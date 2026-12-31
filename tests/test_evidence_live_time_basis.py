"""Live Figma observations have their own dates, even in historical snapshots."""

from base64 import b64decode
import json

import pytest

from kinbase_design.artifacts.bundle import import_bundle, metadata
from kinbase_design.design_evidence import export
from kinbase_design.figma import tokens_from
from tests.test_content_evidence_export import SyntheticFigma, publisher_record, records

# A one-pixel PNG for the versioned render member.
PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgaPgPAAIDAYAkYfWXAAAAAElFTkSuQmCC")


def live(kind, observed_at=None):
    observation = {"kind": kind, "member": kind + ".json", "file_version": None,
                   "association": "live-unversioned"}
    if observed_at is not None:
        observation["observed_at"] = observed_at
    return observation


def stored_snapshot(workspace, file_key, version, modified, *observations, **source):
    # A fresh pull always stamps live members. Store the legacy form at import time.
    api = SyntheticFigma(version=version, modified=modified, **source)
    color = {"resolvedType": "COLOR", "valuesByMode": {"dark": {"r": 0, "g": 1, "b": 0}}}
    payloads = {"comments": api.comments, "variables": {"meta": {"variables": {"v1": color}}}}
    members = {"figma.json": api.file, "tokens.json": tokens_from(api.file["document"]),
               "observations.json": observations}
    files = {name: json.dumps(value).encode() for name, value in members.items()}
    for observation in observations:
        kind = observation["kind"]
        files[observation["member"]] = PNG if kind == "render" else json.dumps(payloads[kind]).encode()
    details = {"source": {"provider": "figma", "file_key": file_key, "version": version},
               "observations": observations}
    return import_bundle(workspace, files, "figma-export", details)


def exported(workspace, artifact):
    created = metadata(workspace, artifact)["created"]
    out = workspace / f"{artifact}.jsonl"
    export(workspace, artifact, out)
    rows = records(out)
    for row in rows:
        publisher_record(row)
        assert row["source"]["digest"] == artifact
    by_kind = {row["source"]["evidence_kind"]: row for row in rows}
    assert len(by_kind) == len(rows)
    return created, by_kind


def assert_live(record, updated_at, time_basis):
    assert record["source"]["version"] is None
    assert record["updated_at"] == updated_at
    assert record["source"]["time_basis"] == time_basis


def test_untimed_comment_uses_artifact_creation_time(tmp_path):
    artifact = stored_snapshot(tmp_path, "bloom", "9", "2021-04-05T12:00:00Z",
                               live("comments"), comment_id="c7")
    created, rows = exported(tmp_path, artifact)
    comment = rows["comment-observation"]
    assert comment["source"]["comment_id"] == "c7"
    assert_live(comment, created, "capture-fallback")


def test_untimed_variables_use_artifact_creation_time_and_stay_unversioned(tmp_path):
    artifact = stored_snapshot(tmp_path, "grove", "12", "2022-02-03T09:00:00Z", live("variables"))
    created, rows = exported(tmp_path, artifact)
    assert_live(rows["variables-reference"], created, "capture-fallback")


def test_node_and_untimed_comment_in_one_snapshot_use_different_dates(tmp_path):
    modified = "2023-01-02T00:00:00Z"
    artifact = stored_snapshot(tmp_path, "synthetic-file", "15", modified, live("comments"),
                               node_id="6:3", comment_id="c8")
    created, rows = exported(tmp_path, artifact)
    node = rows["node-values"]
    assert node["source"]["node_id"] == "6:3"
    assert node["source"]["version"] == "15"
    assert node["updated_at"] == modified
    assert node["source"]["time_basis"] == "source-modified"
    assert rows["comment-observation"]["source"]["comment_id"] == "c8"
    assert_live(rows["comment-observation"], created, "capture-fallback")


def test_jsonl_keeps_variables_observation_time_separate_from_untimed_comment(tmp_path):
    observed = "2025-06-03T14:00:00Z"
    artifact = stored_snapshot(tmp_path, "pool", "42", "2020-01-01T00:00:00Z",
                               live("variables", observed), live("comments"), comment_id="c9")
    created, rows = exported(tmp_path, artifact)
    assert_live(rows["variables-reference"], observed, "observed")
    assert rows["comment-observation"]["source"]["comment_id"] == "c9"
    assert_live(rows["comment-observation"], created, "capture-fallback")


def test_same_comment_keeps_its_identity_across_legacy_snapshots(tmp_path):
    first = stored_snapshot(tmp_path, "bloom", "9", "2021-04-05T12:00:00Z",
                            live("comments"), comment_id="c7")
    second = stored_snapshot(tmp_path, "bloom", "10", "2021-05-06T12:00:00Z",
                             live("comments"), comment_id="c7")
    first_created, first_rows = exported(tmp_path, first)
    second_created, second_rows = exported(tmp_path, second)
    old = first_rows["comment-observation"]
    new = second_rows["comment-observation"]
    assert old["source"]["comment_id"] == new["source"]["comment_id"] == "c7"
    assert old["source"]["digest"] != new["source"]["digest"]
    assert old["id"] == new["id"]
    assert_live(old, first_created, "capture-fallback")
    assert_live(new, second_created, "capture-fallback")


def test_comment_observation_time_takes_precedence_without_changing_identity(tmp_path):
    observed = "2025-06-04T11:00:00Z"
    artifact = stored_snapshot(tmp_path, "bloom", "9", "2021-04-05T12:00:00Z",
                               live("comments", observed), comment_id="c7")
    _, rows = exported(tmp_path, artifact)
    assert_live(rows["comment-observation"], observed, "observed")
    legacy = stored_snapshot(tmp_path, "bloom", "9", "2021-04-05T12:00:00Z",
                             live("comments"), comment_id="c7")
    _, previous = exported(tmp_path, legacy)
    assert rows["comment-observation"]["id"] == previous["comment-observation"]["id"]


def test_versioned_render_keeps_the_document_modification_time(tmp_path):
    modified = "2023-01-02T00:00:00Z"
    render = {"kind": "render", "node_id": "1:2", "file_version": "15", "member": "render-313a32.png"}
    artifact = stored_snapshot(tmp_path, "synthetic-file", "15", modified, render)
    _, rows = exported(tmp_path, artifact)
    reference = rows["render-reference"]
    assert reference["source"]["node_id"] == "1:2"
    assert reference["source"]["version"] == "15"
    assert reference["updated_at"] == modified
    assert reference["source"]["time_basis"] == "source-modified"


def test_live_time_without_timezone_rejects_the_whole_export(tmp_path):
    artifact = stored_snapshot(tmp_path, "grove", "12", "2022-02-03T09:00:00Z",
                               live("variables", "2025-06-03T14:00:00"))
    out = tmp_path / "evidence.jsonl"
    with pytest.raises(ValueError, match="updated_at"):
        export(tmp_path, artifact, out)
    assert not out.exists()
