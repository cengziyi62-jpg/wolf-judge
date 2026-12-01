#!/usr/bin/env bash
# 狼人杀法官工具 · APK 构建脚本（不依赖 Gradle，直接用 Android SDK 工具链）
# 用法：bash build_apk.sh
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
SDK="${ANDROID_SDK_ROOT:-/c/Users/ASUS/AndroidSdk}"
BT="$SDK/build-tools/34.0.0"
ANDROID_JAR="$SDK/platforms/android-34/android.jar"
APP="$ROOT/android"
BUILD="$APP/build"
OUT="$ROOT/狼人杀法官工具.apk"
SRC_REL="com/ziyi/wolfjudge"

# Java 系工具（javac / d8 / apksigner）需要 Windows 风格路径
w() { cygpath -w "$1"; }

echo "==> 清理"
rm -rf "$BUILD"
mkdir -p "$BUILD/res" "$BUILD/classes" "$BUILD/dex" "$BUILD/gen"

echo "==> 同步网页资源"
mkdir -p "$APP/assets/icons"
cp "$ROOT/index.html" "$APP/assets/index.html"
cp "$ROOT/manifest.webmanifest" "$APP/assets/manifest.webmanifest" 2>/dev/null || true
cp "$ROOT/sw.js" "$APP/assets/sw.js" 2>/dev/null || true
cp "$ROOT/icons/"*.png "$APP/assets/icons/" 2>/dev/null || true

echo "==> 编译资源"
"$BT/aapt2.exe" compile --dir "$APP/res" -o "$BUILD/res.zip"

echo "==> 链接资源"
"$BT/aapt2.exe" link \
  -o "$BUILD/base.apk" \
  -I "$ANDROID_JAR" \
  --manifest "$APP/AndroidManifest.xml" \
  "$BUILD/res.zip" \
  --java "$BUILD/gen" \
  -A "$APP/assets" \
  --min-sdk-version 21 --target-sdk-version 34 \
  --version-code 1 --version-name 1.0

echo "==> 编译 Java"
javac -source 8 -target 8 -encoding UTF-8 \
  -bootclasspath "$(w "$ANDROID_JAR")" \
  -d "$(w "$BUILD/classes")" \
  "$(w "$APP/src/$SRC_REL/MainActivity.java")"

echo "==> 转换为 dex"
jar cf "$BUILD/classes.jar" -C "$BUILD/classes" .
R8_JAR="$SDK/tools/r8.jar"
if [ -f "$R8_JAR" ]; then
  # build-tools 34 自带的 d8 在遇到内部类时会抛 NPE，改用独立 R8
  java -cp "$(w "$R8_JAR")" com.android.tools.r8.D8 --release --min-api 21 \
    --lib "$(w "$ANDROID_JAR")" \
    --output "$(w "$BUILD/dex")" \
    "$(w "$BUILD/classes.jar")"
else
  "$BT/d8.bat" --release --min-api 21 --lib "$(w "$ANDROID_JAR")" \
    --output "$(w "$BUILD/dex")" \
    "$(w "$BUILD/classes.jar")"
fi

echo "==> 打包 dex"
python - "$(w "$BUILD/base.apk")" "$(w "$BUILD/dex/classes.dex")" "$(w "$BUILD/unsigned.apk")" <<'PY'
import sys, zipfile, shutil, os
src, dex, dst = sys.argv[1], sys.argv[2], sys.argv[3]
shutil.copyfile(src, dst)
with zipfile.ZipFile(dst, 'a', zipfile.ZIP_DEFLATED) as z:
    z.write(dex, 'classes.dex')
print('    classes.dex 已写入 APK')
PY

echo "==> 对齐"
"$BT/zipalign.exe" -f 4 "$(w "$BUILD/unsigned.apk")" "$(w "$BUILD/aligned.apk")"

echo "==> 签名"
KS="$APP/wolfjudge.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$(w "$KS")" -alias wolfjudge \
    -storepass wolfjudge -keypass wolfjudge \
    -keyalg RSA -keysize 2048 -validity 10950 \
    -dname "CN=WolfJudge, OU=Game, O=Ziyi, L=Zhuzhou, ST=Hunan, C=CN"
fi
"$BT/apksigner.bat" sign \
  --ks "$(w "$KS")" --ks-pass pass:wolfjudge --key-pass pass:wolfjudge \
  --min-sdk-version 21 --v4-signing-enabled false --out "$(w "$OUT")" "$(w "$BUILD/aligned.apk")"

echo "==> 校验"
"$BT/apksigner.bat" verify --print-certs "$(w "$OUT")" | head -4
ls -lh "$OUT"
echo "构建完成：$OUT"
