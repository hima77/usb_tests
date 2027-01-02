"""시험 항목. 각 함수는 성공하면 설명을 돌려주고, 아니면 Fail이나 Skip을 던진다."""
import hashlib
import ipaddress
import json
import os
import re
import time
from pathlib import Path

import host
from phone import adb

SHM = Path("/dev/shm")  # SD카드 속도의 영향을 받지 않게 메모리에 둔다
MB = 1 << 20


class Fail(Exception):
    pass


class Skip(Exception):
    pass


class Stopped(Exception):
    pass


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Ctx:
    def __init__(self, phone, stop):
        self.phone, self.stop = phone, stop
        self.worked = set()  # 이번 실행에서 한 번이라도 적용된 기능
        self.unsupported = {}  # 폰이 적용하지 않은 기능과 이유. 다음 회차에는 기다리지 않는다
        self.enum_s = self.mb_s = None

    def wait(self, fn, timeout):
        """fn이 참이 될 때까지 기다린다. (값, 걸린 초)"""
        t0 = time.monotonic()
        while True:
            if self.stop.is_set():
                raise Stopped
            v = fn()
            el = time.monotonic() - t0
            if v or el > timeout:
                return v, el
            time.sleep(0.05)

    def device(self, timeout=5):
        d, _ = self.wait(lambda: host.find(self.phone.serial), timeout)
        if not d:
            raise Fail("USB 장치가 보이지 않음 (케이블 확인)")
        return d

    def switch(self, func, timeout=15):
        """USB 기능을 바꾸고 RPi가 다시 인식할 때까지 기다린다."""
        if func in self.unsupported:
            raise Skip(self.unsupported[func])
        old = self.device()
        if old.has(func):
            if func == "none":
                return old
            old = self.switch("none")  # 이미 같은 기능이면 재인식이 일어나지 않는다
        t0 = time.monotonic()
        rc, out = self.phone.set_function(func)

        def ready():
            d = host.find(self.phone.serial)
            return d if d and d.devnum != old.devnum and d.has(func) else None

        d, _ = self.wait(ready, timeout)
        if d:
            self.enum_s = time.monotonic() - t0
            time.sleep(0.3)
            d = ready()  # 곧바로 끊기지 않았는지 확인
            if not d:
                raise Fail(f"{func} 인식 직후 연결이 끊김")
            self.worked.add(func)
            return d
        now = host.find(self.phone.serial)
        if not now:
            raise Fail(f"{func} 전환 뒤 USB 장치가 사라짐")
        applied = self.phone.functions()
        if func != "none" and func not in self.worked and (
                rc or (applied is not None and func not in applied)):
            self.unsupported[func] = f"폰이 {func} 기능을 적용하지 않음 {out[:80]}".strip()
            raise Skip(self.unsupported[func])
        raise Fail(f"{func} 기능이 RPi에 나타나지 않음: {now.summary()}")

    def rate(self, size, seconds):
        v = size / MB / max(seconds, 1e-3)
        self.mb_s = v if self.mb_s is None else min(self.mb_s, v)
        return v


def make_file(name, size):
    p = SHM / name
    p.write_bytes(os.urandom(size))
    return p


def test_enum(c):
    """기능을 바꿔 재인식시키고 속도를 확인한다."""
    c.switch("mtp")
    d = c.switch("none")
    if d.speed < 480:
        raise Fail(f"연결 속도가 낮음: {d.speed:g}Mbps")
    return f"{d.speed:g}Mbps {d.vidpid}"


def test_reset(c):
    """USB reset 뒤에도 장치가 정상 응답하는지 확인한다."""
    d = c.switch("none")
    t0 = time.monotonic()
    host.reset(d)

    def answers():
        now = host.find(c.phone.serial)
        try:
            return now and now.interfaces and len(get_descriptor(now)) == 18
        except OSError:
            return False

    ok, _ = c.wait(answers, 10)
    if not ok:
        raise Fail("reset 뒤 응답 없음")
    c.enum_s = time.monotonic() - t0
    return "reset 후 응답 정상"


