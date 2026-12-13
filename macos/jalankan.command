#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/wifi-distance-helper.XXXXXX")
export WIFI_LAB_APP="$BUILD_DIR/WiFiRSSIHelper.app"
zsh macos/build.sh
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ diperlukan"'
echo "Mac harus terhubung ke hotspot Windows 2.4 GHz."
read "SSID?Nama hotspot Windows (SSID): "
while true; do
  read "SERVER?IP:port hotspot Windows [192.168.137.1:8765]: "
  SERVER=${SERVER:-192.168.137.1:8765}
  if python3 -c 'import sys; from wifi_lab.companion import parse_endpoint; print("Target: %s:%s" % parse_endpoint(sys.argv[1]))' "$SERVER" 2>/dev/null; then break; fi
  echo "Alamat tidak valid. Contoh: 192.168.137.1:8765 (port 1–65535)."
done
RSSI_FILE="$BUILD_DIR/rssi.json"
open -n "$WIFI_LAB_APP" --args --output "$RSSI_FILE" --owner-pid "$$"
echo "Izinkan Bluetooth dan Location Services di jendela helper dan Local Network untuk Python/Terminal jika diminta."
python3 -m wifi_lab.companion --ssid "$SSID" --server "$SERVER" --rssi-file "$RSSI_FILE"
