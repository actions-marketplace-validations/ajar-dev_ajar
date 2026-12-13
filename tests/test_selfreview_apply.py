"""Self-review 12/2026 (apply/undo): each test asserts the SAFE behaviour (found in phase 1, fixed in phase 2).

Fixture checks live in setUp, so a broken fixture shows as an error and not as an expected failure."""
import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from ajar import apply as ap
from ajar.apply_report import render_undo_plan
from ajar.state import UndoFile, new_path
from tests import SANDBOX
from tests.test_apply import CONFIRM, FakeGitHub, Isolated, ME, OTHER, newest_undo, run


def reviewer_ids(raw):
    return {r["reviewer"]["id"] for rule in raw.get("protection_rules", [])
            if rule["type"] == "required_reviewers" for r in rule["reviewers"]}


class SelfReviewPlanStaleAtWrite(Isolated):
    def setUp(self):
        super().setUp()
        self.fake = FakeGitHub()
        with mock.patch("subprocess.run", self.fake):
            self.plan = ap.prepare(SANDBOX)
        self.assertTrue(self.plan["ok"])
        step = next((s for s in self.plan["steps"] if s["id"] == "move_secrets_to_environment"), None)
        self.assertIsNotNone(step)
        self.assertEqual(step["action"], "create")

    def test_environment_created_between_plan_and_write_is_not_clobbered(self):
        self.fake.add_env(ap.ENVIRONMENT, reviewers=[OTHER], wait=30)
        record = {"actions": []}
        with mock.patch("subprocess.run", self.fake):
            try:
                record = ap.execute(ap.new_record(self.plan), self.plan["steps"], ap.sender(SANDBOX), lambda r: None)
            except Exception:  # refusing to write is safe; the fake's state decides
                pass
        self.assertIn(OTHER, reviewer_ids(self.fake.envs[ap.ENVIRONMENT]))
        self.assertFalse(any(a["type"] == "environment" and a["change"] == "created" for a in record["actions"]))


class SelfReviewUndoSecretRace(Isolated):
    def setUp(self):
        super().setUp()
        self.fake = FakeGitHub()
        code, _, err, _ = run(["apply", SANDBOX], self.fake, answers=[CONFIRM, "no"])
        self.assertEqual(code, 0, err)
        self.record = ap.validate_record(json.loads(newest_undo().read_text(encoding="utf-8")))
        with mock.patch("subprocess.run", self.fake):
            self.undo = ap.plan_undo(self.record)
        env_path = f"repos/{SANDBOX}/environments/{quote(ap.ENVIRONMENT, safe='')}"
        self.assertTrue(any(s["method"] == "DELETE" and s["path"] == env_path for s in self.undo["steps"]))

    def test_secret_added_while_confirming_keeps_the_environment(self):
        self.fake.env_secrets[ap.ENVIRONMENT] = ["NPM_TOKEN"]
        with mock.patch("subprocess.run", self.fake):
            try:
                ap.execute_undo(self.record, self.undo, ap.sender(SANDBOX), lambda r: None)
            except Exception:  # refusing is safe
                pass
        self.assertIn(ap.ENVIRONMENT, self.fake.envs)


class SelfReviewUndoRevertsOthersEdits(Isolated):
    def setUp(self):
        super().setUp()
        self.fake = FakeGitHub()
        self.fake.add_env(ap.ENVIRONMENT)  # exists before apply: Ajar updates it
        code, _, err, _ = run(["apply", SANDBOX], self.fake, answers=[CONFIRM, "no"])
        self.assertEqual(code, 0, err)
        self.record = ap.validate_record(json.loads(newest_undo().read_text(encoding="utf-8")))
        self.assertTrue(any(a["type"] == "environment" and a["change"] == "updated" for a in self.record["actions"]))

    def test_reviewer_added_by_someone_else_survives_undo(self):
        self.fake.envs[ap.ENVIRONMENT] = FakeGitHub._env_raw(ap.ENVIRONMENT, {
            "reviewers": [{"type": "User", "id": ME}, {"type": "User", "id": OTHER}],
            "prevent_self_review": True, "wait_timer": 30,
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}})
        with mock.patch("subprocess.run", self.fake):
            try:
                undo = ap.plan_undo(self.record)
                ap.execute_undo(self.record, undo, ap.sender(SANDBOX), lambda r: None)
            except Exception:  # refusing a drifted undo is safe
                pass
        self.assertIn(OTHER, reviewer_ids(self.fake.envs[ap.ENVIRONMENT]))


