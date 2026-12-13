import unittest
from wifi_lab.companion import parse_endpoint

class EndpointTests(unittest.TestCase):
    def test_default_and_explicit_port(self):
        self.assertEqual(parse_endpoint('192.168.137.1'), ('192.168.137.1', 8765))
        self.assertEqual(parse_endpoint('192.168.137.1:8765'), ('192.168.137.1', 8765))
        self.assertEqual(parse_endpoint(' 192.168.137.1:4321 '), ('192.168.137.1', 4321))
        self.assertEqual(parse_endpoint('192.168.137.1', 4321), ('192.168.137.1', 4321))
    def test_bad_input(self):
        for value in ['192.168.137.1:', '192.168.137.1:0', '192.168.137.1:65536', '192.168.137.1:abc', '192.168.999.1', '192.168.137.1:8765:1']:
            with self.subTest(value=value), self.assertRaises(ValueError): parse_endpoint(value)
        with self.assertRaises(ValueError): parse_endpoint('192.168.137.1:8765', 4321)
