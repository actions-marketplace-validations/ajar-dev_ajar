import threading
import time
import unittest
from unittest import mock

try:
    from fastapi.testclient import TestClient
    from ajar.server import app as server
except ImportError:  # the server extra is not installed
    server = None

from tests.test_server import FAKE_TOKEN, Recorder, ok_result


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def follow(client, response, seconds=5.0):
    """Polls /api/job until the job is done (real time, bounded)."""
    end = time.monotonic() + seconds
    while response.status_code == 202 and time.monotonic() < end:
        time.sleep(0.01)
        response = client.get("/api/job/" + response.json()["job"])
    return response


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class OneClientGlobalLimitTests(unittest.TestCase):
    def test_one_address_cannot_use_the_whole_hourly_limit(self):
        clock = FakeClock()
        app = server.create_app(token=FAKE_TOKEN, check=Recorder(), clock=clock,
                                wall_clock=lambda: 1_700_000_000.0,
                                global_limit=200, ip_limit=30, day_limit=1000)
        attacker = TestClient(app, client=("198.51.100.7", 50000), raise_server_exceptions=False)
        for i in range(200):
            if i and i % 30 == 0:
                clock.advance(61)  # per-IP window clears; hourly window does not
            follow(attacker, attacker.get(f"/api/check?repo=o/r{i}&intent=review-only"))
        victim = TestClient(app, client=("203.0.113.9", 50000), raise_server_exceptions=False)
        response = victim.get("/api/check?repo=v/repo&intent=review-only")
        self.assertNotEqual(response.status_code, 429, response.text)


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class ClientKeyAndShareTests(unittest.TestCase):
    def test_client_key_groups_ipv6_by_64_and_unmaps_ipv4(self):
        key = server.client_key
        self.assertEqual(key("2001:db8:1:2::1"), key("2001:db8:1:2:ffff:ffff:ffff:ffff"))
        self.assertNotEqual(key("2001:db8:1:2::1"), key("2001:db8:1:3::1"))
        self.assertEqual(key("::ffff:198.51.100.7"), "198.51.100.7")
        self.assertEqual(key("198.51.100.7"), "198.51.100.7")
        self.assertEqual(key("fe80::1%eth0"), key("fe80::1"))
        self.assertEqual((key(None), key("not an address")), ("unknown", "unknown"))

    def test_one_address_cannot_use_more_than_its_share_of_the_day(self):
        clock = FakeClock()
        app = server.create_app(token=FAKE_TOKEN, check=Recorder(), clock=clock, wall_clock=lambda: 1_700_000_000.0,
                                global_limit=10_000, ip_limit=30, day_limit=200)
        client = TestClient(app, client=("198.51.100.7", 50000), raise_server_exceptions=False)
        kinds = []
        for i in range(60):
            if i and i % 30 == 0:
                clock.advance(61)
            r = client.get(f"/api/check?repo=o/d{i}&intent=review-only")
            kinds.append(r.json().get("error", {}).get("kind"))
        self.assertEqual(kinds[49], None)
        self.assertEqual(kinds[50], "ip_quota")  # day limit 200 // 4 = 50 for one address
