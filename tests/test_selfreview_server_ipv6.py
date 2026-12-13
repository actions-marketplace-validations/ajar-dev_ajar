import time
import unittest

try:
    from fastapi.testclient import TestClient
    from ajar.server import app as server
except ImportError:
    server = None

from tests.test_server import FAKE_TOKEN, Recorder


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def follow(client, response, seconds=5.0):
    end = time.monotonic() + seconds
    while response.status_code == 202 and time.monotonic() < end:
        time.sleep(0.01)
        response = client.get("/api/job/" + response.json()["job"])
    return response


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class Ipv6PrefixTests(unittest.TestCase):
    def setUp(self):
        self.app = server.create_app(token=FAKE_TOKEN, check=Recorder(), clock=FakeClock(),
                                     global_limit=1000, ip_limit=30, day_limit=1000)
        for i in range(30):  # fixture: 30 distinct addresses in 2001:db8:1:2::/64, each under every limit
            client = TestClient(self.app, client=(f"2001:db8:1:2::{i + 1:x}", 50000),
                                raise_server_exceptions=False)
            r = follow(client, client.get(f"/api/check?repo=o/r{i}&intent=review-only"))
            self.assertEqual(r.status_code, 200, r.text)

    def test_addresses_in_one_64_share_the_per_ip_limit(self):
        client = TestClient(self.app, client=("2001:db8:1:2::ff", 50000), raise_server_exceptions=False)
        response = client.get("/api/check?repo=o/last&intent=review-only")
        self.assertEqual(response.status_code, 429, response.text)
