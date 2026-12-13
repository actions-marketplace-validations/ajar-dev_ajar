"""Apply the recommended protections, and undo them. No printing, no input, no exiting.

The terminal (cli.py) shows the plan, asks for the typed confirmation and only then calls `execute`.
What is applied is exactly the check's own recommendation for the repository, read again right
before: items already in place are skipped, and nothing outside the plan is ever sent. Ajar never
touches workflow files or secrets: moving a secret into the environment and pointing the job at it
stay with the maintainer, as manual steps (with a suggested workflow patch to review).

Every write goes through `write_api.guarded`; every successful write is added to the undo record
before the next one is sent, so a failure in the middle leaves an exact record of what was done.
"""
from __future__ import annotations

import base64
import binascii
import copy
import difflib
import json
import re
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import quote

from .api import FATAL_KINDS, ApiResult, gh_get, preflight
from .capabilities import ROLES, ruleset_patterns, version_tag_patterns
from .core import EXIT_REPO, EXIT_USAGE, check_repository, failure_from_api
from .output import build_error
from .reader import REPO_RE
from .recommend import (DEFAULT_INTENT, DONE, MISSING, SIMULATED_ENV, UNCONFIRMED,  # noqa: F401 (re-exported)
                        _job_uses_environment, _secret_in_environment, _secret_off_repository, _step_state,
                        manual_state, recommend)
from .write_api import WriteRefused, gh_send, guarded

PREFIX = "ajar: "
NAME_DEFAULT_BRANCH = "ajar: protect default branch"
NAME_TAGS = "ajar: protect release tags"
ENVIRONMENT = SIMULATED_ENV
ADMIN_ROLE_ID = 5  # base role "admin" as a ruleset bypass actor
MAX_REVIEWERS = 6
UNDO_FORMAT = "ajar-undo"
UNDO_VERSION = 1
CUSTOM_POLICY = {"protected_branches": False, "custom_branch_policies": True}

EXIT_CANCELLED = 1
EXIT_NOT_ADMIN = 9
EXIT_WRITE_FAILED = 10
EXIT_NOT_ON_PLAN = 11

ORDER = ("default_branch_ruleset", "tag_ruleset", "move_secrets_to_environment", "immutable_releases")
SKIP_LABELS = {
    "default_branch_ruleset": "default branch ruleset: the check finds the default branch already needs an approved pull request",
    "tag_ruleset": "tag ruleset: the check finds version tags already restricted",
    "move_secrets_to_environment": "environment with a required reviewer: the check finds no credentialed job without one",
    "immutable_releases": "immutable releases: already on, or the check finds no release asset it would protect",
}
CAP_LABELS = {
    "run_release_automation": "run the release automation with its credential",
    "run_credentialed_workflow": "run a workflow that holds a credential",
    "read_repo_secrets": "read repository secrets through a workflow",
    "push_default_branch": "push to the default branch",
    "land_without_approval": "land code on the default branch with no approval",
    "create_tags": "create version tags",
    "create_github_release": "publish a GitHub Release",
    "replace_release_assets": "replace assets of published releases",
}


def confirm_text(repo: str) -> str:
    return f"apply {repo}"


def undo_confirm_text(repo: str) -> str:
    return f"undo {repo}"


IMMUTABLE_CONFIRM = "immutable"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fail(kind: str, message: str, code: int, repo: str | None = None) -> dict:
    return build_error(kind, message, code, repo)


def check_access(repo: str, get=gh_get) -> dict:
    """gh works, the repository exists, and the logged-in account is an admin of it.

    Returns {"ok": True, "user_id": ..., "meta": ...} or an error object. The login is never kept.
    """
    if not isinstance(repo, str) or not REPO_RE.fullmatch(repo):
        return _fail("invalid_repository", f"invalid repository: {repo!r} (use OWNER/REPO)", EXIT_USAGE, None)
    check = preflight(get)
    if not check.ok and check.kind in FATAL_KINDS:
        return build_error(*failure_from_api(check, repo, get), repo)
    user = get("user")
    if not user.ok or not isinstance(user.data, dict) or not isinstance(user.data.get("id"), int):
        if user.kind in FATAL_KINDS:
            return build_error(*failure_from_api(user, repo, get), repo)
        return _fail("no_user", "Could not read which account gh is logged in as, so nothing was changed.",
                     EXIT_NOT_ADMIN, repo)
    meta = get(f"repos/{repo}")
    if not meta.ok:
        if meta.kind in FATAL_KINDS:
            return build_error(*failure_from_api(meta, repo, get), repo)
        return _fail("not_found", f"Repository {repo} was not found, or this gh account cannot see it. "
                     "Nothing was changed.", EXIT_REPO, repo)
    data = meta.data or {}
    canonical = data.get("full_name")
    if not isinstance(canonical, str) or not REPO_RE.fullmatch(canonical):
        return _fail("repository_name_unconfirmed", f"GitHub did not say what {repo} is called now, and Ajar does not "
                     "write to a name it could not confirm. Nothing was changed.", EXIT_REPO, repo)
    if canonical.lower() != repo.lower():
        return _fail("repository_renamed", f"{repo} is now called {canonical}. GitHub redirects the old name, and "
                     f"Ajar does not write through a redirect. Use the current name, {canonical}. "
                     "Nothing was changed.", EXIT_REPO, repo)
    if (data.get("permissions") or {}).get("admin") is not True:
        return _fail("not_admin", f"The account logged in to gh is not an admin of {repo}. Only an admin can add "
                     "rulesets, environments and immutable releases, so nothing was changed. "
                     "Run this as a repository admin, or send the plan (ajar apply --plan) to one.",
                     EXIT_NOT_ADMIN, repo)
    if data.get("archived"):
        return _fail("archived", f"{repo} is archived, so it cannot be changed. Nothing was changed.", EXIT_REPO, repo)
    return {"ok": True, "user_id": user.data["id"], "meta": data}


# --- the plan ----------------------------------------------------------------------------------------------

def _changes(snapshot: dict, intent: str) -> list[tuple[dict, str]]:
    """(change, role it was measured for), in a fixed order, with no repeated id."""
    rec = recommend(snapshot, intent)
    covering = rec["smallest_role_covering_request"]
    found: dict[str, tuple[dict, str]] = {}
    for change in rec["config_changes"]:
        found.setdefault(change["id"], (change, covering))
    for change in rec["protections_if_raised"]:
        found.setdefault(change["id"], (change, "write"))
    return [found[i] for i in ORDER if i in found]


def _why(change: dict, role: str) -> str:
    effects = change.get("effects") or []
    if not effects:
        return "lowers no status in the report on its own; it is part of the recommended protections"
    parts = [f'{CAP_LABELS.get(e["id"], e["summary"])} ({e["before"]} -> {e["after"]})' for e in effects]
    return f"for {role}, closes: " + "; ".join(parts)


def _ruleset_restore_body(detail: dict) -> dict:
    body = {key: copy.deepcopy(detail.get(key)) for key in ("name", "target", "enforcement", "conditions",
                                                             "rules", "bypass_actors")}
    if body["bypass_actors"] is None:
        body["bypass_actors"] = []
    return body


