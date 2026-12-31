"""CSS token discovery takes its context from roots and bare theme switches (B18)."""

import pytest

from tests.test_m5_meaning import CORPUS, by_subject, meaning


def discover_css(library, tmp_path, css):
    sheet = tmp_path / "tokens.css"
    sheet.write_text(css)
    artifact = library.json("import-artifact", "--file", sheet, "--kind", "css")["artifact"]
    return meaning(library, "discover", "--corpus", CORPUS, "--from", artifact)


@pytest.mark.parametrize("rule, ignored", [
    (".highlight { --text-base: #abcdef; --fill-tile: #445566; }", 2),
    (".darkroom { --gap-card: 8px; }", 1),
    ("[data-theme-toggle] { --text-label: #334455; }", 1),
], ids=["highlight", "darkroom", "theme-toggle"])
def test_local_overrides_are_counted_per_declaration(library, tmp_path, rule, ignored):
    result = discover_css(library, tmp_path, ":root { --text-base: #113355; }" + rule)
    assert set(by_subject(result)) == {"css.text-base"}
    assert result["tokens"] == 1
    assert result["contexts"] == ["base"]
    problem, = result["problems"]
    assert problem["message"].startswith(f"{ignored} custom property declarations outside a root or theme scope")
    base = meaning(library, "define", "css.text-base", "--corpus", CORPUS)
    assert base["contexts"] == {"base": {"value": "#113355"}}


@pytest.mark.parametrize("selector, context", [
    ('[data-theme = "dark"]', "dark"),
    ("[data-theme = 'light']", "light"),
])
def test_spaced_quoted_theme_attribute_defines_a_context(library, tmp_path, selector, context):
    result = discover_css(library, tmp_path,
                          ":root { --text-base: #113355; }"
                          f"{selector} {{ --text-base: #ddeeff; }}")
    assert result["problems"] == []
    assert result["contexts"] == ["base", context]
    base = meaning(library, "define", "css.text-base", "--corpus", CORPUS)
    assert base["contexts"] == {"base": {"value": "#113355"}, context: {"value": "#ddeeff"}}


def test_highlight_in_a_root_selector_list_does_not_supply_a_light_context(library, tmp_path):
    result = discover_css(library, tmp_path,
                          ":root, .highlight { --text-body: #203040; }"
                          ".dark { --text-body: #fafafa; }")
    assert result["problems"] == []
    assert result["contexts"] == ["base", "dark"]
    body = meaning(library, "define", "css.text-body", "--corpus", CORPUS)
    assert body["contexts"] == {"base": {"value": "#203040"}, "dark": {"value": "#fafafa"}}


def test_colour_scheme_query_supplies_the_root_context_in_a_mixed_selector_list(library, tmp_path):
    result = discover_css(library, tmp_path,
                          ":root { --text-body: #203040; }"
                          "@media (prefers-color-scheme: light) { .darkroom, :root { --text-body: #fafafa; } }")
    assert result["problems"] == []
    assert result["contexts"] == ["base", "light"]
    body = meaning(library, "define", "css.text-body", "--corpus", CORPUS)
    assert body["contexts"] == {"base": {"value": "#203040"}, "light": {"value": "#fafafa"}}
