"""Coordinate the two links and persist each result as soon as it is available."""
from concurrent.futures import ThreadPoolExecutor
import threading

from . import ble, icmp
from .protocol import PAYLOAD_BYTES


def overlap(wifi, bluetooth):
    """Sender/API intervals on the same Windows monotonic clock, not RF airtime."""
    values = [wifi.get('wifi_transfer_start_monotonic_s'),
              wifi.get('wifi_transfer_end_monotonic_s'),
              bluetooth.get('transfer_start_monotonic_s'),
              bluetooth.get('transfer_end_monotonic_s')]
    if any(value is None for value in values):
        return {'transfer_overlap_s': None, 'concurrency_status': 'unavailable'}
    start_w, end_w, start_b, end_b = values
    seconds = max(0, min(end_w, end_b) - max(start_w, start_b))
    return {'transfer_overlap_s': seconds,
            'concurrency_status': 'overlap' if seconds > 0 else 'no_overlap'}


def run_dual_trial(controller, wire, peer, distance, args, preparation_timeout=60):
    ready, wifi_ready, stop = threading.Event(), threading.Event(), threading.Event()
    record = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        bluetooth = pool.submit(ble.measure, ready, wifi_ready, args.ble_bytes,
                                args.ble_timeout, args.ble_address, stop)
        try:
            print('Mencari receiver Bluetooth...', flush=True)
            prepared = ready.wait(preparation_timeout)
            if not prepared:
                stop.set()
                wifi_ready.set()
                print('Persiapan BLE timeout; Wi-Fi tetap dicatat.', flush=True)
            probes = pool.submit(icmp.probe, peer.get('device_info', {}).get('ip_address', ''))
            try:
                record = controller.run_trial(
                    wire, peer, distance, args.timeout,
                    progress=lambda n: print(f'  Wi-Fi: {n:,}/{PAYLOAD_BYTES:,} byte', flush=True),
                    before_payload=wifi_ready.set)
            finally:
                wifi_ready.set()
            record = controller.store.update(record['test_id'], {'wifi_icmp': probes.result()})
            print('Menunggu hasil BLE... (Ctrl+C untuk berhenti)', flush=True)
            result = bluetooth.result()
            if not prepared:
                result = {**result, 'status': 'preparation_timeout'}
            return controller.store.update(record['test_id'], {'ble': result, **overlap(record, result)})
        except BaseException:
            stop.set()
            wifi_ready.set()
            if record is not None:
                result = bluetooth.result()
                controller.store.update(record['test_id'], {'ble': result, **overlap(record, result)})
            raise


def measure_disconnected(store, record, peer, args):
    ready, wifi_ready = threading.Event(), threading.Event()
    wifi_ready.set()
    result = ble.measure(ready, wifi_ready, args.ble_bytes, args.ble_timeout, args.ble_address)
    store.update(record['test_id'], {'ble': result, **overlap(record, result)})
    store.update(record['test_id'], {'wifi_icmp': icmp.probe(peer.get('device_info', {}).get('ip_address', ''))})
