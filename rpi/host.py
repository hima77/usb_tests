"""RPi(또는 리눅스 PC) 쪽에서 보는 USB 상태."""
import ctypes
import fcntl
import os
import shutil
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

SYS = Path("/sys/bus/usb/devices")

# linux/usbdevice_fs.h
_CTRL = "BBHHHIP"  # usbdevfs_ctrltransfer
USBDEVFS_CONTROL = (3 << 30) | (struct.calcsize(_CTRL) << 16) | (ord("U") << 8)
USBDEVFS_RESET = (ord("U") << 8) | 20


def run(cmd, timeout=10):
    """(종료 코드, stdout+stderr). 시간 초과는 124, 명령이 없으면 127."""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        return r.returncode, r.stdout.decode(errors="replace").strip()
    except subprocess.TimeoutExpired:
        return 124, f"{timeout}초 안에 끝나지 않음: {cmd[0]}"
    except FileNotFoundError:
        return 127, f"명령이 없음: {cmd[0]}"


def _read(p):
    try:
        return p.read_text(errors="replace").strip()
    except OSError:  # 읽는 사이에 장치가 사라질 수 있다
        return ""


@dataclass(frozen=True)
class Interface:
    path: Path
    cls: str     # 클래스+서브클래스+프로토콜, 예: "ff4201"
    name: str
    driver: str


@dataclass(frozen=True)
class Device:
    path: Path
    busnum: int
    devnum: int
    vidpid: str
    speed: float  # Mbps
    interfaces: tuple

    @property
    def node(self):
        return f"/dev/bus/usb/{self.busnum:03}/{self.devnum:03}"

    def has(self, func):
        """이 USB 기능의 인터페이스가 보이는지. none은 데이터 기능이 없다는 뜻(adb는 무시)."""
        ifs = self.interfaces
        if func == "none":
            return bool(ifs) and not any(
                self.has(f) for f in ("mtp", "ptp", "rndis", "ncm", "midi", "accessory"))
        if func == "adb":
            return any(i.cls == "ff4201" for i in ifs)
        if func == "mtp":  # MTP는 인터페이스 이름으로 PTP와 구분한다
            return any("MTP" in i.name for i in ifs)
        if func == "ptp":
            return any(i.cls == "060101" and "MTP" not in i.name for i in ifs)
        if func == "midi":
            return any(i.cls.startswith("0103") for i in ifs)
        if func == "accessory":
            return self.vidpid in ("18d1:2d00", "18d1:2d01")
        return any(i.driver == {"rndis": "rndis_host", "ncm": "cdc_ncm"}[func] for i in ifs)

    def net(self):
        """테더링으로 생긴 네트워크 인터페이스 이름."""
        return next((n.name for i in self.interfaces for n in i.path.glob("net/*")), None)

    def midi(self):
        return [m.name for i in self.interfaces for m in i.path.glob("sound/card*/midiC*")]

    def summary(self):
        return " ".join(f"{i.cls}({i.name or '-'}/{i.driver or '-'})" for i in self.interfaces)


def find(serial):
    """USB 시리얼이 같은 장치. 없으면 None."""
    for p in SYS.glob("*"):
        if _read(p / "serial") != serial:
            continue
        ifs = []
        for i in sorted(p.glob(p.name + ":*")):
            drv = i / "driver"
            ifs.append(Interface(
                i, "".join(_read(i / f"bInterface{k}") for k in ("Class", "SubClass", "Protocol")),
                _read(i / "interface"), os.path.basename(os.path.realpath(drv)) if drv.exists() else ""))
        try:
            return Device(p, int(_read(p / "busnum")), int(_read(p / "devnum")),
                          _read(p / "idVendor") + ":" + _read(p / "idProduct"),
                          float(_read(p / "speed")), tuple(ifs))
        except ValueError:
            return None
    return None


def control_in(dev, request, length):
    buf = ctypes.create_string_buffer(length)
    n = _control(dev, 0xC0, request, 0, buf, length)
    return buf.raw[:n]


def control_out(dev, request, index=0, data=b""):
    buf = ctypes.create_string_buffer(data, max(len(data), 1))
    _control(dev, 0x40, request, index, buf, len(data))


def _control(dev, rtype, request, index, buf, length):
    arg = bytearray(struct.pack(_CTRL, rtype, request, 0, index, length, 1000,
                                ctypes.addressof(buf)))
    fd = os.open(dev.node, os.O_RDWR)
    try:
        return fcntl.ioctl(fd, USBDEVFS_CONTROL, arg)  # 전송된 바이트 수
    finally:
        os.close(fd)


def reset(dev):
    fd = os.open(dev.node, os.O_RDWR)
    try:
        fcntl.ioctl(fd, USBDEVFS_RESET, 0)
    finally:
        os.close(fd)


def release_desktop(serial):
    """데스크톱 파일 관리자가 이 폰의 MTP/PTP를 잡고 있으면 놓게 한다. RPi OS Lite에는 해당 없음."""
    if not shutil.which("gio"):
        return
    _, out = run(["gio", "mount", "-l"])
    for line in out.splitlines():
        uri = line.split(" -> ")[-1].strip()
        if uri.startswith(("mtp://", "gphoto2://")) and serial in uri:
            run(["gio", "mount", "-u", uri])


def undervolt():
    """RPi 전원: now=지금 저전압, past=부팅 후 저전압 있었음, no=정상, 빈 값=RPi가 아님."""
    rc, out = run(["vcgencmd", "get_throttled"])
    if rc or "=" not in out:
        return ""
    v = int(out.split("=")[1], 16)
    return "now" if v & 1 else "past" if v & (1 << 16) else "no"
