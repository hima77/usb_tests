#!/usr/bin/env python3
"""C-to-C로 연결된 두 안드로이드 폰의 USB 역할 전환 반복 시험 (무선 adb 사용).

1회 = 전환 + 복귀. 기본은 두 폰이 번갈아 전환을 요청한다.
끝나거나 중단되면 A폰을 source/host로 되돌린다.

예: ./roleswap_test.py -n 10
    ./roleswap_test.py -n 50 --mode data --b 192.168.0.3:39867

A폰은 USB 인식 상태를 읽기 위해 `su 0`이 되는 userdebug 빌드여야 한다.
"""
import argparse
import csv
import re
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

OPP = {"source": "sink", "sink": "source", "host": "device", "device": "host"}
BASE = ("source", "host")  # A폰의 기준 역할
PORT_CMD = "dumpsys usb | sed -n '/port_manager=/,/alsa_manager=/p'"
# 루트 허브(1d6b)를 뺀 USB 장치의 "버스경로:장치번호"와 gadget 상태
USB_CMD = (
    "su 0 sh -c 'for d in /sys/bus/usb/devices/*; do "
    "[ -f $d/idVendor ] && [ $(cat $d/idVendor) != 1d6b ] && "
    "echo dev=${d##*/}:$(cat $d/devnum); done; "
    "echo udc=$(cat /sys/class/udc/*/state)'"
)
pool = ThreadPoolExecutor(4)


def sh(serial, cmd, timeout=10):
    try:
        r = subprocess.run(["adb", "-s", serial, "shell", cmd],
                           capture_output=True, text=True, timeout=timeout)
        return r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return ""


def role(serial):
    out = sh(serial, PORT_CMD)
    p = re.search(r"\bpower_role=(\w+)", out)
    d = re.search(r"\bdata_role=(\w+)", out)
    return (p[1], d[1]) if p and d else None


def flip(r):
    return tuple(OPP[x] for x in r)


def usb_state(a, data_role):
    """A폰 기준으로 USB가 인식됐으면 식별 문자열, 아니면 None."""
    out = sh(a, USB_CMD)
    if data_role == "host":
        devs = re.findall(r"dev=(\S+)", out)
        return ",".join(devs) or None
    return "configured" if "udc=configured" in out else None


def wait_for(fn, t0, timeout):
    """fn이 참이 될 때까지 기다린다. (값, t0부터 걸린 초)를 돌려준다."""
    while True:
        v = fn()
        el = time.monotonic() - t0
        if v or el > timeout:
            return v, el
        time.sleep(0.05)


def transition(a, b, by, want_a, timeout, hold):
    """want_a는 A폰의 목표 역할. 결과 dict를 돌려준다."""
    goal = (want_a, flip(want_a))

    def roles():
        return tuple(pool.map(role, (a, b)))

    before = role(a)
    usb_before = usb_state(a, before[1]) if before else None
    serial, want = (a, goal[0]) if by == "A" else (b, goal[1])
    t0 = time.monotonic()
    sh(serial, f"dumpsys usb set-port-roles port0 {want[0]} {want[1]}")
    ok, t_role = wait_for(lambda: roles() == goal, t0, timeout)
    usb, t_usb = wait_for(lambda: usb_state(a, want_a[1]), t0, timeout)
    time.sleep(hold)
    last = roles()
    usb_after = usb_state(a, want_a[1])
    # 데이터 역할을 안 바꿨는데 장치번호가 달라졌으면 USB가 끊겼다 붙은 것
    kept = before is not None and before[1] == want_a[1] and usb_before == usb_after
    return {
        "pass": bool(ok and usb and usb_after and last == goal),
        "role_s": round(t_role, 2) if ok else "",
        "usb_s": round(t_usb, 2) if usb else "",
        "usb_kept": kept,
        "after_a": "/".join(last[0]) if last[0] else "?",
        "after_b": "/".join(last[1]) if last[1] else "?",
    }


