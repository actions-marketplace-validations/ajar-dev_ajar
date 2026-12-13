import threading
import time
import unittest
from unittest import mock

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

    def advance(self, seconds):
        self.now += seconds


class Blocking:
    def __init__(self):
        self.release = threading.Event()
        self.calls = []

    def __call__(self, repo, intent, token, deadline):
        self.calls.append(repo)
        self.release.wait(10)
        return ok_result(repo)


def follow(client, response, seconds=5.0):
    end = time.monotonic() + seconds
    while response.status_code == 202 and time.monotonic() < end:
        time.sleep(0.01)
        response = client.get("/api/job/" + response.json()["job"])
    return response


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class QueueDeadlineTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(server, "MAX_PARALLEL", 1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock, self.check = FakeClock(), Blocking()
        self.addCleanup(self.check.release.set)
        app = server.create_app(token=FAKE_TOKEN, check=self.check, clock=self.clock, query_timeout=5,
                                global_limit=200, ip_limit=30, day_limit=1000)
        self.client = TestClient(app, client=("203.0.113.1", 50000), raise_server_exceptions=False)
        self.client.get("/api/check?repo=o/slow&intent=review-only")
        for _ in range(500):
            if self.check.calls:
                break
            time.sleep(0.01)
        self.assertEqual(len(self.check.calls), 1)  # fixture: the only slot is held
        r = self.client.get("/api/check?repo=o/next&intent=review-only")
        self.assertEqual(r.status_code, 202, r.text)
        self.queued = r.json()["job"]
        time.sleep(0.2)
        self.assertEqual(len(self.check.calls), 1)  # fixture: second job waits, does not run

    def test_a_queued_job_does_not_wait_forever(self):
        self.clock.advance(1000)  # 200x the query timeout
        self.client.get("/api/job/" + self.queued)  # lets a poll-time expiry act
        self.check.release.set()  # lets a dequeue-time expiry act
        follow(self.client, self.client.get("/api/job/" + self.queued))
        self.assertEqual(len(self.check.calls), 1, "expired job was still run")