def get_descriptor(dev):
    with open(dev.node, "rb") as f:  # usbfs는 장치 디스크립터를 파일 앞부분으로 보여 준다
        return f.read(18)


def test_charge(c):
    c.switch("none")
    get = lambda: c.phone.sh("dumpsys battery")[1]
    ok, _ = c.wait(lambda: "USB powered: true" in get(), 10)
    out = get()
    val = lambda k: (re.search(rf"^\s*{k}: (.+)$", out, re.M) or [0, "?"])[1]
    if not ok:
        raise Fail(f"USB 충전으로 표시되지 않음 (AC={val('AC powered')})")
    return f"배터리 {val('level')}%, 최대 전류 {val('Max charging current')}uA"


def test_adb(c, size=64 * MB):
    c.switch("none")
    name = c.phone.usb or c.phone.serial
    ok, _ = c.wait(lambda: adb(name, "get-state", timeout=5) == (0, "device"), 20)
    if not ok:
        raise Fail("USB adb가 연결되지 않음")
    remote = "/data/local/tmp/usbtest.bin"
    src, dst = make_file("usbtest_src", size), SHM / "usbtest_dst"
    try:
        speed = []
        for args in (("push", str(src), remote), ("pull", remote, str(dst))):
            t0 = time.monotonic()
            rc, out = adb(name, *args, timeout=120)
            if rc:
                raise Fail(f"adb {args[0]} 실패: {out[-120:]}")
            speed.append(c.rate(size, time.monotonic() - t0))
        if sha(src) != sha(dst):
            raise Fail("받은 파일이 다름")
        return "push {:.1f} / pull {:.1f} MB/s".format(*speed)
    finally:
        src.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
        c.phone.sh(f"rm -f {remote}")


def test_mtp(c, size=16 * MB):
    c.switch("mtp")
    name = "usbtest_mtp.bin"
    src, dst = make_file("usbtest_src", size), SHM / "usbtest_dst"
    on_phone = lambda: c.phone.sh(f"ls /sdcard/{name}")[0] == 0
    log = [""]

    def send():
        host.release_desktop(c.phone.serial)
        _, log[0] = host.run(["mtp-sendfile", str(src), name], 60)
        return re.search(r"New file ID:\s*(\d+)", log[0])

    try:
        c.phone.sh(f"rm -f /sdcard/{name}")
        m, _ = c.wait(send, 20)  # 인식 직후에는 저장소가 아직 안 보일 수 있다
        if not m:
            hint = " (폰 화면이 잠겨 있음)" if c.phone.locked() else ""
            raise Fail(f"파일 보내기 실패{hint}: {log[0][-120:]}")
        if not on_phone():
            raise Fail("보낸 파일이 이 폰에 없음 (다른 MTP 장치 연결 확인)")
        t0 = time.monotonic()
        _, out = host.run(["mtp-getfile", m[1], str(dst)], 60)
        sec = time.monotonic() - t0
        if not dst.exists() or sha(src) != sha(dst):
            raise Fail(f"받은 파일이 없거나 다름: {out[-120:]}")
        host.run(["mtp-delfile", "-n", m[1]], 30)
        if on_phone():
            raise Fail("파일 삭제가 안 됨")
        return f"송신/수신/삭제 정상, 수신 {c.rate(size, sec):.1f} MB/s"
    finally:
        src.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
        c.phone.sh(f"rm -f /sdcard/{name}")


def test_ptp(c, size=5 * MB):
    folder, name = "DCIM/usbtest", "usbtest.jpg"
    src, dst = make_file("usbtest_src", size), SHM / "usbtest_dst"
    log = [""]

    def get():
        host.release_desktop(c.phone.serial)
        d = c.device()
        dst.unlink(missing_ok=True)
        _, log[0] = host.run(
            ["gphoto2", "--port", f"usb:{d.busnum:03},{d.devnum:03}", "--filename", str(dst),
             "--force-overwrite", "--get-file", f"/store_00010001/{folder}/{name}"], 60)
        return dst.exists() and dst.stat().st_size == size

    try:
        c.phone.sh(f"mkdir -p /sdcard/{folder}")
        rc, out = adb(c.phone.wifi, "push", str(src), f"/sdcard/{folder}/{name}", timeout=60)
        if rc:
            raise Fail(f"시험 사진을 넣지 못함: {out[-120:]}")
        c.switch("ptp")
        ok, _ = c.wait(get, 20)
        if not ok:
            hint = " (폰 화면이 잠겨 있음)" if c.phone.locked() else ""
            raise Fail(f"사진 받기 실패{hint}: {log[0][-120:]}")
        if sha(src) != sha(dst):
            raise Fail("받은 사진이 다름")
        return "사진 내려받기 정상"
    finally:
        src.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
        c.phone.sh(f"rm -f /sdcard/{folder}/{name}; rmdir /sdcard/{folder}")


