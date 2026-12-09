"""JSONL 저장, 프로세스 간 잠금, 거래 스트리밍."""

import heapq
import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Iterable, Iterator, TextIO

from .models import LedgerError, Transaction, category_name, positive_int, valid_month


@contextmanager
def atomic_text(path: Path, *, encoding: str = "utf-8") -> Iterator[TextIO]:
    tmp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".ledger-",
                                      suffix=".tmp", encoding=encoding, newline="", delete=False)
    try:
        with tmp:
            yield tmp
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read_records(path: Path) -> Iterator[tuple[int, dict]]:
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("JSON 객체가 필요합니다.")
            except ValueError as exc:
                raise damaged(path, line_no, exc) from exc
            yield line_no, row


def damaged(path: Path, line_no: int, exc: Exception) -> LedgerError:
    return LedgerError(f"{path.name} {line_no}행을 읽을 수 없습니다 ({exc}).",
                       "해당 행의 형식을 확인하거나 정상 백업에서 복원하세요.")


def write_records(path: Path, rows: Iterable[dict]) -> None:
    with atomic_text(path) as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


class LedgerStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.transactions = directory / "transactions.jsonl"
        self.categories = directory / "categories.jsonl"
        self.budgets = directory / "budgets.jsonl"
        self.lockfile = directory / ".ledger.lock"

    @contextmanager
    def session(self) -> Iterator[None]:
        self.directory.mkdir(parents=True, exist_ok=True)
        # Closing the file releases the OS lock, including after process exit.
        with self.lockfile.open("a+b") as lock:
            lock.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise LedgerError("저장 폴더를 잠글 수 없습니다.",
                                  "다른 가계부 명령이 끝난 뒤 다시 시도하고 폴더 권한을 확인하세요.") from exc
            for path in (self.transactions, self.budgets):
                if not path.exists():
                    write_records(path, ())
            if not self.categories.exists():
                self.save_categories({"food", "transport", "rent", "salary", "etc"})
            yield

    def check_csv_path(self, path: Path) -> None:
        for target in (self.transactions, self.categories, self.budgets, self.lockfile):
            if path.resolve() == target.resolve() or (path.exists() and path.samefile(target)):
                raise LedgerError("저장 파일을 CSV 경로로 지정했습니다.", "별도의 CSV 파일 경로를 지정하세요.")

    def category_names(self) -> set[str]:
        names: set[str] = set()
        for n, row in read_records(self.categories):
            try:
                name = row["name"]
                if not isinstance(name, str) or category_name(name) != name or name in names:
                    raise ValueError("카테고리 이름이 올바르지 않거나 중복됩니다.")
                names.add(name)
            except (KeyError, ValueError, LedgerError) as exc:
                raise damaged(self.categories, n, exc) from exc
        return names

    def save_categories(self, names: set[str]) -> None:
        write_records(self.categories, ({"name": name} for name in sorted(names)))

    def monthly_budgets(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for n, row in read_records(self.budgets):
            try:
                month = row["month"]
                if not isinstance(month, str) or type(row["amount"]) is not int or month in result:
                    raise ValueError("예산 필드가 올바르지 않거나 월이 중복됩니다.")
                result[valid_month(month)] = positive_int(row["amount"])
            except (KeyError, ValueError, LedgerError) as exc:
                raise damaged(self.budgets, n, exc) from exc
        return result

    def save_budgets(self, budgets: dict[str, int]) -> None:
        write_records(self.budgets, ({"month": m, "amount": budgets[m]} for m in sorted(budgets)))

    def iter_transactions(self) -> Iterator[Transaction]:
        previous = ""
        for n, row in read_records(self.transactions):
            try:
                tx = Transaction.from_record(row)
                if previous and tx.date > previous:
                    raise ValueError("거래일 내림차순이 아닙니다.")
            except (ValueError, LedgerError) as exc:
                raise damaged(self.transactions, n, exc) from exc
            previous = tx.date
            yield tx

    def save_transactions(self, transactions: Iterable[Transaction]) -> None:
        write_records(self.transactions, (asdict(tx) for tx in transactions))

    def merge_transactions(self, incoming: Iterable[Transaction], *, omit: str | None = None) -> None:
        existing = (tx for tx in self.iter_transactions() if tx.id != omit)
        ordered = heapq.merge(incoming, existing, key=lambda tx: tx.date, reverse=True)
        self.save_transactions(ordered)
