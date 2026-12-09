"""Очищення, групування та числовий аналіз без файлових операцій."""

import math
import re
from datetime import date

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

from labs.lab05.parsing import FIELDS

THRESHOLD = 20000
GROUPS = ("group-1", "group-2", "group-3", "group-4")


def _date(value: str) -> date | None:
    """Перевірити точний формат і календарну коректність дати."""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def validate_quality(quality: dict[str, int]) -> None:
    """Перевірити баланс записів і межі лічильників."""
    if (
        any(value < 0 for value in quality.values())
        or quality["raw_count"]
        != quality["rejected_count"]
        + quality["duplicate_count"]
        + quality["clean_count"]
        or quality["missing_y_count"] > quality["clean_count"]
    ):
        raise ValueError("Порушено інваріант кількостей записів.")


def clean_data(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Відхилити помилки, потім залишити першу придатну появу ID."""
    original = raw[FIELDS].reset_index(drop=True).copy()
    work = original.copy()
    for field in ("record_id", "observed_at", "group", "x", "y"):
        work[field] = work[field].str.strip()
    dates = work["observed_at"].map(_date)
    missing_y = work["y"].isin(["", "—"])
    numbers = {
        field: pd.to_numeric(
            work[field].str.replace(",", ".", regex=False), errors="coerce"
        ).astype(float)
        for field in ("x", "y")
    }
    reasons = pd.Series("", index=work.index, dtype=object)
    checks = [
        (work["record_id"].eq(""), "record_id: порожній ідентифікатор"),
        (dates.isna(), "observed_at: потрібна реальна дата YYYY-MM-DD"),
        (~work["group"].isin(GROUPS), "group: дозволено лише group-1–group-4"),
        (
            ~np.isfinite(numbers["x"]) | numbers["x"].lt(0),
            "x: потрібне скінченне невід'ємне число",
        ),
        (
            ~missing_y & (~np.isfinite(numbers["y"]) | numbers["y"].lt(0)),
            "y: потрібне скінченне невід'ємне число або пропуск (порожньо чи —)",
        ),
    ]
    for invalid, message in checks:
        reasons.loc[invalid & reasons.eq("")] = message
    rejected = original.loc[reasons.ne("")].copy()
    rejected["reason"] = reasons.loc[rejected.index]
    work["observed_at"] = dates
    work["x"] = numbers["x"]
    work["y"] = numbers["y"].mask(missing_y)
    valid = work.loc[reasons.eq("")]
    clean = valid.drop_duplicates(subset=["record_id"], keep="first").reset_index(
        drop=True
    )
    quality = {
        "raw_count": len(original),
        "rejected_count": len(rejected),
        "duplicate_count": len(valid) - len(clean),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    validate_quality(quality)
    return clean, rejected.reset_index(drop=True), quality


def group_summary(clean: pd.DataFrame, threshold: float = THRESHOLD) -> pd.DataFrame:
    """Звести кількості та орендну плату за наявними групами."""
    with np.errstate(over="raise", invalid="raise"):
        summary = (
            clean.assign(above=clean["y"].ge(threshold))
            .groupby("group", sort=True)
            .agg(
                rows=("y", "size"),
                known_y=("y", "count"),
                mean_y=("y", "mean"),
                median_y=("y", "median"),
                above_count=("above", "sum"),
            )
            .reset_index()
        )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    known = summary.loc[summary["known_y"].gt(0), ["mean_y", "median_y"]]
    if not np.isfinite(known.to_numpy()).all():
        raise ValueError("Помилка обчислення групових середніх або медіан.")
    return summary[
        ["group", "rows", "known_y", "missing_y", "mean_y", "median_y", "above_count"]
    ]


def numpy_summary(clean: pd.DataFrame) -> dict[str, float | None]:
    """Обчислити характеристики відомих y з ddof=0."""
    values = clean["y"].dropna().to_numpy(dtype=float)
    if not len(values):
        return {"mean_y": None, "std_y": None}
    if not np.isfinite(values).all():
        raise ValueError("Помилка обчислення: нескінченні значення y.")
    with np.errstate(over="raise", invalid="raise"):
        mean, std = float(np.mean(values)), float(np.std(values, ddof=0))
    if not math.isfinite(mean) or not math.isfinite(std):
        raise ValueError("Помилка обчислення загальних характеристик y.")
    return {"mean_y": mean, "std_y": std}


def correlation(clean: pd.DataFrame) -> dict[str, int | float | str | None]:
    """Оцінити Пірсона лише за повними парами з тих самих рядків."""
    pairs = clean[["x", "y"]].dropna()
    result = {"pairs": len(pairs), "r": None, "status": "insufficient_data"}
    if len(pairs) < 3:
        return result
    if not np.isfinite(pairs.to_numpy(dtype=float)).all():
        raise ValueError("Помилка кореляції: нескінченні значення пар.")
    if pairs["x"].nunique() == 1 or pairs["y"].nunique() == 1:
        result["status"] = "constant_input"
        return result
    r = float(pearsonr(pairs["x"].to_numpy(), pairs["y"].to_numpy()).statistic)
    if not math.isfinite(r) or not -1 <= r <= 1:
        raise ValueError("Помилка обчислення коефіцієнта Пірсона.")
    result.update(r=r, status="ok")
    return result


def build_summary(clean: pd.DataFrame, quality: dict[str, int]) -> dict:
    """Скласти JSON-сумісний звіт другого варіанта."""
    validate_quality(quality)
    return {
        "variant": 2,
        "threshold": THRESHOLD,
        "quality": dict(quality),
        "numpy_summary": numpy_summary(clean),
        "correlation": {
            "overall": correlation(clean),
            "by_group": {
                group: correlation(frame)
                for group, frame in clean.groupby("group", sort=True)
            },
        },
    }
