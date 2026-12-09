"""Збереження перевірених таблиць і JSON-звіту."""

import json
from pathlib import Path

import pandas as pd


def check_output_dir(path: Path) -> None:
    """Захистити непорожній каталог від перезапису."""
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError(f"{path}: потрібен новий або порожній каталог результатів.")


def write_results(
    output: Path,
    clean: pd.DataFrame,
    rejected: pd.DataFrame,
    groups: pd.DataFrame,
    summary: dict,
) -> None:
    """Записати чотири файли або повідомити про неповний результат."""
    json.dumps(summary, ensure_ascii=False, allow_nan=False)
    check_output_dir(output)
    target = output
    try:
        output.mkdir(parents=True, exist_ok=True)
        for name, table in (
            ("clean.csv", clean),
            ("rejected.csv", rejected),
            ("group_summary.csv", groups),
        ):
            target = output / name
            with target.open("x", encoding="utf-8", newline="") as stream:
                table.to_csv(stream, index=False, na_rep="", date_format="%Y-%m-%d")
        target = output / "summary.json"
        with target.open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except OSError as error:
        raise OSError(
            f"Результат неповний: не вдалося записати {target}: {error}"
        ) from error
