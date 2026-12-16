#!/usr/bin/env bash
# 用 Android build-tools 手工构建 APK（不依赖 Gradle）
set -euo pipefail

ROOT="${SOMNIA_ANDROID_TOOLCHAIN:-/d/_apkbuild}"
export JAVA_HOME="$ROOT/jdk/jdk-17.0.20.1+1"
JAVA="$JAVA_HOME/bin/java"
JAVAC="$JAVA_HOME/bin/javac"
BT="$ROOT/sdk/build-tools/android-14"
AJ="$ROOT/sdk/platforms/android-34/android.jar"
APP="$ROOT/app"

UPDATE_CHANNEL="${SOMNIA_UPDATE_CHANNEL:-stable}"
UPDATE_SERVICE_BASE="${SOMNIA_UPDATE_SERVICE_BASE:-https://123.207.16.185}"
SERVER_BASE="${SOMNIA_SERVER_BASE:-https://10.96.175.252:8000}"
CERT_SHA256="${SOMNIA_APK_CERT_SHA256:-}"
case "$UPDATE_CHANNEL" in
  stable|beta) ;;
  *) echo "SOMNIA_UPDATE_CHANNEL must be stable or beta." >&2; exit 1 ;;
esac

cd "$APP"
VERSION_NAME="$(python -c 'import re;print(re.search(r"android:versionName=\"([^\"]+)\"", open("AndroidManifest.xml", encoding="utf-8").read()).group(1))')"
rm -rf build SomniaStation-signed.apk
rm -f SomniaStation-*-signed.apk "SomniaStation-${VERSION_NAME}.apk"
mkdir -p build/compiled build/classes build/dex build/gen build/align build/res
cp -R res/. build/res/

python - "$SERVER_BASE" "$UPDATE_SERVICE_BASE" "$CERT_SHA256" "$UPDATE_CHANNEL" <<'PY'
import sys
import urllib.parse
import xml.sax.saxutils as saxutils

server, update_base, cert, channel = sys.argv[1:5]
for label, value in (("ServerBase", server), ("UpdateServiceBase", update_base)):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise SystemExit(label + " must be a trusted HTTPS origin.")
if cert and (len(cert) != 64 or any(ch not in "0123456789abcdef" for ch in cert.lower())):
    raise SystemExit("SOMNIA_APK_CERT_SHA256 must be 64 hex characters.")
xml = ('<?xml version="1.0" encoding="utf-8"?><resources>'
       '<string name="default_server_base">' + saxutils.escape(server.rstrip("/")) + '</string>'
       '<string name="default_server_cert_sha256">' + saxutils.escape(cert.lower()) + '</string>'
       '<string name="update_service_base">' + saxutils.escape(update_base.rstrip("/")) + '</string>'
       '<string name="update_channel">' + saxutils.escape(channel) + '</string>'
       '</resources>')
with open("build/res/values/strings.xml", "w", encoding="utf-8", newline="\n") as handle:
    handle.write(xml)
print("更新渠道: %s | 更新服务: %s | 门店地址: %s" % (channel, update_base, server))
PY

echo "[1/7] 编译资源 (aapt2 compile)"
"$BT/aapt2.exe" compile --dir build/res -o build/compiled/res.zip

echo "[2/7] 链接资源 + 生成 R.java (aapt2 link)"
"$BT/aapt2.exe" link \
  -o build/base.apk \
  -I "$AJ" \
  --manifest AndroidManifest.xml \
  -R build/compiled/res.zip \
  --java build/gen \
  --min-sdk-version 23 \
  --target-sdk-version 34 \
  --auto-add-overlay

echo "[3/7] 编译 Java (javac)"
find src build/gen -name "*.java" > build/sources.txt
"$JAVAC" -encoding UTF-8 -source 8 -target 8 -bootclasspath "$AJ" -d build/classes @build/sources.txt 2>&1 | grep -v "^注:" || true

echo "[4/7] 转 dex (d8)"
find build/classes -name "*.class" > build/classes.txt
"$JAVA" -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 \
  --lib "$AJ" --min-api 23 --output build/dex @build/classes.txt

echo "[5/7] 打包 dex 进 APK"
python - <<'PY'
import shutil, zipfile
shutil.copy("build/base.apk", "build/unsigned.apk")
with zipfile.ZipFile("build/unsigned.apk", "a", zipfile.ZIP_DEFLATED) as apk:
    apk.write("build/dex/classes.dex", "classes.dex")
print("  已写入 classes.dex")
PY

echo "[6/7] 对齐 (zipalign)"
"$BT/zipalign.exe" -f -p 4 build/unsigned.apk build/align/aligned.apk

echo "[7/7] 签名 (apksigner)"
KEYSTORE="${SOMNIA_ANDROID_KEYSTORE:-$APP/somnia-release.jks}"
KEY_ALIAS="${SOMNIA_ANDROID_KEY_ALIAS:-somnia}"
OUTPUT="${SOMNIA_APK_OUTPUT:-SomniaStation-${VERSION_NAME}.apk}"
if [ ! -f "$KEYSTORE" ]; then
  echo "签名库不存在：$KEYSTORE（部署方保管，须离线备份；不要提交到仓库）" >&2
  exit 1
fi
if [ -z "${SOMNIA_APK_STORE_PASSWORD:-}" ] || [ -z "${SOMNIA_APK_KEY_PASSWORD:-}" ]; then
  echo "请通过环境变量 SOMNIA_APK_STORE_PASSWORD / SOMNIA_APK_KEY_PASSWORD 提供签名口令" >&2
  exit 1
fi
"$JAVA" -jar "$BT/lib/apksigner.jar" sign \
  --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" \
  --ks-pass env:SOMNIA_APK_STORE_PASSWORD --key-pass env:SOMNIA_APK_KEY_PASSWORD \
  --out "$OUTPUT" build/align/aligned.apk

"$JAVA" -jar "$BT/lib/apksigner.jar" verify -v "$OUTPUT" | head -5
echo "产物：$APP/$OUTPUT（$UPDATE_CHANNEL 渠道；发布时资产名必须为 SomniaStation-{versionName}.apk）"
ls -la "$OUTPUT"
