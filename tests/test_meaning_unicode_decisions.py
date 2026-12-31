"""Unicode separators in local review text belong to the decision, even in an existing log (B20)."""

from functools import partial
import json
import subprocess

import pytest

from tests.test_m5_meaning import CORPUS, by_subject, corpus, meaning  # noqa: F401 (fixture)


@pytest.fixture
def library(library):
    # Apply the same timeout policy to corpus setup and every review command.
    library.cli = partial(library.cli, timeout=None)
    return library


def test_corpus_setup_and_review_run_without_timeouts(library, request, monkeypatch):
    run = subprocess.run
    timeouts = []

    def record_timeout(*args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return run(*args, **kwargs)

    # Observe both artifact imports and discovery before exercising the review commands.
    monkeypatch.setattr(subprocess, "run", record_timeout)
    request.getfixturevalue("corpus")
    chosen = meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer", "--accept",
                     "--note", "Soft\u2028sky")
    shown = by_subject(meaning(library, "show", CORPUS))["css.text-primary"]
    defined = meaning(library, "define", "css.text-primary", "--corpus", CORPUS)
    assert shown["decisions"] == defined["decisions"] == chosen["decisions"]
    assert timeouts and all(timeout is None for timeout in timeouts), timeouts


def test_accept_keeps_the_line_separator_in_the_note(library, corpus):
    note = "Soft\u2028sky"
    accepted = meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer", "--accept",
                       "--note", note)
    assert accepted["status"] == "chosen"
    assert accepted["meaning"] == {"property": "color", "emphasis": "neutral"}
    decision, = accepted["decisions"]
    assert decision["note"] == note
    primary = by_subject(meaning(library, "show", CORPUS))["css.text-primary"]
    assert primary["decisions"] == [decision]


def test_reopened_gap_keeps_the_paragraph_separator_in_the_reason(library, corpus):
    reason = "Await\u2029palette"
    meaning(library, "choose", CORPUS, "css.text-secondary", "--author", "Reviewer", "--gap", reason)
    secondary = by_subject(meaning(library, "show", CORPUS))["css.text-secondary"]
    assert secondary["status"] == "gap" and secondary["meaning"] is None
    assert secondary["gap"] == {"reason": "reviewed", "message": reason}
    decision, = secondary["decisions"]
    assert decision["gap"] == reason


def test_colour_choice_keeps_the_next_line_character_in_the_author(library, corpus):
    author = "Blue\u0085Reed"
    chosen = meaning(library, "choose", CORPUS, "css.text-primary", "--author", author,
                     "--property", "color", "--emphasis", "primary")
    assert chosen["status"] == "chosen" and chosen["author"] == author
    assert chosen["meaning"] == {"property": "color", "emphasis": "primary"}
    history = meaning(library, "define", "css.text-primary", "--corpus", CORPUS)
    decision, = history["decisions"]
    assert decision["author"] == author
    assert chosen["decisions"] == [decision]


@pytest.fixture
def decision_log(library, corpus):
    return library.workspace / "meaning" / CORPUS / "decisions.jsonl"


def test_a_separator_alone_is_not_an_author(library, decision_log):
    result = meaning(library, "choose", CORPUS, "css.text-primary", "--author", "\u0085", "--accept", code=2)
    assert result == {"error": "A decision needs an author"}
    assert not decision_log.exists()


def test_correction_extends_a_literal_unicode_log_and_links_to_the_same_token(library, decision_log):
    first = {"id": "decision-11111111111141118111111111111111", "ts": "2026-01-01T10:00:00+00:00",
             "author": "Reviewer One", "subject": "css.text-primary",
             "meaning": {"property": "color", "emphasis": "neutral"}, "gap": None,
             "note": "Soft\u2028sky", "supersedes": None}
    second = {"id": "decision-22222222222242228222222222222222", "ts": "2026-01-01T10:01:00+00:00",
              "author": "Reviewer Two", "subject": "css.text-secondary",
              "meaning": {"property": "color", "emphasis": "muted"}, "gap": None,
              "note": "Body copy", "supersedes": None}
    # Seed literal UTF-8 independently of how new choices are serialized.
    original = b"".join((json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
                        for entry in (first, second))
    decision_log.write_bytes(original)
    before = by_subject(meaning(library, "show", CORPUS))
    assert before["css.text-primary"]["decisions"] == [first]
    assert before["css.text-secondary"]["decisions"] == [second]
    assert decision_log.read_bytes() == original

    chosen = meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer Three",
                     "--property", "color", "--emphasis", "primary")
    extended = decision_log.read_bytes()
    assert extended.startswith(original)
    correction = json.loads(extended[len(original):])
    assert correction["supersedes"] == first["id"]
    assert correction["id"] == chosen["decision"] and correction["id"] not in {first["id"], second["id"]}
    assert chosen["decisions"] == [first, correction]
    after = by_subject(meaning(library, "show", CORPUS))
    assert after["css.text-primary"]["decisions"] == [first, correction]
    assert after["css.text-primary"]["decision"] == correction["id"]
    assert after["css.text-primary"]["meaning"] == {"property": "color", "emphasis": "primary"}
    assert after["css.text-secondary"]["decisions"] == [second]


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085", "\n\n"],
                         ids=["line-separator", "paragraph-separator", "next-line", "blank-record"])
def test_show_rejects_invalid_boundaries_between_decisions(library, decision_log, separator):
    meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer One", "--accept")
    meaning(library, "choose", CORPUS, "css.text-secondary", "--author", "Reviewer Two", "--accept")
    malformed = decision_log.read_bytes().replace(b"\n", separator.encode(), 1)
    decision_log.write_bytes(malformed)
    assert "error" in meaning(library, "show", CORPUS, code=2)
    assert decision_log.read_bytes() == malformed


def test_choose_refuses_to_append_after_a_truncated_decision(library, decision_log):
    meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer One", "--accept")
    truncated = decision_log.read_bytes() + b'{"id": "decision-'
    decision_log.write_bytes(truncated)
    result = meaning(library, "choose", CORPUS, "css.text-secondary", "--author", "Reviewer Two", "--accept", code=2)
    assert "error" in result
    assert decision_log.read_bytes() == truncated


def test_choose_rejects_an_invalid_json_number_before_appending(library, decision_log):
    meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer One", "--accept",
            "--note", "Sample")
    malformed = decision_log.read_bytes().replace(b'"Sample"', b"NaN")
    decision_log.write_bytes(malformed)
    result = meaning(library, "choose", CORPUS, "css.text-secondary", "--author", "Reviewer Two", "--accept", code=2)
    assert "error" in result
    assert decision_log.read_bytes() == malformed
