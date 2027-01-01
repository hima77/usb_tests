# USB 역할 전환(role swap) 시험

C-to-C 케이블로 연결한 두 안드로이드 폰의 USB 데이터 역할(host/device)과 전원 역할(source/sink)을 바꾸고, 성공률과 시간을 측정한다.

시험 방법은 두 가지다.

| 방법 | PC·무선 adb | 쓰임새 |
|---|---|---|
| [APK](#apk로-시험) | 설치할 때만 필요 | 폰만으로 시험, 화면에서 진행 상태 확인 |
| [Python 스크립트](#pc에서-시험) | 계속 필요 | 양쪽 폰의 역할을 직접 확인, 로그 추출 |

## 시험 환경 (2027-01-01)

| 폰 | 빌드 | 역할 |
|---|---|---|
| A: Pixel 3a | AOSP 12 userdebug (test-keys) | 시작 상태 source/host |
| B: 갤럭시 Z 폴드5 (SM-F946N) | Android 17 user | 시작 상태 sink/device |

- PC는 USB-to-LAN으로 공유기(랜허브)에, 두 폰은 같은 공유기의 Wi-Fi에 연결했다. 공유기는 일부러 인터넷에 연결하지 않은 내부망이다.
- PC의 인터넷은 별도 Wi-Fi를 쓴다. 두 망의 대역이 달라 충돌하지 않는다.
- 폰의 USB-C 포트는 상대 폰과 연결하는 데 쓰므로 adb는 무선으로 연결한다.

## 결과

`roleswap_test.py -n 10`, 두 폰이 번갈아 요청. 1회는 전환 + 복귀다. ([원본 CSV](results/20270101_215401.csv))

| 구분 | 성공 | 역할 변경 시간 중앙값 (범위) | USB 데이터 연결 |
|---|---|---|---|
| 데이터 전환 | 10/10 | 0.21초 (0.14~0.42) | 0.70초 만에 재인식 |
| 데이터 복귀 | 10/10 | 0.35초 (0.25~0.70) | 0.95초 만에 재인식 |
| 전원 전환 | 10/10 | 0.65초 (0.55~0.97) | 끊김 없음 |
| 전원 복귀 | 10/10 | 1.00초 (0.73~1.30) | 끊김 없음 |

- 시간에는 무선 adb 지연이 포함되어 실제 전환은 이보다 빠르다.
- 데이터와 전원 역할을 따로 바꿀 수 있고, 어느 폰에서 요청해도 상대가 맞춰서 바뀐다.
- 데이터 역할을 바꾸면 USB가 끊겼다 다시 인식된다. 전원 역할만 바꾸면 데이터 연결은 유지된다.
- user 빌드인 폴드5도 adb shell에 `MANAGE_USB` 권한이 있어 루팅이나 Shizuku 없이 전환을 요청할 수 있다.
- APK 방식은 Pixel 3a에서 정상 동작을 확인했다. 측정값은 따로 기록하지 않았다.

아직 시험하지 않은 것: 데이터와 전원 동시 전환, 파일 전송 중 전환, 10회를 넘는 반복, Shizuku를 통한 전환.

## APK로 시험

소스는 [`app/`](app)에 있다. 같은 APK가 권한에 따라 두 모드로 동작한다.

| 모드 | 조건 | 기능 |
|---|---|---|
| 제어 | `MANAGE_USB` 권한 있음 | 전환 실행, 진행 상태와 결과 표시 |
| 관찰 | 권한 없음 | 자기 역할(추정)과 변화 기록 표시 |

`MANAGE_USB`는 `signature|privileged` 권한이라, **폰 이미지의 플랫폼 키와 같은 키로 서명해야** 일반 설치로 부여된다. AOSP test-keys 이미지는 AOSP 소스에 들어 있는 공개 테스트 키로 서명하면 된다. 전환 요청은 한쪽에서만 하면 되므로 상대 폰에는 앱이 없어도 된다.

### 빌드와 설치

```
cd app
./build.sh                                      # AOSP 플랫폼 키 (기본)
./build.sh --key X.pk8 --cert X.x509.pem        # 지정한 키 파일
./build.sh --ks my.jks --alias 이름             # 지정한 키스토어
adb install -r build/roleswap-aosp.apk
```

- AOSP 키 폴더가 기본 위치와 다르면 `AOSP_KEYS=폴더 ./build.sh`로 지정한다. 나머지 옵션은 `./build.sh --help`에 있다.
- 키가 다른 APK는 덮어 설치할 수 없다. 먼저 앱을 지워야 하며, 폰에 저장된 결과 CSV도 함께 삭제된다.

### 사용

1. 두 폰을 C-to-C 케이블로 연결하고 userdebug 폰에서 **USB Role Swap**을 연다. "제어 모드"인지 확인한다.
2. 데이터/전원과 횟수를 고르고 **시험 시작**을 누른다.
3. 끝나거나 중단하면 시작할 때의 역할로 되돌린다. 앱이 강제 종료되면 되돌리지 못한다.

결과 CSV는 폰의 `/sdcard/Android/data/com.usbtests.roleswap/files/`에 저장되고, 진행 기록은 logcat에 `RoleSwapApp` 태그로 남는다.

## PC에서 시험

### 무선 adb 연결

- **A폰:** USB로 PC에 연결해 `adb tcpip 5555`를 실행하고 `adb connect <IP>:5555`로 연결한다. 재부팅하면 다시 해야 할 수 있다.
- **B폰:** 개발자 옵션의 무선 디버깅에서 `adb pair <IP>:<페어링 포트>` 후 `adb connect <IP>:<연결 포트>`로 연결한다. 연결 포트는 무선 디버깅을 껐다 켜면 바뀐다.

### 반복 시험

```
./roleswap_test.py -n 10
./roleswap_test.py -n 50 --mode data --b <IP>:<포트>
```

내부적으로 `dumpsys usb set-port-roles port0 <source|sink> <host|device>`를 쓴다. 결과는 `results/`에 저장되고, 끝나면 A폰을 source/host로 되돌린다. A폰은 `su 0`이 되는 userdebug 빌드여야 한다.

### 로그 추출

```
./extract_logs.py            # 가장 최근 시험 구간
./extract_logs.py --last 5   # 최근 5분
```

`logs/`에 A폰 원본, B폰 원본, B폰 시각을 A폰에 맞춘 사본(`*_aligned.log`)이 생긴다. 시퀀스 다이어그램 분석기에는 **A폰 원본과 `_aligned` 사본**을 넣는다.

- 폰의 시계가 서로 다르다. 이번 시험에서는 A폰이 B폰보다 약 1.97초 빨랐다. 보정 오차가 약 0.05초이므로 그보다 가까운 두 폰 사이의 순서는 단정할 수 없다.
- 로그 버퍼가 덮어써지기 전에 시험 직후 추출한다.
- 로그에는 기기 정보와 앱 사용 기록이 들어 있을 수 있어 git에서 제외했다.

## 삼성 폰의 Smart Switch 팝업

삼성 폰이 host가 되어 상대를 인식하면 Smart Switch가 자동으로 실행된다. 시험하는 동안 두 앱을 사용 중지했다(삭제 아님).

```
adb -s <B폰> shell pm disable-user --user 0 com.sec.android.easyMover
adb -s <B폰> shell pm disable-user --user 0 com.sec.android.easyMover.Agent
```

시험이 끝나면 되돌린다.

```
adb -s <B폰> shell pm enable com.sec.android.easyMover
adb -s <B폰> shell pm enable com.sec.android.easyMover.Agent
```

## Shizuku

일반 앱이 adb shell 권한을 빌려 쓰는 방법은 [SHIZUKU.md](SHIZUKU.md)에 정리했다. 한쪽 폰에 플랫폼 키로 서명한 APK를 설치할 수 있으면 필요 없다. 두 폰이 모두 user 빌드일 때 검토한다.
