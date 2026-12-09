"""터미널 입력, 출력 및 공통 오류 처리."""

import argparse
import sqlite3
import sys
from decimal import Decimal
from functools import wraps
from pathlib import Path
from typing import Callable, Iterable, NoReturn, ParamSpec, TypeVar

from .exchange import export_csv, import_csv
from .models import Filters, LedgerError, Transaction, positive_int, valid_date, valid_month, valid_type
from .service import BudgetService, Summary
from .storage import LedgerStore


P = ParamSpec("P")
T = TypeVar("T")


def error_message(message: str, hint: str) -> None:
    print(f"[오류] {message}\n[힌트] {hint}", file=sys.stderr)


def handle_errors(func: Callable[P, int]) -> Callable[P, int]:
    @wraps(func)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> int:
        try:
            return func(*args, **kwargs)
        except LedgerError as exc:
            error_message(str(exc), exc.hint)
        except (EOFError, KeyboardInterrupt):
            error_message("입력이 중단되었습니다.", "명령을 다시 실행하세요.")
        except UnicodeError as exc:
            error_message(f"문자 인코딩 오류 ({exc}).", "CSV와 JSONL 파일을 UTF-8로 저장하고 터미널 인코딩을 확인하세요.")
        except (OSError, sqlite3.Error) as exc:
            error_message(str(exc), "파일 경로, 사용 권한, 여유 공간 및 다른 프로그램의 파일 사용 여부를 확인하세요.")
        return 1
    return wrapped


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, add_help=False, allow_abbrev=False, **kwargs)
        self.add_argument("-h", "-help", "--help", action="help", help="사용법 출력")
        self.add_argument("-data-dir", "--data-dir", type=Path, default=argparse.SUPPRESS,
                          help="저장 폴더 (기본 ./data)")

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        error_message(message, f"{self.prog} -help로 사용법을 확인하세요.")
        self.exit(2)


def opt(parser: Parser, name: str, help_text: str, **kwargs) -> None:
    parser.add_argument(f"-{name}", f"--{name}", help=help_text, **kwargs)


def build_parser() -> Parser:
    parser = Parser(prog="python -m budget_app", description="나만의 용돈 기입장 · 수입과 지출을 원 단위로 관리합니다.")
    cmds = parser.add_subparsers(dest="command", required=True)
    cmds.add_parser("add", help="대화형 거래 추가")
    listing = cmds.add_parser("list", help="최신 거래 조회")
    opt(listing, "limit", "표시할 최대 거래 수 (기본 10)", default="10")
    search = cmds.add_parser("search", help="조건으로 거래 검색")
    for name, label in (("from", "시작일"), ("to", "종료일"), ("category", "카테고리"),
                        ("type", "income 또는 expense"), ("q", "메모에 포함된 단어"), ("tag", "태그 한 개")):
        opt(search, name, label)
    summary = cmds.add_parser("summary", help="월별 수입, 지출, 예산 및 지출 순위")
    opt(summary, "month", "조회 월 YYYY-MM", required=True)
    opt(summary, "top", "지출 순위 개수 (기본 3)", default="3")
    budget = cmds.add_parser("budget", help="월 예산 설정 또는 조회")
    actions = budget.add_subparsers(dest="action", required=True)
    setting = actions.add_parser("set", help="월 예산 설정")
    opt(setting, "month", "예산 월 YYYY-MM", required=True)
    opt(setting, "amount", "예산 금액 (양수 정수)", required=True)
    getting = actions.add_parser("get", help="월 예산 조회")
    opt(getting, "month", "예산 월 YYYY-MM", required=True)
    category = cmds.add_parser("category", help="카테고리 관리")
    actions = category.add_subparsers(dest="action", required=True)
    for action, label in (("add", "등록"), ("list", "조회"), ("remove", "삭제")):
        child = actions.add_parser(action, help=label)
        if action != "list":
            opt(child, "name", "카테고리명 (생략 시 대화형)")
    update = cmds.add_parser("update", help="옵션으로 거래 수정")
    opt(update, "id", "거래 id", required=True)
    for key, label in (("date", "날짜"), ("type", "타입"), ("category", "카테고리"),
                       ("amount", "금액"), ("memo", "메모"), ("tags", "태그 (쉼표 구분)")):
        opt(update, key, label)
    delete = cmds.add_parser("delete", help="거래 삭제")
    opt(delete, "id", "거래 id", required=True)
    incoming = cmds.add_parser("import", help="CSV 일괄 등록")
    opt(incoming, "from", "가져올 CSV 경로", dest="source", type=Path, required=True)
    outgoing = cmds.add_parser("export", help="월 또는 날짜 범위를 지정해 CSV로 저장")
    opt(outgoing, "out", "출력 CSV 경로", type=Path, required=True)
    for key, label in (("month", "YYYY-MM"), ("from", "시작일"), ("to", "종료일")):
        opt(outgoing, key, label)
    return parser


