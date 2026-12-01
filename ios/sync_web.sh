#!/usr/bin/env bash
# 把根目录的网页同步进 iOS 工程的 web/ 目录（Xcode 里是一个 folder reference，整目录进包）
# 用法：bash ios/sync_web.sh
set -e

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DST="$ROOT/ios/WolfJudge/web"

rm -rf "$DST"
mkdir -p "$DST/icons"

cp "$ROOT/index.html" "$DST/index.html"
cp "$ROOT/manifest.webmanifest" "$DST/manifest.webmanifest"
cp "$ROOT/sw.js" "$DST/sw.js"
cp "$ROOT/icons/"*.png "$DST/icons/"

echo "已同步到 $DST："
find "$DST" -type f | sed "s|$ROOT/||"
