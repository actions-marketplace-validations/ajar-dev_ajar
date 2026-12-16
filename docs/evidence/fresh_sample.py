#!/usr/bin/env python3
"""Draws a NEW random sample of public GitHub repositories with the criteria of the 200-repository
measurement (docs/evidence/200-repos.md), reads each one with `ajar check` (read-only), and prints the totals (with --show-names, also each sampled repository and its three answers, on the terminal of whoever runs it only).

    python3 docs/evidence/fresh_sample.py --n 50 --seed 20261214
    python3 docs/evidence/fresh_sample.py --n 50 --seed 20261214 --show-names   # also prints the names, to your terminal only

What it does, in order (the same method as the published sample):
  1. Search: `is:public fork:false archived:false pushed:>2026-08-01` plus one of four star bands
     (100-999, 1,000-4,999, 5,000-19,999, 20,000 or more). `--n` is split evenly over the bands.
  2. The two lower bands: creation days drawn at random (from the seed) between 2008-01-01 and yesterday, each
     drawn day taken whole. The two upper bands: the whole population, listed by creation-date ranges.
  3. The candidates of each band are shuffled with the seed and screened in that order until the band's share
     is full. A repository counts when a workflow file on its default branch has a release signal (a `release`
     trigger, `push` with `tags`, `gh release create/upload`, semantic-release, goreleaser, jreleaser, or a
     release action from a fixed list).
  4. Each repository of the sample is read with `ajar check OWNER/REPO --json` and the answers for the role
     Write are counted with the definitions of 200_repos_totals.py: publish a GitHub Release, push straight to
     the default branch, and reach a secret or credential without approval. What could not be read is
     "not_confirmed", never counted as safe; a check that failed counts as not_confirmed on all three.

Read-only: every request is a GET (`gh api`, or GITHUB_TOKEN / GH_TOKEN, chosen by ajar.access; the token is never
printed). Nothing is written to disk and no name is printed unless you pass --show-names. The same seed on the same
day gives the same drawing only if GitHub's search index is unchanged; the printed SHA-256 of the sorted list of
names (same format as 200-repos.md) lets two people confirm they drew the same repositories without sharing names.

Cost: about 23 core API calls per repository for the check (29/11/2026: mean 22.8, maximum 276 in one repository with
hundreds of environments) plus 1 per screened candidate, and about 2 to 3 screened candidates per repository in the
sample; search calls have their own limit (30 per minute with a login) and are paced. 50 repositories took
about 1,500 core calls and 20 to 30 minutes. When a limit is reached the script waits for the reset and goes on.
It needs a login (`gh auth login`) or GITHUB_TOKEN: with no token, 60 calls per hour would not be enough.

Exit codes: 0 done, 2 cannot start (arguments, no login, ajar missing), 3 stopped by GitHub (no totals are printed).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import random
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

FILTERS_TEMPLATE = "pushed:>{pushed} fork:false archived:false is:public"
PUSHED_AFTER = "2026-08-01"
STRATA = [("s1_100-999", "stars:100..999", "days", "100-999"),
          ("s2_1000-4999", "stars:1000..4999", "days", "1k-4.9k"),
          ("s3_5000-19999", "stars:5000..19999", "enum", "5k-20k"),
          ("s4_20000+", "stars:>=20000", "enum", ">20k")]
POOL_PER_SLOT = {"s1_100-999": 12, "s2_1000-4999": 8}  # candidates drawn per repository wanted (600/50 and 400/50)
DAY_START = dt.date(2008, 1, 1)
MAX_DAYS = 800          # a stop for a band whose days are almost all empty
MAX_TRIES = 6
MAX_WAITS = 12          # consecutive limit waits before giving up
CHECK_CALLS = 23        # for the estimate printed at the start
RAW_HOST = "raw.githubusercontent.com"
NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

# the failure kinds of ajar.api (a test keeps these equal)
KIND_MISSING, KIND_AUTH, KIND_RATE, KIND_NETWORK = "gh_missing", "gh_not_logged_in", "rate_limited", "network"
FATAL_SETUP = {KIND_MISSING, KIND_AUTH}


class Stopped(Exception):
    """GitHub stopped the run in a way that waiting does not fix."""


# ---- release workflow detection (the fixed criterion of the 29/11 sample) ----
RELEASE_ACTIONS = [
    "softprops/action-gh-release", "ncipollo/release-action", "actions/create-release",
    "actions/upload-release-asset", "svenstaro/upload-release-action",
    "marvinpinto/action-automatic-releases", "taiki-e/create-gh-release-action",
    "taiki-e/upload-rust-binary-action", "goreleaser/goreleaser-action",
    "googleapis/release-please-action", "google-github-actions/release-please-action",
    "changesets/action", "cycjimmy/semantic-release-action", "jreleaser/release-action",
    "tauri-apps/tauri-action", "anothrnick/github-tag-action",
]
TEXT_PATTERNS = [r"\bgh\s+release\s+(create|upload)\b", r"\bsemantic-release\b", r"\bgoreleaser\s+release\b",
                 r"\bjreleaser\b"]


def _triggers(doc):
    if not isinstance(doc, dict):
        return {}
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {k: None for k in on if isinstance(k, str)}
    if isinstance(on, dict):
        return on
    return {}


def release_reasons(text: str) -> list[str]:
    import yaml  # PyYAML, the one dependency of ajar-cli
    reasons = []
    try:
        doc = yaml.safe_load(text)
    except Exception:
        doc = None
    triggers = _triggers(doc)
    if "release" in triggers:
        reasons.append("trigger:release")
    push = triggers.get("push")
    if isinstance(push, dict) and ("tags" in push or "tags-ignore" in push):
        reasons.append("trigger:push-tags")
    low = text.lower()
    reasons += ["action:" + a for a in RELEASE_ACTIONS if a in low]
    reasons += ["text:" + p for p in TEXT_PATTERNS if re.search(p, text)]
    return reasons


# ---- the answers, with the definitions of 200_repos_totals.py ----
def load_totals():
    spec = importlib.util.spec_from_file_location("totals_200", HERE / "200_repos_totals.py")
    module = importlib.util.module_from_spec(spec)
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # no __pycache__ inside docs/evidence
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def _answer(statuses) -> str:
    """yes if any path needs no approval; else not_confirmed if any was unreadable; else no."""
    if "yes" in statuses:
        return "yes"
    if not statuses or "unknown" in statuses or any(s not in ("no", "gated") for s in statuses):
        return "not_confirmed"
    return "no"


def classify(result) -> dict:
    """The three answers for the role Write from `ajar check --json`; a failed or odd result is not_confirmed."""
    unconfirmed = {"create_github_release": "not_confirmed", "push_default_branch": "not_confirmed",
                   "reach_credential": "not_confirmed"}
    try:
        if not result.get("ok"):
            return unconfirmed
        caps = {c["id"]: c["status"] for c in result["roles"]["write"]["capabilities"]}
    except (AttributeError, KeyError, TypeError):
        return unconfirmed
    return {"create_github_release": _answer([caps.get("create_github_release", "unknown")]),
            "push_default_branch": _answer([caps.get("push_default_branch", "unknown")]),
            "reach_credential": _answer([caps.get("read_repo_secrets", "unknown"),
                                         caps.get("run_credentialed_workflow", "unknown")])}


def names_sha256(names) -> str:
    text = "".join(f"{n.lower()}\n" for n in sorted({n.lower() for n in names}, key=lambda s: s.encode()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def shares(n: int) -> list[int]:
    """`n` over the four bands, the first ones taking the remainder (50 -> 13, 13, 12, 12)."""
    return [n // 4 + (1 if i < n % 4 else 0) for i in range(4)]


class Sampler:
    def __init__(self, get, fetch_text, run_check, sleep=time.sleep, clock=time.time, log=None,
                 pushed=PUSHED_AFTER, today=None):
        self.get, self.fetch_text, self.run_check = get, fetch_text, run_check
        self.sleep, self.clock = sleep, clock
        self.log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        self.filters = FILTERS_TEMPLATE.format(pushed=pushed)
        self.day_end = (today or dt.datetime.now(dt.timezone.utc).date()) - dt.timedelta(days=1)
        self.calls = {"core": 0, "search": 0}
        self.check_calls = 0
        self.check_calls_known = 0
        self.waited = 0.0
        self.truncated = 0
        self._last_search = None
        self.search_gap = 2.2
        self.core_floor = 200

    # -- one request, with waiting for the limit --
    def request(self, path, params=None, search=False):
        """(status, data); data is None for a 404 or another answer that is not a failure of the run."""
        url = path + ("?" + urlencode(params) if params else "")
        bucket = "search" if search else "core"
        waits = 0
        failures = 0
        while True:
            if search:
                self._pace_search()
            result = self.get(url)
            self.calls[bucket] += 1
            if result.ok:
                return result.status or 200, result.data
            kind = getattr(result, "kind", None)
            if kind == KIND_RATE:
                waits += 1
                if waits > MAX_WAITS:
                    raise Stopped("GitHub kept refusing after repeated waits for the limit to reset")
                self.wait_for_reset(bucket)
                continue
            if kind in FATAL_SETUP or result.status == 401:
                raise Stopped("GitHub does not accept the login (gh auth login, or check GITHUB_TOKEN)")
            if result.status and result.status < 500:
                return result.status, None
            failures += 1  # network, timeout, 5xx
            if failures >= MAX_TRIES:
                raise Stopped("GitHub could not be reached after several tries")
            self._sleep(5 * failures)

    def _sleep(self, seconds):
        self.sleep(seconds)
        self.waited += seconds

    def _pace_search(self):
        if self._last_search is not None:
            gap = self.search_gap - (self.clock() - self._last_search)
            if gap > 0:
                self.sleep(gap)
        self._last_search = self.clock()

    def limits(self):
        result = self.get("rate_limit")  # costs no quota
        if not result.ok:
            return {}
        return (result.data or {}).get("resources") or {}

    def wait_for_reset(self, bucket):
        info = self.limits().get(bucket) or {}
        reset = info.get("reset")
        seconds = max(0, reset - self.clock()) + 5 if isinstance(reset, (int, float)) else (65 if bucket == "search" else 120)
        seconds = min(seconds, 3700)
        self.log(f"GitHub limit reached ({bucket}); waiting {int(seconds)} s for the reset, then continuing")
        self._sleep(seconds)
        self._last_search = None

    def core_remaining(self):
        """Calls left (waits for the reset first when fewer than the floor are left); None if unreadable."""
        core = self.limits().get("core") or {}
        remaining = core.get("remaining")
        if not isinstance(remaining, int):
            return None
        if remaining < min(self.core_floor, max(1, (core.get("limit") or 0) // 2)):
            self.wait_for_reset("core")
            core = self.limits().get("core") or {}
            remaining = core.get("remaining") if isinstance(core.get("remaining"), int) else None
        return remaining

    def setup_pacing(self):
        resources = self.limits()
        limit = (resources.get("search") or {}).get("limit")
        if isinstance(limit, int) and limit > 0:
            self.search_gap = 60 / limit + 0.2
        return (resources.get("core") or {}).get("limit")

    # -- search --
    def search_all(self, query):
        items, page, incomplete = [], 1, False
        while True:
            status, data = self.request("search/repositories", {"q": query, "per_page": 100, "page": page}, search=True)
            if status != 200 or not isinstance(data, dict):
                raise Stopped(f"the search was refused (HTTP {status})")
            total = data.get("total_count", 0)
            incomplete |= bool(data.get("incomplete_results"))
            items += data.get("items") or []
            if len(items) >= min(total, 1000) or not data.get("items"):
                return total, items, incomplete
            page += 1

    def enum_range(self, stars, first, last, found):
        query = f"{stars} created:{first.isoformat()}..{last.isoformat()} {self.filters}"
        status, data = self.request("search/repositories", {"q": query, "per_page": 1}, search=True)
        if status != 200 or not isinstance(data, dict):
            raise Stopped(f"the search was refused (HTTP {status})")
        count = data.get("total_count", 0)
        if count >= 1000 and first < last:
            middle = first + (last - first) // 2
            self.enum_range(stars, first, middle, found)
            self.enum_range(stars, middle + dt.timedelta(days=1), last, found)
            return
        if count == 0:
            return
        total, items, incomplete = self.search_all(query)
        if incomplete or total > len(items):
            self.truncated += 1
        found.extend(items)

    def build_pool(self, name, stars, mode, wanted, seed):
        found = []
        if mode == "enum":
            self.enum_range(stars, dt.date(2000, 1, 1), self.day_end, found)
        else:
            rng = random.Random(f"{seed}-{name}-days")
            days = list(range((self.day_end - DAY_START).days + 1))
            rng.shuffle(days)
            target = POOL_PER_SLOT[name] * wanted
            seen = set()
            for count, index in enumerate(days):
                if len(seen) >= target or count >= MAX_DAYS:
                    break
                query = f"{stars} created:{(DAY_START + dt.timedelta(days=index)).isoformat()} {self.filters}"
                _, items, incomplete = self.search_all(query)
                if incomplete:
                    self.truncated += 1
                found.extend(items)
                seen.update(i["full_name"] for i in items)
        pool = {}
        for item in found:
            if NAME.match(item.get("full_name", "")):
                pool[item["full_name"]] = {"owner_type": (item.get("owner") or {}).get("type"),
                                           "default_branch": item.get("default_branch") or "HEAD"}
        return pool

    # -- screening --
    def screen(self, name, info):
        """('release' | 'no_release' | 'no_workflows' | 'unreadable') for one candidate."""
        status, data = self.request(f"repos/{name}/contents/.github/workflows", {"ref": info["default_branch"]})
        if status == 404:
            return "no_workflows"
        if status != 200 or not isinstance(data, list):
            return "unreadable"
        for entry in data:
            if entry.get("type") != "file" or not re.search(r"\.ya?ml$", entry.get("name", "")):
                continue
            url = entry.get("download_url") or ""
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.hostname != RAW_HOST:
                continue
            try:
                text = self.fetch_text(url)
            except (OSError, ValueError):
                continue
            if text and release_reasons(text):
                return "release"
        return "no_release"

    # -- the whole run --
    def run(self, n, seed):
        started = self.clock()
        funnel = {"candidates": 0, "screened": 0, "with_workflows": 0, "release": 0, "unreadable": 0, "short": 0}
        picked = []  # (name, band label)
        for (name, stars, mode, label), wanted in zip(STRATA, shares(n)):
            if wanted == 0:
                continue
            pool = self.build_pool(name, stars, mode, wanted, seed)
            order = sorted(pool)
            random.Random(f"{seed}-{name}-order").shuffle(order)
            funnel["candidates"] += len(order)
            self.log(f"band {label}: {len(order)} candidates, wanting {wanted}")
            chosen = 0
            for candidate in order:
                if chosen >= wanted:
                    break
                funnel["screened"] += 1
                verdict = self.screen(candidate, pool[candidate])
                if verdict != "no_workflows" and verdict != "unreadable":
                    funnel["with_workflows"] += 1
                if verdict == "unreadable":
                    funnel["unreadable"] += 1
                if verdict == "release":
                    funnel["release"] += 1
                    chosen += 1
                    picked.append((candidate, label))
            funnel["short"] += wanted - chosen
            self.log(f"band {label}: {chosen} of {wanted} found after screening")
        rows, failures = [], 0
        for index, (name, label) in enumerate(picked, 1):
            answers, failed = self.read(name)
            failures += failed
            rows.append({"name": name, "stars_band": label, **answers})
            self.log(f"checked {index} of {len(picked)}")
        return {"rows": rows, "funnel": funnel, "failures": failures, "elapsed": self.clock() - started}

    def read(self, name):
        """(answers, 1 if the check failed): the check, waiting for the limit and trying again when it is hit."""
        result = None
        for _ in range(3):
            before = self.core_remaining()
            result = self.run_check(name)
            after = (self.limits().get("core") or {}).get("remaining")
            error = None if (result or {}).get("ok") else ((result or {}).get("error") or {}).get("kind")
            if isinstance(before, int) and isinstance(after, int) and before >= after:
                self.check_calls += before - after
                self.check_calls_known += 1
            if error != KIND_RATE:
                break
            self.wait_for_reset("core")
        failed = 0 if (result or {}).get("ok") else 1
        return classify(result), failed


def report(outcome, n, seed, today, version, show_names=False, totals=None) -> str:
    totals = totals or load_totals()
    rows, funnel = outcome["rows"], outcome["funnel"]
    import io
    import contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        print(f"Fresh sample of public repositories, role Write, read-only (ajar-cli {version})")
        print(f"date (UTC): {today.isoformat()}   seed: {seed}   requested: {n}   in the sample: {len(rows)}")
        print(f"search: {FILTERS_TEMPLATE.format(pushed=PUSHED_AFTER)} + star band (100-999, 1,000-4,999, 5,000-19,999, 20,000+)")
        print(f"funnel: {funnel['candidates']} candidates, {funnel['screened']} screened, {funnel['with_workflows']} with workflows, "
              f"{funnel['release']} with a release workflow, {len(rows)} in the sample"
              + (f"; {funnel['unreadable']} candidates could not be screened" if funnel["unreadable"] else "")
              + (f"; {funnel['short']} places not filled (candidates ran out)" if funnel["short"] else ""))
        print(f"read failures: {outcome['failures']} (counted as not_confirmed on all three)")
        print(f"names: SHA-256 of the sorted owner/repo list {names_sha256(r['name'] for r in rows)}"
              + ("" if show_names else " (names not shown)"))
        print()
        table_rows = [{k: r[k] for k in ("stars_band", "create_github_release", "push_default_branch", "reach_credential")} for r in rows]
        totals.table(table_rows, "All repositories")
        for band in totals.BANDS:
            part = [r for r in table_rows if r["stars_band"] == band]
            if part:
                print()
                totals.table(part, f"Stars {band} ({len(part)} rows)")
        print()
        if rows:
            for column, text in totals.CAPABILITIES:
                yes = sum(1 for r in rows if r[column] == "yes")
                print(f"{yes:>4} of {len(rows)} ({yes / len(rows):.1%}): {text}")
        print()
        minutes = outcome["elapsed"] / 60
        per_check = (f"{outcome['check_calls'] / outcome['check_calls_known']:.1f} per check"
                     if outcome.get("check_calls_known") else "per-check calls not measured")
        print(f"calls: {outcome['core_calls']} core ({outcome['check_calls']} inside the checks, {per_check}; "
              f"{outcome['screen_calls']} for screening), {outcome['search_calls']} search; "
              f"time: {minutes:.0f} min, {outcome['waited'] / 60:.0f} min of it waiting for GitHub's limits")
        if outcome.get("truncated"):
            print(f"warning: {outcome['truncated']} search results were cut off by GitHub (incomplete or over 1,000); the drawing is not exact")
        if show_names:
            print()
            print("Names (printed because --show-names was given; this script writes nothing to disk):")
            for r in sorted(rows, key=lambda r: r["name"].lower()):
                print(f"  {r['name']}  band {r['stars_band']}  release={r['create_github_release']}  "
                      f"push={r['push_default_branch']}  credential={r['reach_credential']}")
    return out.getvalue()


# ---- the real world: gh / token, the ajar command, raw files ----
def fetch_raw(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != RAW_HOST:
        raise ValueError("only public raw files")
    request = urllib.request.Request(url, headers={"User-Agent": "ajar-fresh-sample"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(2_000_000).decode("utf-8", "replace")


def ajar_check(name: str) -> dict:
    cwd = ROOT if (ROOT / "ajar" / "__init__.py").exists() else None
    try:
        proc = subprocess.run([sys.executable, "-m", "ajar", "check", name, "--json"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=900, cwd=cwd)
        return json.loads(proc.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return {"ok": False, "error": {"kind": "no_json"}}


def parse(argv):
    p = argparse.ArgumentParser(description="Draw a new sample with the criteria of the 200-repository measurement and print totals only.")
    p.add_argument("--n", type=int, default=50, help="repositories in the sample, split over four star bands (default 50)")
    p.add_argument("--seed", required=True, help="seed of the drawing (any text or number)")
    p.add_argument("--show-names", action="store_true", help="also print owner/repo and the three answers to your terminal (never saved)")
    return p.parse_args(argv)


def main(argv) -> int:
    args = parse(argv)
    if not 4 <= args.n <= 400:
        print("--n must be between 4 and 400", file=sys.stderr)
        return 2
    if (ROOT / "ajar" / "__init__.py").exists():
        sys.path.insert(0, str(ROOT))
    try:
        from ajar import __version__, access
        import yaml  # noqa: F401
    except ImportError as exc:
        print(f"cannot start: {exc}. Install ajar-cli (python3 -m pip install ajar-cli) or run this from a checkout.", file=sys.stderr)
        return 2
    picked = access.pick()
    if picked.mode == "anonymous":
        print("cannot start: no login. Run gh auth login or set GITHUB_TOKEN (60 calls per hour would not be enough).", file=sys.stderr)
        return 2
    if picked.note:
        print(picked.note, file=sys.stderr)
    sampler = Sampler(picked.get, fetch_raw, ajar_check)
    core_limit = sampler.setup_pacing()
    estimate = args.n * (CHECK_CALLS + 3)
    print(f"about {estimate} core calls for {args.n} repositories (core limit: {core_limit or 'unknown'} per hour); "
          "the script waits for the reset when the limit is reached. Nothing is written to disk.", file=sys.stderr)
    today = dt.datetime.now(dt.timezone.utc).date()
    try:
        outcome = sampler.run(args.n, args.seed)
    except Stopped as exc:
        print(f"stopped: {exc}. No totals printed.", file=sys.stderr)
        return 3
    outcome.update({"core_calls": sampler.calls["core"] + sampler.check_calls, "check_calls": sampler.check_calls,
                    "check_calls_known": sampler.check_calls_known, "screen_calls": sampler.calls["core"],
                    "search_calls": sampler.calls["search"], "waited": sampler.waited, "truncated": sampler.truncated})
    print(report(outcome, args.n, args.seed, today, __version__, args.show_names), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
