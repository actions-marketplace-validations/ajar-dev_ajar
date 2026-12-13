import threading
import unittest

try:
    from fastapi.testclient import TestClient
    from ajar.server import app as server
except ImportError:
    server = None

from tests.test_server import FAKE_TOKEN, ok_result


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Blocking:
    """A fake `check` that waits until released (stands in for a slow repository)."""

    def __init__(self):
        self.release = threading.Event()

    def __call__(self, repo, intent, token, deadline):
        self.release.wait(10)
        return ok_result(repo)


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class JobSlotTests(unittest.TestCase):
    def test_one_address_cannot_hold_every_job_slot(self):
        check = Blocking()
        self.addCleanup(check.release.set)
        big = server.MAX_ACTIVE_JOBS + 100  # rate limits must not be what stops the attacker
        app = server.create_app(token=FAKE_TOKEN, check=check, clock=FakeClock(),
                                global_limit=big, ip_limit=big, day_limit=big)
        attacker = TestClient(app, client=("198.51.100.7", 50000), raise_server_exceptions=False)
        for i in range(server.MAX_ACTIVE_JOBS):
            attacker.get(f"/api/check?repo=o/slow{i}&intent=review-only")
        victim = TestClient(app, client=("203.0.113.9", 50000), raise_server_exceptions=False)
        response = victim.get("/api/check?repo=v/repo&intent=review-only")
        self.assertIn(response.status_code, (200, 202), response.text)

    def test_the_address_that_holds_its_slots_gets_ip_busy_without_using_a_limit(self):
        check = Blocking()
        self.addCleanup(check.release.set)
        app = server.create_app(token=FAKE_TOKEN, check=check, clock=FakeClock(),
                                global_limit=1000, ip_limit=1000, day_limit=1000)
        client = TestClient(app, client=("198.51.100.7", 50000), raise_server_exceptions=False)
        for i in range(server.MAX_JOBS_PER_IP):
            self.assertEqual(client.get(f"/api/check?repo=o/slow{i}&intent=review-only").status_code, 202)
        refused = client.get("/api/check?repo=o/one-more&intent=review-only")
        self.assertEqual((refused.status_code, refused.json()["error"]["kind"]), (429, "ip_busy"))
        self.assertTrue(refused.headers.get("Retry-After"))
        again = client.get("/api/check?repo=o/slow0&intent=review-only")  # the same check shares its job
        self.assertEqual(again.status_code, 202)
