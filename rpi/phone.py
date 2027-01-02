"""adb로 폰을 찾고 USB 기능을 바꾼다. 제어는 무선 adb로 한다."""
import re
import time
from dataclasses import dataclass

from host import run

FUNCTIONS = ("mtp", "ptp", "rndis", "ncm", "midi", "accessory")


class PhoneError(Exception):
    pass


def adb(serial, *args, timeout=15):
    return run(["adb", "-s", serial, *args], timeout)


def is_network(adb_serial):
    return ":" in adb_serial or "._adb-tls" in adb_serial


@dataclass
class Phone:
    serial: str        # ro.serialno, USB 시리얼과 같다
    model: str
    usb: str = ""      # USB adb 이름
    wifi: str = ""     # 무선 adb 이름

    def connect(self):
        """무선 adb를 준비한다. 없으면 USB adb로 켠다."""
        if self.wifi and self._alive():
            return
        if self.wifi and self._reconnect(5):
            return
        if not self.usb:
            raise PhoneError("adb 연결이 없습니다. USB 디버깅 허용을 확인하세요")
        rc, out = adb(self.usb, "shell", "ip -4 -o addr show wlan0")
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
        if rc or not m:
            raise PhoneError("폰의 Wi-Fi 주소를 읽을 수 없습니다. Wi-Fi 연결을 확인하세요")
        self.wifi = f"{m[1]}:5555"
        rc, out = adb(self.usb, "tcpip", "5555")
        if rc:
            raise PhoneError(f"무선 adb를 켜지 못했습니다: {out}")
        if not self._reconnect(20):
            raise PhoneError(f"무선 adb({self.wifi})에 연결할 수 없습니다. "
                             "폰과 같은 Wi-Fi인지 확인하세요")

    def _alive(self):
        # 주소가 다른 폰으로 넘어갔을 수 있어 시리얼까지 확인한다
        return adb(self.wifi, "shell", "getprop ro.serialno", timeout=5) == (0, self.serial)

    def _reconnect(self, timeout):
        end = time.monotonic() + timeout
        while True:
            if ":" in self.wifi:
                run(["adb", "disconnect", self.wifi])
                run(["adb", "connect", self.wifi], 10)
            if self._alive():
                return True
            if time.monotonic() > end:
                return False
            time.sleep(0.5)

    def sh(self, cmd, timeout=15):
        """무선 adb로 실행. 연결이 끊겼으면 다시 연결해 한 번 더 시도한다."""
        rc, out = adb(self.wifi, "shell", cmd, timeout=timeout)
        if rc and not self._alive():
            if not self._reconnect(15):
                raise PhoneError("무선 adb 연결이 끊겼습니다")
            rc, out = adb(self.wifi, "shell", cmd, timeout=timeout)
        return rc, out

    def set_function(self, func):
        return self.sh("svc usb setFunctions" + ("" if func == "none" else " " + func))

    def functions(self):
        """폰이 보고하는 현재 기능. 읽지 못하면 None."""
        rc, out = self.sh("svc usb getFunctions")
        if rc:
            return None
        return {f for f in re.findall(r"\w+", out.lower()) if f in FUNCTIONS}

    def locked(self):
        _, out = self.sh("dumpsys trust")
        m = re.search(r"\(current\).*?deviceLocked=(\d)", out)
        return bool(m and m[1] == "1")

    def stay_on(self, value=None):
        """충전 중 화면 켜짐 설정. 값을 주면 바꾸고, 없으면 현재 값을 돌려준다."""
        key = "global stay_on_while_plugged_in"
        if value is None:
            _, out = self.sh(f"settings get {key}")
            return out if out.isdigit() else "0"
        return self.sh(f"settings put {key} {value}")[0] == 0


def discover():
    """(폰 목록, 안내 메시지 목록)"""
    rc, out = run(["adb", "devices"])
    if rc:
        return [], [out]
    phones, notes = {}, []
    for line in out.splitlines():
        name, _, state = line.partition("\t")
        if not state:
            continue
        if state == "unauthorized":
            notes.append("폰 화면에서 USB 디버깅을 허용하세요")
        elif state.startswith("no permissions"):
            notes.append("USB 접근 권한이 없습니다. setup.sh를 실행하세요")
        if state != "device":
            continue
        rc, props = adb(name, "shell", "getprop ro.serialno; getprop ro.product.model", timeout=5)
        props = props.splitlines()
        if rc or len(props) < 2:
            continue
        p = phones.setdefault(props[0], Phone(props[0], props[1]))
        if is_network(name):
            p.wifi = name
        else:
            p.usb = name
    return list(phones.values()), notes
