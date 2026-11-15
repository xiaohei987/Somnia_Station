#!/usr/bin/env bash
# 用 Android build-tools 手工构建 APK（不依赖 Gradle）
set -euo pipefail

ROOT="${SOMNIA_ANDROID_TOOLCHAIN:-/d/_apkbuild}"
export JAVA_HOME="$ROOT/jdk/jdk-17.0.20.1+1"
JAVA="$JAVA_HOME/bin/java"
JAVAC="$JAVA_HOME/bin/javac"
KEYTOOL="$JAVA_HOME/bin/keytool"
BT="$ROOT/sdk/build-tools/android-14"
AJ="$ROOT/sdk/platforms/android-34/android.jar"
APP="$ROOT/app"

cd "$APP"
rm -rf build SomniaStation-signed.apk
mkdir -p build/compiled build/classes build/dex build/gen build/align

echo "[1/7] 编译资源 (aapt2 compile)"
"$BT/aapt2.exe" compile --dir res -o build/compiled/res.zip

echo "[2/7] 链接资源 + 生成 R.java (aapt2 link)"
"$BT/aapt2.exe" link \
  -o build/base.apk \
  -I "$AJ" \
  --manifest AndroidManifest.xml \
  -R build/compiled/res.zip \
  --java build/gen \
  --min-sdk-version 23 \
  --target-sdk-version 34 \
  --version-code 3 \
  --version-name 1.1.0 \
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
if [ ! -f somnia-release.jks ]; then
  "$KEYTOOL" -genkeypair -v -keystore somnia-release.jks \
    -storepass somnia123456 -keypass somnia123456 \
    -alias somnia -keyalg RSA -keysize 2048 -validity 10950 \
    -dname "CN=Somnia Station, OU=Store, O=Somnia, L=Beijing, ST=Beijing, C=CN" >/dev/null 2>&1
  echo "  已生成签名密钥 somnia-release.jks"
fi
"$JAVA" -jar "$BT/lib/apksigner.jar" sign \
  --ks somnia-release.jks --ks-pass pass:somnia123456 --key-pass pass:somnia123456 \
  --out SomniaStation-signed.apk build/align/aligned.apk

"$JAVA" -jar "$BT/lib/apksigner.jar" verify -v SomniaStation-signed.apk | head -5
echo "产物：$APP/SomniaStation-signed.apk"
ls -la SomniaStation-signed.apk
