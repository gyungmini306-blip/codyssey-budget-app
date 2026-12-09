# 나만의 용돈 기입장

Python 콘솔에서 수입과 지출을 기록하고, 월별 잔액과 예산 사용률을 확인하는 프로그램이다. 금액은 원 단위의 양수 정수로 입력한다. 거래 타입은 수입 `income`과 지출 `expense` 중 하나다.

## Windows CMD에서 시작하기

Python 3.10 이상이 필요하다. 표준 라이브러리만 사용한다. **README.md와 budget_app 폴더가 함께 보이는 위치**에서 실행한다.

```bat
python --version
python -m budget_app -help
python -m budget_app add
python -m budget_app list -limit 5
```

`add`가 날짜, 타입, 카테고리, 금액, 메모, 태그를 차례대로 묻는다. 아래 값을 한 줄씩 입력하면 지출 15,000원 한 건이 저장된다. 메모와 태그는 Enter로 건너뛸 수 있다.

```text
2024-01-15
expense
food
15000
점심
식사,학교
```

저장 직후 출력된 `TX-...` 전체가 거래 ID다. 다음 두 명령을 실행하면 총지출 15,000원, 잔액 −15,000원, 사용률 150.0%, 예산 초과액 5,000원을 확인할 수 있다. 이 예시는 처음 만든 저장 폴더에 위 거래만 있는 경우다.

```bat
python -m budget_app budget set -month 2024-01 -amount 10000
python -m budget_app summary -month 2024-01 -top 3
```

## 명령과 옵션

모든 명령과 하위 명령에 `-help`를 붙일 수 있다. 예를 들어 `python -m budget_app category remove -help`를 실행한다. 표의 명령 앞에는 `python -m budget_app`을 붙인다. `-month`와 `--month`처럼 단일·이중 하이픈을 모두 지원한다.

| 기능 | 명령 예시 | 동작 |
| --- | --- | --- |
| 거래 추가 | `add` | 대화형 입력 후 고유 ID 출력. 잘못된 필드는 재입력 |
| 목록 | `list -limit 5` | 거래일 내림차순. 기본 10건 |
| 검색 | `search -from 2024-01-01 -to 2024-01-31 -category food -type expense -q 점심 -tag 학교` | 지정한 조건을 모두 만족하는 거래 출력. 기간 양끝 포함 |
| 월별 요약 | `summary -month 2024-01 -top 3` | 총수입·총지출·잔액, 지출 카테고리 순위, 설정된 예산과 초과 경고 |
| 예산 설정·조회 | `budget set -month 2024-01 -amount 10000` / `budget get -month 2024-01` | 같은 월을 다시 설정하면 금액 변경 |
| 카테고리 | `category add` / `category list` / `category remove -name 간식` | 추가·삭제할 이름을 생략하면 대화형 입력. 거래에서 사용 중이면 삭제 차단 |
| 거래 수정 | `update -id TX-실제ID -amount 12000 -tags "식사,학교"` | 옵션 방식. 지정한 필드만 수정하며 ID 유지 |
| 거래 삭제 | `delete -id TX-실제ID` | 해당 ID 한 건 삭제. 없는 ID는 오류 |
| 가져오기 | `import -from "입력 내역.csv"` | 모든 행을 검증하고 등록 건수 출력 |
| 내보내기 | `export -out "1월 내역.csv" -month 2024-01` | 지정 월의 거래와 헤더를 CSV로 저장 |
| 기간 내보내기 | `export -out week.csv -from 2024-01-08 -to 2024-01-14` | 시작일과 종료일을 함께 지정 |

- 검색에서 날짜 한쪽만 지정하면 그날 이후 또는 이전 전체가 대상이다. 메모는 대소문자 구분 없이 부분 일치, 태그는 개별 태그 전체 일치로 검색한다.
- 거래 수정 시 `-date`, `-type`, `-category`, `-amount`, `-memo`, `-tags`를 조합할 수 있다. Windows CMD에서는 `-memo ""` 또는 `-tags ""`로 기존 값을 비운다.
- 사용률은 **총지출 ÷ 월 예산 × 100**이다. 지출이 예산과 같으면 100.0%이고, 예산보다 클 때 경고한다. 지출 합계가 같으면 카테고리명 오름차순으로 순위를 정한다. 거래가 없는 달은 ‘데이터 없음’으로 표시한다.
- 정상 종료 코드는 0, 입력·저장 오류는 1, 명령 문법 오류는 2다. 오류 원인과 해결 힌트는 표준 오류로 출력한다. CMD에서 명령 직후 `echo %ERRORLEVEL%`로 확인할 수 있다.

## 저장 파일

기본 위치는 **명령을 실행한 폴더 아래의 data**다. 다른 경로를 사용할 때는 모든 명령에서 같은 경로를 지정한다.

```bat
python -m budget_app -data-dir "D:\내 가계부" add
python -m budget_app list -data-dir "D:\내 가계부"
```

모든 영구 데이터는 UTF-8 JSONL로 저장한다. 한 줄이 JSON 객체 한 개다. 저장 폴더와 누락된 파일은 첫 데이터 명령에서 자동 생성한다.

