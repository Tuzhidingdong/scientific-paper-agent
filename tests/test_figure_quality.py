from smaf.figures.quality import WIDTHS_MM, _is_panel_label


class FakeText:
    def __init__(self, text, weight="normal"):
        self.text = text
        self.weight = weight

    def get_text(self):
        return self.text

    def get_fontweight(self):
        return self.weight


def test_width_profiles_are_fixed():
    assert WIDTHS_MM == {"one_third": 58.0, "single_column": 89.0, "double_column": 183.0}


def test_panel_label_requires_single_lowercase_bold_letter():
    assert _is_panel_label(FakeText("a", "bold"))
    assert _is_panel_label(FakeText("z", "heavy"))
    assert not _is_panel_label(FakeText("a", "normal"))
    assert not _is_panel_label(FakeText("ab", "bold"))
    assert not _is_panel_label(FakeText("A", "bold"))