def same_ruleset_settings(detail: dict, body: dict) -> bool:
    """Does a ruleset read from GitHub already do everything `body` asks? Extra fields GitHub adds are ignored."""
    def ref_names(data):
        names = ((data.get("conditions") or {}).get("ref_name") or {})
        return sorted(names.get("include") or []), sorted(names.get("exclude") or [])

    def rules(data):
        return {r.get("type"): r.get("parameters") or {} for r in data.get("rules") or []}

    def actors(data):
        return sorted((a.get("actor_type"), a.get("actor_id"), a.get("bypass_mode")) for a in data.get("bypass_actors") or [])

    if detail.get("enforcement") != body["enforcement"] or detail.get("target") != body["target"]:
        return False
    if ref_names(detail) != ref_names(body) or actors(detail) != actors(body):
        return False
    have, want = rules(detail), rules(body)
    return set(have) == set(want) and all(have[t].get(k) == v for t, params in want.items() for k, v in params.items())


ADMIN_BYPASS = [{"actor_id": ADMIN_ROLE_ID, "actor_type": "RepositoryRole", "bypass_mode": "always"}]


def default_branch_body() -> dict:
    return {
        "name": NAME_DEFAULT_BRANCH, "target": "branch", "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "rules": [{"type": "pull_request", "parameters": {
            "required_approving_review_count": 1, "dismiss_stale_reviews_on_push": True,
            "require_code_owner_review": False, "require_last_push_approval": True,
            "required_review_thread_resolution": False}}],
        "bypass_actors": copy.deepcopy(ADMIN_BYPASS),
    }


def tag_body(patterns: list[str]) -> dict:
    return {
        "name": NAME_TAGS, "target": "tag", "enforcement": "active",
        "conditions": {"ref_name": {"include": [f"refs/tags/{p}" for p in patterns], "exclude": []}},
        "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
        "bypass_actors": copy.deepcopy(ADMIN_BYPASS),
    }


def _ruleset_step(repo, snapshot, get, change_id, body, what_new, what_update, why):
    base = f"repos/{repo}/rulesets"
    if snapshot.get("rulesets") is None:
        return None, "rulesets could not be read, and Ajar does not write what it could not read first"
    existing = next((r for r in snapshot["rulesets"] if r.get("name") == body["name"]
                     and r.get("source_type") in (None, "Repository")), None)
    if existing is None:
        return {"id": change_id, "action": "create", "what": what_new, "why": why,
                "method": "POST", "path": base, "body": body, "reversible": True,
                "reversible_text": "yes: ajar undo deletes this ruleset"}, None
    detail = get(f"{base}/{existing['id']}")
    if not detail.ok or not isinstance(detail.data, dict):
        return None, (f'ruleset "{body["name"]}" exists but its settings could not be read, so a change '
                      "could not be undone; nothing planned for it")
    if same_ruleset_settings(detail.data, body):
        return None, f'ruleset "{body["name"]}" already exists with these settings (skipped)'
    return {"id": change_id, "action": "update", "what": what_update, "why": why,
            "method": "PUT", "path": f"{base}/{existing['id']}", "body": body, "ruleset_id": existing["id"],
            "previous": _ruleset_restore_body(detail.data), "reversible": True,
            "reversible_text": "yes: ajar undo puts back its previous settings"}, None


def environment_body(raw: dict | None) -> dict:
    """The PUT body that keeps an environment exactly as `raw` (a GET of it) shows; None: a new one."""
    raw = raw or {}
    reviewers, prevent, wait = [], False, 0
    for rule in raw.get("protection_rules") or []:
        if rule.get("type") == "required_reviewers":
            prevent = bool(rule.get("prevent_self_review"))
            reviewers += [{"type": r.get("type"), "id": (r.get("reviewer") or {}).get("id")}
                          for r in rule.get("reviewers") or []]
        elif rule.get("type") == "wait_timer":
            wait = rule.get("wait_timer") or 0
    policy = raw.get("deployment_branch_policy")
    if policy is not None:
        policy = {"protected_branches": bool(policy.get("protected_branches")),
                  "custom_branch_policies": bool(policy.get("custom_branch_policies"))}
    return {"wait_timer": wait, "prevent_self_review": prevent, "reviewers": reviewers or None,
            "deployment_branch_policy": policy,
            "can_admins_bypass": raw.get("can_admins_bypass", True) if raw else True}


def deployment_policies(snapshot: dict) -> list[dict]:
    """Where the environment may deploy from: the default branch (which the plan protects) and the version tags
    (which the tag ruleset protects). GitHub cannot combine "protected branches only" with tag rules, so the
    protected refs are named one by one."""
    branch = snapshot["repo"]["default_branch"]
    tags = ruleset_patterns(version_tag_patterns(snapshot))
    return [{"name": branch, "type": "branch"}] + [{"name": t, "type": "tag"} for t in tags]


def _policies_text(policies: list[dict]) -> str:
    branches = [p["name"] for p in policies if p["type"] == "branch"]
    tags = [p["name"] for p in policies if p["type"] == "tag"]
    parts = ([f"branch {', '.join(branches)}"] if branches else []) + ([f"tags {', '.join(tags)}"] if tags else [])
    return " and ".join(parts)


def _environment_step(repo, snapshot, get, user_id, why):
    if snapshot.get("environments") is None:
        return None, "environments could not be read, and Ajar does not write what it could not read first"
    path = f"repos/{repo}/environments/{quote(ENVIRONMENT, safe='')}"
    wanted = deployment_policies(snapshot)
    exists = any(e["name"] == ENVIRONMENT for e in snapshot["environments"])
    if not exists:
        body = environment_body(None)
        body.update(reviewers=[{"type": "User", "id": user_id}], prevent_self_review=True,
                    deployment_branch_policy=dict(CUSTOM_POLICY))
        return {"id": "move_secrets_to_environment", "action": "create",
                "what": (f'create environment "{ENVIRONMENT}" with you (the gh account) as required reviewer and '
                         f"self-review prevented, deployable only from the protected refs ({_policies_text(wanted)}); "
                         "admins keep their bypass, so you can still run your own releases"),
                "why": why, "method": "PUT", "path": path, "body": body, "environment": ENVIRONMENT,
                "policies": wanted, "reversible": True,
                "reversible_text": "yes: ajar undo deletes the environment (its branch and tag rules go with it), "
                                   "unless it holds secrets by then (then it stays, and you decide)"}, None
    raw = get(path)
    if not raw.ok or not isinstance(raw.data, dict):
        return None, f'environment "{ENVIRONMENT}" exists but could not be read; nothing planned for it'
    previous = environment_body(raw.data)
    policy = previous["deployment_branch_policy"]
    notes, add = [], []
    if policy is None:
        add = wanted
    elif policy["protected_branches"]:
        notes.append("its deployments stay limited to protected branches, as they are")
    else:
        listed = get(f"{path}/deployment-branch-policies?per_page=100", paginate=True)
        if not listed.ok or not isinstance(listed.data, dict):
            return None, (f'environment "{ENVIRONMENT}" limits branches and tags, but those rules could not be read; '
                          "nothing planned for it")
        have = {(p.get("name"), p.get("type") or "branch") for p in listed.data.get("branch_policies") or []}
        add = [p for p in wanted if (p["name"], p["type"]) not in have]
    reviewers = list(previous["reviewers"] or [])
    has_me = any(r.get("type") == "User" and r.get("id") == user_id for r in reviewers)
    if has_me and previous["prevent_self_review"] and not add:
        return None, (f'environment "{ENVIRONMENT}" already has you as required reviewer with self-review '
                      "prevented, and limits where it deploys from (skipped)")
    if not has_me and len(reviewers) >= MAX_REVIEWERS:
        return None, f'environment "{ENVIRONMENT}" already has {MAX_REVIEWERS} reviewers, the most GitHub allows'
    body = copy.deepcopy(previous)
    body.update(reviewers=reviewers + ([] if has_me else [{"type": "User", "id": user_id}]), prevent_self_review=True)
    if policy is None:
        body["deployment_branch_policy"] = dict(CUSTOM_POLICY)
    if add:
        notes.append(f"deployments allowed only from {_policies_text(add)}" if policy is None
                     else f"adds {_policies_text(add)} to the branches and tags it may deploy from")
    return {"id": "move_secrets_to_environment", "action": "update",
            "what": (f'add you (the gh account) as required reviewer to the existing environment "{ENVIRONMENT}" '
                     "and prevent self-review" + "".join(f"; {n}" for n in notes) +
                     "; its other rules stay as they are"),
            "why": why, "method": "PUT", "path": path, "body": body, "environment": ENVIRONMENT,
            "policies": add, "previous": previous, "reversible": True,
            "reversible_text": ("yes: ajar undo puts back its previous reviewers and rules"
                                + (" and removes the branch and tag rules it added" if add else ""))}, None


