#!/usr/bin/env python3
"""USB로 연결한 안드로이드 폰의 USB 기능 반복 시험.

예: ./usb_test.py                       모든 항목 1회
    ./usb_test.py -n 10 --tests mtp,ptp
    ./usb_test.py --probe               기능별 적용 여부만 확인
"""
import argparse
import sys
import time

import host
from phone import PhoneError, discover
from runner import Runner
from tests import TESTS


def probe(phone):
    """기능을 하나씩 켜 보고 폰과 RPi 양쪽의 상태를 출력한다."""
    phone.connect()
    print("무선 adb:", phone.wifi, "| 화면 잠김:", phone.locked())
    initial = phone.functions()
    print("시작 기능:", initial)
    try:
        for func in ("none", "mtp", "ptp", "rndis", "ncm", "midi"):
            rc, out = phone.set_function(func)
            time.sleep(4)
            kept = phone._alive()
            d = host.find(phone.serial)
            print(f"\n[{func}] rc={rc} {out}\n  폰: {phone.functions()}  무선 adb 유지: {kept}")
            print(f"  RPi: {d.vidpid} {d.speed:g}Mbps {d.summary()}\n  인식: {d.has(func)}"
                  if d else "  RPi: 장치 없음")
    finally:
        phone.set_function(next(iter((initial or set()) - {"accessory"}), "none"))


def show(kind, data):
    if kind == "info":
        print("*", data, flush=True)
    elif kind == "result":
        t = f"{data['enum_s']}s" if data["enum_s"] != "" else "-"
        print(f"{data['round']:4} {data['test']:7} {data['result']} 인식={t} "
              f"전체={data['total_s']}s {data['detail']}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=1, help="반복 횟수 (기본 1)")
    ap.add_argument("--tests", default=",".join(TESTS), help="쉼표로 구분 (기본: 전부) " + ",".join(TESTS))
    ap.add_argument("--phone", default="", help="폰이 여러 대일 때 모델명 일부")
    ap.add_argument("--probe", action="store_true", help="기능별 적용 여부만 확인")
    o = ap.parse_args()
    names = o.tests.split(",")
    if bad := [t for t in names if t not in TESTS]:
        ap.error("없는 항목: " + ", ".join(bad))
    if o.n < 1:
        ap.error("-n은 1 이상이어야 합니다")

    phones, notes = discover()
    for n in notes:
        print("*", n)
    phones = [p for p in phones if o.phone.lower() in p.model.lower() and host.find(p.serial)]
    if len(phones) != 1:
        sys.exit("USB로 연결된 폰이 없습니다." if not phones else
                 "--phone으로 하나를 고르세요: " + ", ".join(p.model for p in phones))
    try:
        if o.probe:
            return probe(phones[0])
    except PhoneError as e:
        sys.exit(str(e))

    r = Runner(phones[0], names, o.n, show).run()
    print()
    sec = lambda v, u: "-" if v is None else f"{v:.2f}{u}"
    for s in r.summary():
        print(f"{s['test']:7} {s['pass']}/{s['pass'] + s['fail']} 성공, 건너뜀 {s['skip']} | 중앙값 "
              f"인식 {sec(s['enum_s'], 's')} 전체 {sec(s['total_s'], 's')} {sec(s['mb_s'], 'MB/s')}")
    if r.aborted:
        print("중단:", r.aborted)
    if r.path:
        print("결과 파일:", r.path)
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
