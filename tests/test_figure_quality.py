from __future__ import annotations

from pathlib import Path

import pytest
PIL = pytest.importorskip("PIL")
from PIL import Image

from smaf.figures.quality import audit_figure


def _image(path: Path, image_format: str, size=(2200, 1200), dpi=(300, 300)) -> None:
    Image.new("RGB", size, "white").save(path, format=image_format, dpi=dpi)


def test_valid_pair_passes_with_visual_review(tmp_path: Path) -> None:
    png, tif = tmp_path / "figure.png", tmp_path / "figure.tif"
    _image(png, "PNG")
    _image(tif, "TIFF")
    report = audit_figure(png, tif)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert report["metadata"]["tif"]["sha256"]


def test_missing_dpi_fails_closed(tmp_path: Path) -> None:
    png, tif = tmp_path / "figure.png", tmp_path / "figure.tif"
    Image.new("RGB", (2200, 1200), "white").save(png, format="PNG")
    Image.new("RGB", (2200, 1200), "white").save(tif, format="TIFF")
    assert audit_figure(png, tif)["status"] == "FAIL"


def test_wrong_format_fails(tmp_path: Path) -> None:
    png, tif = tmp_path / "figure.png", tmp_path / "figure.tif"
    _image(png, "JPEG")
    _image(tif, "TIFF")
    report = audit_figure(png, tif)
    assert report["status"] == "FAIL"
    assert any(x["check"] == "PNG format" and x["status"] == "FAIL" for x in report["checks"])


def test_small_export_fails_three_column_width(tmp_path: Path) -> None:
    png, tif = tmp_path / "figure.png", tmp_path / "figure.tif"
    _image(png, "PNG", (500, 400))
    _image(tif, "TIFF", (500, 400))
    report = audit_figure(png, tif)
    assert report["status"] == "FAIL"
    assert any(x["check"] == "TIFF three-column width" and x["status"] == "FAIL" for x in report["checks"])



def test_matplotlib_export_creates_matching_single_column_pair_and_report(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from smaf.figures.quality import export_figure

    with plt.rc_context({"font.family": "Arial", "font.size": 7, "xtick.labelsize": 7, "ytick.labelsize": 7}):
        figure, axis = plt.subplots(figsize=(6, 4))
    axis.plot([0, 1, 2], [0, 1, 4])
    original_size = tuple(figure.get_size_inches())

    report = export_figure(figure, tmp_path / "Figure_1", width_mm=89, dpi=300)

    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert report["export"]["render_dpi"] > report["export"]["minimum_dpi"]
    assert tuple(figure.get_size_inches()) == original_size
    assert Path(report["files"]["png"]).is_file()
    assert Path(report["files"]["tif"]).is_file()
    assert Path(report["report_path"]).is_file()
    assert any(item["check"] == "TIFF target width" and item["status"] == "PASS"
               for item in report["checks"])
    plt.close(figure)


def test_matplotlib_export_refuses_overwrite_without_force(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from smaf.figures.quality import export_figure

    figure, _ = plt.subplots(figsize=(6, 4))
    export_figure(figure, tmp_path / "Figure_1", width_mm=89, dpi=300)
    with pytest.raises(FileExistsError):
        export_figure(figure, tmp_path / "Figure_1", width_mm=89, dpi=300)
    plt.close(figure)



def test_matplotlib_export_fails_nonstandard_source_typography(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from smaf.figures.quality import export_figure

    figure, axis = plt.subplots(figsize=(6, 4))
    axis.plot([0, 1], [0, 1])
    report = export_figure(figure, tmp_path / "Figure_bad", width_mm=89, dpi=300)
    typography = next(item for item in report["checks"]
                      if item["check"] == "Matplotlib source typography (Arial, 7 pt)")
    assert typography["status"] == "FAIL"
    assert report["status"] == "FAIL"
    plt.close(figure)
