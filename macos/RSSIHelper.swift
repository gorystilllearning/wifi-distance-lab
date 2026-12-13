import AppKit
import CoreLocation
import CoreWLAN
import Foundation
import CoreBluetooth
let serviceID = CBUUID(string: "9E410000-ABCD-4567-8123-123456789ABC")
let ctlID = CBUUID(string: "9E410001-ABCD-4567-8123-123456789ABC")
let dataID = CBUUID(string: "9E410002-ABCD-4567-8123-123456789ABC")
let resultID = CBUUID(string: "9E410003-ABCD-4567-8123-123456789ABC")
class Receiver: NSObject, CBPeripheralManagerDelegate {
    var manager: CBPeripheralManager!
    var status = "Memulai Bluetooth..."
    var seen = Set<UInt32>()
    var bytes: UInt64 = 0
    var first: TimeInterval? = nil
    var last: TimeInterval = 0
    var token: UInt32? = nil
    var snapshot = Data()
    override init() { super.init(); manager = CBPeripheralManager(delegate: self, queue: nil) }
    func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
        guard peripheral.state == .poweredOn else { status = "Bluetooth belum siap (status \(peripheral.state.rawValue))"; return }
        status = "Menyiapkan layanan BLE..."
        peripheral.removeAllServices()
        let ctl = CBMutableCharacteristic(type: ctlID, properties: [.write], value: nil, permissions: [.writeable])
        let data = CBMutableCharacteristic(type: dataID, properties: [.writeWithoutResponse], value: nil, permissions: [.writeable])
        let result = CBMutableCharacteristic(type: resultID, properties: [.read], value: nil, permissions: [.readable])
        let service = CBMutableService(type: serviceID, primary: true)
        service.characteristics = [ctl,data,result]; peripheral.add(service)
    }
    func peripheralManager(_ peripheral: CBPeripheralManager, didAdd service: CBService, error: Error?) {
        if let error = error { status = "BLE error: \(error.localizedDescription)"; return }
        peripheral.startAdvertising([CBAdvertisementDataServiceUUIDsKey:[serviceID], CBAdvertisementDataLocalNameKey:"WirelessLab"])
    }
    func peripheralManagerDidStartAdvertising(_ peripheral: CBPeripheralManager, error: Error?) { status = error.map { "BLE advertising error: \($0.localizedDescription)" } ?? "BLE receiver ready" }
    func u32(_ d: Data, _ offset: Int) -> UInt32 { d.dropFirst(offset).prefix(4).reduce(UInt32(0)) { ($0 << 8) | UInt32($1) } }
    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveWrite requests: [CBATTRequest]) {
        for r in requests {
            guard let d = r.value else { continue }
            if r.characteristic.uuid == ctlID {
                guard d.count == 5 else { peripheral.respond(to:r, withResult:.invalidAttributeValueLength); continue }
                if d.first == 1 {
                    token = u32(d,1); seen.removeAll(); bytes=0; first=nil; last=0; snapshot=Data()
                } else if d.first != 2 || token != u32(d,1) {
                    peripheral.respond(to:r, withResult:.unlikelyError); continue
                }
                peripheral.respond(to:r, withResult:.success)
            } else if r.characteristic.uuid == dataID && d.count > 8 && token == u32(d,0) {
                if seen.insert(u32(d,4)).inserted { let now = ProcessInfo.processInfo.systemUptime; if first == nil { first=now }; last=now; bytes += UInt64(d.count-8) }
            }
        }
    }
    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveRead request: CBATTRequest) {
        if request.offset == 0 {
            let duration = first.map { last-$0 } ?? 0
            // 16 bytes: token, unique packet count, received bytes, duration ms
            var data = Data()
            for v in [token ?? 0, UInt32(seen.count), UInt32(clamping:bytes), UInt32(clamping:Int64(duration*1000))] { var be = v.bigEndian; withUnsafeBytes(of:&be) { data.append(contentsOf:$0) } }
            snapshot=data
        }
        guard request.offset <= snapshot.count else { peripheral.respond(to:request, withResult:.invalidOffset); return }
        request.value = snapshot.dropFirst(request.offset); peripheral.respond(to:request, withResult:.success)
    }
}


