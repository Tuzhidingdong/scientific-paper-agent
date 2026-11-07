import matplotlib.pyplot as plt
import pytest
from matplotlib import font_manager

from smaf.figures.quality import WIDTHS_MM, _is_panel_label, validate_figure


class FakeText:
    def __init__(self, text, weight="normal"):
        self.text = text
        self.weight = weight

    def get_text(self):
        return self.text

    def get_fontweight(self):
        return self.weight


def test_width_profiles_are_fixed():
    assert WIDTHS_MM == {"one_third": 61.0, "single_column": 89.0, "double_column": 183.0}


def test_panel_label_requires_single_lowercase_bold_letter():
    assert _is_panel_label(FakeText("a", "bold"))
    assert _is_panel_label(FakeText("z", "heavy"))
    assert not _is_panel_label(FakeText("a", "normal"))
    assert not _is_panel_label(FakeText("ab", "bold"))
    assert not _is_panel_label(FakeText("A", "bold"))


@pytest.fixture
def arial_lookup(monkeypatch):
    monkeypatch.setattr(font_manager, "findfont", lambda *args, **kwargs: "/mock/Arial.ttf")


def test_valid_figure_passes_mechanical_checks(arial_lookup):
    with plt.rc_context({
        "font.family": "Arial",
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "text.color": "black",
        "axes.labelcolor": "black",
        "xtick.color": "black",
        "ytick.color": "black",
    }):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.plot([0, 1], [0, 1], linewidth=1.0, color="#0072B2")
        ax.set_xlabel("Potential (V)")
        ax.set_ylabel("Current (mA)")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert errors == []


def test_nonstandard_font_size_is_rejected(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.set_xlabel("Potential (V)", fontsize=6, color="black")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert any(error["code"] == "TEXT_SIZE" for error in errors)


def test_unapproved_in_plot_title_is_rejected(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.set_title("My plot", color="black", fontsize=7)
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert any(error["code"] == "IN_PLOT_TITLE" for error in errors)

def test_shared_mplstyle_loads_and_enforces_fixed_typography():
    from matplotlib import rc_params_from_file

    params = rc_params_from_file("styles/smaf_publication.mplstyle", use_default_template=False)
    assert params["font.family"] == ["Arial"]
    assert params["font.size"] == 7
    assert params["axes.labelsize"] == 7
    assert params["xtick.labelsize"] == 7
    assert params["ytick.labelsize"] == 7
    assert params["legend.fontsize"] == 7
    assert params["text.color"] == "black"
    assert len(params["axes.prop_cycle"]) == 8
