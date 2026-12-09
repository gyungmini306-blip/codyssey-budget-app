"""거래, 카테고리, 예산과 월별 통계의 업무 규칙."""

from collections import Counter
from dataclasses import dataclass
from itertools import islice
from typing import Iterator

from .models import Filters, LedgerError, Transaction, category_name, positive_int, valid_month
from .storage import LedgerStore


@dataclass(frozen=True)
class Summary:
    count: int
    income: int
    expense: int
    top: list[tuple[str, int]]
    budget: int | None


class BudgetService:
    def __init__(self, store: LedgerStore) -> None:
        self.store = store

    @staticmethod
    def require_category(name: str, names: set[str]) -> None:
        if name not in names:
            raise LedgerError(f"등록되지 않은 카테고리입니다 ({name}).",
                              "category list로 확인하거나 category add로 등록하세요.")

    def add(self, tx: Transaction) -> None:
        self.require_category(tx.category, self.store.category_names())
        self.store.merge_transactions((tx,))

    def search(self, filters: Filters) -> Iterator[Transaction]:
        if filters.category is not None:
            self.require_category(filters.category, self.store.category_names())
        for tx in self.store.iter_transactions():
            if filters.matches(tx):
                yield tx

    def latest(self, limit: int) -> Iterator[Transaction]:
        yield from islice(self.store.iter_transactions(), limit)

    def find(self, tx_id: str) -> Transaction:
        for tx in self.store.iter_transactions():
            if tx.id == tx_id:
                return tx
        raise LedgerError(f"없는 데이터입니다 (id={tx_id}).", "list 또는 search에서 거래 id를 확인하세요.")

    def update(self, tx_id: str, changes: dict[str, str]) -> None:
        old = self.find(tx_id)
        if not changes:
            raise LedgerError("수정할 항목이 없습니다.", "-amount 5000처럼 변경할 필드를 하나 이상 지정하세요.")
        new = Transaction.create(changes.get("date", old.date), changes.get("type", old.type),
                                 changes.get("category", old.category), changes.get("amount", old.amount),
                                 changes.get("memo", old.memo), changes.get("tags", ",".join(old.tags)),
                                 tx_id=tx_id)
        self.require_category(new.category, self.store.category_names())
        if new.date == old.date:
            self.store.save_transactions(new if tx.id == tx_id else tx for tx in self.store.iter_transactions())
        else:
            self.store.merge_transactions((new,), omit=tx_id)

    def delete(self, tx_id: str) -> None:
        self.find(tx_id)
        self.store.save_transactions(tx for tx in self.store.iter_transactions() if tx.id != tx_id)

    def category(self, action: str, value: str) -> str:
        name = category_name(value)
        names = self.store.category_names()
        if action == "add":
            if name in names:
                raise LedgerError(f"이미 등록된 카테고리입니다 ({name}).", "category list에서 확인하세요.")
            names.add(name)
        else:
            self.require_category(name, names)
            if any(tx.category == name for tx in self.store.iter_transactions()):
                raise LedgerError(f"사용 중인 카테고리입니다 ({name}).",
                                  "search -category로 조회하고 해당 거래의 카테고리를 먼저 변경하세요.")
            names.remove(name)
        self.store.save_categories(names)
        return name

    def set_budget(self, month: str, amount: str) -> int:
        budgets = self.store.monthly_budgets()
        value = positive_int(amount)
        budgets[valid_month(month)] = value
        self.store.save_budgets(budgets)
        return value

    def summarize(self, month: str, top: int) -> Summary:
        income = expense = count = 0
        by_category: Counter[str] = Counter()
        for tx in self.search(Filters(month=month)):
            count += 1
            if tx.type == "income":
                income += tx.amount
            else:
                expense += tx.amount
                by_category[tx.category] += tx.amount
        ranked = sorted(by_category.items(), key=lambda pair: (-pair[1], pair[0]))
        return Summary(count, income, expense, ranked[:top], self.store.monthly_budgets().get(month))