// An actual app bundle is needed for a useful Location Services permission flow.
// Nothing scans for networks or changes the current Wi-Fi connection.
final class AppDelegate: NSObject, NSApplicationDelegate, CLLocationManagerDelegate {
    private let location = CLLocationManager()
    private var bleReceiver: Receiver?
    private let wlan = CWWiFiClient.shared()
    private var timer: Timer?
    private var window: NSWindow?
    private var statusLabel: NSTextField?
    private let output: URL
    private let interfaceName: String?
    private let ownerPID: Int32?

    override init() {
        let args = CommandLine.arguments
        func argument(_ flag: String) -> String? {
            guard let i = args.firstIndex(of: flag), i + 1 < args.count else { return nil }
            return args[i + 1]
        }
        let path = argument("--output") ?? NSHomeDirectory() + "/Library/Caches/WifiDistanceLab/rssi.json"
        output = URL(fileURLWithPath: path)
        interfaceName = argument("--interface")
        ownerPID = argument("--owner-pid").flatMap { Int32($0) }
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        bleReceiver = Receiver()
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 540, height: 180),
                         styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        w.title = "Wi-Fi + Bluetooth Distance Lab"
        let label = NSTextField(wrappingLabelWithString: "Allow Location Services to read native Wi-Fi RSSI.\nConnect to the Windows hotspot.")
        label.frame = NSRect(x: 18, y: 18, width: 504, height: 140)
        w.contentView?.addSubview(label)
        w.center()
        w.makeKeyAndOrderFront(nil)
        window = w
        statusLabel = label
        NSApp.activate(ignoringOtherApps: true)
        location.delegate = self
        location.requestWhenInUseAuthorization()
        sample()
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in self?.sample() }
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        sample()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    private func sample() {
        if let pid = ownerPID, kill(pid, 0) == -1 && errno == ESRCH { NSApplication.shared.terminate(nil); return }
        var row: [String: Any] = ["timestamp": Date().timeIntervalSince1970,
                                  "rssi_dbm": NSNull(), "ssid": "", "bssid": "", "source": "CoreWLAN"]
        var reason = ""
        let permission = location.authorizationStatus
        // macOS uses authorizedAlways; authorizedWhenInUse is iOS-only.
        let allowed = permission == .authorizedAlways
        if !CLLocationManager.locationServicesEnabled() {
            reason = "Location Services disabled"
        } else if !allowed {
            reason = "Location permission not granted (status \(permission.rawValue))"
        } else if let iface = interfaceName.flatMap({ wlan.interface(withName: $0) }) ?? wlan.interface() {
            row["interface"] = iface.interfaceName ?? ""
            row["ssid"] = iface.ssid() ?? ""
            row["bssid"] = iface.bssid() ?? ""
            let value = iface.rssiValue()
            if !iface.powerOn() {
                reason = "Wi-Fi interface powered off"
            } else if iface.ssid() == nil || iface.bssid() == nil {
                reason = "SSID/BSSID unavailable: disconnected or macOS privacy restriction"
            } else if value >= -127 && value < 0 {
                row["rssi_dbm"] = value
            } else {
                reason = "CoreWLAN did not return valid native RSSI (\(value))"
            }
        } else {
            reason = "No Wi-Fi interface found"
        }
        row["reason"] = reason
        row["ble_status"] = bleReceiver?.status ?? "Bluetooth belum siap"
        do {
            try FileManager.default.createDirectory(at: output.deletingLastPathComponent(), withIntermediateDirectories: true)
            let data = try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])
            try data.write(to: output, options: .atomic)
            let value = row["rssi_dbm"] is NSNull ? "unavailable" : "\(row["rssi_dbm"]!) dBm"
            statusLabel?.stringValue = "SSID: \(row["ssid"] ?? "")\nBSSID: \(row["bssid"] ?? "")\nRSSI: \(value)\nBluetooth: \(bleReceiver?.status ?? "Belum siap")\n\(reason.isEmpty ? "Native CoreWLAN reading; leave this window open." : reason)"
        } catch {
            statusLabel?.stringValue = "Cannot save RSSI: \(error.localizedDescription)"
        }
    }
}

let application = NSApplication.shared
let delegate = AppDelegate()
application.delegate = delegate
application.setActivationPolicy(.regular)
application.run()
