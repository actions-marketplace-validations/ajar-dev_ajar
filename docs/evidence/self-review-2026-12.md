# Self-review 2026-12: Ajar reviewing its own server, apply/undo, Ajar watch and site

This is the second outside-style review of Ajar's own code this month. The first one
(`adversarial-review-2026-12.md`) looked at the engine that answers "what can this role do". This one looks at
everything around it: the web server, `apply`/`undo` (the only code that writes), the Ajar watch Action and the
site.

How it was done:

- The review was done by `claude-opus-5-5`, working from the source with no access to any repository on GitHub.
  Every hypothesis was checked against the code by us before a test was written, and the tests were reviewed once
  more by the same model.
- Phase 1 turned each confirmed weakness into a test that asserts the safe behaviour and is marked as an expected
  failure (commit `094aeff`). Phase 2 fixed the code and turned each into a normal test that passes.
- We first asked `claude-fable-5-2` to do the review. The call came back with a refusal (stop reason `refusal`), so nothing from Fable is in these results, and no other model was used in its place. The
  review was done with Opus 5.5.
- Everything ran locally against fakes. No real GitHub repository was touched, the production site was not touched
  and the model never saw a token.

Cost of phase 1 (model calls): about US$ 3.90. That is US$ 1.46 for the refused Fable call (refusals are billed),
US$ 2.04 for the three Opus hypothesis runs (server, apply/undo, Action and site) and US$ 0.39 for the Opus review
of the tests. Phase 2 (fixes) made no model calls.

## Findings that were fixed

One line each: what it is, severity as rated by the review (our own re-rating in brackets where it differs), the
fix, and the test.

- F3, apply/undo, medium: undo put back an old environment or ruleset over changes other people made after the
  apply (for example a reviewer added to the `release` environment). Fix: the undo file now keeps what GitHub stored
  after each write; undo reverts an item only if its current state is exactly that, otherwise it skips the item and
  says what changed. Test: `test_selfreview_apply.py` (`SelfReviewUndoRevertsOthersEdits`,
  `SelfReviewUndoSaysWhatChanged`).
- F6, apply/undo, low (we treat it as high priority because the README promised "reverts only what Ajar did"):
  undo deleted an environment Ajar had created even if it now held variables, rules Ajar did not add, or had been
  edited. Fix: it is deleted only if unchanged and holding no secret, no variable and no rule Ajar did not add;
  otherwise it stays and is listed for you to decide. Test: `SelfReviewUndoEnvironmentContents`.
- F2, apply/undo, medium: the secrets of an environment were counted when the undo plan was shown, not when the
  DELETE was sent, so a secret added while you were confirming was lost. Fix: every undo step is decided again from
  what GitHub shows right before it is sent; if it changed, the step is skipped and reported. Test:
  `SelfReviewUndoSecretRace`.
