import unittest

try:
    from ajar.server import app as server
except ImportError:
    server = None


@unittest.skipIf(server is None, "the server extra (fastapi) is not installed")
class WorkerGuardTests(unittest.TestCase):
    def test_gunicorn_cmd_args_workers_are_seen(self):
        self.assertEqual(server.requested_workers({"GUNICORN_CMD_ARGS": "--workers 4"}, argv=[]), 4)
