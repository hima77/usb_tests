#!/usr/bin/env python3
"""두 폰의 logcat을 시험 구간만 잘라 각각 파일로 추출한다 (무선 adb 사용).

폰마다 시계가 다르므로 PC와의 시계 차이를 재서 같은 구간을 자르고,
B폰은 시각을 A폰 시계에 맞춘 사본(*_aligned.log)도 함께 만든다.

예: ./extract_logs.py                      가장 최근 시험(results/*.csv) 구간
    ./extract_logs.py --csv results/X.csv  지정한 시험 구간
    ./extract_logs.py --last 5             최근 5분

로그 버퍼는 오래되면 덮어써지므로 시험 직후에 실행하는 것이 좋다.
"""
import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
LINE = re.compile(rb"\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}")
EVENT = b"USB port changed"


def adb(serial, *args, timeout=15):
    r = subprocess.run(["adb", "-s", serial, *args], capture_output=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{serial}: {(r.stderr or r.stdout).decode(errors='replace').strip()}")
    return r.stdout


def stamp(t):
    return t.strftime("%m-%d %H:%M:%S.%f")[:-3]


def clock_offset(serial):
    """(폰 시계 - PC 시계, 오차) 초. 왕복이 가장 짧았던 측정값을 쓴다."""
    best = None
    for _ in range(7):
        t0 = time.time()
        phone = float(adb(serial, "shell", "date +%s.%N"))
        t1 = time.time()
        m = (t1 - t0, phone - (t0 + t1) / 2)
        best = min(best, m) if best else m
    return best[1], best[0] / 2


def fetch(serial, start, end):
    """PC 시각 start~end에 해당하는 로그 줄을 가져온다."""
    model = adb(serial, "shell", "getprop ro.product.model").decode().strip()
    off, err = clock_offset(serial)
    s, e = (stamp(t + timedelta(seconds=off)) for t in (start, end))
    raw = adb(serial, "logcat", "-d", "-v", "threadtime", "-T", s, timeout=120)
    lines = [l for l in raw.splitlines(True)
             if LINE.match(l) and s.encode() <= l[:18] <= e.encode()]
    return {"name": re.sub(r"\W+", "_", model), "off": off, "err": err,
            "start": s, "lines": lines}


def shift(lines, seconds, year):
    d = timedelta(seconds=seconds)
    return [stamp(datetime.strptime(f"{year}-{l[:18].decode()}", "%Y-%m-%d %H:%M:%S.%f") + d)
            .encode() + l[18:] for l in lines]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--csv", type=Path, help="구간을 정할 시험 결과 파일 (기본: 가장 최근)")
    g.add_argument("--last", type=float, metavar="분", help="지금부터 최근 N분")
    ap.add_argument("--a", default="192.168.0.2:5555", help="A폰 adb 시리얼 (기준 시계)")
    ap.add_argument("--b", default="192.168.0.3:39867", help="B폰 adb 시리얼")
    ap.add_argument("--out", type=Path, default=HERE / "logs", help="저장 폴더")
    ap.add_argument("--force", action="store_true", help="같은 이름의 파일을 덮어쓴다")
    o = ap.parse_args()

    if o.last:
        end = datetime.now()
        start, tag = end - timedelta(minutes=o.last), f"{end:%Y%m%d_%H%M%S}"
    else:
        path = o.csv or max((HERE / "results").glob("*.csv"),
                            key=lambda p: p.stat().st_mtime, default=None)
        if not path or not path.is_file():
            sys.exit("시험 결과 파일이 없습니다. --last로 시간을 지정하세요.")
        tag = path.stem
        try:
            start = datetime.strptime(tag, "%Y%m%d_%H%M%S") - timedelta(seconds=5)
        except ValueError:
            sys.exit(f"{path.name}: 이름이 날짜_시각 형식이 아닙니다. --last를 쓰세요.")
        end = datetime.fromtimestamp(path.stat().st_mtime) + timedelta(seconds=10)
    print(f"구간(PC 시각): {start:%m-%d %H:%M:%S} ~ {end:%m-%d %H:%M:%S}")

    try:
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda s: fetch(s, start, end), (o.a, o.b))
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        sys.exit(f"로그를 가져오지 못했습니다: {e}")

    diff = a["off"] - b["off"]
    files = [(f"{tag}_A_{a['name']}.log", a["lines"]),
             (f"{tag}_B_{b['name']}.log", b["lines"]),
             (f"{tag}_B_{b['name']}_aligned.log", shift(b["lines"], diff, start.year))]
    o.out.mkdir(parents=True, exist_ok=True)
    exist = [n for n, _ in files if (o.out / n).exists()]
    if exist and not o.force:
        sys.exit("이미 있는 파일이라 저장하지 않았습니다 (덮어쓰려면 --force): " + ", ".join(exist))
    for name, lines in files:
        (o.out / name).write_bytes(b"".join(lines))
        print(f"{(o.out / name).resolve()}  {len(lines)}줄, "
              f"역할 변경 기록 {sum(EVENT in l for l in lines)}건")
    print(f"시계 차이: A폰이 B폰보다 {diff:+.3f}초 (오차 ±{a['err'] + b['err']:.3f}초), "
          "aligned 사본에 반영함")

    bad = False
    for label, p in (("A", a), ("B", b)):
        if not p["lines"]:
            print(f"경고: {label}폰은 이 구간의 로그가 없습니다.")
            bad = True
            continue
        first = p["lines"][0][:18].decode()
        gap = (datetime.strptime(f"{start.year}-{first}", "%Y-%m-%d %H:%M:%S.%f")
               - datetime.strptime(f"{start.year}-{p['start']}", "%Y-%m-%d %H:%M:%S.%f"))
        if gap > timedelta(seconds=10):
            print(f"경고: {label}폰 로그가 구간 시작보다 {gap.total_seconds():.0f}초 늦게 시작합니다. "
                  "앞부분이 버퍼에서 지워졌을 수 있습니다.")
            bad = True
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
