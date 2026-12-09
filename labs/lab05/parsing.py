"""Виділення первинних записів із локального HTML."""

from bs4 import BeautifulSoup

FIELDS = ["source_file", "card_index", "record_id", "observed_at", "group", "x", "y"]


def parse_page(html: str, source_file: str) -> list[dict[str, str | int]]:
    """Повернути картки в порядку появи, залишаючи числа текстом."""
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("main#measurements") is None:
        raise ValueError(f"{source_file}: відсутній контейнер main#measurements.")
    cards = soup.select("main#measurements article.measurement")
    if not cards:
        raise ValueError(f"{source_file}: відсутні картки article.measurement.")
    records = []
    for index, card in enumerate(cards, start=1):
        time = card.select_one("time")
        record = {
            "source_file": source_file,
            "card_index": index,
            "record_id": str(card.get("data-id", "")).strip(),
            "observed_at": str(time.get("datetime", "")).strip() if time else "",
        }
        for field in ("group", "x", "y"):
            element = card.select_one(f".{field}")
            record[field] = element.get_text(" ", strip=True) if element else ""
        records.append(record)
    return records