def _tether(c, func):
    d = c.switch(func)
    nic, _ = c.wait(lambda: (host.find(c.phone.serial) or d).net(), 5)
    if not nic:
        raise Fail("네트워크 인터페이스가 생기지 않음")

    def address():
        rc, out = host.run(["ip", "-4", "-j", "addr", "show", "dev", nic])
        infos = [a for i in json.loads(out or "[]") for a in i.get("addr_info", [])] if not rc else []
        return next((ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}") for a in infos), None)

    mine, _ = c.wait(address, 25)
    _, out = c.phone.sh("ip -4 -o addr")
    theirs = [ipaddress.ip_address(a) for a in re.findall(r"inet ([\d.]+)", out)]
    if not mine:
        raise Fail(f"{nic}: DHCP 주소를 받지 못함 (폰에서 테더링이 시작됐는지 확인)")
    peer = next((a for a in theirs if a in mine.network), None)
    if not peer:
        raise Fail(f"{nic}: 같은 대역({mine.network})의 폰 주소가 없음")
    rc, out = host.run(["ping", "-I", nic, "-c", "3", "-i", "0.3", "-W", "2", str(peer)], 15)
    if rc:
        raise Fail(f"{nic}: {peer} ping 실패")
    rtt = re.search(r"= [\d.]+/([\d.]+)/", out)
    return f"{nic} ping 평균 {rtt[1] if rtt else '?'}ms"


def test_rndis(c):
    return _tether(c, "rndis")


def test_ncm(c):
    return _tether(c, "ncm")


def test_midi(c):
    c.switch("midi")
    ports, _ = c.wait(lambda: c.device().midi(), 5)
    if not ports:
        raise Fail("ALSA MIDI 포트가 생기지 않음")
    return ", ".join(ports)


def test_aoa(c):
    """Android Open Accessory: 버전을 묻고 accessory 모드로 전환시킨다."""
    d = c.switch("none")
    try:
        version = int.from_bytes(host.control_in(d, 51, 2), "little")
    except OSError as e:
        raise Skip(f"AOA 요청에 응답하지 않음: {e.strerror}")
    if version < 1:
        raise Skip("AOA를 지원하지 않음")
    # URI(4번)를 비워 두면 폰에 안내 팝업이 뜨지 않는다
    for i, s in enumerate(("usb_tests", "usbtest", "USB test", "1", "", "0")):
        host.control_out(d, 52, i, s.encode() + b"\0")
    t0 = time.monotonic()
    host.control_out(d, 53)

    def accessory():
        n = host.find(c.phone.serial)
        return n if n and n.has("accessory") else None

    n, _ = c.wait(accessory, 10)
    if not n:
        raise Fail("accessory 모드로 바뀌지 않음")
    enum = time.monotonic() - t0
    c.switch("none")
    c.enum_s = enum
    return f"AOA v{version}, {n.vidpid}"


# 이름: (화면 표시, 함수). 이 순서로 실행한다.
TESTS = {
    "enum": ("인식", test_enum),
    "reset": ("USB reset", test_reset),
    "charge": ("충전", test_charge),
    "adb": ("USB adb", test_adb),
    "mtp": ("MTP", test_mtp),
    "ptp": ("PTP", test_ptp),
    "rndis": ("RNDIS", test_rndis),
    "ncm": ("NCM", test_ncm),
    "midi": ("MIDI", test_midi),
    "aoa": ("AOA", test_aoa),
}
