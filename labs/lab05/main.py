"""CLI аналізу двох локальних HTML-сторінок варіанта №2."""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from labs.lab05.analysis import build_summary, clean_data, group_summary
from labs.lab05.parsing import FIELDS, parse_page
from labs.lab05.reporting import check_output_dir, write_results
from shared import student


def load_data(input_dir: Path) -> pd.DataFrame:
    """Прочитати обидві UTF-8-сторінки у визначеному порядку."""
    if not input_dir.is_dir():
        raise ValueError(f"{input_dir}: вхідний каталог відсутній або не є каталогом.")
    records = []
    for name in ("page_1.html", "page_2.html"):
        path = input_dir / name
        try:
            html = path.read_text(encoding="utf-8")
        except UnicodeError as error:
            raise ValueError(f"{path}: потрібне правильне кодування UTF-8.") from error
        except OSError as error:
            raise OSError(f"Не вдалося прочитати {path}: {error}") from error
        records.extend(parse_page(html, str(path)))
    raw = pd.DataFrame(records, columns=FIELDS)
    raw["source_file"] = raw["source_file"].map(lambda path: Path(path).name)
    return raw


def main(argv: list[str] | None = None) -> int:
    """Виконати аналіз до запису файлів і повернути код завершення."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input-dir", type=Path, required=True, help="каталог HTML")
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="новий/порожній каталог"
    )
    args = parser.parse_args(argv)
    try:
        if type(student.VARIANT_NUMBER) is not int or student.VARIANT_NUMBER != 2:
            raise ValueError("shared.student.VARIANT_NUMBER має дорівнювати 2.")
        check_output_dir(args.output_dir)
        raw = load_data(args.input_dir)
        clean, rejected, quality = clean_data(raw)
        if clean.empty:
            raise ValueError(
                f"{args.input_dir}: після очищення немає придатних записів."
            )
        groups = group_summary(clean)
        summary = build_summary(clean, quality)
        json.dumps(summary, ensure_ascii=False, allow_nan=False)
    except (OSError, ValueError, ArithmeticError) as error:
        print(f"Помилка аналізу: {error}", file=sys.stderr)
        return 1
    try:
        write_results(args.output_dir, clean, rejected, groups, summary)
    except (OSError, ValueError) as error:
        print(f"Помилка запису ({args.output_dir}): {error}", file=sys.stderr)
        return 1
    print(f"Успішно створено всі 4 файли в {args.output_dir}.")
    print(
        f"Карток: {quality['raw_count']}; відхилено: {quality['rejected_count']}; "
        f"дублікатів: {quality['duplicate_count']}; чистих: {quality['clean_count']}; "
        f"пропусків y: {quality['missing_y_count']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
