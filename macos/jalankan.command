#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/wifi-distance-helper.XXXXXX")
export WIFI_LAB_APP="$BUILD_DIR/WiFiRSSIHelper.app"
zsh macos/build.sh
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ diperlukan"'
echo "Mac harus terhubung ke hotspot Windows 2.4 GHz."
read "SSID?Nama hotspot Windows (SSID): "
read "SERVER?IP hotspot Windows [192.168.137.1]: "
SERVER=${SERVER:-192.168.137.1}
open -n "$WIFI_LAB_APP" --args --output "$PWD/macos/build/rssi.json"
echo "Izinkan Bluetooth dan Location Services di jendela helper dan Local Network untuk Python/Terminal jika diminta."
python3 -m wifi_lab.companion --ssid "$SSID" --server "$SERVER" --rssi-file "$PWD/macos/build/rssi.json"
