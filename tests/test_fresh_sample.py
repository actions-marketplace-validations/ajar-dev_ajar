"""docs/evidence/fresh_sample.py: the drawing, the counting and the privacy of the names, with a fake GitHub. No network."""
import contextlib
import datetime as dt
import hashlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ajar import api
from ajar.api import ApiResult

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "docs" / "evidence" / "fresh_sample.py"
TODAY = dt.date(2026, 12, 15)

spec = importlib.util.spec_from_file_location("fresh_sample", SCRIPT)
fs = importlib.util.module_from_spec(spec)
_keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # no __pycache__ inside docs/evidence
spec.loader.exec_module(fs)
sys.dont_write_bytecode = _keep

RELEASE_YAML = "on:\n  push:\n    tags: ['v*']\njobs:\n  b:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
PLAIN_YAML = "on: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo test\n"


class Clock:
    def __init__(self):
        self.now = 1_000_000.0
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class World:
    """A fake GitHub: three repositories on every day for the lower bands, a fixed list for the upper bands."""

    def __init__(self, clock, rate_limited_searches=0, auth_failure=False):
        self.clock = clock
        self.paths = []
        self.core_left = 5000
        self.rate_limited_searches = rate_limited_searches
        self.auth_failure = auth_failure
        self.upper = {s: [(f"acme-demo/{s.replace('>=', 'over').replace('..', '-')}-{i:03d}", dt.date(2026, 10, 1) + dt.timedelta(days=i // 3)) for i in range(60)]
                      for s in ("5000..19999", ">=20000")}

    @staticmethod
    def item(name):
        return {"full_name": name, "default_branch": "main", "owner": {"type": "Organization"}}

    def get(self, path):
        self.paths.append(path)
        parts = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if self.auth_failure:
            return ApiResult(path, False, status=401, error="bad", kind=api.KIND_AUTH)
        if parts.path == "rate_limit":
            return ApiResult(path, True, status=200, data={"resources": {
                "core": {"limit": 5000, "remaining": self.core_left, "reset": self.clock.now + 600},
                "search": {"limit": 30, "remaining": 30, "reset": self.clock.now + 30}}})
        if parts.path == "search/repositories":
            if self.rate_limited_searches:
                self.rate_limited_searches -= 1
                return ApiResult(path, False, status=403, error="rate limit", kind=api.KIND_RATE)
            return ApiResult(path, True, status=200, data=self.search(query))
        match = re.match(r"repos/([^/]+/[^/]+)/contents/\.github/workflows$", parts.path)
        if match:
            name = match.group(1)
            if self.no_workflows(name):
                return ApiResult(path, False, status=404, error="not found")
            return ApiResult(path, True, status=200, data=[{"type": "file", "name": "ci.yml",
                             "download_url": f"https://raw.githubusercontent.com/{name}/main/.github/workflows/ci.yml"}])
        return ApiResult(path, False, status=404, error="not found")

    def search(self, query):
        q = query["q"]
        stars = re.search(r"stars:(\S+)", q).group(1)
        created = re.search(r"created:(\S+)", q).group(1)
        if ".." not in created:  # one day: three repositories for the lower bands
            band = "lo" if stars == "100..999" else "mid"
            items = [self.item(f"acme-demo/{band}-{created}-{k}") for k in range(3)]
        else:
            first, last = (dt.date.fromisoformat(x) for x in created.split(".."))
            items = [self.item(n) for n, d in self.upper.get(stars, []) if first <= d <= last]
        page, size = int(query.get("page", 1)), int(query.get("per_page", 30))
        return {"total_count": len(items), "incomplete_results": False, "items": items[(page - 1) * size:page * size]}

    @staticmethod
    def no_workflows(name):
        return sum(map(ord, name)) % 5 == 0

    @staticmethod
    def has_release(name):
        return sum(map(ord, name)) % 2 == 0

    def fetch_text(self, url):
        name = "/".join(urlsplit(url).path.split("/")[1:3])
        return RELEASE_YAML if self.has_release(name) else PLAIN_YAML

    def run_check(self, name):
        self.core_left -= 23
        seed = sum(map(ord, name)) % 6
        statuses = {0: ("yes", "yes", "yes", "no"), 1: ("yes", "unknown", "unknown", "yes"),
                    2: ("yes", "unknown", "gated", "unknown"), 3: ("unknown", "yes", "no", "no"),
                    4: ("yes", "unknown", "no", "gated"), 5: None}[seed]
        if statuses is None:
            return {"ok": False, "error": {"kind": "network"}}
        ids = ("create_github_release", "push_default_branch", "read_repo_secrets", "run_credentialed_workflow")
        return {"ok": True, "roles": {"write": {"capabilities": [{"id": i, "status": s} for i, s in zip(ids, statuses)]}}}


def sampler(world, clock):
    return fs.Sampler(world.get, world.fetch_text, world.run_check, sleep=clock.sleep, clock=clock.time,
                      log=lambda message: None, today=TODAY)


def run(n=20, seed="s1", **world_kwargs):
    clock = Clock()
    world = World(clock, **world_kwargs)
    s = sampler(world, clock)
    s.setup_pacing()
    return s, world, s.run(n, seed)


def render(s, outcome, n=20, seed="s1", show_names=False):
    outcome.update({"core_calls": s.calls["core"] + s.check_calls, "check_calls": s.check_calls,
                    "check_calls_known": s.check_calls_known, "screen_calls": s.calls["core"],
                    "search_calls": s.calls["search"], "waited": s.waited, "truncated": s.truncated})
    return fs.report(outcome, n, seed, TODAY, "0.0.0", show_names)


class DrawingTests(unittest.TestCase):
    def test_shares_split_n_over_four_bands(self):
        self.assertEqual(fs.shares(50), [13, 13, 12, 12])
        self.assertEqual(fs.shares(200), [50, 50, 50, 50])
        self.assertEqual(sum(fs.shares(7)), 7)

    def test_the_sample_has_n_repositories_in_four_bands_with_a_release_workflow(self):
        s, world, outcome = run(n=20)
        rows = outcome["rows"]
        self.assertEqual(len(rows), 20)
        bands = [r["stars_band"] for r in rows]
        self.assertEqual({b: bands.count(b) for b in set(bands)}, {"100-999": 5, "1k-4.9k": 5, "5k-20k": 5, ">20k": 5})
        for r in rows:
            self.assertTrue(world.has_release(r["name"]) and not world.no_workflows(r["name"]))
        f = outcome["funnel"]
        self.assertEqual((f["release"], f["short"]), (20, 0))
        self.assertGreater(f["screened"], f["release"])

    def test_same_seed_same_drawing_other_seed_other_drawing(self):
        names = lambda seed: sorted(r["name"] for r in run(seed=seed)[2]["rows"])
        self.assertEqual(names("a"), names("a"))
        self.assertNotEqual(names("a"), names("b"))

    def test_a_band_that_runs_out_of_candidates_says_so(self):
        clock = Clock()
        world = World(clock)
        world.upper[">=20000"] = world.upper[">=20000"][:2]
        s = sampler(world, clock)
        outcome = s.run(20, "s1")
        self.assertEqual(len(outcome["rows"]), 20 - outcome["funnel"]["short"])
        self.assertGreater(outcome["funnel"]["short"], 0)
        self.assertIn("places not filled", render(s, outcome))

    def test_only_get_requests_and_search_is_url_encoded(self):
        s, world, outcome = run(n=8)
        self.assertTrue(any(p.startswith("search/repositories?q=") for p in world.paths))
        self.assertTrue(all(" " not in p for p in world.paths))
        text = SCRIPT.read_text(encoding="utf-8")
        for verb in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertNotIn(verb, text)


class CountingTests(unittest.TestCase):
    def test_answers_use_the_definitions_of_the_totals_script(self):
        def caps(**kw):
            base = {"create_github_release": "yes", "push_default_branch": "unknown", "read_repo_secrets": "no",
                    "run_credentialed_workflow": "no"}
            base.update(kw)
            return {"ok": True, "roles": {"write": {"capabilities": [{"id": k, "status": v} for k, v in base.items()]}}}
        self.assertEqual(fs.classify(caps()), {"create_github_release": "yes", "push_default_branch": "not_confirmed", "reach_credential": "no"})
        self.assertEqual(fs.classify(caps(read_repo_secrets="yes"))["reach_credential"], "yes")
        self.assertEqual(fs.classify(caps(read_repo_secrets="unknown", run_credentialed_workflow="yes"))["reach_credential"], "yes")
        self.assertEqual(fs.classify(caps(run_credentialed_workflow="unknown"))["reach_credential"], "not_confirmed")
        self.assertEqual(fs.classify(caps(run_credentialed_workflow="gated"))["reach_credential"], "no")  # needs approval
        self.assertEqual(fs.classify(caps(push_default_branch="gated"))["push_default_branch"], "no")

    def test_a_failed_check_is_not_confirmed_on_all_three_never_safe(self):
        for odd in ({"ok": False, "error": {"kind": "network"}}, None, {"ok": True}, {"ok": True, "roles": {}}):
            self.assertEqual(set(fs.classify(odd).values()), {"not_confirmed"})

    def test_totals_in_the_report_match_the_rows(self):
        s, world, outcome = run(n=20)
        rows = outcome["rows"]
        text = render(s, outcome)
        for column, label in (("create_github_release", "publish a GitHub Release"),
                              ("push_default_branch", "push straight to the default branch"),
                              ("reach_credential", "reach a secret or credential")):
            yes = sum(r[column] == "yes" for r in rows)
            self.assertRegex(text, rf"{yes:>4} of 20 \({yes / 20:.1%}\): {label}")
        self.assertEqual(outcome["failures"], sum(1 for r in rows if set(
            r[c] for c in ("create_github_release", "push_default_branch", "reach_credential")) == {"not_confirmed"}))
        self.assertIn(f"read failures: {outcome['failures']}", text)

    def test_calls_per_check_are_measured_from_the_limit(self):
        s, world, outcome = run(n=8)
        self.assertEqual(s.check_calls, 23 * 8)
        self.assertEqual(s.check_calls_known, 8)
        self.assertIn("23.0 per check", render(s, outcome, n=8))

    def test_names_sha256_is_the_published_format(self):
        names = ["Zed/b", "acme/a"]
        expected = hashlib.sha256(b"acme/a\nzed/b\n").hexdigest()
        self.assertEqual(fs.names_sha256(names), expected)
        self.assertEqual(fs.names_sha256(reversed(names)), expected)


class PrivacyTests(unittest.TestCase):
    def test_no_name_is_printed_without_show_names(self):
        s, world, outcome = run(n=12)
        text = render(s, outcome, n=12)
        self.assertNotIn("acme-demo", text)
        self.assertIn("names not shown", text)
        self.assertIn(fs.names_sha256(r["name"] for r in outcome["rows"]), text)

    def test_show_names_prints_them_and_still_writes_nothing(self):
        before = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                s, world, outcome = run(n=8)
                text = render(s, outcome, n=8, show_names=True)
                self.assertEqual(os.listdir(d), [])
            finally:
                os.chdir(before)
        for r in outcome["rows"]:
            self.assertIn(r["name"], text)

    def test_progress_messages_carry_no_names(self):
        clock = Clock()
        world = World(clock)
        lines = []
        s = fs.Sampler(world.get, world.fetch_text, world.run_check, sleep=clock.sleep, clock=clock.time, log=lines.append, today=TODAY)
        s.run(8, "s1")
        self.assertTrue(lines)
        self.assertFalse(any("acme-demo" in line for line in lines))


class LimitTests(unittest.TestCase):
    def test_a_search_limit_waits_for_the_reset_and_goes_on(self):
        s, world, outcome = run(n=8, rate_limited_searches=1)
        self.assertEqual(len(outcome["rows"]), 8)
        self.assertGreaterEqual(s.waited, 35)  # reset in 30 s + 5 s margin

    def test_a_core_limit_before_a_check_waits_for_the_reset(self):
        clock = Clock()
        world = World(clock)
        world.core_left = 50  # under the floor of 200
        s = sampler(world, clock)
        s.setup_pacing()
        s.core_remaining()
        self.assertGreaterEqual(s.waited, 600)

    def test_a_check_that_hits_the_limit_is_repeated(self):
        clock = Clock()
        world = World(clock)
        answers = [{"ok": False, "error": {"kind": "rate_limited"}}]
        good = world.run_check("acme-demo/x-0")
        while good["ok"] is False:
            good = world.run_check("acme-demo/y-1")
        s = fs.Sampler(world.get, world.fetch_text, lambda name: answers.pop(0) if answers else good,
                       sleep=clock.sleep, clock=clock.time, log=lambda m: None, today=TODAY)
        row, failed = s.read("acme-demo/z")
        self.assertEqual(failed, 0)
        self.assertGreaterEqual(s.waited, 600)

    def test_a_login_that_github_rejects_stops_the_run(self):
        with self.assertRaises(fs.Stopped):
            run(n=8, auth_failure=True)

    def test_the_failure_kinds_match_ajar_api(self):
        self.assertEqual((fs.KIND_MISSING, fs.KIND_AUTH, fs.KIND_RATE, fs.KIND_NETWORK),
                         (api.KIND_MISSING, api.KIND_AUTH, api.KIND_RATE, api.KIND_NETWORK))


class ScreeningTests(unittest.TestCase):
    def test_release_signals(self):
        self.assertTrue(fs.release_reasons("on:\n  release:\n    types: [published]\njobs: {}\n"))
        self.assertTrue(fs.release_reasons(RELEASE_YAML))
        self.assertTrue(fs.release_reasons("on: push\njobs:\n  a:\n    steps:\n      - run: gh release create v1\n"))
        self.assertTrue(fs.release_reasons("on: push\njobs:\n  a:\n    steps:\n      - uses: softprops/action-gh-release@v2\n"))
        self.assertEqual(fs.release_reasons(PLAIN_YAML), [])

    def test_only_raw_github_files_are_fetched(self):
        with self.assertRaises(ValueError):
            fs.fetch_raw("https://example.com/x.yml")
        with self.assertRaises(ValueError):
            fs.fetch_raw("http://raw.githubusercontent.com/x.yml")

    def test_a_workflow_with_a_download_url_elsewhere_is_ignored(self):
        clock = Clock()
        world = World(clock)
        world.get = lambda path: ApiResult(path, True, status=200, data=[{"type": "file", "name": "a.yml", "download_url": "https://evil.example/a.yml"}])
        s = sampler(world, clock)
        self.assertEqual(s.screen("acme-demo/x", {"default_branch": "main"}), "no_release")


class CommandLineTests(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, timeout=60)

    def test_help_and_bad_arguments_need_no_network(self):
        out = self.run_script("--help")
        self.assertEqual(out.returncode, 0)
        self.assertIn("--show-names", out.stdout)
        self.assertEqual(self.run_script("--n", "50").returncode, 2)  # --seed is required (argparse exits 2)
        bad = self.run_script("--n", "3", "--seed", "x")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("--n must be between", bad.stderr)

    def test_main_refuses_to_start_without_a_login(self):
        from ajar import access
        picked = access.Access("anonymous", lambda path: None)
        stderr = io.StringIO()
        original = access.pick
        access.pick = lambda *a, **k: picked
        try:
            with contextlib.redirect_stderr(stderr):
                code = fs.main(["--n", "8", "--seed", "x"])
        finally:
            access.pick = original
        self.assertEqual(code, 2)
        self.assertIn("no login", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
