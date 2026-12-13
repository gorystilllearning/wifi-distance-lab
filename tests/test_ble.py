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
            self.token = struct.unpack('!BI', data)[1]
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

    def test_cancel_before_transfer(self):
        fake = SimpleNamespace(BleakScanner=FakeScanner, BleakClient=FakeClient)
        stop = threading.Event(); stop.set()
        args = SimpleNamespace(ble_address=None, ble_bytes=36, timeout=10, ble_interval=0)
        with patch.dict(sys.modules, {'bleak': fake}):
            result = asyncio.run(ble(args, threading.Event(), threading.Event(), stop))
        self.assertEqual(result['status'], 'cancelled')
