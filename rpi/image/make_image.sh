#!/usr/bin/env bash
# 공식 RPi OS Lite 이미지에 시험 프로그램과 첫 부팅 설정을 넣는다. root 권한은 필요 없다.
# 사용법: LOGIN_PASSWORD=암호 ./make_image.sh <공식 이미지.img.xz> <결과.img.xz>
set -euo pipefail
[[ $# == 2 && -n ${LOGIN_PASSWORD:-} ]] || { sed -n 2,3p "$0"; exit 2; }
SRC=$(realpath "$1") OUT=$(realpath -m "$2")
HERE=$(dirname "$(realpath "$0")") OWNER=${OWNER:-$USER}
MCOPY=${MCOPY:-mcopy}
command -v "$MCOPY" >/dev/null || { echo "mtools가 필요합니다"; exit 1; }
W=$(mktemp -d -p "$(dirname "$OUT")"); trap 'rm -rf "$W"' EXIT

tar -czf "$W/usb-tests.tar.gz" -C "$HERE/../.." --owner=0 --group=0 \
  --exclude=rpi/image --exclude=rpi/logs --exclude='rpi/results/*.csv' --exclude=__pycache__ \
  --transform='s,^,usb_tests/,' README.md rpi
HASH=$(openssl passwd -6 -stdin <<<"$LOGIN_PASSWORD")
indent() { sed 's/^/      /'; }
{
  cat <<U
#cloud-config
hostname: usb-tester
timezone: Asia/Seoul
ssh_pwauth: true
users:
  - name: $OWNER
    groups: [adm, dialout, cdrom, audio, users, sudo, video, games, plugdev, input, gpio, spi, i2c, netdev, render]
    shell: /bin/bash
    lock_passwd: false
    passwd: "$HASH"
    sudo: ["ALL=(ALL) NOPASSWD:ALL"]
write_files:
  - path: /usr/local/sbin/usb-tests-boot
    permissions: "0755"
    content: |
U
  sed "s|@USER@|$OWNER|g" "$HERE/usb-tests-boot" | indent
  cat <<'U'
  - path: /etc/systemd/system/usb-tests-boot.service
    permissions: "0644"
    content: |
      [Unit]
      Description=USB tester: Wi-Fi settings and first-boot install
      Wants=NetworkManager.service
      After=NetworkManager.service

      [Service]
      Type=exec
      ExecStart=/usr/local/sbin/usb-tests-boot
      StandardOutput=journal+console
      StandardError=journal+console

      [Install]
      WantedBy=multi-user.target
runcmd:
  - [systemctl, daemon-reload]
  - [systemctl, enable, --now, --no-block, usb-tests-boot.service]
U
} > "$W/user-data"
: > "$W/ssh"  # 이 파일이 있으면 SSH가 켜진다
sed 's/$/\r/' "$HERE/wifi.txt" > "$W/wifi.txt"  # Windows 메모장에서도 편하게 연다

xz -dc "$SRC" > "$W/os.img"
START=$(sfdisk -d "$W/os.img" | sed -n 's/.*start= *\([0-9]*\),.*type=c.*/\1/p' | head -1)
MTOOLS_SKIP_CHECK=1 "$MCOPY" -o -i "$W/os.img@@$((START * 512))" \
  "$W/user-data" "$W/ssh" "$W/wifi.txt" "$W/usb-tests.tar.gz" ::
xz -T0 -2 -c "$W/os.img" > "$W/out.xz"
mv "$W/out.xz" "$OUT"
(cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" | tee "$(basename "$OUT").sha256")