def _immutable_step(repo, snapshot, why):
    setting = snapshot.get("immutable_releases")
    if setting is None:
        return None, "immutable releases: its current state could not be read (needs admin), so it is not planned"
    if setting.get("enabled"):
        return None, "immutable releases: already on (skipped)"
    return {"id": "immutable_releases", "action": "enable",
            "what": "turn on immutable releases: the tag and assets of releases published from now on cannot change",
            "why": why, "method": "PUT", "path": f"repos/{repo}/immutable-releases", "body": None,
            "reversible": False,
            "reversible_text": ("partly: ajar undo turns it off, but every release published while it was on "
                                "stays immutable for good. Asked separately, after the rest")}, None


def _workflow_text(repo, branch, path, get) -> str | None:
    result = get(f"repos/{repo}/contents/{quote(path)}?ref={quote(branch, safe='')}")
    if not result.ok or not isinstance(result.data, dict):
        return None
    try:
        return base64.b64decode(result.data.get("content", "")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


def _insert_environment(text: str, job_line: int) -> str | None:
    """`environment: release` as the first key of the job that starts at `job_line` (1-based)."""
    lines = text.splitlines(keepends=True)
    if job_line < 1 or job_line > len(lines):
        return None
    key = lines[job_line - 1]
    if not re.match(r"^\s*[^\s#][^:]*:\s*(#.*)?$", key.rstrip("\r\n")):
        return None  # a job written inline ({...}) is left to the maintainer
    key_indent = len(key) - len(key.lstrip(" "))
    for following in lines[job_line:]:
        stripped = following.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(following) - len(following.lstrip(" "))
        if indent <= key_indent:
            return None
        newline = "\r\n" if key.endswith("\r\n") else "\n"
        lines.insert(job_line, " " * indent + f"environment: {ENVIRONMENT}" + newline)
        return "".join(lines)
    return None


def suggested_patch(repo: str, snapshot: dict, jobs: list[str], get) -> dict:
    """A unified diff that points each job at the environment. Only suggested: never applied by Ajar."""
    branch = snapshot["repo"]["default_branch"]
    by_path = {w["path"]: w for w in snapshot.get("workflows") or []}
    job_lines: dict[str, list[int]] = {}
    left = []
    for ref in jobs:
        path, _, job_id = ref.partition("#")
        workflow = by_path.get(path)
        job = next((j for j in (workflow or {}).get("jobs", []) if j["id"] == job_id), None)
        if job is None:
            left.append(f"{ref}: job not found in what was read")
        elif job.get("environment") == ENVIRONMENT and not job.get("environment_dynamic"):
            continue  # already points at the environment: nothing to patch, nothing to ask
        elif job.get("environment_line") is not None:
            left.append(f"{ref}: already sets an environment (line {job['environment_line']}); change it to "
                        f"'{ENVIRONMENT}' yourself, or add the reviewer to that one")
        else:
            job_lines.setdefault(path, []).append(job["line"])
    diff = []
    for path, lines in job_lines.items():
        original = _workflow_text(repo, branch, path, get)
        if original is None:
            left.append(f"{path}: workflow file could not be read")
            continue
        new = original
        for line in sorted(lines, reverse=True):  # from the bottom up, so earlier line numbers stay right
            inserted = _insert_environment(new, line)
            if inserted is None:
                left.append(f"{path} line {line}: job layout not recognized; add 'environment: {ENVIRONMENT}' yourself")
                continue
            new = inserted
        if new != original:
            diff += difflib.unified_diff(original.splitlines(keepends=True), new.splitlines(keepends=True),
                                         fromfile=f"a/{path}", tofile=f"b/{path}")
    text = "".join(line if line.endswith("\n") else line + "\n" for line in diff)
    return {"text": text or None, "left_to_maintainer": left}


NOT_ON_PLAN_TEXT = "not available on this GitHub plan here"
PLAN_NAMES = {"default_branch_ruleset": "the default branch ruleset", "tag_ruleset": "the tag ruleset",
              "move_secrets_to_environment": "the environment with a required reviewer"}


def not_on_plan(changes: list[dict]) -> list[dict]:
    """The recommended changes this GitHub plan does not allow here, each with why and the plan it needs."""
    return [{"id": c["id"], "name": PLAN_NAMES.get(c["id"], c["text"]), "plan_note": c["plan_note"]}
            for c in changes if c.get("available") is False]


def plan_refusal(repo: str, blocked: list[dict]) -> dict:
    """The error object when nothing the check recommends can be applied on this GitHub plan here."""
    notes: dict[str, list[str]] = {}
    for item in blocked:
        notes.setdefault(item["plan_note"], []).append(item["name"])
    why = "; ".join(f"{' and '.join(names)}: {note}" for note, names in notes.items())
    return _fail("not_on_plan", f"Not available on this GitHub plan: {why}. GitHub answered the check's reads "
                 f"of {repo} with \"Upgrade to GitHub Pro or make this repository public to enable this feature\", "
                 "and nothing else the check recommends is left to apply. Nothing was changed.", EXIT_NOT_ON_PLAN, repo)


def manual_left(manual: dict | None) -> bool:
    """True when at least one manual step is still to do or could not be confirmed."""
    return bool(manual) and any(s["status"] != DONE for s in manual["steps"].values())


def _manual_steps(change: dict, patch: dict, snapshot: dict) -> dict:
    params = change.get("params") or {}
    secrets = list(params.get("secrets") or [])
    jobs = list(params.get("jobs") or [])
    only_token = bool(params.get("only_workflow_token"))
    return {"environment": ENVIRONMENT, "secrets": secrets, "jobs": jobs, "only_workflow_token": only_token,
            "steps": manual_state(snapshot, secrets, jobs, only_token), "patch": patch}


def prepare(repo: str, intent: str = DEFAULT_INTENT, get=gh_get, on_read_start=None) -> dict:
    """Read everything and build the plan. Sends nothing. Returns the plan or an error object."""
    access = check_access(repo, get)
    if not access.get("ok"):
        return access
    before = check_repository(repo, intent, get=get, on_read_start=on_read_start)
    if not before["ok"]:
        return before
    snapshot = before["snapshot"]
    steps, skipped, manual = [], [], None
    planned = {change["id"]: (change, role) for change, role in _changes(snapshot, intent)}
    # Not tried at all: listed apart, before the confirmation, with the plan each one needs.
    blocked = not_on_plan([change for change, _ in planned.values()])
    blocked_ids = {item["id"] for item in blocked}
    for change_id in ORDER:
        if change_id in blocked_ids:
            continue
        if change_id not in planned:
            skipped.append({"id": change_id, "text": SKIP_LABELS[change_id] + " (skipped)"})
            continue
        change, role = planned[change_id]
        why = _why(change, role)
        if change_id == "default_branch_ruleset":
            step, reason = _ruleset_step(
                repo, snapshot, get, change_id, default_branch_body(),
                f'create ruleset "{NAME_DEFAULT_BRANCH}" on the default branch: changes only by pull request with '
                "1 approval, old approvals dismissed on push and the last push approved by someone else; no bypass "
                "for write or maintain (admin keeps bypass: an admin can change rulesets anyway)",
                f'reset the existing ruleset "{NAME_DEFAULT_BRANCH}" to the settings above (it no longer has them)',
                why)
        elif change_id == "tag_ruleset":
            patterns = (change.get("params") or {}).get("patterns") or []
            step, reason = _ruleset_step(
                repo, snapshot, get, change_id, tag_body(patterns),
                f'create ruleset "{NAME_TAGS}" on tags {", ".join(patterns)}: creating, moving and deleting them is '
                "blocked; no bypass for write or maintain (admin keeps bypass)",
                f'reset the existing ruleset "{NAME_TAGS}" to block creating, moving and deleting '
                f'{", ".join(patterns)} (it no longer does)', why)
        elif change_id == "move_secrets_to_environment":
            jobs = (change.get("params") or {}).get("jobs") or []
            manual = _manual_steps(change, suggested_patch(repo, snapshot, jobs, get), snapshot)
            # Same per-step state as "Left to you": only a step read and confirmed done stops the warning.
            if manual_left(manual):
                env_why = ("the API part of the required change; once you finish the manual steps (the job uses "
                           "the environment and the secret lives only there), " + why)
            else:
                done = ("the job uses the environment and the secret lives only there"
                        if "recreate_secret" in manual["steps"] else "the job uses the environment")
                env_why = (f"the API part of the required change; the manual steps are already done ({done}, as "
                           "read from the repository), " + why)
            step, reason = _environment_step(repo, snapshot, get, access["user_id"], env_why)
        else:
            step, reason = _immutable_step(repo, snapshot, why)
        if step is None:
            skipped.append({"id": change_id, "text": reason})
        else:
            step["role"] = role
            steps.append(step)
    if blocked and not steps:
        return plan_refusal(repo, blocked)
    if [s["id"] for s in steps] == ["immutable_releases"]:  # nothing else to come after
        steps[0]["reversible_text"] = steps[0]["reversible_text"].replace(". Asked separately, after the rest", "")
    denied = [u for u in snapshot.get("unread") or [] if u.get("status") == 403]
    warnings = []
    if denied:
        warnings.append(f"{len(denied)} read(s) came back HTTP 403 although this account is an admin: the gh token "
                        "probably lacks admin permission on this repository, so writes may fail too (Ajar stops at the "
                        "first failure and keeps the undo file)")
    return {"ok": True, "repo": repo, "intent": intent, "user_id": access["user_id"], "before": before,
            "warnings": warnings,
            "steps": [s for s in steps if s["id"] != "immutable_releases"],
            "immutable": next((s for s in steps if s["id"] == "immutable_releases"), None),
            "skipped": skipped, "manual": manual,
            **({"not_on_plan": blocked} if blocked else {})}


# --- applying ------------------------------------------------------------------------------------------------

# --- What Ajar wrote, in a form two reads of GitHub can be compared in. The undo only reverts an item whose
# current state is exactly this; anything else was changed by someone after Ajar and stays as it is.

def _sort_key(item) -> str:
    return json.dumps(item, sort_keys=True, default=str)


def ruleset_canon(data: dict) -> dict:
    conditions = copy.deepcopy(data.get("conditions") or {})
    ref = conditions.pop("ref_name", None) or {}
    return {"name": data.get("name"), "target": data.get("target"), "enforcement": data.get("enforcement"),
            "include": sorted(ref.get("include") or []), "exclude": sorted(ref.get("exclude") or []),
            "other_conditions": conditions,
            "rules": sorted(({"type": r.get("type"), "parameters": copy.deepcopy(r.get("parameters") or {})}
                             for r in data.get("rules") or []), key=_sort_key),
            "bypass": sorted(({"actor_id": a.get("actor_id"), "actor_type": a.get("actor_type"),
                               "bypass_mode": a.get("bypass_mode")} for a in data.get("bypass_actors") or []),
                             key=_sort_key)}


def env_canon(body: dict) -> dict:
    policy = body.get("deployment_branch_policy")
    return {"wait_timer": body.get("wait_timer") or 0, "prevent_self_review": bool(body.get("prevent_self_review")),
            "reviewers": sorted(([r.get("type"), r.get("id")] for r in body.get("reviewers") or []), key=_sort_key),
            "branch_policy": None if policy is None else [bool(policy.get("protected_branches")),
                                                           bool(policy.get("custom_branch_policies"))],
            "can_admins_bypass": bool(body.get("can_admins_bypass", True))}


def _written_ruleset(step: dict, result: ApiResult) -> dict:
    """What GitHub says it stored (the answer to the write), or, failing that, what was sent."""
    data = result.data if isinstance(result.data, dict) and "rules" in result.data and "conditions" in result.data else None
    return ruleset_canon(data or step["body"])


def _written_environment(step: dict, result: ApiResult) -> dict:
    data = result.data if isinstance(result.data, dict) and "protection_rules" in result.data else None
    return env_canon(environment_body(data) if data else step["body"])


def _actors_text(actors: list[dict]) -> str:
    return "; ".join(f"{a['actor_type']} {a['actor_id']} ({a['bypass_mode']})" for a in actors) or "none"


def _rules_text(rules: list[dict]) -> str:
    return ", ".join(sorted(str(r["type"]) for r in rules)) or "none"


def describe_ruleset(canon: dict) -> str:
    return (f"enforcement {canon['enforcement']}; {canon['target']} refs {', '.join(canon['include']) or 'none'}"
            + (f" except {', '.join(canon['exclude'])}" if canon["exclude"] else "")
            + f"; rules: {_rules_text(canon['rules'])}; bypass: {_actors_text(canon['bypass'])}")


def ruleset_differences(now: dict, wrote: dict) -> list[str]:
    out = []
    for field in ("name", "target", "enforcement"):
        if now[field] != wrote[field]:
            out.append(f"{field} is now {now[field]}, Ajar wrote {wrote[field]}")
    if (now["include"], now["exclude"], now["other_conditions"]) != (wrote["include"], wrote["exclude"], wrote["other_conditions"]):
        out.append(f"the refs it covers are now {', '.join(now['include']) or 'none'}, Ajar wrote "
                   f"{', '.join(wrote['include']) or 'none'}")
    if now["rules"] != wrote["rules"]:
        same_types = _rules_text(now["rules"]) == _rules_text(wrote["rules"])
        out.append("the settings of its rules differ" if same_types else
                   f"its rules are now {_rules_text(now['rules'])}, Ajar wrote {_rules_text(wrote['rules'])}")
    if now["bypass"] != wrote["bypass"]:
        out.append(f"bypass is now {_actors_text(now['bypass'])}, Ajar wrote {_actors_text(wrote['bypass'])}")
    return out


def _reviewers_text(reviewers: list) -> str:
    return ", ".join(f"{t} {i}" for t, i in reviewers) or "none"


def describe_environment(canon: dict) -> str:
    policy = canon["branch_policy"]
    where = ("any branch or tag" if policy is None else "protected branches only" if policy[0]
             else "selected branches and tags")
    return (f"required reviewers: {_reviewers_text(canon['reviewers'])}; self-review "
            f"{'prevented' if canon['prevent_self_review'] else 'allowed'}; wait {canon['wait_timer']} min; "
            f"deploys from: {where}; admins {'can' if canon['can_admins_bypass'] else 'cannot'} bypass")


def environment_differences(now: dict, wrote: dict) -> list[str]:
    out = []
    if now["reviewers"] != wrote["reviewers"]:
        out.append(f"required reviewers are now {_reviewers_text(now['reviewers'])}, "
                   f"Ajar wrote {_reviewers_text(wrote['reviewers'])}")
    for field, label in (("prevent_self_review", "self-review prevention"), ("wait_timer", "the wait timer"),
                         ("branch_policy", "where it may deploy from"), ("can_admins_bypass", "the admin bypass")):
        if now[field] != wrote[field]:
            out.append(f"{label} is now {now[field]}, Ajar wrote {wrote[field]}")
    return out


def new_record(plan: dict) -> dict:
    return {"format": UNDO_FORMAT, "version": UNDO_VERSION, "repo": plan["repo"], "created_at": _now(),
            "actions": [], "failed": None, "complete": False, "undone_at": None}


def _action_for(step: dict, result: ApiResult) -> dict:
    kind = step["id"]
    if kind in ("default_branch_ruleset", "tag_ruleset"):
        action = {"type": "ruleset", "item": kind, "name": step["body"]["name"]}
        if step["action"] == "create":
            data = result.data if isinstance(result.data, dict) else {}
            action.update(change="created", ruleset_id=data.get("id"))
        else:
            action.update(change="updated", ruleset_id=step["ruleset_id"], previous=step["previous"])
        action["written"] = _written_ruleset(step, result)
    elif kind == "move_secrets_to_environment":
        action = {"type": "environment", "item": kind, "name": step["environment"],
                  "change": "created" if step["action"] == "create" else "updated"}
        if step["action"] == "update":
            action["previous"] = step["previous"]
        action["written"] = _written_environment(step, result)
    else:
        action = {"type": "immutable_releases", "item": kind, "change": "enabled", "previous": {"enabled": False}}
    action["undone"] = False
    return action


def _is_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _success(result: ApiResult) -> bool:
    return result.ok and (result.status is None or 200 <= result.status < 300)


def _expected_response(step: dict, result: ApiResult) -> bool:
    """Does the answer to this write look like GitHub's answer to it? A write whose answer does not is not
    recorded as done: the call may have been answered by something else (a redirect turned into a GET, say).

    POST of a ruleset: an object with an integer id. PUT of an environment: an object with its name. PUT of
    immutable releases: a success with no body (GitHub answers 204). Updating a ruleset is not checked here."""
    data = result.data
    if not _success(result):
        return False
    if step["id"] in ("default_branch_ruleset", "tag_ruleset"):
        return step["action"] != "create" or (isinstance(data, dict) and _is_id(data.get("id")))
    if step["id"] == "move_secrets_to_environment":
        return isinstance(data, dict) and data.get("name") == step["environment"]
    return data is None


def _unexpected_failure(item: str, endpoint: str, result: ApiResult) -> dict:
    # The call may have changed something on GitHub even so, and Ajar cannot say what: uncertain.
    return {"item": item, "endpoint": endpoint, "status": result.status, "error": "unexpected response",
            "at": _now(), "uncertain": True, "unexpected": True}


def _changed(step: dict, reason: str) -> dict:
    return {"item": step["id"], "endpoint": f"{step['method']} /{step['path']}", "status": None, "error": reason,
            "at": _now(), "uncertain": False, "changed": True}


def _still_as_planned(step: dict, get) -> str | None:
    """Read the target again, right before writing it. None: it is as the plan saw it. Otherwise why not."""
    repo_base = "/".join(step["path"].split("/")[:3])  # repos/OWNER/REPO
    if step["id"] in ("default_branch_ruleset", "tag_ruleset"):
        if step["action"] == "create":
            listed = get(f"{repo_base}/rulesets?per_page=100", paginate=True)
            if not listed.ok or not isinstance(listed.data, list):
                return "the rulesets could not be read again"
            if any(r.get("name") == step["body"]["name"] and r.get("source_type") in (None, "Repository")
                   for r in listed.data):
                return f'a ruleset named "{step["body"]["name"]}" exists now'
            return None
        detail = get(step["path"])
        if not detail.ok or not isinstance(detail.data, dict):
            return f'ruleset "{step["body"]["name"]}" could not be read again'
        if ruleset_canon(_ruleset_restore_body(detail.data)) != ruleset_canon(step["previous"]):
            return f'ruleset "{step["body"]["name"]}" was changed after the plan was read'
        return None
    if step["id"] == "move_secrets_to_environment":
        current = get(step["path"])
        if step["action"] == "create":
            if current.status == 404:
                return None
            return (f'environment "{step["environment"]}" exists now' if current.ok
                    else f'environment "{step["environment"]}" could not be read again')
        if not current.ok or not isinstance(current.data, dict):
            return f'environment "{step["environment"]}" could not be read again'
        if env_canon(environment_body(current.data)) != env_canon(step["previous"]):
            return f'environment "{step["environment"]}" was changed after the plan was read'
        return None
    current = get(step["path"])
    if not current.ok or not isinstance(current.data, dict):
        return "immutable releases could not be read again"
    return None if current.data.get("enabled") is False else "immutable releases changed after the plan was read"


def execute(record: dict, steps: list[dict], send: Callable[..., ApiResult], persist: Callable[[dict], None],
            get=gh_get) -> dict:
    """Send `steps` in order, stopping at the first failure. `persist(record)` runs after every change.

    `send` must already be guarded (see `sender`). Before each write the target is read again: if it is no
    longer as the plan saw it (someone changed it since the confirmation), nothing more is sent. Ctrl-C while a
    call is in flight is recorded as uncertain before it propagates. Returns the record.
    """
    sending, item = None, "apply"
    try:
        for step in steps:
            item = step["id"]
            reason = _still_as_planned(step, get)
            if reason:
                record["failed"] = _changed(step, reason)
                persist(record)
                return record
            sending = f"{step['method']} /{step['path']}"
            try:
                result = send(step["method"], step["path"], step["body"])
            except WriteRefused as refused:
                result = ApiResult(f"{step['method']} /{step['path']}", False, error=str(refused), kind="refused")
            if not result.ok:
                # With no HTTP status (a timeout, for example) the call may still have gone through on GitHub.
                record["failed"] = {"item": step["id"], "endpoint": f"{step['method']} /{step['path']}",
                                    "status": result.status, "error": result.error, "at": _now(),
                                    "uncertain": result.status is None and result.kind != "refused"}
                persist(record)
                return record
            if not _expected_response(step, result):
                record["failed"] = _unexpected_failure(step["id"], f"{step['method']} /{step['path']}", result)
                persist(record)
                return record
            record["actions"].append(_action_for(step, result))
            persist(record)
            for policy in step.get("policies") or []:
                path = f"{step['path']}/deployment-branch-policies"
                sending = f"POST /{path}"
                try:
                    result = send("POST", path, policy)
                except WriteRefused as refused:
                    result = ApiResult(f"POST /{path}", False, error=str(refused), kind="refused")
                if not result.ok:
                    record["failed"] = {"item": "environment_branch_policy", "endpoint": f"POST /{path}",
                                        "status": result.status, "error": result.error, "at": _now(),
                                        "uncertain": result.status is None and result.kind != "refused"}
                    persist(record)
                    return record
                data = result.data if isinstance(result.data, dict) else {}
                if not _success(result) or not _is_id(data.get("id")):
                    record["failed"] = _unexpected_failure("environment_branch_policy", f"POST /{path}", result)
                    persist(record)
                    return record
                record["actions"].append({"type": "deployment_policy", "item": step["id"],
                                          "environment": step["environment"], "name": policy["name"],
                                          "policy_type": policy["type"], "policy_id": data.get("id"),
                                          "environment_change": "created" if step["action"] == "create" else "updated",
                                          "undone": False})
                persist(record)
            sending = None
    except KeyboardInterrupt:
        # The call in flight may or may not have gone through: record it as uncertain, then let it propagate.
        record["failed"] = {"item": item, "endpoint": sending or "between two calls",
                            "status": None, "error": "interrupted (Ctrl-C)", "at": _now(),
                            "uncertain": sending is not None, "interrupted": True}
        persist(record)
        raise
    return record


def finish(record: dict, persist: Callable[[dict], None]) -> dict:
    record["complete"] = record["failed"] is None
    persist(record)
    return record


def sender(repo: str, send=gh_send):
    return guarded(repo, send)


# --- before and after ---------------------------------------------------------------------------------------

def _statuses(result: dict) -> dict:
    return {role: {c["id"]: c for c in result["roles"][role]["capabilities"]} for role in ROLES}


def compare(before: dict, after: dict, manual: dict | None, applied_environment: bool) -> dict:
    """What changed in the report, role by role, and why the high risks that stay open stay open."""
    old, new = _statuses(before), _statuses(after)
    changed = []
    for role in ROLES:
        for cap_id, cap in old[role].items():
            later = new[role].get(cap_id)
            if later and later["status"] != cap["status"]:
                changed.append({"role": role, "id": cap_id, "summary": cap["summary"],
                                "before": cap["status"], "after": later["status"]})
    rec_before, rec_after = before["recommendation"], after["recommendation"]
    still_open, reasons = [], []
    simulation = rec_after.get("simulation") or {}
    role = simulation.get("role") or rec_after.get("smallest_role")
    if role:
        for cap in after["roles"][role]["capabilities"]:
            if cap["id"] in ("run_release_automation", "run_credentialed_workflow", "read_repo_secrets") \
                    and cap["status"] in ("yes", "unknown"):
                still_open.append({"role": role, "id": cap["id"], "summary": cap["summary"], "status": cap["status"]})
    if still_open:
        required = rec_after.get("required_changes") or []
        if applied_environment and manual and any(c["id"] == "move_secrets_to_environment" for c in required):
            if manual["only_workflow_token"]:
                reasons.append(f'the environment "{manual["environment"]}" now has a required reviewer, but the job '
                               "does not use it yet; the manual step above closes it")
            else:
                names = ", ".join(manual["secrets"]) or "the secret"
                reasons.append(f'the environment "{manual["environment"]}" now has a required reviewer, but the job '
                               f"does not use it yet and {names} is still a repository secret, which a workflow that "
                               "this role pushes can read with no approval; the manual steps above close it")
        else:
            reasons += [c["text"] + (f" ({NOT_ON_PLAN_TEXT}: {c['plan_note']})" if c.get("available") is False else "")
                        for c in required]
        if not reasons:
            reasons.append("part of the configuration could not be read; unknown never counts as safe")
    return {"changed": changed, "decision_before": rec_before["decision"], "decision_after": rec_after["decision"],
            "recommended_before": rec_before["recommended_now"], "recommended_after": rec_after["recommended_now"],
            "still_open": still_open, "reasons": reasons}


# --- undo -----------------------------------------------------------------------------------------------------

class BadUndoFile(ValueError):
    pass


RULESET_BODY_KEYS = {"name", "target", "enforcement", "conditions", "rules", "bypass_actors"}
ACTOR_TYPES = {"RepositoryRole", "Team", "Integration", "OrganizationAdmin", "DeployKey"}
BYPASS_MODES = {"always", "pull_request", "exempt"}
ENV_BODY_KEYS = {"wait_timer", "prevent_self_review", "reviewers", "deployment_branch_policy", "can_admins_bypass"}


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _validate_ruleset_body(body, name: str) -> None:
    """`previous` is sent back as the body of a PUT: it has to be the shape Ajar writes there (a ruleset read
    from GitHub: the six settings, no more), and the name of the ruleset the action is about."""
    bad = BadUndoFile("the undo file holds settings for a ruleset that are not in the form Ajar writes")
    if not isinstance(body, dict) or set(body) != RULESET_BODY_KEYS or body["name"] != name:
        raise bad
    if body["target"] not in ("branch", "tag", "push") or body["enforcement"] not in ("active", "disabled", "evaluate"):
        raise bad
    conditions = body["conditions"]
    if not isinstance(conditions, dict) or not set(conditions) <= {"ref_name"}:
        raise bad
    ref = conditions.get("ref_name")
    if ref is not None and (not isinstance(ref, dict) or not set(ref) <= {"include", "exclude"}
                            or not all(_strings(v) for v in ref.values())):
        raise bad
    if not isinstance(body["rules"], list) or not all(
            isinstance(r, dict) and isinstance(r.get("type"), str) and set(r) <= {"type", "parameters"}
            and isinstance(r.get("parameters", {}), dict) for r in body["rules"]):
        raise bad
    actors = body["bypass_actors"]
    if not isinstance(actors, list) or not all(
            isinstance(a, dict) and set(a) <= {"actor_id", "actor_type", "bypass_mode"}
            and (a.get("actor_id") is None or _is_id(a["actor_id"]))
            and a.get("actor_type") in ACTOR_TYPES and a.get("bypass_mode") in BYPASS_MODES for a in actors):
        raise bad


def _validate_environment_body(body) -> None:
    bad = BadUndoFile("the undo file holds settings for an environment that are not in the form Ajar writes")
    if not isinstance(body, dict) or set(body) != ENV_BODY_KEYS:
        raise bad
    if not _is_id(body["wait_timer"]) or not 0 <= body["wait_timer"] <= 43200:
        raise bad
    if not isinstance(body["prevent_self_review"], bool) or not isinstance(body["can_admins_bypass"], bool):
        raise bad
    reviewers = body["reviewers"]
    if reviewers is not None and (not isinstance(reviewers, list) or len(reviewers) > MAX_REVIEWERS or not all(
            isinstance(r, dict) and set(r) == {"type", "id"} and r["type"] in ("User", "Team") and _is_id(r["id"])
            for r in reviewers)):
        raise bad
    policy = body["deployment_branch_policy"]
    if policy is not None and (not isinstance(policy, dict) or set(policy) != {"protected_branches", "custom_branch_policies"}
                               or not all(isinstance(v, bool) for v in policy.values())):
        raise bad


def _validate_written(action: dict) -> None:
    if "written" in action and not isinstance(action["written"], dict):
        raise BadUndoFile("the undo file has a record of what was written that Ajar cannot read")


def _validate_ruleset_action(action: dict) -> None:
    if action.get("change") not in ("created", "updated"):
        raise BadUndoFile("the undo file has a ruleset change Ajar does not know")
    if action.get("ruleset_id") is not None and not _is_id(action["ruleset_id"]):
        raise BadUndoFile("the undo file has a ruleset id that is not a number")
    if action["change"] == "updated":
        _validate_ruleset_body(action.get("previous"), action["name"])
    _validate_written(action)


def _validate_environment_action(action: dict) -> None:
    if action.get("change") not in ("created", "updated"):
        raise BadUndoFile("the undo file has an environment change Ajar does not know")
    if action["change"] == "updated":
        _validate_environment_body(action.get("previous"))
    _validate_written(action)


def validate_record(data) -> dict:
    if not isinstance(data, dict) or data.get("format") != UNDO_FORMAT or data.get("version") != UNDO_VERSION:
        raise BadUndoFile("this is not an Ajar undo file")
    if not isinstance(data.get("repo"), str) or not REPO_RE.fullmatch(data["repo"]):
        raise BadUndoFile("the undo file names no valid repository")
    if not isinstance(data.get("actions"), list):
        raise BadUndoFile("the undo file has no list of actions")
    for action in data["actions"]:
        if not isinstance(action, dict) or action.get("type") not in ("ruleset", "environment", "deployment_policy",
                                                                      "immutable_releases"):
            raise BadUndoFile("the undo file has an action Ajar does not know")
        if action["type"] == "ruleset" and not str(action.get("name", "")).startswith(PREFIX):
            raise BadUndoFile("the undo file names a ruleset Ajar would not have created")
        if action["type"] == "ruleset":
            _validate_ruleset_action(action)
        if action["type"] == "environment" and action.get("name") != ENVIRONMENT:
            raise BadUndoFile("the undo file names an environment Ajar would not have created")
        if action["type"] == "environment":
            _validate_environment_action(action)
        if action["type"] == "deployment_policy" and (
                action.get("environment") != ENVIRONMENT or action.get("policy_type") not in ("branch", "tag")
                or action.get("environment_change") not in ("created", "updated")
                or not isinstance(action.get("name"), str)):
            raise BadUndoFile("the undo file names a branch or tag rule Ajar would not have added")
    return data


def _find_ruleset(repo, action, get):
    """(detail or None, why not) for the ruleset this action is about."""
    base = f"repos/{repo}/rulesets"
    rid = action.get("ruleset_id")
    if rid is None:  # the create answer had no id: look it up by its Ajar name
        listed = get(f"{base}?per_page=100", paginate=True)
        if not listed.ok:
            return None, "the rulesets could not be read"
        match = [r for r in listed.data or [] if r.get("name") == action["name"] and r.get("source_type") in (None, "Repository")]
        if len(match) != 1:
            return None, "already gone" if not match else "more than one ruleset has this name"
        rid = match[0]["id"]
    detail = get(f"{base}/{rid}")
    if detail.status == 404:
        return None, "already gone"
    if not detail.ok or not isinstance(detail.data, dict):
        return None, "it could not be read"
    return detail.data, None


def _find_policy(env_path, action, get):
    """(policy or None, why not) for the branch or tag rule this action added."""
    pid = action.get("policy_id")
    if pid is None:
        listed = get(f"{env_path}/deployment-branch-policies?per_page=100", paginate=True)
        if not listed.ok or not isinstance(listed.data, dict):
            return None, "the branch and tag rules could not be read"
        match = [p for p in listed.data.get("branch_policies") or []
                 if p.get("name") == action["name"] and (p.get("type") or "branch") == action["policy_type"]]
        if len(match) != 1:
            return None, "already gone" if not match else "more than one rule has this name"
        return match[0], None
    current = get(f"{env_path}/deployment-branch-policies/{pid}")
    if current.status == 404:
        return None, "already gone"
    if not current.ok or not isinstance(current.data, dict):
        return None, "it could not be read"
    return current.data, None


LEGACY = ("this undo file was written by an older Ajar and does not say what was written, so Ajar cannot "
          "tell whether someone changed it since; it leaves it alone")


def _env_extras(path, record, with_env, get) -> list[str]:
    """Why an environment Ajar created cannot simply be deleted: what it holds that Ajar did not put there."""
    reasons = []
    for noun, tail, key in (("secrets", "secrets", "secrets"), ("variables", "variables", "variables")):
        listed = get(f"{path}/{tail}?per_page=100", paginate=True)
        count = ((listed.data or {}).get("total_count", len((listed.data or {}).get(key) or []))
                 if listed.ok and isinstance(listed.data, dict) and key in listed.data else None)
        if count is None:
            reasons.append(f"may hold {noun} (they could not be listed)")
        elif count > 0:
            reasons.append(f"holds {noun} now")
    listed = get(f"{path}/deployment-branch-policies?per_page=100", paginate=True)
    if not listed.ok or not isinstance(listed.data, dict):
        reasons.append("has branch and tag rules that could not be read")
    else:
        ours = {(record["actions"][i]["name"], record["actions"][i]["policy_type"]) for i in with_env}
        have = {(p.get("name"), p.get("type") or "branch") for p in listed.data.get("branch_policies") or []}
        if have - ours:
            reasons.append("has branch or tag rules Ajar did not add")
    return reasons


def _decide(record: dict, index: int, get, with_env: list[int]):
    """What to do about one action of the record, from the state GitHub has now: ("step", step), ("note", note)
    or None (nothing to say). An item is reverted only if it is exactly what Ajar wrote."""
    repo = record["repo"]
    action = record["actions"][index]
    if action["type"] == "deployment_policy":
        if action["environment_change"] == "created":
            return None
        env_path = f"repos/{repo}/environments/{quote(action['environment'], safe='')}"
        label = f'{action["policy_type"]} rule "{action["name"]}" of environment "{action["environment"]}"'
        policy, why = _find_policy(env_path, action, get)
        if policy is None:
            return "note", {"index": index, "text": f"{label}: {why}; nothing to do", "done": why == "already gone"}
        if policy.get("name") != action["name"] or (policy.get("type") or "branch") != action["policy_type"]:
            return "note", {"index": index, "done": False, "text": f"{label} was changed since; Ajar leaves it alone"}
        return "step", {"index": index, "method": "DELETE", "body": None,
                        "path": f"{env_path}/deployment-branch-policies/{policy['id']}",
                        "what": f"remove the {label} (added by Ajar)"}
    if action["type"] == "ruleset":
        detail, why = _find_ruleset(repo, action, get)
        if detail is None:
            return "note", {"index": index, "text": f'ruleset "{action["name"]}": {why}; nothing to do',
                            "done": why == "already gone"}
        if detail.get("name") != action["name"]:
            return "note", {"index": index, "done": False,
                            "text": f'ruleset "{action["name"]}" was renamed since; Ajar leaves it alone'}
        if "written" not in action:
            return "note", {"index": index, "done": False, "text": f'ruleset "{action["name"]}": {LEGACY}'}
        differences = ruleset_differences(ruleset_canon(detail), action["written"])
        if differences:
            return "note", {"index": index, "done": False,
                            "text": f'ruleset "{action["name"]}" was changed since Ajar wrote it ('
                                    + "; ".join(differences) + "); Ajar leaves it as it is"}
        path = f"repos/{repo}/rulesets/{detail['id']}"
        if action["change"] == "created":
            return "step", {"index": index, "method": "DELETE", "path": path, "body": None,
                            "what": f'delete ruleset "{action["name"]}" (created by Ajar)'}
        return "step", {"index": index, "method": "PUT", "path": path, "body": action["previous"],
                        "what": f'put back the previous settings of ruleset "{action["name"]}"',
                        "sets": describe_ruleset(ruleset_canon(action["previous"]))}
    if action["type"] == "environment":
        path = f"repos/{repo}/environments/{quote(action['name'], safe='')}"
        current = get(path)
        if current.status == 404:
            return "note", {"index": index, "done": True, "also": with_env if action["change"] == "created" else [],
                            "text": f'environment "{action["name"]}": already gone; nothing to do'}
        if not current.ok or not isinstance(current.data, dict):
            return "note", {"index": index, "done": False,
                            "text": f'environment "{action["name"]}" could not be read; left as it is'}
        if "written" not in action:
            return "note", {"index": index, "done": False, "text": f'environment "{action["name"]}": {LEGACY}'}
        differences = environment_differences(env_canon(environment_body(current.data)), action["written"])
        if differences:
            kept = ("; it stays as it is, with its rules. Delete it in Settings > Environments if you want it gone"
                    if action["change"] == "created" else "; Ajar leaves it as it is")
            return "note", {"index": index, "done": False,
                            "text": f'environment "{action["name"]}" was changed since Ajar wrote it ('
                                    + "; ".join(differences) + ")" + kept}
        if action["change"] == "updated":
            return "step", {"index": index, "method": "PUT", "path": path, "body": action["previous"],
                            "what": f'put back the previous reviewers and rules of environment "{action["name"]}"',
                            "sets": describe_environment(env_canon(action["previous"]))}
        reasons = _env_extras(path, record, with_env, get)
        if reasons:
            return "note", {"index": index, "done": False,
                            "text": f'environment "{action["name"]}" {"; ".join(reasons)}, which Ajar did not '
                                    "put there; it stays as it is, with its reviewer and branch and tag rules. "
                                    "Delete it in Settings > Environments if you want it gone"}
        return "step", {"index": index, "method": "DELETE", "path": path, "body": None, "also": with_env,
                        "what": f'delete environment "{action["name"]}" (created by Ajar, holds no secrets or '
                                "variables; its branch and tag rules go with it)"}
    path = f"repos/{repo}/immutable-releases"
    current = get(path)
    if current.ok and isinstance(current.data, dict) and current.data.get("enabled") is False:
        return "note", {"index": index, "done": True, "text": "immutable releases: already off; nothing to do"}
    return "step", {"index": index, "method": "DELETE", "path": path, "body": None, "warning": True,
                    "what": "turn off immutable releases. Releases published while it was on stay immutable"}


def _with_env(record: dict) -> list[int]:
    """Rules added to an environment Ajar created go with it: deleted together, or kept together if it stays."""
    return [i for i, a in enumerate(record["actions"])
            if a["type"] == "deployment_policy" and a["environment_change"] == "created" and not a.get("undone")]


def plan_undo(record: dict, get=gh_get) -> dict:
    """Read the current state of everything in the record and decide what to send. Sends nothing."""
    steps, notes = [], []
    with_env = _with_env(record)
    for index in reversed(range(len(record["actions"]))):
        if record["actions"][index].get("undone"):
            continue
        decided = _decide(record, index, get, with_env)
        if decided is not None:
            (steps if decided[0] == "step" else notes).append(decided[1])
    return {"repo": record["repo"], "steps": steps, "notes": notes}


def execute_undo(record: dict, undo: dict, send, persist, get=gh_get) -> dict:
    """Send the undo steps in order, stopping at the first failure; mark each action as it is undone.

    Each step is decided again from what GitHub shows right before it is sent: if the item changed (or got
    something new, like a secret) since the plan was shown, it is skipped and listed in `undo_skipped`."""
    for note in undo["notes"]:
        if note["done"]:
            for index in [note["index"], *note.get("also", [])]:
                record["actions"][index]["undone"] = True
    record["undo_failed"] = None
    record["undo_skipped"] = []
    with_env = _with_env(record)
    for step in undo["steps"]:
        decided = _decide(record, step["index"], get, with_env)
        if decided is None or decided[0] != "step" or any(
                decided[1][key] != step[key] for key in ("method", "path", "body")):
            text = decided[1]["text"] if decided and decided[0] == "note" else \
                f"{step['what']}: it changed since the plan was shown"
            record["undo_skipped"].append({"index": step["index"], "text": text})
            continue
        try:
            result = send(step["method"], step["path"], step["body"])
        except WriteRefused as refused:
            result = ApiResult(f"{step['method']} /{step['path']}", False, error=str(refused), kind="refused")
        if not result.ok and not (step["method"] == "DELETE" and result.status == 404):
            record["undo_failed"] = {"endpoint": f"{step['method']} /{step['path']}", "status": result.status,
                                     "error": result.error, "at": _now()}
            persist(record)
            return record
        # A DELETE that GitHub carried out is answered with 204 and no body: anything else is not proof.
        if step["method"] == "DELETE" and result.ok and result.data is not None:
            record["undo_failed"] = {"endpoint": f"{step['method']} /{step['path']}", "status": result.status,
                                     "error": "unexpected response", "at": _now()}
            persist(record)
            return record
        for index in [step["index"], *step.get("also", [])]:
            record["actions"][index]["undone"] = True
        persist(record)
    if all(a.get("undone") for a in record["actions"]):
        record["undone_at"] = _now()
    persist(record)
    return record
