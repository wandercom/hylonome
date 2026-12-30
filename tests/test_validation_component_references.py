"""R1: component references must resolve against the construct, layout and assets."""

from tests.support import assert_finding


def test_undeclared_component_state(library, language):
    library.validate()
    language["components"]["listing-card"]["states"] = {"pinned": {}}
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/components/listing-card/states/pinned", {})


def test_undeclared_component_slot(library, language):
    library.validate()
    language["components"]["listing-card"]["slots"]["badge"] = {}
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/components/listing-card/slots/badge", {})


def test_undeclared_component_variant(library, language):
    library.validate()
    language["components"]["listing-card"]["variant"] = "compact"
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/components/listing-card/variant", "compact")


def test_wrong_asset_kind_for_logo(library, language):
    library.validate()
    language["components"]["nav"]["assets"]["logo"] = "fixture-image:primary"
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/components/nav/assets/logo", "fixture-image:primary")
