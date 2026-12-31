"""Heading binding uses the visible hero blocks across display: contents wrappers."""
import pytest

pytestmark = pytest.mark.browser

EYEBROW = '<p data-kd-slot="hero.eyebrow">Field notes</p>'
TITLE = '<h1 data-kd-slot="hero.title">The garden path</h1>'
BODY = '<p data-kd-slot="hero.body">The first leaves have opened.</p>'


@pytest.fixture
def check_hero(page, library, language):
    from kinbase_design.checks.browser import observe
    from kinbase_design.checks.composition import evaluate
    from kinbase_design.checks.evaluate import Evaluation
    from tests.composition_support import language_for_content

    document = language_for_content(library, language)
    vocabulary = library.json("vocabulary")

    def check(markup, before, after, extra=""):
        page.set_content(f"""<!doctype html>
          <style>
            section {{display:flex; flex-direction:column}}
            div {{display:contents}}
            h1, p {{margin:0; line-height:20px}}
            [data-kd-slot="hero.eyebrow"] {{margin-bottom:{before}px}}
            [data-kd-slot="hero.body"] {{margin-top:{after}px}}
            {extra}
          </style>
          <section data-kd-construct="hero">{markup}</section>""")
        # Measure the three hero slots directly, independent of sibling traversal.
        slots = page.locator('[data-kd-slot^="hero."]').all()
        previous, heading, following = [slot.bounding_box() for slot in slots]
        assert heading["y"] - previous["y"] - previous["height"] == before
        assert following["y"] - heading["y"] - heading["height"] == after
        observed = observe(page, vocabulary)["composition"]
        evaluation = Evaluation(document, vocabulary)
        evaluate(evaluation, "index.html", page.viewport_size["width"], observed)
        findings = [f for f in evaluation.findings if f["rule"] == "heading-binding"]
        return observed["headingBindings"], findings

    return check


def assert_violation(findings, before, after):
    assert len(findings) == 1, findings
    finding = findings[0]
    assert finding["type"] == "violation", finding
    assert not finding.get("exception"), finding
    assert finding["target"] == "hero.title", finding
    assert finding["measured"] == {"before": before, "after": after,
                                   "previous": "hero.eyebrow", "next": "hero.body"}, finding


def test_wrapped_heading_reports_equal_gaps(check_hero):
    _, findings = check_hero(f"{EYEBROW}<div>{TITLE}</div>{BODY}", 12, 12)
    assert_violation(findings, 12, 12)


def test_wrapped_preceding_paragraph_keeps_its_slot(check_hero):
    _, findings = check_hero(f"<div>{EYEBROW}</div>{TITLE}{BODY}", 4, 16)
    assert_violation(findings, 4, 16)


def test_nested_following_paragraph_keeps_its_slot(check_hero):
    _, findings = check_hero(f"{EYEBROW}{TITLE}<div><div>{BODY}</div></div>", 8, 20)
    assert_violation(findings, 8, 20)


def test_nearer_wrapped_paragraph_binds_before_later_sibling(check_hero, page):
    later = '<p style="margin-top:16px">A later note.</p>'
    bindings, findings = check_hero(f"{EYEBROW}{TITLE}<div>{BODY}</div>{later}", 8, 4)
    heading = page.get_by_role("heading").bounding_box()
    distant = page.get_by_text("A later note.", exact=True).bounding_box()
    assert distant["y"] - heading["y"] - heading["height"] == 40
    assert len(bindings) == 1, bindings
    binding = bindings[0]
    assert binding["target"] == "hero.title"
    assert (binding["before"], binding["after"]) == (8, 4), binding
    assert binding["previous"] == "hero.eyebrow"
    assert binding["next"] == "hero.body"
    assert not findings, findings


def test_hidden_paragraph_before_wrapped_following_block_is_ignored(check_hero):
    hidden = "<p hidden>Hidden note.</p>"
    _, findings = check_hero(f"{EYEBROW}{TITLE}{hidden}<div>{BODY}</div>", 6, 10)
    assert_violation(findings, 6, 10)


@pytest.mark.parametrize("display", ["contents", "flex"])
def test_nested_card_contributes_only_its_own_box(check_hero, page, display):
    card = '<article data-kd-construct="card"><h2 data-kd-slot="card.title">The orchard</h2></article>'
    bindings, findings = check_hero(f"{EYEBROW}{TITLE}{card}{BODY}", 8, 24, f"""
        article {{display:{display}}}
        h2 {{margin:4px 0 0; line-height:20px}}
        [data-kd-slot="hero.body"] {{margin-top:0}}
    """)
    heading = page.locator('[data-kd-slot="hero.title"]').bounding_box()
    inner = page.locator('[data-kd-slot="card.title"]').bounding_box()
    assert inner["y"] - heading["y"] - heading["height"] == 4
    assert len(bindings) == 1, bindings
    if display == "contents":
        assert_violation(findings, 8, 24)
    else:
        assert bindings[0]["next"] == "card", bindings
        assert bindings[0]["after"] == 0, bindings
        assert not findings, findings


def test_boxless_card_before_heading_keeps_its_own_neighbors(check_hero):
    card = ('<article data-kd-construct="card"><p data-kd-slot="card.eyebrow">Field notes</p>'
            '<h2 data-kd-slot="card.title">The orchard</h2><p data-kd-slot="card.body">New buds.</p></article>')
    bindings, findings = check_hero(f"{EYEBROW}<div>{card}</div>{TITLE}{BODY}", 72, 8, """
        [data-kd-slot="hero.eyebrow"] {margin-bottom:0}
        article {display:contents}
        h2 {margin:8px 0 4px; line-height:20px}
    """)
    assert [(b["target"], b["previous"], b["next"], b["before"], b["after"]) for b in bindings] == [
        ("card.title", "card.eyebrow", "card.body", 8, 4),
        ("hero.title", "hero.eyebrow", "hero.body", 72, 8),
    ]
    assert not findings, findings


@pytest.mark.parametrize("display", ["flex", "contents"])
def test_wrapped_heading_cannot_borrow_a_block_outside_its_construct(page, library, display):
    from kinbase_design.checks.browser import observe

    page.set_content(f"""<!doctype html>
      <style>
        main, section {{display:flex; flex-direction:column; gap:12px}}
        section {{display:{display}}}
        div {{display:contents}}
        h1, p {{margin:0}}
      </style>
      <main><p>Outside the hero.</p>
        <section data-kd-construct="hero"><div>{TITLE}</div>{BODY}</section>
      </main>""")
    observed = observe(page, library.json("vocabulary"))["composition"]
    assert not observed["headingBindings"], observed


def test_wrapped_block_in_a_separate_column_is_not_a_vertical_neighbor(check_hero):
    bindings, findings = check_hero(f"{EYEBROW}{TITLE}<div>{BODY}</div>", 8, 20, """
        h1, p {width:240px}
        [data-kd-slot="hero.body"] {align-self:end}
    """)
    assert not bindings, bindings
    assert not findings, findings


def test_wrapped_paragraph_overlapping_the_heading_is_not_a_vertical_neighbor(check_hero):
    bindings, findings = check_hero(f"<div>{EYEBROW}</div>{TITLE}{BODY}", -4, 12)
    assert not bindings, bindings
    assert not findings, findings
