#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
APP="${WIFI_LAB_APP:-${TMPDIR:-/tmp}/wifi-distance-lab-helper/WiFiRSSIHelper.app}"
CACHE="${TMPDIR:-/tmp}/wifi-distance-lab-swift-cache"
mkdir -p "$CACHE"
mkdir -p "$APP/Contents/MacOS"
cp -X macos/Info.plist "$APP/Contents/Info.plist"
xcrun swiftc -module-cache-path "$CACHE" -O -swift-version 5 -target arm64-apple-macosx13.0 \
  macos/RSSIHelper.swift -o "$APP/Contents/MacOS/RSSIHelper" \
  -framework AppKit -framework CoreWLAN -framework CoreLocation
codesign --force --sign - "$APP"
echo "Built $APP. Jalankan jalankan.command untuk meminta izin dan menerima data."
