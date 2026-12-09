"""CSV 교환. 임시 디스크 정렬로 대량 가져오기도 메모리 사용량을 제한한다."""

import csv
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Iterator

from .models import Filters, LedgerError, Transaction
from .service import BudgetService
from .storage import atomic_text


COLUMNS = ("date", "type", "category", "amount", "memo", "tags")


def read_csv(path: Path, service: BudgetService) -> Iterator[Transaction]:
    names = service.store.category_names()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, [])
            if (not set(COLUMNS[:4]).issubset(header) or not set(header).issubset(COLUMNS)
                    or len(header) != len(set(header))):
                raise LedgerError("CSV 헤더가 올바르지 않습니다.",
                                  "필수 열은 date,type,category,amount이며 선택 열은 memo,tags입니다.")
            for cells in reader:
                if not cells:
                    continue
                try:
                    if len(cells) != len(header):
                        raise LedgerError("열 개수가 다릅니다.", '쉼표가 든 메모와 태그는 큰따옴표로 묶으세요.')
                    tx = Transaction.create(**dict(zip(header, cells)))
                    service.require_category(tx.category, names)
                except LedgerError as exc:
                    raise LedgerError(f"CSV {reader.line_num}행: {exc}", exc.hint) from exc
                yield tx
        except csv.Error as exc:
            raise LedgerError(f"CSV {reader.line_num}행: {exc}", "큰따옴표와 열 구분을 확인하세요.") from exc


def import_csv(service: BudgetService, path: Path) -> int:
    service.store.check_csv_path(path)
    count = 0
    # An empty SQLite filename requests a private temporary database on disk.
    with closing(sqlite3.connect("")) as staging:
        staging.execute("PRAGMA temp_store=FILE")
        staging.execute("CREATE TABLE incoming (date TEXT, record TEXT)")
        for tx in read_csv(path, service):
            staging.execute("INSERT INTO incoming VALUES (?, ?)",
                            (tx.date, json.dumps(asdict(tx), ensure_ascii=False)))
            count += 1
        if count:
            rows = staging.execute("SELECT record FROM incoming ORDER BY date DESC, rowid ASC")
            service.store.merge_transactions(Transaction.from_record(json.loads(row[0])) for row in rows)
    return count


def export_csv(service: BudgetService, path: Path, filters: Filters) -> int:
    if filters.month and (filters.start or filters.end):
        raise LedgerError("월과 기간 조건이 함께 지정되었습니다.", "-month 또는 -from과 -to 한 쌍을 사용하세요.")
    if not filters.month and not (filters.start and filters.end):
        raise LedgerError("내보낼 기간이 필요합니다.", "-month 또는 -from과 -to 한 쌍을 지정하세요.")
    service.store.check_csv_path(path)
    count = 0
    with atomic_text(path, encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for tx in service.search(filters):
            writer.writerow((tx.date, tx.type, tx.category, tx.amount, tx.memo, ",".join(tx.tags)))
            count += 1
    return count
