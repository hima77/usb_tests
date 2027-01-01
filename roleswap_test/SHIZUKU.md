# Shizuku란?

Shizuku는 **일반 앱이 adb shell 권한으로 시스템 기능을 호출할 수 있게 중계해 주는 오픈소스 안드로이드 앱**이다. 루팅은 필요 없다.

- 다운로드: https://shizuku.rikka.app/download/
- 소스: https://github.com/RikkaApps/Shizuku

## 왜 필요한가

USB role을 조회하거나 바꾸려면 `MANAGE_USB` 권한이 필요한데, 일반 APK는 이 권한을 받을 수 없다. 반면 `adb shell`은 이 권한을 갖고 있다. Shizuku가 그 사이를 이어 준다.

```
우리 앱 → Shizuku (adb shell 권한으로 실행 중) → 시스템 USB 서비스 → role swap
```

## 사용 방법

1. 폰에 Shizuku를 설치한다.
2. 무선 디버깅으로 Shizuku를 시작한다(Android 11 이상). 폰에서 바로 할 수 있고, PC의 adb로도 된다.
3. 우리 앱을 처음 실행하면 뜨는 Shizuku 권한 요청을 허용한다.

두 폰 모두에 설치해야 한다.

## 알아둘 점

- 폰을 **재부팅하면 다시 시작**해야 한다(루팅하지 않은 폰 기준).
- 허용한 앱은 adb shell 수준의 강한 권한을 쓰게 되므로, 테스트가 끝나면 Shizuku를 중지하거나 삭제하는 것이 좋다.
- 회사 단말이라면 외부 앱 설치와 무선 디버깅이 허용되는지 먼저 확인한다.
- role swap 중에 Shizuku가 종료될 가능성이 있다. 실제 단말에서 아직 확인하지 않았다.

## Shizuku를 쓰지 않는 방법

| 방법 | 대상 | 단점 |
|---|---|---|
| PC에서 adb로 도우미 프로세스를 띄우고 앱이 접속 | 두 폰 모두 | 재부팅할 때마다 PC에서 명령을 실행해야 하고, 구현할 코드가 늘어남 |
| root로 시스템 앱처럼 설치 | userdebug 폰만 | user 폰에서는 플랫폼 키로 서명하지 않는 한 불가능 |

외부 앱 설치에 문제가 없다면 Shizuku를 추천한다.
