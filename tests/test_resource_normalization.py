"""Offline correctness fixtures for normal embedded image/path handling."""
import unittest

from kinbase_design.checks.grouping import observation_context, resource


class ResourceNormalization(unittest.TestCase):
    def test_preview_paths_and_css_delimiters(self):
        self.assertEqual(resource("http://localhost/preview/assets/icon.svg"), "assets/icon.svg")
        self.assertEqual(resource("/tmp/work/preview/assets/a.png"), "assets/a.png")
        self.assertEqual(resource("file:///tmp/work/assets/icon.svg"), "assets/icon.svg")
        self.assertEqual(
            resource('url("http://localhost/preview/assets/a.png"), url(\'file:///tmp/work/assets/b.png\')'),
            'url("assets/a.png"), url(\'assets/b.png\')',
        )

    def test_embedded_image_is_not_rewritten(self):
        data = "data:image/svg+xml;base64,PHN2Zy8+"
        self.assertEqual(resource(data), data)
        # URL-encoded inline SVG content remains an inline image, even if
        # its descriptive text contains a familiar asset path.
        described = "data:image/svg+xml,%3Csvg%3E%3Cdesc%3E/preview/assets/icon.svg%3C/desc%3E%3C/svg%3E"
        self.assertEqual(resource(described), described)
        self.assertEqual(
            resource(f'url("{data}"), url("/tmp/preview/assets/a.png")'),
            f'url("{data}"), url("assets/a.png")',
        )
        self.assertEqual(observation_context({"image": True, "imageURL": data}), {"asset": data})

    def test_quoted_inline_description_with_spaces_preserves_adjacent_layers(self):
        data = "data:image/svg+xml,%3Csvg%3E%3Cdesc%3E icon /preview/assets/pic.svg %3C/desc%3E%3C/svg%3E"
        self.assertEqual(resource(data), data)
        self.assertEqual(observation_context({"image": True, "imageURL": data}), {"asset": data})
        uppercase = "DATA:" + data[5:]
        self.assertEqual(resource(uppercase), uppercase)
        for quote in ('"', "'"):
            inline = f"url({quote}{data}{quote})"
            self.assertEqual(resource(inline), inline)
            self.assertEqual(
                resource(inline + ', url("/tmp/preview/assets/a.png")'),
                inline + ', url("assets/a.png")',
            )

    def test_file_authority_is_not_an_asset_directory(self):
        for value in ("file://assets/icons/ui.svg", "file://preview/assets.svg"):
            self.assertEqual(resource(value), value)
            self.assertEqual(observation_context({"image": True, "imageURL": value}), {"asset": value})
        self.assertEqual(resource("file://server/tmp/assets/icon.svg"), "assets/icon.svg")
        self.assertEqual(resource("file:///tmp/assets/icon.svg"), "assets/icon.svg")
        self.assertEqual(resource('url("file://assets/icons/ui.svg"), url("file://server/tmp/assets/b.svg")'),
                         'url("file://assets/icons/ui.svg"), url("assets/b.svg")')

    def test_normalize_outer_preview_path_not_file_uri_in_query(self):
        suffix = "?source=file:///tmp/example.svg"
        for path in ("http://localhost/preview/assets/icon.svg", "/tmp/work/preview/assets/icon.svg"):
            self.assertEqual(resource(path + suffix), "assets/icon.svg" + suffix)
        self.assertEqual(resource("file://assets/icons/ui.svg" + suffix), "file://assets/icons/ui.svg" + suffix)
        self.assertEqual(resource("file://server/tmp/assets/icon.svg" + suffix), "assets/icon.svg" + suffix)
        self.assertEqual(resource("https://example.test/images/icon.svg?hint=/preview/assets/demo"),
                         "https://example.test/images/icon.svg?hint=/preview/assets/demo")

    def test_non_preview_paths_keep_identity(self):
        for value in (None, 5, "none", "assets/icon.svg", "https://example.test/images/photo.png"):
            self.assertEqual(resource(value), value)
        self.assertEqual(
            observation_context({"image": True, "asset": "assets/pinned.svg", "imageURL": "file:///tmp/assets/x.svg"}),
            {"asset": "assets/pinned.svg"},
        )
