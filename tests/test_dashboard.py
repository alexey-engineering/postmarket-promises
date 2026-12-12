import copy
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook

from postmarket_promises import dashboard

ROOT = Path(__file__).resolve().parents[1]
CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


@pytest.fixture(scope="module")
def results() -> dict:
    return json.loads((ROOT / "reports/results.json").read_text())


@pytest.fixture(scope="module")
def workbook(results, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("out") / "dashboard.xlsx"
    dashboard.build(results, path)
    return path


@pytest.fixture(scope="module")
def charts(workbook) -> list:
    archive = zipfile.ZipFile(workbook)
    return [ElementTree.fromstring(archive.read(n))  # noqa: S314 - workbook built above
            for n in archive.namelist() if n.startswith("xl/charts/chart")]


def numbers(node) -> list[float]:
    return [float(v.text) for v in node.iter(f"{CHART}v")]


def test_every_formula_points_at_the_data_sheet_and_holds_its_value(workbook):
    formulas, values = load_workbook(workbook), load_workbook(workbook, data_only=True)
    checked = 0
    for sheet in formulas:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    target = cell.value.removeprefix("=Datos!").replace("$", "")
                    shown, stored = values[sheet.title][cell.coordinate].value, values["Datos"][target].value
                    assert stored is not None
                    assert shown == (pytest.approx(stored) if isinstance(stored, float) else stored)
                    checked += 1
    assert checked > 300


def test_workbook_has_no_macros_or_external_links(workbook):
    names = zipfile.ZipFile(workbook).namelist()
    assert not [n for n in names if "vba" in n.lower() or "external" in n.lower() or "connections" in n.lower()]


def test_hostile_text_is_stored_as_text(results, tmp_path):
    hostile = copy.deepcopy(results)
    hostile["oldest"][0]["product"] = '=HYPERLINK("http://example.com","x")'
    dashboard.build(hostile, tmp_path / "x.xlsx")
    archive = zipfile.ZipFile(tmp_path / "x.xlsx")
    assert "HYPERLINK" in archive.read("xl/sharedStrings.xml").decode()
    for name in archive.namelist():
        if name.startswith("xl/worksheets/sheet"):
            assert all(f.startswith("Datos!$") for f in re.findall(r"<f>(.*?)</f>", archive.read(name).decode()))


def test_charts_plot_the_published_numbers(charts, results):
    drawn = [[numbers(s.find(f"{CHART}val")) for s in c.iter(f"{CHART}ser")] for c in charts]
    child = results["pediatric"]
    expected = [
        [[r["late"] for r in results["timeline"]], [r["on_time"] for r in results["timeline"]]],
        [[r["first_share"] for r in results["types"]]],
        [[child["published_share"], child["first_share"]]],
        [[r["late_share"] for r in results["companies"]]],
    ]
    assert len(drawn) == len(expected)
    for series in expected:
        assert any([len(d) for d in plotted] == [len(s) for s in series]
                   and all(d == pytest.approx(s) for d, s in zip(plotted, series, strict=True)) for plotted in drawn)


def test_intervals_and_axis_limits_contain_every_bar(charts, results):
    with_errors = [s for c in charts for s in c.iter(f"{CHART}ser") if s.find(f"{CHART}errBars") is not None]
    assert len(with_errors) == 1
    bars = with_errors[0].find(f"{CHART}errBars")
    types = results["types"]
    assert numbers(bars.find(f"{CHART}minus")) == pytest.approx([r["first_share"] - r["first_low"] for r in types])
    assert numbers(bars.find(f"{CHART}plus")) == pytest.approx([r["first_high"] - r["first_share"] for r in types])
    assert max(r["first_high"] for r in types) < 0.5
    for chart in charts:
        top = chart.find(f".//{CHART}valAx/{CHART}scaling/{CHART}max")
        if top is not None:
            assert max(max(numbers(s.find(f"{CHART}val"))) for s in chart.iter(f"{CHART}ser")) < float(top.get("val"))


def test_every_category_has_a_spanish_name(results):
    assert {r["type"] for r in (*results["types"], *results["oldest"])} <= dashboard.TYPES.keys()
    assert {r["status"] for r in results["statuses"]} == dashboard.STATUSES.keys()


def test_palette_avoids_yellow_mustard_and_pale_green(workbook):
    styles = zipfile.ZipFile(workbook).read("xl/styles.xml").decode()
    fills = {part[2:8] for part in styles.split('<fgColor rgb="')[1:]}
    allowed = {c.removeprefix("#") for c in (dashboard.BLACK, dashboard.WHITE, dashboard.CRIMSON, dashboard.COBALT,
                                             dashboard.EMERALD, dashboard.PLUM)}
    assert fills <= allowed
