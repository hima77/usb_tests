#!/usr/bin/env bash
# RPi OS(Bookworm 이후) 또는 데비안/우분투 PC에 시험 환경을 설치한다.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

case ${1:-} in
  "") KIOSK=0 ;;
  --kiosk) KIOSK=1 ;;
  *) echo "사용법: ./setup.sh [--kiosk]   --kiosk: 부팅하면 시험 화면을 자동으로 띄운다"; exit 2 ;;
esac
[[ $EUID -ne 0 ]] || { echo "sudo 없이 실행하세요. 필요할 때 암호를 묻습니다."; exit 2; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || { echo "Python 3.11 이상이 필요합니다 (RPi OS Bookworm 이후)."; exit 1; }

PKGS=(mtp-tools gphoto2 python3-tk fonts-nanum iputils-ping network-manager)
command -v adb >/dev/null || PKGS+=(adb)
DESKTOP=0
[[ $(systemctl get-default) != graphical.target ]] || DESKTOP=1
((!KIOSK || DESKTOP)) || PKGS+=(xserver-xorg xserver-xorg-legacy xinit)
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "${PKGS[@]}"

# 일반 사용자가 폰의 USB 장치를 열 수 있게 한다 (Google, 삼성)
sudo tee /etc/udev/rules.d/51-usb-tests.rules >/dev/null <<'R'
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="18d1", MODE="0660", GROUP="plugdev", TAG+="uaccess"
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="04e8", MODE="0660", GROUP="plugdev", TAG+="uaccess"
R
sudo udevadm control --reload
sudo usermod -aG plugdev,adm "$USER"

# 테더링이 기본 경로를 가져가 Wi-Fi 제어 연결이 끊기는 것을 막는다.
# 같은 드라이버를 쓰는 USB 랜카드에도 적용된다.
sudo tee /etc/NetworkManager/system-connections/usb-tests-tether.nmconnection >/dev/null <<'N'
[connection]
id=usb-tests-tether
type=ethernet
autoconnect-priority=100
multi-connect=3

[match]
driver=rndis_host;cdc_ncm;

[ipv4]
method=auto
never-default=true

[ipv6]
method=disabled
N
sudo chmod 600 /etc/NetworkManager/system-connections/usb-tests-tether.nmconnection
sudo nmcli connection reload

if ((KIOSK && DESKTOP)); then
  mkdir -p ~/.config/autostart
  cat > ~/.config/autostart/usb-test.desktop <<D
[Desktop Entry]
Type=Application
Name=USB Test
Exec=/usr/bin/python3 "$PWD/gui.py" --fullscreen
D
elif ((KIOSK)); then
  # 로그인 화면 없이 서비스에서 X를 띄울 수 있게 한다
  printf 'allowed_users=anybody\nneeds_root_rights=yes\n' | sudo tee /etc/X11/Xwrapper.config >/dev/null
  sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$PWD|g" usb-test.service \
    | sudo tee /etc/systemd/system/usb-test.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable usb-test.service
fi
echo "설치 완료. 그룹과 자동 실행 설정을 적용하려면 재부팅하세요."
