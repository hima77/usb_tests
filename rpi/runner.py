"""시험을 반복 실행하고 결과를 저장한다. CLI와 GUI가 함께 쓴다."""
import csv
import re
import statistics
import threading
import time
from datetime import datetime
from pathlib import Path

import host
from phone import PhoneError, adb
from tests import TESTS, Ctx, Fail, Skip, Stopped

HERE = Path(__file__).resolve().parent
FIELDS = ("round", "test", "result", "enum_s", "total_s", "mb_s", "undervolt", "detail")
MAX_MISSES = 4


class Runner:
    def __init__(self, phone, names, rounds, notify=lambda kind, data: None):
        """notify(kind, data): kind는 info, start, result 중 하나."""
        self.phone, self.names, self.rounds, self.notify = phone, names, rounds, notify
        self.stop = threading.Event()
        self.rows, self.path, self.aborted = [], None, ""

    def run(self):
        stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
        model = re.sub(r"\W+", "-", self.phone.model)
        initial = stay = None
        try:
            self.notify("info", "무선 adb 연결 중")
            self.phone.connect()
            initial, stay = self.phone.functions(), self.phone.stay_on()
            self.phone.stay_on("7")  # 반복 중에 화면이 꺼져 잠기지 않게 한다
            if self.phone.locked():
                self.notify("info", "폰 화면 잠금을 해제하세요. MTP/PTP가 실패할 수 있습니다")
            self.path = HERE / "results" / f"{stamp}_{model}.csv"
            self.path.parent.mkdir(exist_ok=True)
            with self.path.open("w", newline="") as f:
                w = csv.DictWriter(f, FIELDS)
                w.writeheader()
                self._loop(w, f, HERE / "logs" / f"{stamp}_{model}")
        except (Stopped, KeyboardInterrupt):
            self.aborted = "사용자가 중단함"
        except PhoneError as e:
            self.aborted = str(e)
        finally:
            if stay is not None:
                self._restore(initial, stay)
        return self

    def _loop(self, w, f, logdir):
        ctx, misses = Ctx(self.phone, self.stop), 0
        for n in range(1, self.rounds + 1):
            for name in self.names:
                if self.stop.is_set():
                    raise Stopped
                self.notify("start", (n, name))
                row = self._one(ctx, n, name)
                self.rows.append(row)
                w.writerow(row)
                f.flush()
                self.notify("result", row)
                if row["result"] == "FAIL":
                    self._save_logs(logdir, n, name)
                    misses += 1
                elif row["result"] == "PASS":
                    misses = 0
                if misses >= MAX_MISSES:
                    self.aborted = f"{MAX_MISSES}번 연속 실패해 중단함"
                    return

    def _one(self, ctx, n, name):
        ctx.enum_s = ctx.mb_s = None
        t0 = time.monotonic()
        try:
            result, detail = "PASS", TESTS[name][1](ctx)
        except Skip as e:
            result, detail = "SKIP", str(e)
        except (Fail, PhoneError, OSError) as e:
            result, detail = "FAIL", str(e)
        num = lambda v: "" if v is None else round(v, 2)
        # 오류 메시지에 섞인 시리얼은 결과 파일에 남기지 않는다
        detail = " ".join(detail.split()).replace(self.phone.serial, "<serial>")
        return dict(zip(FIELDS, (n, name, result, num(ctx.enum_s), num(time.monotonic() - t0),
                                 num(ctx.mb_s), host.undervolt(), detail)))

    def _save_logs(self, d, n, name):
        d.mkdir(parents=True, exist_ok=True)
        _, k = host.run(["journalctl", "-k", "-n", "300", "--no-pager"])
        (d / f"{n:03}_{name}_kernel.log").write_text(k)
        _, k = adb(self.phone.wifi, "logcat", "-d", "-t", "2000", timeout=20)
        (d / f"{n:03}_{name}_logcat.log").write_text(k)

    def _restore(self, functions, stay):
        try:
            self.phone.stay_on(stay)
            func = next(iter((functions or set()) - {"accessory"}), "none")
            rc, out = self.phone.set_function(func)
            self.notify("info", f"폰 설정 복원 {'실패: ' + out if rc else '완료'}")
        except PhoneError as e:
            self.notify("info", f"폰 설정을 복원하지 못함: {e}")

    @property
    def ok(self):
        return bool(self.rows) and not self.aborted and all(r["result"] != "FAIL" for r in self.rows)

    def summary(self):
        """항목별 dict 목록"""
        out = []
        for name in self.names:
            g = [r for r in self.rows if r["test"] == name]
            if not g:
                continue
            p = [r for r in g if r["result"] == "PASS"]
            med = lambda k: (lambda v: statistics.median(v) if v else None)(
                [r[k] for r in p if r[k] != ""])
            out.append({"test": name, "pass": len(p), "fail": sum(r["result"] == "FAIL" for r in g),
                        "skip": sum(r["result"] == "SKIP" for r in g), "enum_s": med("enum_s"),
                        "total_s": med("total_s"), "mb_s": med("mb_s"),
                        "last_problem": next((r["detail"] for r in reversed(g)
                                              if r["result"] != "PASS"), "")})
        return out
