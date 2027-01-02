# RPi 3B 안드로이드 USB 기능 시험기

Raspberry Pi 3B에 안드로이드 폰을 연결해 폰의 USB 기능을 반복 시험하고, 7인치 터치 화면에서 결과를 확인한다. 리눅스 PC에서도 같은 프로그램을 쓸 수 있다.

> **상태 (2027-01-03):** 가짜 폰과 컨테이너로만 확인했다. 실제 폰과 RPi에서는 아직 실행하지 않았다. 자세한 내용은 [PROGRESS.md](PROGRESS.md)에 있다.

## 준비물

- Raspberry Pi 3B, 공식 5V 2.5A 어댑터
- 공식 7인치 Touch Display (800x480, DSI)
- 데이터 통신이 되는 USB-A to C 케이블
- 폰과 RPi가 함께 접속할 Wi-Fi (인터넷은 설치할 때만 필요)

```
폰 ──USB-C to A──> RPi 3B ──DSI──> 7인치 LCD
 └──── Wi-Fi (무선 adb, 제어용) ────┘
```

USB 기능을 바꾸면 USB adb가 끊기므로 제어는 무선 adb로 한다. 3B의 이더넷은 USB와 대역을 나눠 쓰므로 RPi도 Wi-Fi로 연결한다.

## 설치 1: 준비된 이미지 (추천)

`image/make_image.sh`는 공식 RPi OS Lite 이미지에 시험 프로그램과 첫 부팅 설정을 넣는다. 결과 이미지는 git에 올리지 않는다.

```
LOGIN_PASSWORD=<암호> image/make_image.sh <공식 Lite 이미지.img.xz> image/<결과>.img.xz
```

1. Raspberry Pi Imager에서 "사용자 정의 이미지"로 결과 파일을 골라 microSD에 쓴다. **OS 사용자 정의 설정은 "아니요"**를 고른다. 적용하면 이미지에 넣은 설정과 충돌할 수 있다.
2. 카드를 다시 꽂고 `bootfs`의 `wifi.txt`에 Wi-Fi 이름과 암호를 적는다. 랜선으로 설치한다면 나중에 적어도 된다.
3. RPi에 꽂고 켠다. 인터넷에서 패키지를 설치한 뒤 재부팅하고 시험 화면을 띄운다.

Wi-Fi를 바꾸려면 `wifi.txt`를 고치고 다시 부팅한다. 접속은 `ssh <사용자>@usb-tester.local`로 한다.

## 설치 2: 이미 설치된 Raspberry Pi OS

Raspberry Pi OS **Bookworm 이후 버전**이 필요하다. 새로 설치한다면 Lite 64비트를 추천한다. 데스크톱 버전도 쓸 수 있다.

```
git clone <이 저장소>
cd usb_tests/rpi
./setup.sh --kiosk     # 부팅하면 시험 화면을 자동으로 띄운다
sudo reboot
```

PC나 명령줄에서만 쓸 때는 `./setup.sh`만 실행한다. 이 스크립트는 패키지, USB 접근 권한(udev), 테더링용 네트워크 설정을 설치한다.

## 사용

1. 폰에서 Wi-Fi와 USB 디버깅을 켜고, **화면 잠금을 해제**한다.
2. 폰을 RPi에 꽂고, 처음이면 폰 화면에서 USB 디버깅을 허용한다("항상 허용" 선택).
3. 화면에서 항목과 횟수를 고르고 **시작**을 누른다.

명령줄:

```
./usb_test.py --probe                  # 처음 쓰는 폰: 기능별 적용 여부 확인
./usb_test.py                          # 모든 항목 1회
./usb_test.py -n 10 --tests mtp,ptp
./gui.py                               # PC에서 화면 보기
```

- 무선 adb는 USB adb로 `adb tcpip 5555`를 실행해 자동으로 켠다. 이 방법이 안 되면 무선 디버깅에서 `adb pair`, `adb connect`로 미리 연결해 둔다.
- 시험 중에는 폰이 충전 중 화면을 끄지 않게 설정한다. 끝나거나 중단하면 이 설정과 USB 기능을 되돌린다. 프로그램이 강제 종료되면 되돌리지 못한다.
- 시험이 끝나도 무선 adb는 켜져 있다. `adb usb`를 실행하거나 폰을 재부팅하면 꺼진다.

## 시험 항목

| 이름 | PASS 기준 |
|---|---|
| `enum` | MTP로 바꿨다가 되돌릴 때 다시 인식되고 480Mbps 이상으로 연결 |
| `reset` | USB reset 뒤 정상 응답 |
| `charge` | 데이터 기능이 없을 때 USB 충전으로 표시 |
| `adb` | USB adb로 64MB를 보내고 받은 파일이 같음 |
| `mtp` | 16MB 파일 송신, 수신, 삭제 |
| `ptp` | DCIM에 넣은 시험 사진을 내려받아 같음 |
| `rndis`, `ncm` | 테더링 인터페이스 생성, DHCP 주소 획득, 폰까지 ping |
| `midi` | MIDI 포트 생성 (데이터 송수신은 시험하지 않음) |
| `aoa` | Android Open Accessory 모드로 전환 |

- **SKIP**은 폰이 그 기능을 적용하지 않았다는 뜻이다. 같은 실행에서 한 번이라도 성공한 기능이 나중에 적용되지 않으면 FAIL이다.
- 속도는 기록만 하고 합격 기준으로 쓰지 않는다.
- 4번 연속 실패하면 중단한다.

## 결과

- `results/`: 회차별 CSV. `enum_s`는 다시 인식될 때까지, `total_s`는 항목 전체에 걸린 시간이다.
- `undervolt`: `now`는 지금 저전압, `past`는 부팅 후 저전압이 있었다는 뜻이다. 둘 중 하나가 나오면 어댑터를 바꾸거나 유전원 USB 허브를 쓴다.
- `logs/`: 실패했을 때의 커널 로그와 logcat. 기기 정보가 들어 있을 수 있어 git에서 제외했다.

## 3B로 시험할 수 없는 것

- **폰이 host인 기능(OTG).** 3B의 USB 포트는 host로만 동작한다.
- **역할 전환, USB PD, 고속충전, USB 3.x, DP 출력.** USB-A 2.0 포트라서 할 수 없다. 역할 전환은 [roleswap_test](../roleswap_test/README.md)로 시험한다.
- **실제 케이블 탈착.** 기능 전환과 USB reset으로 재인식만 시험한다.

## 문제 해결

- **MTP/PTP만 실패:** 폰 화면 잠금을 확인한다. MTP 장치를 여러 대 꽂았으면 한 대만 남긴다.
- **삼성 폰에서 Smart Switch가 뜸:** [사용 중지 방법](../roleswap_test/README.md#삼성-폰의-smart-switch-팝업)을 참고한다.
- **시험 화면이 안 뜸(Lite):** `journalctl -u usb-test -b`로 로그를 본다.
