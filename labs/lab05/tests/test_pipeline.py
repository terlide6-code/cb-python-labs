"""Незалежні приклади, граничні випадки та локальний CLI-конвеєр."""

import json
import math
import os
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from labs.lab05 import analysis, main, reporting
from labs.lab05.parsing import FIELDS, parse_page

DATA = Path(__file__).resolve().parents[1] / "data" / "variant_02"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Заборонити мережеві з'єднання в усіх тестах."""

    def forbidden(*args, **kwargs):
        raise AssertionError("Тести не повинні використовувати мережу")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def record(**changes):
    """Створити один явно заданий коректний первинний запис."""
    return {
        "source_file": "page_1.html",
        "card_index": 1,
        "record_id": "demo",
        "observed_at": "2026-10-19",
        "group": "group-1",
        "x": "1",
        "y": "10",
    } | changes


def clean_records(records):
    return analysis.clean_data(pd.DataFrame(records, columns=FIELDS))


def page(records):
    """Скласти ізольовану тестову сторінку, не змінюючи основні дані."""
    cards = []
    for row in records:
        cards.append(
            f'<article class="measurement" data-id="{row["record_id"]}">'
            f'<time datetime="{row["observed_at"]}">інша видима дата</time>'
            f'<span class="group">{row["group"]}</span>'
            f'<span class="x">{row["x"]}</span>'
            f'<span class="y">{row["y"]}</span></article>'
        )
    return '<main id="measurements">' + "".join(cards) + "</main>"


def input_dir(tmp_path, rows=None):
    directory = tmp_path / "input"
    directory.mkdir()
    rows = rows or [record()]
    for name in ("page_1.html", "page_2.html"):
        (directory / name).write_text(page(rows), encoding="utf-8")
    return directory


def test_parse_fields_scope_order_and_missing():
    html = """<article class="measurement" data-id="outside"><span class="y">999</span></article>
    <main id="measurements"><article class="measurement featured" data-id=" A ">
    <time datetime=" 2026-01-02 ">ignored</time><span class="group"> group-2 </span>
    <span class="x"> 12,5 </span><span class="y"> 0 </span></article>
    <article class="measurement"><h2>Not an ID</h2></article></main>"""
    assert parse_page(html, "test.html") == [
        {
            "source_file": "test.html",
            "card_index": 1,
            "record_id": "A",
            "observed_at": "2026-01-02",
            "group": "group-2",
            "x": "12,5",
            "y": "0",
        },
        {
            "source_file": "test.html",
            "card_index": 2,
            "record_id": "",
            "observed_at": "",
            "group": "",
            "x": "",
            "y": "",
        },
    ]


@pytest.mark.parametrize(
    "html, message",
    [
        ("<main></main>", "контейнер"),
        (
            '<main id="measurements"></main><article class="measurement"></article>',
            "картки",
        ),
    ],
)
def test_bad_structure(html, message):
    with pytest.raises(ValueError, match=message):
        parse_page(html, "bad.html")


@pytest.mark.parametrize("y", ["", "  ", "—", " — "])
def test_allowed_missing_y(y):
    clean, rejected, quality = clean_records([record(x=" 12,5 ", y=y)])
    assert clean.loc[0, "x"] == 12.5
    assert pd.isna(clean.loc[0, "y"])
    assert rejected.empty
    assert quality["missing_y_count"] == 1


def test_absent_y_element_is_allowed():
    html = page([record()]).replace('<span class="y">10</span>', "")
    clean, rejected, _ = clean_records(parse_page(html, "test.html"))
    assert len(clean) == 1 and rejected.empty and pd.isna(clean.loc[0, "y"])