- F5, apply/undo, medium: the `previous` settings in an undo file were sent as a PUT body without being checked and
  without being shown. Fix: they must have the exact shape Ajar writes (the six ruleset settings, known actor types
  and modes, name equal to the action's name; for environments the five settings, at most six reviewers) and the
  plan prints what the PUT will set. Test: `SelfReviewUndoFileContent`.
- F1, apply/undo, medium: the plan was not read again before writing, so an environment created by someone else
  between the plan and the write was overwritten and recorded as created by Ajar. Fix: each target is read again
  right before its write; if it is no longer as the plan saw it, nothing more is sent. Test:
  `SelfReviewPlanStaleAtWrite`.
- F4, apply/undo, medium (needs a state folder others can write): a predictable `.tmp` name was opened through a
  symlink and kept a foreign mode, and the state folder's mode was never checked. Fix: the temporary file has an
  unpredictable name, is created new with mode 0600 and moved into place; Ajar refuses a state folder that is
  writable by others or owned by someone else, and creates its own folders as 0700 whatever the umask. Test:
  `SelfReviewPrivateWrite`, `SelfReviewStateFolderCreation`.
- F7, apply/undo, low: Ctrl-C during `apply` did not record the call in flight and did not print the undo file's
  path. Fix: the call is recorded as uncertain in the undo file before the interrupt propagates, and the path and
  the undo command are printed (exit code 130). Test: `SelfReviewInterruptedApply`.
- S1, server, high: one client address could use the whole hourly and daily limit and lock everyone else out. Fix:
  one address may use at most a quarter of each (new 429 kind `ip_quota`, with `Retry-After`). Test:
  `test_selfreview_server_limits.py`.
- S2, server, medium: one client could hold every job slot. Fix: at most 5 unfinished jobs per address (429
  `ip_busy`, not counted in the limits). Test: `test_selfreview_server_jobs.py`.
- S3, server, medium: the per-address limit was keyed on the full IPv6 address, so one network had billions of
  clients. Fix: an IPv6 address counts as its /64; an IPv4-mapped address counts as the IPv4 one. Test:
  `test_selfreview_server_ipv6.py`, `ClientKeyAndShareTests`.
- S4, server, medium: a job waiting for its turn had no deadline. Fix: it expires after the reading timeout with
  `timeout` and never runs. Test: `test_selfreview_server_queue.py`.
- S8, server, low: the single-process guard ignored `GUNICORN_CMD_ARGS`. Fix: it reads `--workers`/`-w` from there
  too. Known limit: a gunicorn config file (`workers = N`) is still not read; the deploy docs say to start the
  server without one. Test: `test_selfreview_server_workers.py`.
- W1, Ajar watch, high as rated, but only the pagination part is new (see below): with more than 100 issues by the
  bot, the watch issue fell off the first page and the baseline was lost. Fix: issues are read page by page until
  the watch issue is found. Test: `test_selfreview_watch.py` (`IssueSelectionTests`, `IssuePagesTests`).
- W3, Ajar watch, medium (only the link case is reachable): a tag prefix such as `www.example-*` in a capability
  summary could become a link in the bot's issue. Fix: addresses go in a code span, which GitHub does not turn into
  a link. Test: `TagPrefixAutolinkTests`, `CleanTests`.
- W7, site, low: an environment name from the repository could write a sentence into a row of the grid. Fix: only a
  plain short name (letters, digits, `.`, `_`, `-`, up to 30 characters) is used; otherwise the row keeps its
  general label. Test: `web/site/tests/selfreview.test.mjs`.

## Found while reviewing our own fixes

- The new check on the state folder would have refused it on machines with umask 002 (a folder created with the
  default mode is group-writable). Fixed in the same phase: folders Ajar creates are 0700. Test:
  `SelfReviewStateFolderCreation`.
- Undo files written by earlier versions of Ajar have no record of what was written. Undo leaves their items alone
  and says so, instead of guessing. That is the cautious choice; it means such a file has to be undone by hand.

## Not fixed, with the reason

- S5, no GitHub request budget per check: a design limit, not a defect with a clean test. The documented limits
  already cap it (200 checks an hour against a 5,000-an-hour token quota is by design).
- S6, a path built from repository data leaving `repos/OWNER/REPO` through dot segments: not reachable. Every
  dynamic segment is percent-encoded with nothing left safe, or comes from GitHub's own listing, and one `..`
  cannot climb out of three segments.
- S7, admin-only settings of public repositories visible through the server token: depends on the token's scope;
  the deploy notes require a read-only token limited to the demo repositories. A deploy check, not code.
- S9, client address behind Cloudflare and a proxy: deploy configuration, already documented (trusted proxies,
  never `*`).
- W1 (rename or look-alike issue resets the baseline) and W2 (state in the issue body can be forged by someone with
  Write): admitted in the README ("an alarm, not a lock"): anyone with Write can edit the state or push a workflow
  of their own. Only the pagination part of W1 went beyond the admission.
- W3, first part (mentions and `#` references surviving the escaping): not reachable today, since every summary is
  a fixed string except the tag prefix, which cannot contain `@`, `#`, `[`, `(` or `:`.
- W4, the installer fetching an unpinned build backend: install-time supply chain, no local test. Noted.
- W5, the `_` marks in the snapshot inside `--json`: by design; `check --snapshot` replays that reading and needs
  them.
- W6, no Content Security Policy: wrong for the server, which sends one on every response; the static preview with
  `http.server` is for development only.
- Hypotheses the reviewer dropped on its own after checking: job id guessing, `valid_repo`, `/v/` path traversal,
  redirects and the token's destination, token in logs, private repositories, cache poisoning, XSS from check JSON,
  the poll and wake scripts.

## What this does not claim

The review was one model reading code it could run only against fakes. It did not test a deployed server, a real
GitHub repository or the real timing of GitHub's answers. In particular the exact comparison in `undo` depends on
GitHub returning the same fields when it is read later as it returned when it wrote; if it ever does not, undo
skips the item and says what differs, which is the safe side but means a manual step.
