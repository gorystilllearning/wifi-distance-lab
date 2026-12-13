import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wifi_lab.controller import Controller
from wifi_lab.experiment import overlap, run_dual_trial
from wifi_lab.icmp import probe
from wifi_lab.storage import Store


class ExperimentTests(unittest.TestCase):
    def test_summary_tracks_links_independently_and_excludes_configuration_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            for distance, status in ((1, 'success'), (2, 'timeout'), (3, 'configuration_error')):
                ident = str(distance)
                store.begin({'test_id': ident, 'device': 'macbook', 'distance_m': distance})
                store.update(ident, {'status': 'success', 'report_status': 'received', 'ble': {'status': status}})
            summary = json.loads((Path(directory) / 'ringkasan.json').read_text())
            self.assertEqual(summary['wifi']['last_success_distance_m'], 3)
            self.assertIsNone(summary['wifi']['first_observed_failure_distance_m'])
            self.assertEqual(summary['ble']['last_success_distance_m'], 1)
            self.assertEqual(summary['ble']['first_observed_failure_distance_m'], 2)
            self.assertEqual(summary['ble']['first_confirmed_failure_distance_m'], 2)
            self.assertEqual(summary['ble']['measurement_errors'], 1)

    def test_overlap_and_missing_or_sequential_transfers(self):
        wifi = {'wifi_transfer_start_monotonic_s': 10, 'wifi_transfer_end_monotonic_s': 12}
        self.assertEqual(overlap(wifi, {'transfer_start_monotonic_s': 11, 'transfer_end_monotonic_s': 20}),
                         {'transfer_overlap_s': 1, 'concurrency_status': 'overlap'})
        self.assertEqual(overlap(wifi, {'transfer_start_monotonic_s': 13, 'transfer_end_monotonic_s': 20}),
                         {'transfer_overlap_s': 0, 'concurrency_status': 'no_overlap'})
        self.assertIsNone(overlap(wifi, {})['transfer_overlap_s'])

    def test_preparation_timeout_stops_ble_and_preserves_wifi(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = Controller(Store(Path(directory)), 'a' * 32, 'lab')
            args = SimpleNamespace(ble_bytes=100, ble_timeout=2, ble_address=None, timeout=1)

            def bluetooth(ready, wifi_ready, size, timeout, address, stop):
                if not stop.wait(2):
                    raise AssertionError('Coordinator did not stop BLE')
                self.assertTrue(wifi_ready.wait(1))
                return {'status': 'cancelled'}

            def wifi(wire, peer, distance, timeout, **kwargs):
                kwargs['before_payload']()
                controller.store.begin({'test_id': 'trial', 'device': 'macbook', 'distance_m': distance})
                return controller.store.update('trial', {'status': 'success'})

            with patch('wifi_lab.experiment.ble.measure', side_effect=bluetooth), \
                    patch('wifi_lab.experiment.icmp.probe', return_value={'status': 'success'}), \
                    patch.object(controller, 'run_trial', side_effect=wifi):
                record = run_dual_trial(controller, None, {'device': 'macbook'}, 1, args,
                                        preparation_timeout=.01)
            self.assertEqual(record['status'], 'success')
            self.assertEqual(record['ble']['status'], 'preparation_timeout')
            self.assertEqual(record['concurrency_status'], 'unavailable')
            self.assertEqual(Store(Path(directory)).records['trial']['ble']['status'], 'preparation_timeout')

    def test_raw_icmp_probes_are_retained_for_auditing(self):
        probes = [{'seq': 1, 'status': 'Success', 'rtt_ms': 3, 'error': ''},
                  {'seq': 2, 'status': 'TimedOut', 'rtt_ms': None, 'error': ''}]
        with patch('wifi_lab.icmp.measure', return_value=probes):
            result = probe('192.168.137.2')
        self.assertEqual(result['probes'], probes)
        self.assertEqual(result['packet_loss_pct'], 50)

    def test_new_records_reject_unsupported_receivers(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'Invalid device'):
                Store(Path(directory)).begin({'test_id': 'trial', 'device': 'unsupported'})