@pytest.mark.parametrize("field", ["x", "y"])
@pytest.mark.parametrize(
    "value", ["abc", "помилка", "-1", "NaN", "nan", "inf", "-inf", "Infinity", "1e999"]
)
def test_invalid_numbers(field, value):
    clean, rejected, quality = clean_records([record(**{field: value})])
    assert clean.empty
    assert rejected.loc[0, field] == value
    assert rejected.loc[0, "reason"].startswith(field + ":")
    assert quality["rejected_count"] == 1


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"record_id": "  "}, "record_id"),
        ({"x": ""}, "x:"),
        ({"x": "—"}, "x:"),
        ({"observed_at": "2026-02-30"}, "observed_at"),
        ({"observed_at": "2026-2-01"}, "observed_at"),
        ({"observed_at": "20261019"}, "observed_at"),
        ({"observed_at": "2026-10-19T00:00:00"}, "observed_at"),
        ({"observed_at": ""}, "observed_at"),
        ({"group": "group-5"}, "group"),
        ({"group": ""}, "group"),
    ],
)
def test_invalid_required_fields(changes, reason):
    clean, rejected, _ = clean_records([record(**changes)])
    assert clean.empty and reason in rejected.loc[0, "reason"]


def test_zero_decimal_date_and_original_unchanged():
    raw = pd.DataFrame([record(x=" 0 ", y="0.0", observed_at="2024-02-29")])
    before = raw.copy(deep=True)
    clean, rejected, _ = analysis.clean_data(raw)
    assert clean.loc[0, "x"] == clean.loc[0, "y"] == 0.0
    assert clean.loc[0, "observed_at"] == date(2024, 2, 29)
    assert rejected.empty
    pd.testing.assert_frame_equal(raw, before)


def test_first_valid_duplicate_and_quality():
    clean, rejected, quality = clean_records(
        [
            record(y="abc"),
            record(source_file="page_2.html", card_index=3, y="20"),
            record(card_index=4, y="30"),
            record(record_id="other", y="—"),
        ]
    )
    assert clean["y"].iloc[0] == 20
    assert clean["source_file"].iloc[0] == "page_2.html"
    assert clean["card_index"].iloc[0] == 3
    assert rejected["y"].tolist() == ["abc"]
    assert quality == {
        "raw_count": 4,
        "rejected_count": 1,
        "duplicate_count": 1,
        "clean_count": 2,
        "missing_y_count": 1,
    }


def test_quality_invariant_is_enforced():
    with pytest.raises(ValueError, match="інваріант"):
        analysis.validate_quality(
            {
                "raw_count": 5,
                "rejected_count": 1,
                "duplicate_count": 1,
                "clean_count": 2,
                "missing_y_count": 1,
            }
        )


def test_handbook_example():
    clean, _, _ = clean_records(
        [
            record(record_id=str(i), x=str(i), y=y)
            for i, y in enumerate(["10", "", "30"], start=1)
        ]
    )
    assert analysis.group_summary(clean, 30).to_dict("records") == [
        {
            "group": "group-1",
            "rows": 3,
            "known_y": 2,
            "missing_y": 1,
            "mean_y": 20.0,
            "median_y": 20.0,
            "above_count": 1,
        }
    ]
    assert analysis.numpy_summary(clean) == {
        "mean_y": pytest.approx(20),
        "std_y": pytest.approx(10),
    }
    assert analysis.correlation(clean) == {
        "pairs": 2,
        "r": None,
        "status": "insufficient_data",
    }


def test_groups_boundary_median_and_all_missing():
    clean, _, quality = clean_records(
        [
            record(record_id="a", group="group-2", y=""),
            record(record_id="b", y="0"),
            record(record_id="c", y="20000"),
            record(record_id="d", y="100000"),
        ]
    )
    groups = analysis.group_summary(clean)
    assert groups["group"].tolist() == ["group-1", "group-2"]
    assert groups["above_count"].tolist() == [2, 0]
    assert groups.loc[0, "mean_y"] == pytest.approx(40000)
    assert groups.loc[0, "median_y"] == pytest.approx(20000)
    assert pd.isna(groups.loc[1, "mean_y"]) and pd.isna(groups.loc[1, "median_y"])
    missing = clean[clean["group"] == "group-2"]
    assert analysis.numpy_summary(missing) == {"mean_y": None, "std_y": None}
    assert analysis.correlation(missing) == {
        "pairs": 0,
        "r": None,
        "status": "insufficient_data",
    }
    json.dumps(analysis.build_summary(clean, quality), allow_nan=False)


