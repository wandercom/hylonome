"""Meaning drafts retain supported DTCG values and the evidence for unusable aliases."""

import json

import pytest

from tests.test_m5_meaning import CORPUS, by_subject, draft, meaning, saved

INK = {"$type": "color", "$value": "#183044"}


def discover_dtcg(library, tmp_path, tokens):
    source = tmp_path / "palette.tokens.json"
    source.write_text(json.dumps(tokens), encoding="utf-8")
    artifact = library.json("import-artifact", "--file", source, "--kind", "dtcg")["artifact"]
    result = meaning(library, "discover", "--corpus", CORPUS, "--from", artifact)
    assert set(by_subject(result)) == set(tokens)
    return artifact


def draft_style(library, context="base"):
    language = "fixture-" + context
    draft(library, language, "--context", context)
    document, provenance = saved(library, language)
    return document["style"], provenance


def test_draft_keeps_the_complete_gradient(library, tmp_path):
    fade = {"$type": "gradient", "$value": [
        {"color": "#183044", "position": 0}, {"color": "#ffffff", "position": 1}]}
    artifact = discover_dtcg(library, tmp_path, {"ink": INK, "fade": fade})
    style, provenance = draft_style(library)
    assert style["ink"] == INK
    assert style["fade"] == fade
    assert provenance["/style/fade/$value"] == {
        "kind": "source", "artifact": artifact, "location": "/fade/$value"}


def test_draft_keeps_the_selected_gradient_and_its_base_color_reference(library, tmp_path):
    light = [{"color": "#ffffff", "position": 0}, {"color": "#183044", "position": 1}]
    dark = [{"color": "{ink}", "position": 0}, {"color": "#ffffff", "position": 1}]
    fade = {"$type": "gradient", "light": {"$value": light}, "dark": {"$value": dark}}
    artifact = discover_dtcg(library, tmp_path, {"ink": INK, "fade": fade})
    style, provenance = draft_style(library, "dark")
    assert style["ink"] == INK
    assert style["fade"] == {"$type": "gradient", "$value": dark}
    assert provenance["/style/fade/$value"] == {
        "kind": "source", "artifact": artifact, "location": "/fade/dark/$value"}


def test_draft_keeps_shadow_color_and_blur_references(library, tmp_path):
    mist = {"$type": "shadow", "$value": {
        "color": "{ink}", "offsetX": "0px", "offsetY": "2px", "blur": "{softness}", "spread": "0px"}}
    softness = {"$type": "dimension", "$value": "6px"}
    artifact = discover_dtcg(library, tmp_path, {"ink": INK, "mist": mist, "softness": softness})
    style, provenance = draft_style(library)
    assert style["mist"] == mist
    assert style["ink"] == INK
    assert style["softness"] == softness
    assert provenance["/style/mist/$value"] == {
        "kind": "source", "artifact": artifact, "location": "/mist/$value"}


def test_draft_omits_both_sides_of_an_alias_cycle(library, tmp_path):
    echo = {"$type": "color", "$value": "{ink}"}
    artifact = discover_dtcg(library, tmp_path, {
        "dawn": {"$type": "color", "$value": "{dusk}"},
        "dusk": {"$type": "color", "$value": "{dawn}"},
        "echo": echo,
        "ink": INK,
    })
    style, provenance = draft_style(library)
    assert style["ink"] == INK
    assert style["echo"] == echo
    assert provenance["/style/echo/$value"] == {
        "kind": "source", "artifact": artifact, "location": "/echo/$value"}
    assert "dawn" not in style
    assert "dusk" not in style


@pytest.fixture
def mismatched_tokens():
    return {
        "accent": {"$type": "color", "$value": "{inset}"},
        "inset": {"$type": "dimension", "$value": "12px"},
        "paper": {"$type": "color", "$value": "#ffffff"},
    }


def test_draft_omits_a_color_alias_to_a_dimension(library, tmp_path, mismatched_tokens):
    discover_dtcg(library, tmp_path, mismatched_tokens)
    style, _ = draft_style(library)
    assert style["inset"] == mismatched_tokens["inset"]
    assert style["paper"] == mismatched_tokens["paper"]
    assert "accent" not in style


def test_draft_omits_the_dependent_but_preserves_both_definitions(library, tmp_path, mismatched_tokens):
    mismatched_tokens["highlight"] = {"$type": "color", "$value": "{accent}"}
    artifact = discover_dtcg(library, tmp_path, mismatched_tokens)
    before = {name: meaning(library, "define", name, "--corpus", CORPUS) for name in ("accent", "highlight")}
    style, _ = draft_style(library)
    assert style["inset"] == mismatched_tokens["inset"]
    assert style["paper"] == mismatched_tokens["paper"]
    for name, definition in before.items():
        assert name not in style
        assert definition["standing"] == "gap"
        assert definition["gap"]["reason"] == "unsupported-value"
        assert definition["contexts"]["base"]["value"] == mismatched_tokens[name]["$value"]
        assert definition["contexts"]["base"]["unsupported"]
        assert definition["source"] == {
            "kind": "source", "artifact": artifact, "location": f"json:/{name}/$value"}
        assert meaning(library, "define", name, "--corpus", CORPUS) == definition