@unittest.skipIf(os.name == "nt", "POSIX symlinks and modes")
class SelfReviewPrivateWrite(Isolated):
    def setUp(self):
        super().setUp()
        self.path = new_path("undo", SANDBOX, ".json")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def test_symlinked_tmp_is_not_followed(self):
        victim = Path(os.environ["AJAR_STATE_DIR"]) / "victim.txt"
        victim.write_text("keep\n")
        os.symlink(victim, self.path.with_name(self.path.name + ".tmp"))
        try:
            UndoFile(self.path).save({"x": 1})
        except OSError:
            pass  # refusing is safe
        self.assertEqual(victim.read_text(), "keep\n")

    def test_pre_created_tmp_does_not_lend_its_mode(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text("")
        os.chmod(tmp, 0o666)
        UndoFile(self.path).save({"x": 1})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_world_writable_state_folder_is_not_used_as_is(self):
        folder = self.path.parent  # whatever folder Ajar actually uses
        os.chmod(folder, 0o777)
        try:
            new_path("undo", SANDBOX, ".json")
        except (OSError, ValueError):
            return  # refusing is safe
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode) & 0o022, 0)


@unittest.skipIf(os.name == "nt", "POSIX modes")
class SelfReviewStateFolderCreation(Isolated):
    def test_folders_made_by_ajar_are_private_even_with_a_permissive_umask(self):
        fresh = Path(os.environ["AJAR_STATE_DIR"]) / "nested" / "ajar"
        old = os.umask(0o000)
        try:
            with mock.patch.dict(os.environ, {"AJAR_STATE_DIR": str(fresh)}):
                path = new_path("undo", SANDBOX, ".json")
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)


EVIL = {"name": ap.NAME_DEFAULT_BRANCH, "target": "branch", "enforcement": "disabled",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "rules": [],
        "bypass_actors": [{"actor_id": 999999, "actor_type": "Integration", "bypass_mode": "always"}]}


def record(rid, previous, written=True):
    action_extra = {"written": ap.ruleset_canon(ap.default_branch_body())} if written else {}
    return {"format": ap.UNDO_FORMAT, "version": ap.UNDO_VERSION, "repo": SANDBOX, "created_at": "x",
            "actions": [{"type": "ruleset", "item": "default_branch_ruleset", "name": ap.NAME_DEFAULT_BRANCH,
                         "change": "updated", "ruleset_id": rid, "previous": previous, "undone": False,
                         **action_extra}],
            "failed": None, "complete": True, "undone_at": None}


class SelfReviewUndoFileContent(Isolated):
    def test_undo_file_without_a_record_of_what_was_written_is_left_alone(self):
        rec = ap.validate_record(record(self.rid, ap.default_branch_body(), written=False))
        with mock.patch("subprocess.run", self.fake):
            undo = ap.plan_undo(rec)
        self.assertEqual(undo["steps"], [])
        self.assertIn("older Ajar", undo["notes"][0]["text"])

    def test_previous_with_extra_keys_is_rejected(self):
        for extra in ({"id": 1}, {"source": "x"}):
            with self.assertRaises(ap.BadUndoFile):
                ap.validate_record(record(self.rid, {**ap.default_branch_body(), **extra}))

    def test_previous_with_an_unknown_bypass_actor_type_is_rejected(self):
        evil = {**EVIL, "bypass_actors": [{"actor_id": 1, "actor_type": "Anything", "bypass_mode": "always"}]}
        with self.assertRaises(ap.BadUndoFile):
            ap.validate_record(record(self.rid, evil))

    def setUp(self):
        super().setUp()
        self.fake = FakeGitHub()
        self.rid = self.fake.add_ruleset(ap.default_branch_body())

    def test_previous_that_renames_the_ruleset_is_rejected(self):
        with self.assertRaises(ap.BadUndoFile):
            ap.validate_record(record(self.rid, {**EVIL, "name": "Org security baseline"}))

    def test_undo_plan_shows_what_the_put_sets(self):
        try:
            rec = ap.validate_record(record(self.rid, EVIL))
            with mock.patch("subprocess.run", self.fake):
                text = render_undo_plan(ap.plan_undo(rec))
        except ap.BadUndoFile:
            return  # refusing the file is also safe
        self.assertIn("999999", text)    # the bypass actor the PUT would add
        self.assertIn("disabled", text)  # the enforcement the PUT would set