@pytest.mark.parametrize(
    "xs, ys, status, r",
    [
        ([1, 2, 3], [3, 2, 1], "ok", -1),
        ([1, 2], [3, 2], "insufficient_data", None),
        ([1, 1], [2, 2], "insufficient_data", None),
        ([1, 1, 1], [1, 2, 3], "constant_input", None),
        ([1, 2, 3], [0, 0, 0], "constant_input", None),
        ([1, 2, 3, 4], [4, None, 2, 1], "ok", -1),
    ],
)
def test_correlations(xs, ys, status, r):
    result = analysis.correlation(pd.DataFrame({"x": xs, "y": ys}))
    assert result["pairs"] == sum(y is not None for y in ys)
    assert result["status"] == status
    assert result["r"] == (pytest.approx(r) if r is not None else None)


def test_nonfinite_computations_are_errors(monkeypatch):
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0]})
    monkeypatch.setattr(
        analysis, "pearsonr", lambda *args: SimpleNamespace(statistic=float("nan"))
    )
    with pytest.raises(ValueError, match="Пірсона"):
        analysis.correlation(frame)
    with pytest.raises((ValueError, ArithmeticError)):
        analysis.numpy_summary(pd.DataFrame({"y": [1e308, 1e308]}))
    with pytest.raises((ValueError, ArithmeticError)):
        analysis.group_summary(
            pd.DataFrame({"group": ["group-1"] * 2, "y": [1e308, 1e308]})
        )


def test_real_variant_values():
    raw = main.load_data(DATA)
    assert raw.groupby("source_file").size().tolist() == [20, 20]
    clean, rejected, quality = analysis.clean_data(raw)
    assert quality == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    assert clean["record_id"].tolist() == [f"V02-{i:03d}" for i in range(1, 35)]
    assert rejected["card_index"].tolist() == [17, 18, 19, 20]
    groups = analysis.group_summary(clean)
    assert groups["rows"].tolist() == [9, 9, 8, 8]
    assert groups["known_y"].tolist() == [8, 8, 8, 8]
    assert groups["missing_y"].tolist() == [1, 1, 0, 0]
    assert groups["mean_y"].tolist() == pytest.approx([15000, 16000, 17000, 18000])
    assert groups["median_y"].tolist() == pytest.approx([15000, 16000, 17000, 18000])
    assert groups["above_count"].tolist() == [3, 3, 3, 4]
    report = analysis.build_summary(clean, quality)
    assert report["numpy_summary"] == {
        "mean_y": pytest.approx(16500),
        "std_y": pytest.approx(math.sqrt(85250000)),
    }
    # Незалежний еталон: перші 32 спостереження мають y = 1000*i.
    xs = [0 if i == 1 else 100 if i % 4 == 0 else 10 * i + 2 for i in range(1, 33)]
    ys = [1000 * i for i in range(1, 33)]

    def reference_r(x, y):
        dx = [v - sum(x) / len(x) for v in x]
        dy = [v - sum(y) / len(y) for v in y]
        return sum(a * b for a, b in zip(dx, dy)) / math.sqrt(
            sum(a * a for a in dx) * sum(b * b for b in dy)
        )

    assert report["correlation"]["overall"] == {
        "pairs": 32,
        "r": pytest.approx(reference_r(xs, ys)),
        "status": "ok",
    }
    for group in range(1, 4):
        assert report["correlation"]["by_group"][f"group-{group}"] == {
            "pairs": 8,
            "r": pytest.approx(reference_r(xs[group - 1 :: 4], ys[group - 1 :: 4])),
            "status": "ok",
        }
    assert report["correlation"]["by_group"]["group-4"] == {
        "pairs": 8,
        "r": None,
        "status": "constant_input",
    }


def test_cli_outputs_and_no_overwrite(tmp_path, capsys):
    source = input_dir(tmp_path)
    output = tmp_path / "out"
    args = ["--input-dir", str(source), "--output-dir", str(output)]
    assert main.main(args) == 0
    assert {p.name for p in output.iterdir()} == {
        "clean.csv",
        "rejected.csv",
        "group_summary.csv",
        "summary.json",
    }
    report = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert set(report) == {
        "variant",
        "threshold",
        "quality",
        "numpy_summary",
        "correlation",
    }
    assert report["variant"] == 2 and report["threshold"] == 20000
    assert report["quality"] == {
        "raw_count": 2,
        "rejected_count": 0,
        "duplicate_count": 1,
        "clean_count": 1,
        "missing_y_count": 0,
    }
    assert report["correlation"]["overall"]["r"] is None
    assert list(pd.read_csv(output / "rejected.csv").columns) == FIELDS + ["reason"]
    assert "2026-10-19" in (output / "clean.csv").read_text()
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    assert main.main(args) == 1
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}
    assert "порожній" in capsys.readouterr().err


