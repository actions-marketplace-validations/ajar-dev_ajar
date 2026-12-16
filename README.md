<p align="center"><img src="https://raw.githubusercontent.com/ajar-dev/ajar/main/docs/assets/ajar-banner.png" alt="Ajar: see what they could do before you click Add." width="720"></p>

# Ajar

Submitted to GenHacks 2026 · Project page: https://devpost.com/software/ajar-ybsvoq · Video (3 min): https://youtu.be/XGh3-Wd4ysc · Live demo: https://ajar-b57eed4.deployxa.online

Before an open source maintainer gives someone access, Ajar shows what each GitHub role could actually do in that repository, recommends the smallest role and the protections to add first, and uses AI to point out patterns seen in past takeovers in the access request, without judging the person.

## In one minute

- 156 of 200 randomly sampled public repositories that release with GitHub Actions: giving someone Write there would also let them use the project's stored credentials (secrets or cloud login) with no approval step.
- A maintainer acted on an Ajar finding: Home-Mandate, https://github.com/home-mandate/spec/pull/148 (merged 11 Nov 2026).
- 204 of 212 of Ajar's predictions matched what GitHub actually let a second account do, on two test repositories.
- 13 → 6: on the first test repository, a second account with Write tried 15 actions on real GitHub: 13 worked before `ajar apply` and 6 after (the other 2 of the 17 actions in the test could not be tried; how it is counted from the CSV: [`predicted-vs-real.md`](https://github.com/ajar-dev/ajar/blob/main/docs/evidence/predicted-vs-real.md)).
- What this does not show: the AI part is optional and has only one real takeover to test (XZ), so it has no detection rate. Third-party repository names are withheld (available privately to the judges on request).

## Quick start (60 seconds)

Windows (PowerShell):

```
python -m pip install --user ajar-cli
python -m ajar demo        # the check before and after the fix, from recorded data: no network, no token
python -m ajar check OWNER/REPO    # a live read of any public repository
```

(If `python` does not exist, use `py`.)

macOS / Linux:

```
python3 -m venv ~/.ajar && ~/.ajar/bin/pip install ajar-cli
~/.ajar/bin/ajar demo      # the check before and after the fix, from recorded data: no network, no token
~/.ajar/bin/ajar check OWNER/REPO  # a live read of any public repository
```

No git or pipx needed. If you use pipx: `pipx install ajar-cli`.

To install the latest code from GitHub instead of PyPI, use the zip: Windows `python -m pip install --user https://github.com/ajar-dev/ajar/archive/refs/heads/main.zip`; macOS / Linux `~/.ajar/bin/pip install https://github.com/ajar-dev/ajar/archive/refs/heads/main.zip` (after the `python3 -m venv ~/.ajar` above); pipx takes the same zip. The rest of this page writes the command as `ajar`; on Windows, write `python -m ajar` instead.

A token is optional: with the GitHub CLI logged in (`gh auth login`), Ajar uses it; otherwise it uses `GITHUB_TOKEN` if set, or reads public data with no token (60 requests per hour; settings only admins can see are listed as unknown).

## The problem

Maintainers are often overworked volunteers, and requests like "can I get commit rights to help?" arrive all the time. Saying yes is usually the kind thing to do, but it is hard to know what a role really allows once workflows, secrets and release automation are involved.

In 2024, a backdoor was found in XZ Utils, a small compression library used by most Linux systems. It had been planted by a contributor who spent about two years earning the trust of a tired solo maintainer, helped by other accounts pushing for a new co-maintainer, until they were given release rights.

## What Ajar does

- Reads the repository's configuration and works out what triage, write and maintain can do there in practice: push, merge, tags, releases, workflows that use a secret.
- Recommends the smallest role for the request, and what to change before a bigger role is safe.
- Reads the conversation where someone asks for access and points out patterns seen in past takeovers (urgency, pile-on pressure, asking for release rights with no history). It talks about the request, never about who wrote it.
- Changes nothing on its own. `ajar apply` can add the recommended protections, but only after the maintainer reads the plan and types an exact confirmation, and every apply can be undone. The maintainer decides.

Real output on one of the demo repositories, where a release workflow uses a publishing secret. It was run with a login that can read admin-only settings, which is what a maintainer sees on their own repository:

```
$ ajar check ajar-dev/demo-autorelease
ajar-dev/demo-autorelease: write covers prepare-release but reaches credentials with no approval
  step; recommended now: triage.

WHAT EACH ROLE CAN DO HERE
  no role (any account): pull requests from a fork; reviews and comments
  triage: organize issues and pull requests
  write, beyond triage: push, direct push to main, merge, landing code with no approval, version
    tags, releases, swapping release assets, release automation with a credential, reading secrets,
    overwriting secrets
  maintain: same as write here
  admin: everything, including settings and secrets

RECOMMENDED NOW: triage
  Smallest role that covers the request: write; move to it after applying the required changes
  - required: move DEMO_PUBLISH_TOKEN to an environment with a required reviewer and prevent
    self-review, and make .github/workflows/release.yml#publish use that environment
PROTECTIONS for write (simulated; nothing was changed): add a default branch ruleset (pull request
  with 1 approval); add a tag ruleset for v*; turn on immutable releases
RESIDUAL RISK (write, all changes applied): write can still publish a new GitHub Release with assets
  using a tag outside v* or one that exists, and the assets need not match the code; replace a
  secret stored in the release environment, without reading it.
COULD NOT READ: nothing from the endpoints this tool uses

Evidence for each line (file:line, endpoints, docs) and the full report: add --details.
```

In plain words: give triage now; give write only after the secret sits behind an environment that needs a reviewer's approval.

Without a login, `ajar check` on the same demo cannot read what only an admin can read: it lists 4 items under COULD NOT READ ("4 need admin to read (no login was used)"), marks "swapping release assets" as "unknown (needs admin to read)", and says that moving to write also needs the repository and organization secret names to be read. It still recommends triage now. This is on purpose: "unknown" never counts as safe.

## Install

Requirements: Python 3.10+. Optional: the [GitHub CLI](https://cli.github.com/) (`gh`), logged in with your own account (`gh auth login`), to read private repositories and settings that need admin, and for `apply`/`undo`. Without it, `check` reads with `GITHUB_TOKEN` (or `GH_TOKEN`) if set, or with no token.

See the quick start above (Windows, or macOS / Linux). With pipx:

```
pipx install https://github.com/ajar-dev/ajar/archive/refs/heads/main.zip
```

or, from a local copy:

```
python3 -m venv .venv && . .venv/bin/activate && pip install -e .
```

The package is `ajar-cli`; the command is `ajar`. For new AI analyses (`review --live`), install the extra: `pip install -e ".[ai]"`.

## Use

```
ajar demo                                      # recorded scenario, offline (add --details for the evidence)
ajar check OWNER/REPO                          # short report
ajar check OWNER/REPO --intent review-only     # the task: prepare-release (default) or review-only
ajar check OWNER/REPO --details                # full report, with the evidence for each line
ajar check OWNER/REPO --json                   # complete result as JSON (docs/json-output.md)

ajar review https://github.com/OWNER/REPO/issues/123   # analysis of the access request
ajar review request.txt                                # or a text file, or - for stdin
```

`review` without `--live` only replays recorded answers and sends nothing. Those exist only for the XZ cases in `data/cases/` of a clone of this repository (they are not in the PyPI package), for example `ajar review data/cases/xz-2022-java-thread.txt`. For any other text, `review` works only with `--live`, which calls Claude and needs your own API key in `~/.config/genhacks/env` as `GENHACKS_ANTHROPIC_KEY=...` (chmod 600). Output format: `docs/review-output.md`.

## Apply with approval

`ajar apply` adds the protections that `ajar check` recommends for the repository, and nothing else. It needs a repository admin's `gh` login.

```
ajar apply OWNER/REPO --plan   # show exactly what would be done; changes nothing
ajar apply OWNER/REPO          # show the plan, then ask you to type: apply OWNER/REPO
ajar undo FILE                 # revert one apply; asks you to type: undo OWNER/REPO
```

- The plan lists one change at a time: what changes, which risk in the report it closes, the API call (method and path), and whether it can be undone. Items already in place are skipped and listed as skipped.
- What it can add: a ruleset `ajar: protect default branch` (changes only by pull request with 1 approval, old approvals dismissed on push, the last push approved by someone else), a ruleset `ajar: protect release tags` (version tags cannot be created, moved or deleted), and an environment `release` with you as required reviewer and self-review prevented, deployable only from the protected refs: the default branch and the version tags (GitHub cannot mix "protected branches only" with tag rules, so they are named one by one). In both rulesets only the admin role can bypass (an admin can change rulesets anyway); write and maintain cannot.
- Immutable releases is asked separately, after the rest, with its own typed confirmation (`immutable`): turning it off later does not unlock releases published while it was on. Saying no leaves the rest applied.
- Anything other than the exact text cancels, and there is no flag to skip the question. If the account is not an admin, nothing is changed.
- It never edits workflow files and never reads, copies or moves a secret. At the end it lists the manual steps (recreate the secret in the environment, point the job at it, delete the old secret) and writes a suggested workflow patch to a local file for you to review; it never applies the patch.
- Before each write, `apply` reads that item again and stops if it is no longer as the plan showed it (someone changed it after you confirmed); nothing is sent for it. Every apply writes an undo file outside the repository (`~/.local/state/ajar/undo/OWNER-REPO-<time>.json`, readable only by you, in a folder only you can write; Ajar refuses a state folder others can write) before each next call, with what GitHub stored after each write, and prints the undo command. If a call fails, it stops there, keeps the undo file with what was already done and shows how to revert it. Ctrl-C marks the call in flight as uncertain in the file and prints its path.
- `undo` reverts an item only if it is still exactly what Ajar wrote. If someone changed it since (a reviewer added, enforcement turned off, a rule edited), that item is skipped and the plan says what changed; it is never overwritten. It deletes the rulesets it created (not one renamed or changed since), puts back the previous settings of what it changed (shown in the plan before you confirm), removes the branch and tag rules it added to an existing environment, and deletes the environment it created (with its rules) only if it is unchanged and holds no secret, no variable and no rule Ajar did not add; if it cannot list them, it leaves the environment as it is. It reads each item again right before sending, so a secret added while you were confirming also keeps the environment. An undo file from an older Ajar has no record of what was written, so `undo` leaves its items alone and says so. The undo file itself is checked: the settings it would put back must have the shape Ajar writes.
- After applying, it runs the check again and shows what changed in the report, and why anything still open stays open (for example, the job does not use the environment yet).
- Exit codes: 0 done (or `--plan`), 1 cancelled, 9 not an admin, 10 a call failed (the undo file is kept); the others as in `check` (`docs/json-output.md`).

## Ajar watch (a GitHub Action)

`ajar check` needs someone to run it. Ajar watch runs it for you and opens **one issue** when what triage, write or maintain can do changes (for example: "Write: publish a release with your secret — was NO, now YES"). With no change it does nothing. It only reads settings; it never changes them.

Copy [`examples/ajar-watch.yml`](https://github.com/ajar-dev/ajar/blob/main/examples/ajar-watch.yml) to `.github/workflows/ajar-watch.yml`:

```yaml
on:
  branch_protection_rule:
  push: { branches: [main], paths: [".github/workflows/**"] }
  schedule: [{ cron: "17 6 * * *" }]
  workflow_dispatch:
permissions: { contents: read, issues: write }
jobs:
  watch:
    runs-on: ubuntu-latest
    steps:
      - uses: ajar-dev/ajar@<commit-sha>   # full 40-character SHA of a commit you reviewed
```

- **Pin the Action to a commit SHA: `uses: ajar-dev/ajar@<commit-sha>`.** A branch or tag can be moved to different code later; a SHA cannot. The Action installs Ajar from its own checkout, so the SHA fixes the version of the Action and of Ajar together (nothing is downloaded from `main`).
- **Token: only the workflow's own `GITHUB_TOKEN`, with `contents: read` and `issues: write`.** Do not store an admin token as a repository secret for this or anything like it: anyone with Write can add a workflow of their own that reads that secret, which is exactly the kind of reach Ajar warns about. The Action has no secrets and its example workflow does not use any.
- **What it can't read shows as NOT READ, never as safe.** `GITHUB_TOKEN` cannot see settings only an admin can read (for example the details of a classic branch protection or the secret lists), so those items appear as NOT READ, and a change from or to NOT READ is reported as a change. For the complete picture, an admin still runs `ajar check OWNER/REPO` locally.
- **When it runs:** a branch protection rule is created, edited or deleted; a workflow file is pushed to your default branch; once a day; and by hand. GitHub has no workflow event for a collaborator being added or for rulesets and environments, so the daily run is what catches those. It is not real time.
- **The last result** is kept as a hidden line (statuses only, no names, no evidence) in the body of the issue the Action opened. The first run opens that issue and closes it; a change adds a comment with the difference, refreshes the body and reopens it. Anyone who can edit issues can edit that line, so treat the issue as a notice, not as a record.
- It does not check out code, does not run on `pull_request_target` and does not run anyone's code: it reads settings through the API. By default it installs the copy of Ajar that came with the Action; `ajar-source` is an optional input to install something else.
- **An alarm, not a lock.** Anyone with Write can edit the state issue (including its hidden line) or push a workflow of their own that does the same, and so can silence or fake this Action. It tells an honest maintainer that something changed; it does not stop anyone, and it is not evidence against someone who has Write. Keep the real protections (rulesets, environments) as the lock.
- It speaks only about settings, never about who changed them (the audit log does that).

## Browser extension (prototype)

On GitHub's invite screen (`https://github.com/OWNER/REPO/invite_member`), when you choose a role, a small panel above the buttons shows what that role could do in that repository, in the words of the Ajar report: a seal (red "Not safe yet", orange "Not confirmed", and the other seals the site uses), one or two sentences, "Recommended now: <role>" and a link to the site. Write, Maintain and Triage come from Ajar's check; Read and Admin show the report's fixed sentence; Moderate (GitHub's new role) says Ajar doesn't model it yet and never gets a green seal. If the check fails, hits a limit, finds the repository private or leaves reads unconfirmed, the panel says so and suggests `ajar check OWNER/REPO`; it never says "safe" without a complete read.

- **What it sends:** only the repository name (`OWNER/REPO`, from the address), to the Ajar server (`GET /api/check`, then `GET /api/job/<id>` until the answer is ready, the same calls as the site, with no cookies). One check per page; trying other roles does not ask again.
- **What it does not do:** it reads nothing else from the page than the address and the selected role; it does not call GitHub's API; it has no `tabs`, `cookies` or `storage` permission and no access to any host except the Ajar server; it changes nothing on GitHub (it only adds the panel) and never clicks or submits for you; the server's words go into the page as text, never as markup.
- **Limits:** organization repositories only (a personal account has another invite flow); public repositories only (on the two demo repositories, `ajar-dev/demo-autorelease` and `ajar-dev/demo-manual-release`, the server has a read-only token that also sees admin settings; on any other public repository it reads only what is public, so settings only an admin can read stay "not confirmed"); Moderate is not modeled; the recommendation is for the `prepare-release` intent, as on the site; "Full report" opens the site's start page, which does not take a repository from the link yet. If you reach the invite screen without a page load (GitHub navigates inside the page), reload it once.
- **Load it** (Chrome, Chromium-based browsers): open `chrome://extensions`, turn on Developer mode, choose "Load unpacked" and select the `extension` folder. Nothing to build. `extension/lib/` holds unchanged copies of `web/site/js/{analysis,story,config,poll}.js`, so the words are the site's; a test fails if they differ.
- **Status:** a prototype. It was run in Chromium 131 against a copy of the invite screen's structure and the live server. On 2026-12-14 it was also run on GitHub itself, signed in as an organization administrator, on the invite screen of `ajar-dev/demo-autorelease`: Write showed "Not safe yet" and Triage "No secret reached"; no invitation was sent.

## How it works

Two parts, and only one uses AI:
- The repository check is code, not AI: it reads the configuration and works out what each role can reach.
- The AI reads only the access request, never the repository. Three AIs answer on their own and the code counts the votes.

`ajar demo` replays the video's scenario offline. `ajar check` reads any public repository live, and your own private ones with your `gh` login.

- Reading: `check` and `review` send only GET requests: through `gh api` with your own `gh` login, or, for `check` without it, straight to GitHub's API with `GITHUB_TOKEN`/`GH_TOKEN` or with no token; only `apply` and `undo` write, after the typed confirmation, and only to rulesets, environments and the immutable releases setting of that one repository. It reads the repository, workflow files, rulesets, branch protection and environments. Ajar never sees or stores your token.
- Calculation, no AI: fixed rules decide what each role reaches, and every line has evidence (a workflow file and line, an API endpoint or a docs page). Most rules come from GitHub's documentation; a few come from tests on real repositories (for example the numeric ids of base roles as bypass actors, and the effect of a push restriction on merging), and where the documentation is silent the rule takes the cautious reading and the evidence says so. Protections are simulated to show what each one would change.
- AI: only in `review`. The conversation is sent to Claude; when it comes from GitHub, accounts are replaced by "Participant N". The answer must use a fixed list of 7 signals, each quoted excerpt must appear in the conversation, and answers with words that judge a person are rejected.
- 3-AI panel (precomputed, `data/precomputed/panel/`): Claude Opus 5.5, GPT-5.6 Sol (called directly at OpenAI) and Gemini 4 Argon (called through OpenRouter, pinned to Google AI Studio / Google Vertex with fallbacks off) each read the same request alone, with the same frozen instructions. A signal is shown only when at least 2 of them report it; the attention level is the one at least 2 gave, otherwise "no agreement". Agreeing is not the same as being right. The website never calls an AI live. `review --provider gpt|gemini` uses keys `GENHACKS_OPENAI_KEY` and `GENHACKS_OPENROUTER_KEY`.

## Experimental: file check

The same 3 AIs can also be asked which files in a change deserve a careful look (`ajar.review.core.review_files`; not a command and not on the website yet). In a small blind test with 8 files (3 with a planted problem, 5 normal), the panel flagged 3 of 3 and 0 of 5. Alone, Claude declined 2 files and Gemini raised 1 false alarm; a declined file still counts as needing review. A test this small is not a general measure of accuracy. Only the votes are in the repository (`data/precomputed/panel/mode2-blind.json`); the files and the answer key are not.

## How is this different from OpenSSF Scorecard?

Scorecard gives a repository an overall security score. Ajar answers a narrower question: what could this person do with this role in this repository, and what should change before you grant it.

## Honest limits

- Ajar aims to answer "unknown" whenever it could not read something. That is a goal, not a guarantee: anything Ajar tried to read and could not is listed and treated as a risk. Some inputs are not read or not modeled at all (see "Not modeled" below), and for those Ajar can still answer "no" when the honest answer is "unknown". An outside review in 2026-12 tested 20 hypotheses of this kind; 11 were confirmed and corrected, 3 more now answer "unknown", and one fix (H12) was undone after a second look ([`docs/evidence/adversarial-review-2026-12.md`](https://github.com/ajar-dev/ajar/blob/main/docs/evidence/adversarial-review-2026-12.md)).
- Ajar does not understand locks written as a script inside a workflow (for example, a step that checks who started the run). It only sees what GitHub itself enforces: rulesets, branch protection and environments.
- On someone else's repository, without admin access, several reads come back as unknown (branch protection details, secret lists, Actions settings). The report marks them "needs admin to read".
- With no token, GitHub allows 60 requests per hour. Checking one of the demo repositories takes about 15 (measured on 2026-12-15: 15 and 14), so about 4 checks fit in an hour; a large repository can need more than 40 and run out. Then the check does not stop: what it could not read is marked "API limit", stays unknown, and the report says how to read the rest (`gh auth login` or `GITHUB_TOKEN`).
- Read and admin are not calculated. The report covers triage, write and maintain; admin is a fixed line.
- The file check is experimental and was tested on 8 files only.
- It is not a vulnerability scanner. It looks at access and configuration, not at the code.
- It sees only what the GitHub API shows your account; organization settings and other people's secrets are usually out of reach.
- The AI results on the website are precomputed 3-AI panel answers (`web/site/data/panel.json`, built by `tools/build_site_panel.py` from `data/precomputed/panel/`), not generated live. Agreement is not proof.

## Not modeled

Things Ajar does not read or does not calculate. An answer of "no" does not cover them:

- OpenID Connect trust: a workflow of the role's own that mints a cloud token is not calculated, and the trust policy on the cloud side is not read.
- Self-hosted runners: `runs-on` is not read, so code that runs on a persistent runner with its own credentials is not counted.
- The workflow token (`GITHUB_TOKEN`) is not counted as a credential, even with a write permission: it gives a job started by Write what Write already has. It is used in one place: where code chosen by a pull request author may run with a write token, triage's push, tag and release answers become "unknown". The repository's default permission for that token is not read: a workflow with no `permissions:` block is not counted as holding a write token.
- Job `if:` conditions and `paths` filters: every trigger of a workflow is paired with every job in it, so Ajar can list an event that in practice does not run that job (for example a branch push next to a job with `if: startsWith(github.ref, 'refs/tags/')`). A push `branches` filter only picks which branch name is tested. The error goes toward "yes" or "unknown", never toward "no".
- Existing branches: a push to a branch that already exists (including the default branch, through an unfiltered `on: push`) is not measured against creation rules; only new branches and tags are.
- Workflows on branches other than the default branch, CODEOWNERS contents and Dependabot secrets.
- Teams and apps on a classic push restriction, and what a person given a role could do through a team or app named as a ruleset bypass actor (the answer is "unknown", not a calculation).
- Anything written as a script inside a workflow (for example, a step that checks who started the run).
- `ajar apply` simulations assume that GitHub Actions cannot approve pull requests, because that setting is read only when a real approval rule already exists.

## Evidence

What the claims rest on, with the data and a command for each, is in [`docs/evidence/`](https://github.com/ajar-dev/ajar/tree/main/docs/evidence/): a test of Ajar's answers against what GitHub allowed for a second account, on two repositories, a read-only measurement of 200 public repositories (anonymized), the 3-AI panel on 150 real access requests (aggregates only), and the evidence levels from real-world to experimental.

From a copy of this repository:

```
pip install -e ".[server,test]"                             # once: the extras the server tests need
python3 -m unittest discover -s tests -t .                  # the test suite, no network
python3 docs/evidence/200_repos_totals.py --check           # recompute the 200-repository totals from the CSV
python3 docs/evidence/predicted_vs_real_summary.py          # recount predicted vs real
python3 docs/evidence/panel_cases_summary.py                # recount the saved panel answers
```

With `.[server,test]` the whole suite runs; without it the server's 79 tests are skipped.

## Built with

- AI tools used in development: Claude Code (writing and testing the code), Claude Opus (`claude-opus-5-5`) via the Anthropic API for the access request analysis.
- Libraries and tools: Python, PyYAML, the Anthropic Python SDK and httpx (optional, for `review --live`), the OpenAI and OpenRouter HTTP APIs (panel), GitHub CLI (`gh`), FastAPI and uvicorn (optional, for the website's server).

## License

MIT, see [LICENSE](https://github.com/ajar-dev/ajar/blob/main/LICENSE). The fonts in `web/site/assets/fonts/` keep their own SIL Open Font License (the `OFL-*.txt` files next to them).
