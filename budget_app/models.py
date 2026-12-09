"""사용자 입력 검증과 거래 모델."""

import re
from dataclasses import dataclass
from datetime import date as calendar_date
from uuid import uuid4


class LedgerError(Exception):
    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.hint = hint


def valid_date(value: str) -> str:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            calendar_date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise LedgerError(f"날짜가 올바르지 않습니다 ({value}).", "실제 날짜를 YYYY-MM-DD 형식으로 입력하세요. 예: 2024-01-15")


def valid_month(value: str) -> str:
    try:
        valid_date(value + "-01")
    except LedgerError:
        raise LedgerError(f"월이 올바르지 않습니다 ({value}).", "YYYY-MM 형식으로 입력하세요. 예: 2024-01") from None
    return value


def positive_int(value: str | int) -> int:
    raw = str(value).strip()
    if re.fullmatch(r"[0-9]+", raw):
        try:
            number = int(raw)
        except ValueError:
            pass
        else:
            if number > 0:
                return number
    raise LedgerError("양의 정수가 필요합니다.", "1 이상의 정수를 쉼표와 단위 없이 입력하세요.")


def valid_type(value: str) -> str:
    if value not in {"income", "expense"}:
        raise LedgerError(f"거래 타입이 올바르지 않습니다 ({value}).", "income 또는 expense를 사용하세요.")
    return value


def category_name(value: str) -> str:
    value = value.strip()
    if not value or not value.isprintable():
        raise LedgerError("카테고리명이 비어 있거나 제어 문자가 있습니다.", "예: food 또는 식비")
    return value


def parse_tags(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(tag.strip() for tag in value.split(",") if tag.strip()))


@dataclass(frozen=True)
class Transaction:
    id: str
    date: str
    type: str
    category: str
    amount: int
    memo: str
    tags: tuple[str, ...]

    @classmethod
    def create(cls, date: str, type: str, category: str, amount: str | int,
               memo: str = "", tags: str = "", *, tx_id: str | None = None) -> "Transaction":
        return cls(tx_id or "TX-" + uuid4().hex, valid_date(date), valid_type(type),
                   category_name(category), positive_int(amount), memo, parse_tags(tags))

    @classmethod
    def from_record(cls, record: dict) -> "Transaction":
        for key in ("id", "date", "type", "category", "memo"):
            if not isinstance(record.get(key), str):
                raise ValueError(f"{key} 필드는 문자열이어야 합니다.")
        tags = record.get("tags")
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError("tags 필드는 문자열 배열이어야 합니다.")
        if not record["id"] or type(record.get("amount")) is not int:
            raise ValueError("id 또는 amount 필드가 올바르지 않습니다.")
        return cls.create(record["date"], record["type"], record["category"], record["amount"],
                          record["memo"], ",".join(tags), tx_id=record["id"])


@dataclass(frozen=True)
class Filters:
    start: str | None = None
    end: str | None = None
    month: str | None = None
    category: str | None = None
    kind: str | None = None
    query: str | None = None
    tag: str | None = None

    def __post_init__(self) -> None:
        if self.start is not None:
            valid_date(self.start)
        if self.end is not None:
            valid_date(self.end)
        if self.start and self.end and self.start > self.end:
            raise LedgerError("시작일이 종료일보다 늦습니다.", "-from과 -to의 순서를 확인하세요.")
        if self.month is not None:
            valid_month(self.month)
        if self.kind is not None:
            valid_type(self.kind)

    def matches(self, tx: Transaction) -> bool:
        return (
            (self.start is None or tx.date >= self.start)
            and (self.end is None or tx.date <= self.end)
            and (self.month is None or tx.date.startswith(self.month))
            and (self.category is None or tx.category == self.category)
            and (self.kind is None or tx.type == self.kind)
            and (self.query is None or self.query.casefold() in tx.memo.casefold())
            and (self.tag is None or self.tag in tx.tags)
        )
