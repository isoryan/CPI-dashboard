"""Tests for the font-coverage check in prepare_data.py (standard library only).

Run from this folder:  python -m unittest test_font_check -v
"""
import sys
sys.dont_write_bytecode = True  # keep the folder free of __pycache__

import os
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prepare_data as pd_script  # noqa: E402

MINUS = '−'


def build_draft_page():
    """Render the page exactly as prepare_data.py does before subsetting fonts."""
    payload = pd_script.prepare_cpi_data()
    return pd_script.generate_index_html(payload, {k: '' for k in pd_script.FONT_FILES})


class JsEscapeDecodingTests(unittest.TestCase):
    def test_escapes_are_decoded_in_strings_and_template_literals(self):
        src = r"""const a = '−'; const b = "\u{2212}"; const c = `x\x41${ ok ? '·' : "" }y`;"""
        found = ''.join(pd_script._js_string_literals(src))
        self.assertIn(MINUS, found)          # \uXXXX and \u{...}
        self.assertIn('A', found)            # \xXX inside a template literal
        self.assertIn('·', found)       # \uXXXX inside a ${...} expression
        self.assertNotIn('2212', found)      # escape digits are not recorded as text


class FontCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = build_draft_page()

    def test_page_writes_minus_only_as_an_escape(self):
        # Guards the premise of the next test: the minus reaches the page only via '−'.
        self.assertNotIn(MINUS, self.page)
        self.assertIn('\\u2212', self.page)
        visible, _ = pd_script.collect_page_characters(self.page)
        self.assertIn(MINUS, visible)

    def test_check_stops_when_escaped_minus_is_missing_from_subset(self):
        original_populate = pd_script.subset.Subsetter.populate

        def populate_without_minus(self, *args, text='', **kwargs):
            return original_populate(self, *args, text=text.replace(MINUS, ''), **kwargs)

        with mock.patch.object(pd_script.subset.Subsetter, 'populate', populate_without_minus):
            with self.assertRaises(ValueError) as ctx:
                pd_script.build_fonts(self.page)
        self.assertIn('U+2212', str(ctx.exception))

    def test_check_passes_on_the_real_page(self):
        fonts = pd_script.build_fonts(self.page)
        self.assertEqual(set(fonts), set(pd_script.FONT_FILES))


if __name__ == '__main__':
    unittest.main()