def test_module_cli_in_subprocess(tmp_path):
    source = input_dir(tmp_path)
    # Заборона мережі поширюється також на новий процес через sitecustomize.
    guard = tmp_path / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(
        "import socket\ndef forbidden(*a, **k):\n raise RuntimeError('network forbidden')\n"
        "socket.socket.connect = forbidden\nsocket.create_connection = forbidden\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(guard) + os.pathsep + str(Path.cwd())
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "labs.lab05.main",
            "--input-dir",
            str(source),
            "--output-dir",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        check=False,
        text=True,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "всі 4 файли" in result.stdout


@pytest.mark.parametrize(
    "failure", ["directory", "file", "utf8", "container", "cards", "invalid"]
)
def test_cli_input_errors_before_writing(tmp_path, capsys, failure):
    source = input_dir(tmp_path, [record(y="abc")] if failure == "invalid" else None)
    path = source / "page_2.html"
    if failure == "directory":
        source = tmp_path / "missing"
    elif failure == "file":
        path.unlink()
    elif failure == "utf8":
        path.write_bytes(b"\xff")
    elif failure == "container":
        path.write_text("<html></html>")
    elif failure == "cards":
        path.write_text('<main id="measurements"></main>')
    output = tmp_path / "out"
    assert main.main(["--input-dir", str(source), "--output-dir", str(output)]) == 1
    assert not output.exists()
    error = capsys.readouterr().err
    assert str(source) in error and "Traceback" not in error


@pytest.mark.parametrize("variant", [1, 3, True, "2"])
def test_wrong_variant(tmp_path, capsys, monkeypatch, variant):
    monkeypatch.setattr(main.student, "VARIANT_NUMBER", variant)
    assert (
        main.main(["--input-dir", str(DATA), "--output-dir", str(tmp_path / "out")])
        == 1
    )
    assert "VARIANT_NUMBER" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_cli_all_missing_y_and_empty_output(tmp_path):
    source = input_dir(tmp_path, [record(y="—")])
    output = tmp_path / "out"
    output.mkdir()
    assert main.main(["--input-dir", str(source), "--output-dir", str(output)]) == 0
    report = json.loads((output / "summary.json").read_text())
    assert report["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert report["correlation"]["overall"] == {
        "pairs": 0,
        "r": None,
        "status": "insufficient_data",
    }
    assert (output / "clean.csv").read_text().splitlines()[1].endswith(",1.0,")


def test_partial_write_error_is_explained(tmp_path, monkeypatch, capsys):
    original_open = Path.open

    def failing_open(self, *args, **kwargs):
        if self.name == "group_summary.csv":
            raise PermissionError("тестова заборона запису")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    output = tmp_path / "out"
    assert main.main(["--input-dir", str(DATA), "--output-dir", str(output)]) == 1
    captured = capsys.readouterr()
    assert "неповний" in captured.err and "group_summary.csv" in captured.err
    assert "Успішно" not in captured.out
    assert (output / "clean.csv").exists() and not (output / "summary.json").exists()


def test_computation_error_prevents_writing(tmp_path, monkeypatch, capsys):
    def fail(*args):
        raise ValueError("Помилка обчислення")

    monkeypatch.setattr(main, "build_summary", fail)
    output = tmp_path / "out"
    assert main.main(["--input-dir", str(DATA), "--output-dir", str(output)]) == 1
    assert not output.exists() and "обчислення" in capsys.readouterr().err


def test_json_nan_rejected_before_directory_creation(tmp_path):
    output = tmp_path / "out"
    with pytest.raises(ValueError):
        reporting.write_results(
            output,
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            {"bad": float("nan")},
        )
    assert not output.exists()
