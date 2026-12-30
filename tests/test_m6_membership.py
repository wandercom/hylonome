"""Permitted values and token paths in the exported verification contract."""

from kinbase_design.export.contract import expected


def test_exported_font_stack_and_weights(language, vocabulary):
    fonts = language["style"]["type"]
    fonts["family"]["$value"] = ["MiXeD Sans", "serif"]
    fonts["medium"] = {"$type": "fontWeight", "$value": 550}

    closed = expected(language, vocabulary, language["id"])["closed_set"]
    assert closed["font_families"] == {"type.family": "mixed sans"}
    assert closed["font_weights"] == {"type.weight": 400, "type.medium": 550}


def test_fractional_rem_in_pixels(language, vocabulary):
    language["style"]["size"]["body"]["$value"] = "1.15625rem"
    language["style"]["space"]["small"]["$value"] = "0.34375rem"
    language["components"]["card"]["properties"]["padding"] = "{space.small}"

    closed = expected(language, vocabulary, language["id"])["closed_set"]
    assert closed["font-size"]["size.body"] == 18.5
    assert closed["space"]["space.small"] == 5.5


def test_exported_dimension_scales(language, vocabulary):
    sizes = language["style"]["size"]
    sizes["limit"] = {"$value": "640px"}
    sizes["corner"] = {"$value": "6px"}
    language["components"]["card"]["properties"] = {"max-width": "{size.limit}", "border-radius": "{size.corner}"}

    contract = expected(language, vocabulary, language["id"])
    assert contract["breakpoints"] == {"md": 768, "lg": 1280}
    closed = contract["closed_set"]
    # The fixture leaves space.small and size.large unreferenced.
    assert closed["space"] == {"space.small": 8}
    assert closed["font-size"] == {"size.body": 16, "size.large": 24}
    assert closed["border-radius"] == {"size.corner": 6, "size.large": 24}


def test_equal_spacing_uses_first_sorted_path(language, vocabulary):
    # Insert the alphabetically earlier path after space.small.
    language["style"]["space"]["compact"] = {"$value": "8px"}

    closed = expected(language, vocabulary, language["id"])["closed_set"]
    assert closed["space"] == {"space.compact": 8}