def created_record():
    return {"format": ap.UNDO_FORMAT, "version": ap.UNDO_VERSION, "repo": SANDBOX, "created_at": "x",
            "actions": [{"type": "environment", "item": "move_secrets_to_environment", "name": ap.ENVIRONMENT,
                         "change": "created", "undone": False}],
            "failed": None, "complete": True, "undone_at": None}


class SelfReviewUndoEnvironmentContents(Isolated):
    env_path = f"repos/{SANDBOX}/environments/{quote(ap.ENVIRONMENT, safe='')}"

    def _deletes_env(self, fake):
        with mock.patch("subprocess.run", fake):
            undo = ap.plan_undo(ap.validate_record(created_record()))
        return any(s["method"] == "DELETE" and s["path"] == self.env_path for s in undo["steps"])

    def test_environment_with_variables_is_kept(self):
        fake = FakeGitHub()
        fake.add_env(ap.ENVIRONMENT, reviewers=[ME], prevent=True)
        fake.env_variables[ap.ENVIRONMENT] = ["DEPLOY_URL"]
        self.assertFalse(self._deletes_env(fake))

    def test_environment_with_rules_ajar_did_not_add_is_kept(self):
        fake = FakeGitHub()
        fake.add_env(ap.ENVIRONMENT, reviewers=[ME], prevent=True, rules=[("release/*", "branch")],
                     policy={"protected_branches": False, "custom_branch_policies": True})
        self.assertFalse(self._deletes_env(fake))


class SelfReviewInterruptedApply(Isolated):
    def setUp(self):
        super().setUp()
        probe = FakeGitHub()
        with mock.patch("subprocess.run", probe):
            plan = ap.prepare(SANDBOX)
        self.assertGreaterEqual(len(plan["steps"]) + sum(len(s.get("policies") or []) for s in plan["steps"]), 2)

    def test_interrupted_write_is_recorded_and_undo_file_named(self):
        code, out, err, _ = run(["apply", SANDBOX], FakeGitHub(interrupt_at=2), answers=[CONFIRM, "no"])
        self.assertEqual(code, 130)
        path = newest_undo()
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsNotNone(loaded["failed"])
        self.assertTrue(loaded["failed"]["uncertain"])
        self.assertIn(path.name, out + err)


class SelfReviewUndoSaysWhatChanged(Isolated):
    def test_ruleset_changed_by_someone_else_is_skipped_and_says_what(self):
        fake = FakeGitHub()
        code, _, err, _ = run(["apply", SANDBOX], fake, answers=[CONFIRM, "no"])
        self.assertEqual(code, 0, err)
        record_ = ap.validate_record(json.loads(newest_undo().read_text(encoding="utf-8")))
        rid = next(i for i, r in fake.rulesets.items() if r["name"] == ap.NAME_DEFAULT_BRANCH)
        fake.rulesets[rid]["enforcement"] = "disabled"
        with mock.patch("subprocess.run", fake):
            undo = ap.plan_undo(record_)
            ap.execute_undo(record_, undo, ap.sender(SANDBOX), lambda r: None)
        self.assertIn(rid, fake.rulesets)
        text = " ".join(n["text"] for n in undo["notes"])
        self.assertIn("enforcement is now disabled, Ajar wrote active", text)

    def test_environment_created_by_ajar_and_edited_later_is_kept(self):
        fake = FakeGitHub()
        code, _, err, _ = run(["apply", SANDBOX], fake, answers=[CONFIRM, "no"])
        self.assertEqual(code, 0, err)
        record_ = ap.validate_record(json.loads(newest_undo().read_text(encoding="utf-8")))
        fake.envs[ap.ENVIRONMENT] = FakeGitHub._env_raw(ap.ENVIRONMENT, {
            "reviewers": [{"type": "User", "id": ME}, {"type": "User", "id": OTHER}], "prevent_self_review": True,
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}})
        with mock.patch("subprocess.run", fake):
            undo = ap.plan_undo(record_)
        self.assertFalse(any(s["method"] == "DELETE" and s["path"].endswith(quote(ap.ENVIRONMENT, safe="")) for s in undo["steps"]))
        self.assertIn(f"User {OTHER}", " ".join(n["text"] for n in undo["notes"]))