def restore(a, b):
    for serial, want in ((a, BASE), (b, flip(BASE))):
        if role(a) == BASE and role(b) == flip(BASE):
            return True
        sh(serial, f"dumpsys usb set-port-roles port0 {want[0]} {want[1]}")
        time.sleep(3)
    return role(a) == BASE and role(b) == flip(BASE)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=10, help="모드별 반복 횟수 (기본 10)")
    ap.add_argument("--mode", choices=["data", "power", "both"], default="both",
                    help="both = data 시험 후 power 시험")
    ap.add_argument("--by", choices=["A", "B", "alt"], default="alt",
                    help="전환을 요청할 폰 (alt = 번갈아)")
    ap.add_argument("--a", default="192.168.0.2:5555", help="A폰 adb 시리얼")
    ap.add_argument("--b", default="192.168.0.3:39867", help="B폰 adb 시리얼")
    ap.add_argument("--timeout", type=float, default=8, help="전환 대기 한도(초)")
    ap.add_argument("--hold", type=float, default=0.5, help="전환 후 유지 확인 시간(초)")
    ap.add_argument("--csv", type=Path, help="결과 파일 (기본: results/ 아래 날짜 이름)")
    o = ap.parse_args()

    if not (role(o.a) and role(o.b)):
        sys.exit("두 폰의 USB 역할을 읽을 수 없습니다. adb와 C-to-C 연결을 확인하세요.")
    if not restore(o.a, o.b):
        sys.exit("시작 상태(A=source/host)로 맞추지 못했습니다.")

    path = o.csv or (Path(__file__).resolve().parent / "results"
                     / f"{datetime.now():%Y%m%d_%H%M%S}.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows, misses = [], 0
    try:
        with path.open("w", newline="") as f:
            w = None
            for mode in (["data", "power"] if o.mode == "both" else [o.mode]):
                swapped = (BASE[0], OPP[BASE[1]]) if mode == "data" else (OPP[BASE[0]], BASE[1])
                for i in range(1, o.n + 1):
                    by = o.by if o.by != "alt" else "AB"[(i - 1) % 2]
                    for kind, want in (("swap", swapped), ("back", BASE)):
                        r = {"mode": mode, "round": i, "by": by, "step": kind,
                             **transition(o.a, o.b, by, want, o.timeout, o.hold)}
                        rows.append(r)
                        if w is None:
                            w = csv.DictWriter(f, r.keys())
                            w.writeheader()
                        w.writerow(r)
                        f.flush()
                        print(f"{mode:5} {i:3} {by} {kind} {'PASS' if r['pass'] else 'FAIL'} "
                              f"role={r['role_s']}s usb={r['usb_s']}s "
                              f"A={r['after_a']} B={r['after_b']}", flush=True)
                        misses = 0 if r["pass"] else misses + 1
                        if misses >= 4:
                            raise RuntimeError("4번 연속 실패해 중단합니다.")
                        if not r["pass"]:
                            restore(o.a, o.b)
    except (KeyboardInterrupt, RuntimeError) as e:
        print(f"중단: {e or '사용자 요청'}")
    finally:
        print("\n복귀:", "성공" if restore(o.a, o.b) else "실패 - 직접 확인 필요")

    for mode in ("data", "power"):
        for kind in ("swap", "back"):
            g = [r for r in rows if r["mode"] == mode and r["step"] == kind]
            if not g:
                continue
            line = f"{mode:5} {kind}: {sum(r['pass'] for r in g)}/{len(g)} 성공"
            for k in ("role_s", "usb_s"):
                t = [r[k] for r in g if r["pass"]]
                if t:
                    line += f" | {k} 중앙값 {statistics.median(t):.2f} 최소 {min(t):.2f} 최대 {max(t):.2f}"
            if mode == "power":
                line += f" | USB 유지 {sum(r['usb_kept'] for r in g)}/{len(g)}"
            print(line)
    print("결과 파일:", path)
    planned = o.n * 2 * (2 if o.mode == "both" else 1)
    return 0 if len(rows) == planned and all(r["pass"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
