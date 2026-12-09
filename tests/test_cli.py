import csv
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from budget_app.cli import main
from budget_app.storage import LedgerStore, atomic_text


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.store = LedgerStore(self.data)

    def cli(self, *args, inputs=(), code=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr), patch("builtins.input", side_effect=inputs):
            result = main(["-data-dir", str(self.data), *args])
        self.assertEqual(result, code, stdout.getvalue() + stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        if code:
            self.assertIn("[힌트]", stderr.getvalue())
        return stdout.getvalue(), stderr.getvalue()

    def add(self, date="2024-01-10", kind="expense", category="food", amount="100", memo="점심", tags="식사"):
        out, _ = self.cli("add", inputs=(date, kind, category, amount, memo, tags))
        return out.split("id=")[1].strip()

    def csv_file(self, content):
        path = self.root / "in.csv"
        path.write_bytes(content.encode("utf-8-sig"))
        return path

    def test_initialization_and_interactive_retry(self):
        out, err = self.cli("add", inputs=("2023-02-29", "2024-02-29", "bad", "expense", "missing", "food",
                                           "0", "-1", "100", "점심", "식사, 학교,식사"))
        self.assertIn("id=TX-", out)
        self.assertEqual(err.count("[오류]"), 5)
        self.assertEqual(len(list(self.data.glob("*.jsonl"))), 3)
        self.assertEqual(next(self.store.iter_transactions()).tags, ("식사", "학교"))

    def test_latest_and_date_update(self):
        jan = self.add()
        feb = self.add("2024-02-29")
        dec = self.add("2023-12-31")
        self.assertIn(feb, self.cli("list", "--limit", "1")[0])
        self.assertNotIn(jan, self.cli("list", "-limit", "1")[0])
        self.cli("update", "--id", dec, "--date", "2024-03-01", "-memo", "", "-tags", "")
        self.assertEqual([t.id for t in self.store.iter_transactions()], [dec, feb, jan])
        self.assertEqual(next(self.store.iter_transactions()).tags, ())
        self.cli("delete", "--id", dec)
        self.assertNotIn(dec, self.cli("list")[0])

    def test_streaming_limit_reads_only_requested_rows(self):
        selected = self.add()
        with self.store.transactions.open("a", encoding="utf-8") as stream:
            stream.write("잘못된 JSON\n")
        self.assertIn(selected, self.cli("list", "-limit", "1")[0])
        self.assertIn("2행", self.cli("list", "-limit", "2", code=1)[1])

    def test_search_combined_and_inclusive_boundaries(self):
        hit = self.add(memo="Lunch café", tags="간식,학교")
        miss = self.add(memo="Lunch café", tags="학교앞")
        self.add("2024-02-01", memo="Lunch café", tags="학교")
        result, _ = self.cli("search", "-from", "2024-01-10", "--to", "2024-01-10", "-category", "food",
                             "-type", "expense", "-q", "LUNCH", "-tag", "학교")
        self.assertIn(hit, result)
        self.assertNotIn(miss, result)
        self.assertEqual(result.count("TX-"), 1)
        self.assertIn("데이터 없음", self.cli("search", "-type", "income")[0])

    def test_same_day_order_and_in_place_update(self):
        first = self.add()
        second = self.add()
        self.cli("update", "-id", first, "--amount", "333")
        self.assertEqual([t.id for t in self.store.iter_transactions()], [second, first])

    def test_missing_id_and_invalid_update_preserve_file(self):
        tx_id = self.add()
        before = self.store.transactions.read_bytes()
        for args in (("delete", "-id", "missing"), ("update", "-id", "missing", "-amount", "20"),
                     ("update", "-id", tx_id), ("update", "-id", tx_id, "-amount", "0"),
                     ("update", "-id", tx_id, "-category", "unregistered")):
            with self.subTest(args=args):
                self.cli(*args, code=1)
                self.assertEqual(self.store.transactions.read_bytes(), before)

    def test_categories_and_last_removed(self):
        self.cli("category", "add", inputs=("책",))
        self.assertIn("책", self.cli("category", "list")[0])
        self.cli("category", "add", "--name", "책", code=1)
        tx_id = self.add(category="책")
        self.cli("category", "remove", "--name", "책", code=1)
        self.cli("delete", "-id", tx_id)
        for name in self.store.category_names():
            self.cli("category", "remove", "--name", name)
        self.assertIn("먼저 등록", self.cli("add", code=1)[1])

    def test_budget_summary_and_empty_month(self):
        self.add(kind="income", category="salary", amount="1200")
        self.add(amount="300")
        self.add(category="rent", amount="500")
        self.add("2024-02-01", amount="999")
        self.cli("budget", "set", "--month", "2024-01", "--amount", "400")
        summary, _ = self.cli("summary", "--month", "2024-01", "-top", "1")
        for part in ("총 수입: 1,200원", "총 지출: 800원", "잔액: 400원", "200.0%", "400원 초과", "1) rent 500원"):
            self.assertIn(part, summary)
        self.assertNotIn("food", summary)
        self.cli("budget", "set", "-month", "2024-01", "-amount", "800")
        self.assertNotIn("[경고]", self.cli("summary", "-month", "2024-01")[0])
        self.assertIn("800원", self.cli("budget", "get", "-month", "2024-01")[0])
        self.cli("budget", "set", "-month", "2024-03", "-amount", "100")
        empty = self.cli("summary", "-month", "2024-03")[0]
        self.assertIn("데이터 없음", empty)
        self.assertIn("0.0%", empty)

    def test_csv_roundtrip_sorting_and_quoted_fields(self):
        csv_in = self.csv_file('date,type,category,amount,memo,tags\n2024-01-01,expense,food,250,"빵, 우유","간식,학교"\n'
                               '2024-04-01,income,salary,900,"첫 줄\n두 번째 줄",\n')
        self.assertIn("imported=2", self.cli("import", "--from", str(csv_in))[0])
        self.assertEqual([tx.date for tx in self.store.iter_transactions()], ["2024-04-01", "2024-01-01"])
        out = self.root / "out.csv"
        self.cli("export", "-out", str(out), "-from", "2024-01-01", "-to", "2024-01-01")
        with out.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["memo"], rows[0]["tags"]), ("빵, 우유", "간식,학교"))
        self.cli("export", "-out", str(out), "--month", "2024-04")
        self.cli("import", "-from", str(out))
        txs = list(self.store.iter_transactions())
        self.assertEqual(txs[0].memo, "첫 줄\n두 번째 줄")
        self.assertEqual(len({tx.id for tx in txs}), 3)

    def test_import_rolls_back_late_error(self):
        self.add()
        before = self.store.transactions.read_bytes()
        header = "date,type,category,amount\n"
        for bad in ("2024-01-03,expense,unknown,10", "2024-99-01,expense,food,10",
                    "2024-01-03,expense,food,0", '2024-01-03,expense,food,"broken'):
            with self.subTest(bad=bad):
                path = self.csv_file(header + "2024-01-02,expense,food,10\n" + bad)
                self.assertIn("3행", self.cli("import", "-from", str(path), code=1)[1])
                self.assertEqual(before, self.store.transactions.read_bytes())

    def test_csv_missing_optional_columns_and_errors(self):
        path = self.csv_file("amount,category,type,date\n10,food,expense,2024-01-01\n")
        self.cli("import", "-from", str(path))
        self.assertEqual(next(self.store.iter_transactions()).memo, "")
        self.csv_file("date,type,amount,amount\n")
        self.cli("import", "-from", str(path), code=1)
        self.cli("import", "-from", str(self.root / "missing.csv"), code=1)
        self.cli("export", "-out", str(self.store.transactions), "-month", "2024-01", code=1)
        self.assertEqual(len(list(self.store.iter_transactions())), 1)

    def test_export_and_filter_errors(self):
        path = self.root / "out.csv"
        path.write_text("keep", encoding="utf-8")
        for options in ((), ("-from", "2024-01-01"), ("-month", "2024-13"),
                        ("-from", "2024-02-01", "-to", "2024-01-01"), ("-month", "2024-01", "-to", "2024-01-01")):
            self.cli("export", "-out", str(path), *options, code=1)
            self.assertEqual(path.read_text(), "keep")
        self.cli("search", "-category", "unknown", code=1)
        self.cli("list", "-limit", "0", code=1)
        self.cli("summary", "-month", "2024-01", "-top", "-1", code=1)
        self.cli("export", "-out", str(path), "-month", "2024-01")
        self.assertEqual(path.read_text(encoding="utf-8-sig").splitlines(), ["date,type,category,amount,memo,tags"])

    def test_atomic_write_preserves_original(self):
        path = self.root / "test.jsonl"
        path.write_text("before", encoding="utf-8")
        with self.assertRaises(OSError):
            with atomic_text(path) as stream:
                stream.write("after")
                raise OSError("simulated write failure")
        self.assertEqual(path.read_text(), "before")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_cli_entrypoint_exit_codes_help_and_lock(self):
        def launch(*args):
            return subprocess.run([sys.executable, "-X", "utf8", "-m", "budget_app", *args],
                                  capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(launch("category", "remove", "-help").returncode, 0)
        invalid = launch("delete", "--data-dir", str(self.data))
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("[힌트]", invalid.stderr)
        self.assertNotIn("Traceback", invalid.stderr)
        with self.store.session():
            busy = launch("budget", "set", "--data-dir", str(self.data), "-month", "2024-01", "-amount", "30")
            self.assertEqual(busy.returncode, 1)
        self.assertEqual(launch("budget", "get", "-month", "2024-01", "-data-dir", str(self.data)).returncode, 0)
        self.assertEqual(self.store.monthly_budgets(), {})


if __name__ == "__main__":
    unittest.main()
