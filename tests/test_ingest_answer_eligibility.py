"""B7/B8: only the current visual choices may change a draft and its provenance."""

import hashlib
import json
import shutil
from urllib.parse import urlencode

import pytest

from kinbase_design.artifacts import runtime
from kinbase_design.ingest import render_questions, summary
from kinbase_design.ingest.quantize import measurements
from tests.m2_support import dimension_px, provenance_at, read_json
from tests.support import pointer_value, request
from tests.test_m2_capture import tree_hashes

GAP = "/style/space/small/$value"
CHOICES = ("choice-one", "choice-two", "choice-three", "choice-four", "choice-five")


@pytest.fixture
def save_gap_question(library, language, monkeypatch, tmp_path):
    root = library.workspace / "drafts" / "spacing"
    shutil.copytree(library.path().parent / "assets", root / "assets")
    language["id"] = root.name
    language["components"]["hero"]["properties"].update({
        "display": "flex", "flex-direction": "column", "gap": "{space.small}"})
    assert pointer_value(language, GAP) == "8px"
    (root / "working.json").write_text(json.dumps(language))
    provenance = {"": {"kind": "inferred", "method": "Fixture defaults", "inputs": []}}
    (root / "provenance.json").write_text(json.dumps(provenance))
    state = {"mapping": "heuristic", "facts": measurements([]), "assets": [], "notes": [],
             "views": [], "references": [], "artifacts": []}
    (root / "state.json").write_text(json.dumps(state))

    # A successful CLI answer refreshes previews in a separate process.
    empty_installation = tmp_path / "empty-playwright-installation"
    empty_installation.mkdir()
    library.command_env["PLAYWRIGHT_BROWSERS_PATH"] = str(empty_installation)

    def save(values, *, verified=True):
        candidates = [{"id": CHOICES[i], "value": value} for i, value in enumerate(values)]
        target = {"pointer": GAP, "construct": "hero", "state": "default", "reason": "Choose the gap"}
        question = {**target, "id": "question-1", "targets": [target], "value": "8px", "candidates": candidates}
        # Supply only the browser observations. The real preview code validates,
        # groups equal appearances and saves the offered and retained candidates.
        pixels = {item["id"]: hashlib.sha256(str(dimension_px(item["value"])).encode()).hexdigest()
                  for item in candidates}

        def observe(module, job):
            assert module == "kinbase_design.ingest.question_preview"
            if not verified:
                raise ValueError("Preview verification unavailable")
            return {"candidates": [{"question": item["question"], "candidate": item["candidate"],
                                    "pixels": pixels[item["candidate"]]} for item in job["candidates"]]}

        monkeypatch.setattr(runtime, "run_job", observe)
        render_questions(library.library, library.workspace, root.name, [question])
        assert summary(library.library, library.workspace, root.name)["accepted"]
        return root

    return save


def post_answer(app, root, candidate):
    body = urlencode({"question": "question-1", "candidate": candidate}).encode()
    return request(app, f"/ingest/drafts/{root.name}/answer", "POST", body, "application/x-www-form-urlencoded")


def assert_choice(root, candidate, value):
    assert pointer_value(read_json(root / "working.json"), GAP) == value
    chosen = provenance_at(read_json(root / "provenance.json"), GAP)
    assert chosen["kind"] == "chosen" and chosen["choice"] == "question-1/" + candidate
    question, = read_json(root / "questions.json")
    assert question["answer"] == candidate and question["value"] == value


def test_cli_rejects_question_when_preview_verification_failed(library, save_gap_question):
    root = save_gap_question(["8px", "12px"], verified=False)
    question, = read_json(root / "questions.json")
    assert not question["visual"] and question["preview_problem"]
    assert [item["value"] for item in question["candidates"]] == ["8px", "12px"]
    assert question["candidates"][1]["id"] == "choice-two"
    assert library.json("questions", root.name) == []
    before = tree_hashes(root)
    library.cli("answer", root.name, "question-1", "choice-two", code=2)
    assert tree_hashes(root) == before


def test_workbench_rejects_lone_usable_candidate(app, save_gap_question):
    root = save_gap_question(["14px"])
    question, = read_json(root / "questions.json")
    assert not question["visual"]
    assert [item["value"] for item in question["candidates"]] == ["14px"]
    assert question["candidates"][0]["id"] == "choice-one"
    assert question["candidates"][0]["preview_kind"] == "candidate"
    before = tree_hashes(root)
    assert post_answer(app, root, "choice-one")["status"] == 400
    assert tree_hashes(root) == before


def test_workbench_rejects_visually_identical_evidence(app, save_gap_question):
    root = save_gap_question(["8px", "12px", "0.75rem"])
    question, = read_json(root / "questions.json")
    assert question["visual"] and [item["value"] for item in question["candidates"]] == ["8px", "12px"]
    evidence, = question["evidence_candidates"]
    assert evidence["id"] == "choice-three" and evidence["value"] == "0.75rem"
    assert evidence["preview_pixels"] == question["candidates"][1]["preview_pixels"]
    before = tree_hashes(root)
    assert post_answer(app, root, "choice-three")["status"] == 400
    assert tree_hashes(root) == before


@pytest.fixture
def answered_gap(app, save_gap_question):
    root = save_gap_question(["8px", "12px", "16px", "20px", "24px"])
    assert post_answer(app, root, "choice-two")["status"] == 303
    assert_choice(root, "choice-two", "12px")
    current, = read_json(root / "summary.json")["question_items"]
    assert current["answer"] == "choice-two" and current["value"] == "12px"
    question, = read_json(root / "questions.json")
    assert question["visual"]
    assert [item["value"] for item in question["candidates"]] == ["8px", "12px", "16px", "20px"]
    evidence, = question["evidence_candidates"]
    assert evidence["id"] == "choice-five" and evidence["value"] == "24px"
    return root


def test_cli_rejects_fifth_alternative_without_replacing_choice(library, answered_gap):
    before = tree_hashes(answered_gap)
    library.cli("answer", answered_gap.name, "question-1", "choice-five", code=2)
    assert tree_hashes(answered_gap) == before


def test_cli_can_supersede_with_an_offered_choice(library, answered_gap):
    library.cli("answer", answered_gap.name, "question-1", "choice-four")
    assert_choice(answered_gap, "choice-four", "20px")


def test_workbench_can_supersede_with_an_offered_choice(app, answered_gap):
    assert post_answer(app, answered_gap, "choice-three")["status"] == 303
    assert_choice(answered_gap, "choice-three", "16px")
