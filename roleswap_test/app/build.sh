#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'U'
사용법: ./build.sh [서명 옵션]

  (옵션 없음)                       AOSP 플랫폼 테스트 키로 서명 -> build/roleswap-aosp.apk
  --key X.pk8 --cert X.x509.pem     지정한 키로 서명             -> build/roleswap-<키 이름>.apk
  --ks X.jks [--alias 이름]         지정한 키스토어로 서명       -> build/roleswap-<키스토어 이름>.apk
  --name 이름                       출력 파일 이름의 <키 이름> 부분을 바꾼다

환경 변수
  AOSP_KEYS     platform.pk8, platform.x509.pem이 있는 폴더
  KS_PASS       키스토어 암호 (없으면 실행 중에 물어본다)
  ANDROID_HOME, BUILD_TOOLS, PLATFORM

제어 모드(MANAGE_USB)는 폰 이미지의 플랫폼 키와 같은 키로 서명해야 동작한다.
U
}
die() { echo "오류: $*" >&2; exit 2; }

AOSP_KEYS=${AOSP_KEYS:-$HOME/ssd_work/android_works/android_12.1.0_r6/build/make/target/product/security}
KEY= CERT= KS= ALIAS= NAME=
while (($#)); do
  case $1 in
    -h|--help) usage; exit 0 ;;
    --key|--cert|--ks|--alias|--name)
      [[ -n ${2:-} ]] || die "$1 값이 없습니다"
      v=$2
      case $1 in
        --key) KEY=$(realpath -m -- "$v") ;;
        --cert) CERT=$(realpath -m -- "$v") ;;
        --ks) KS=$(realpath -m -- "$v") ;;
        --alias) ALIAS=$v ;;
        --name) NAME=$v ;;
      esac
      shift 2 ;;
    *) usage >&2; die "알 수 없는 옵션: $1" ;;
  esac
done

[[ -z $KS || -z $KEY$CERT ]] || die "--ks와 --key/--cert는 함께 쓸 수 없습니다"
[[ -z $ALIAS || -n $KS ]] || die "--alias는 --ks와 함께 써야 합니다"
if [[ -n $KS ]]; then
  [[ -f $KS ]] || die "파일이 없습니다: $KS"
  SIGN=(--ks "$KS")
  [[ -z $ALIAS ]] || SIGN+=(--ks-key-alias "$ALIAS")
  [[ -z ${KS_PASS:-} ]] || SIGN+=(--ks-pass env:KS_PASS)
  NAME=${NAME:-$(basename "${KS%.*}")}
else
  if [[ -z $KEY$CERT ]]; then
    KEY=$AOSP_KEYS/platform.pk8 CERT=$AOSP_KEYS/platform.x509.pem NAME=${NAME:-aosp}
  fi
  [[ -n $KEY && -n $CERT ]] || die "--key와 --cert를 함께 지정하세요"
  for f in "$KEY" "$CERT"; do [[ -f $f ]] || die "파일이 없습니다: $f"; done
  SIGN=(--key "$KEY" --cert "$CERT")
  NAME=${NAME:-$(basename "${KEY%.*}")}
fi
[[ $NAME != */* ]] || die "--name에 /를 쓸 수 없습니다"

cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-$HOME/Android/Sdk}
BT=$SDK/build-tools/${BUILD_TOOLS:-35.0.1}
JAR=$SDK/platforms/android-${PLATFORM:-35}/android.jar
OUT=build/roleswap-$NAME.apk

rm -rf build/classes build/dex && mkdir -p build/classes build/dex
"$BT/aapt2" link -o build/base.apk -I "$JAR" --manifest AndroidManifest.xml
javac -Xlint:all,-options -encoding UTF-8 --release 11 -cp "$JAR" -d build/classes $(find src -name '*.java')
"$BT/d8" --min-api 29 --lib "$JAR" --output build/dex $(find build/classes -name '*.class')
(cd build/dex && zip -q -j ../base.apk classes.dex)
"$BT/zipalign" -f 4 build/base.apk build/aligned.apk
# v4 서명(.idsig)은 만들지 않는다. 있으면 adb가 증분 설치를 시도하다 오류를 출력한다.
"$BT/apksigner" sign "${SIGN[@]}" --v4-signing-enabled false --out "$OUT" build/aligned.apk
rm -f "$OUT.idsig"
"$BT/apksigner" verify --print-certs "$OUT" | grep -E 'DN|SHA-256'
echo "$PWD/$OUT"
