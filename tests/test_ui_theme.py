import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dashboard_elements import style_comparison_table
from theme import UI_THEMES, apply_ui_theme


class UiThemeTests(unittest.TestCase):
    def test_selected_stylesheet_and_chart_colours(self):
        for name in UI_THEMES:
            with self.subTest(theme=name), patch("streamlit.markdown") as markdown:
                colors = apply_ui_theme(name)
                html = markdown.call_args.args[0]
                styles_dir = Path(__file__).resolve().parents[1] / "src" / "styles"
                self.assertIn((styles_dir / "shared.css").read_text(encoding="utf-8"), html)
                self.assertIn((styles_dir / f"{name.lower()}.css").read_text(encoding="utf-8"), html)
                other = "dark" if name == "Light" else "light"
                self.assertNotIn((styles_dir / f"{other}.css").read_text(encoding="utf-8"), html)
                self.assertEqual(colors, UI_THEMES[name])
                self.assertTrue(markdown.call_args.kwargs["unsafe_allow_html"])

    def test_unknown_theme_is_rejected(self):
        with patch("streamlit.markdown") as markdown:
            with self.assertRaises(KeyError):
                apply_ui_theme("Unknown")
            markdown.assert_not_called()

    def test_comparison_text_is_centered_on_average_in_both_themes(self):
        values = pd.DataFrame(
            {"above": [1.0, 2.0, 1.0], "below": [1.0, 0.0, 1.0], "flat": [3.0, 3.0, 3.0]}
        )
        for name, colors in UI_THEMES.items():
            with self.subTest(theme=name):
                styles = style_comparison_table(values, name)._compute().ctx
                self.assertEqual(dict(styles[(0, 0)])["color"], colors["chart_text"].lower())
                self.assertEqual(dict(styles[(1, 0)])["color"], colors["table_positive"].lower())
                self.assertEqual(dict(styles[(1, 1)])["color"], colors["table_negative"].lower())
                self.assertEqual(dict(styles[(2, 0)])["color"], colors["chart_text"].lower())
                self.assertNotIn((0, 2), styles)

    def test_comparison_table_handles_missing_values(self):
        values = pd.DataFrame({"mixed": [1.0, None, 2.0], "missing": [None, None, None]})
        for name, colors in UI_THEMES.items():
            with self.subTest(theme=name):
                styler = style_comparison_table(values, name)
                self.assertEqual(dict(styler._compute().ctx[(1, 0)])["color"], colors["chart_text"].lower())
                self.assertIn("nan", styler.to_html())


if __name__ == "__main__":
    unittest.main()