def ask(label: str, validate: Callable[[str], T]) -> T:
    while True:
        try:
            return validate(input(label).strip())
        except LedgerError as exc:
            error_message(str(exc), exc.hint)


def prompt_transaction(service: BudgetService) -> Transaction:
    with service.store.session():
        names = service.store.category_names()
    if not names:
        raise LedgerError("등록된 카테고리가 없습니다.", "category add로 카테고리를 먼저 등록하세요.")

    def select_category(value: str) -> str:
        service.require_category(value, names)
        return value

    date = ask("날짜(YYYY-MM-DD): ", valid_date)
    kind = ask("타입(income/expense): ", valid_type)
    print("등록된 카테고리:", ", ".join(sorted(names)))
    category = ask("카테고리: ", select_category)
    amount = ask("금액(양수 정수): ", positive_int)
    memo = input("메모(선택): ")
    tags = input("태그(쉼표 구분, 선택): ")
    return Transaction.create(date, kind, category, amount, memo, tags)


def show_transactions(rows: Iterable[Transaction]) -> None:
    found = False
    for tx in rows:
        if not found:
            print("ID | 날짜 | 타입 | 카테고리 | 금액 | 메모 | 태그")
            found = True
        memo = " ".join(tx.memo.splitlines())
        print(f"{tx.id} | {tx.date} | {tx.type} | {tx.category} | {tx.amount:,}원 | {memo} | {', '.join(tx.tags)}")
    if not found:
        print("데이터 없음")


def show_summary(report: Summary, top: int) -> None:
    if not report.count:
        print("데이터 없음")
    print(f"총 수입: {report.income:,}원\n총 지출: {report.expense:,}원\n잔액: {report.income - report.expense:,}원")
    if report.budget is not None:
        percent = Decimal(report.expense) * 100 / report.budget
        print(f"예산: {report.budget:,}원 (사용률 {percent:.1f}%)")
        if report.expense > report.budget:
            print(f"[경고] 예산을 {report.expense - report.budget:,}원 초과했습니다.")
    print(f"지출 TOP {top}")
    for rank, (name, amount) in enumerate(report.top, 1):
        print(f"{rank}) {name} {amount:,}원")
    if not report.top:
        print("지출 내역 없음")


def run(args: argparse.Namespace, service: BudgetService) -> None:
    command = args.command
    if command == "list":
        show_transactions(service.latest(min(positive_int(args.limit), sys.maxsize)))
    elif command == "search":
        filters = Filters(getattr(args, "from"), args.to, category=args.category,
                          kind=args.type, query=args.q, tag=args.tag)
        show_transactions(service.search(filters))
    elif command == "summary":
        top = positive_int(args.top)
        show_summary(service.summarize(args.month, top), top)
    elif command == "budget":
        month = valid_month(args.month)
        if args.action == "set":
            amount = service.set_budget(month, args.amount)
            print(f"[저장 완료] {month} 예산 {amount:,}원")
        else:
            amount = service.store.monthly_budgets().get(month)
            print(f"{month} 예산 {amount:,}원" if amount is not None else f"{month} 예산 미설정")
    elif command == "category":
        if args.action == "list":
            names = sorted(service.store.category_names())
            print("\n".join(f"- {name}" for name in names) or "카테고리 없음 · category add로 등록하세요.")
        else:
            name = service.category(args.action, args.name)
            label = "저장 완료" if args.action == "add" else "삭제 완료"
            print(f"[{label}] category={name}")
    elif command == "update":
        fields = ("date", "type", "amount", "category", "memo", "tags")
        changes = {f: getattr(args, f) for f in fields if getattr(args, f) is not None}
        service.update(args.id, changes)
        print(f"[수정 완료] id={args.id}")
    elif command == "delete":
        service.delete(args.id)
        print(f"[삭제 완료] id={args.id}")
    elif command == "import":
        print(f"[완료] imported={import_csv(service, args.source)}")
    elif command == "export":
        filters = Filters(getattr(args, "from"), args.to, month=args.month)
        count = export_csv(service, args.out, filters)
        print(f"[완료] {args.out} ({count}건)")


@handle_errors
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = LedgerStore(getattr(args, "data_dir", Path("data")))
    service = BudgetService(store)
    if args.command == "add":
        tx = prompt_transaction(service)
        with store.session():
            service.add(tx)
        print(f"[저장 완료] id={tx.id}")
    else:
        if args.command == "category" and args.action != "list" and args.name is None:
            args.name = input("카테고리명: ")
        with store.session():
            run(args, service)
    return 0