| 파일 | 저장 항목 |
| --- | --- |
| `data/transactions.jsonl` | id, date, type, category, amount, memo, tags. tags는 문자열 배열 |
| `data/categories.jsonl` | 카테고리당 한 줄. 예: `{"name":"food"}` |
| `data/budgets.jsonl` | 월별 한 줄. 예: `{"month":"2024-01","amount":10000}` |

카테고리 파일이 처음 만들어지면 `food`, `transport`, `rent`, `salary`, `etc`를 등록한다. 사용자가 마지막 카테고리까지 삭제해 파일이 비면 `category add`로 다시 등록하도록 안내한다. `.ledger.lock`은 같은 폴더에 접근하는 명령의 충돌을 방지한다. 실제 가계부 데이터와 내보낸 CSV는 기본 Git 추적 대상에서 제외한다.

## CSV 가져오기·내보내기

첫 행에 영문 헤더가 필요하다. UTF-8과 UTF-8 BOM 입력을 지원하며, 내보낸 파일에는 Windows Excel에서 한글을 읽을 수 있도록 UTF-8 BOM을 붙인다.

| 열 | 필수 | 형식 |
| --- | --- | --- |
| date | 예 | 실제 날짜, YYYY-MM-DD |
| type | 예 | income 또는 expense |
| category | 예 | 미리 등록된 카테고리명 |
| amount | 예 | 1 이상 정수. 천 단위 쉼표와 원 기호 생략 |
| memo | 아니요 | 메모 문자열. 열을 생략하면 빈 문자열 |
| tags | 아니요 | 쉼표로 구분한 태그. 열을 생략하면 빈 목록 |

```csv
date,type,category,amount,memo,tags
2024-01-15,expense,food,15000,"점심, 커피","식사,학교"
2024-01-01,income,salary,300000,1월 용돈,
```

가져올 때 각 거래에 새 ID를 부여한다. 같은 CSV를 두 번 가져오면 각각 별도 거래로 등록된다. 한 행이라도 잘못되면 행 번호와 원인을 출력하며 가져오기 전체를 취소한다. 내보내기에는 월 한 개 또는 시작일과 종료일 한 쌍이 필요하다. 결과가 없어도 헤더를 생성하고 0건을 출력한다. 기존 출력 CSV는 성공 시 교체한다.

## 설계와 데이터 보호

| 모듈 | 책임 |
| --- | --- |
| `models.py` | 데이터 클래스 Transaction과 Filters, 날짜·타입·금액 검증 |
| `storage.py` | 제너레이터로 JSONL 읽기, 날짜순 병합, 임시 파일과 원자적 교체, 파일 잠금 |
| `service.py` | 거래 CRUD와 검색, 카테고리 사용 여부, 예산 및 월별 집계 |
| `exchange.py` | CSV 검증·변환, 입력 순서와 관계없이 대량 데이터 정렬 및 병합 |
| `cli.py` | 명령 해석, 대화형 입력, 결과 출력, 공통 오류 처리 |

- **최신순 스트리밍**. 거래 파일 자체를 거래일 내림차순으로 유지한다. `iter_transactions() -> Iterator[Transaction]`은 한 줄을 읽을 때마다 `yield`한다. `list -limit N`은 N건에서 읽기를 멈추고, `search`는 한 건씩 검사해 일치하는 즉시 출력한다. 같은 날짜에는 새로 추가한 거래가 앞에 온다. 같은 CSV 안에서는 같은 날짜의 입력 순서를 유지한다.
- **쓰기 비용과 안전성**. 추가·수정·삭제는 기존 파일을 순회하므로 거래 수에 비례하는 시간이 든다. 같은 폴더에 임시 파일을 완성하고 flush와 fsync를 거친 뒤 `os.replace`로 교체한다. 중간 오류 시 기존 파일을 보존한다. 쓰기 도중에는 원본과 임시 파일을 함께 보관할 여유 공간이 필요하다.
- **대량 CSV**. 가져올 행은 표준 라이브러리 sqlite3의 임시 데이터베이스에서 날짜순으로 정렬한다. 정렬 결과와 기존 JSONL을 스트리밍 병합한다. 완료 후 임시 데이터베이스는 닫히며, 영구 저장 형식은 JSONL이다.
- **데코레이터**. CLI 진입점의 `@handle_errors`가 입력·파일 처리 예외를 원인, 해결 힌트, 종료 코드로 바꾼다. 서비스와 저장소에서는 오류 내용을 사용자 화면에 직접 출력하지 않는다.
- **타입 힌트**. 예를 들어 `BudgetService.summarize(month: str, top: int) -> Summary`는 조회 월과 순위 개수를 받아 집계 객체를 반환한다. 날짜 형식과 금액 범위는 실행 시에도 별도로 검사한다.

## 테스트

```bat
python -m unittest discover -s tests -v
```

각 테스트는 독립된 임시 폴더를 사용한다. 거래 순서, 필터 조합, 예산 경계값, 사용 중 카테고리, 한글 CSV 왕복, 잘못된 CSV의 일괄 취소, 파일 쓰기 실패 및 동시 실행을 확인한다.
