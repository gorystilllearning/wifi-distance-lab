import asyncio
import struct
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from wifi_lab.ble import SERVICE, CTL, DATA, RESULT, ble


class FakeScanner:
    @staticmethod
    async def discover(**kwargs):
        return {'test': (SimpleNamespace(name='MacBook', address='AA:BB'),
                         SimpleNamespace(service_uuids=[SERVICE], local_name='WirelessLab', rssi=-54))}


class FakeClient:
    def __init__(self, device, **kwargs):
        self.services = SimpleNamespace(get_characteristic=lambda _: SimpleNamespace(max_write_without_response_size=20))
        self.token = None
        self.packets = {}

    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass

    async def write_gatt_char(self, char, data, response):
        if char == CTL:
            command, token = struct.unpack('!BI', data)
            if command == 1:
                self.token = token
            elif command != 2 or token != self.token:
                raise ValueError('Invalid RTT command/token')
        else:
            token, seq = struct.unpack('!II', data[:8])
            assert token == self.token
            assert len(data) <= 20
            # Drop packet 1 intentionally to test loss accounting.
            if seq != 1:
                self.packets[seq] = len(data)-8

    async def read_gatt_char(self, char):
        assert char == RESULT
        return struct.pack('!IIII', self.token, len(self.packets), sum(self.packets.values()), 10)


class BLETests(unittest.TestCase):
    def test_sequence_loss_and_received_throughput(self):
        fake = SimpleNamespace(BleakScanner=FakeScanner, BleakClient=FakeClient)
        ready = threading.Event(); ready.set()
        args = SimpleNamespace(ble_address=None, ble_bytes=36, timeout=10, ble_interval=0)
        with patch.dict(sys.modules, {'bleak': fake}):
            result = asyncio.run(ble(args, ready, threading.Event(), threading.Event()))
        self.assertEqual(result['packets_sent'], 3)
        self.assertEqual(result['packets_received'], 2)
        self.assertAlmostEqual(result['packet_loss_pct'], 33.3333)
        self.assertEqual(result['bytes_received'], 24)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['rtt_attempts'], 20)
        self.assertEqual(result['rtt_replies'], 20)
        self.assertEqual(len(result['rtt_samples']), 20)
        self.assertGreaterEqual(result['transfer_end_monotonic_s'], result['transfer_start_monotonic_s'])

    def test_small_write_size_rejects_impossible_duration_before_payload(self):
        fake = SimpleNamespace(BleakScanner=FakeScanner, BleakClient=FakeClient)
        ready = threading.Event()
        args = SimpleNamespace(ble_address=None, ble_bytes=10_000_000, timeout=1800, ble_interval=.005)
        with patch.dict(sys.modules, {'bleak': fake}):
            result = asyncio.run(ble(args, threading.Event(), ready, threading.Event()))
        self.assertTrue(ready.is_set())
        self.assertEqual(result['status'], 'configuration_error')
        self.assertEqual(result['write_size'], 20)
        self.assertGreater(result['minimum_pacing_s'], 4166)
        self.assertNotIn('packet_loss_pct', result)
        self.assertNotIn('transfer_start_monotonic_s', result)

    def test_cancel_before_transfer(self):
        fake = SimpleNamespace(BleakScanner=FakeScanner, BleakClient=FakeClient)
        stop = threading.Event(); stop.set()
        args = SimpleNamespace(ble_address=None, ble_bytes=36, timeout=10, ble_interval=0)
        with patch.dict(sys.modules, {'bleak': fake}):
            result = asyncio.run(ble(args, threading.Event(), threading.Event(), stop))
        self.assertEqual(result['status'], 'cancelled')
