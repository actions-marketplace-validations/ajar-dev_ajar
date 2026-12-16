# 200 public repositories: what Write can reach

Ajar's read-only check was run on 200 randomly sampled public GitHub repositories that publish releases from GitHub Actions. This page gives the method and the per-repository results, with every repository anonymized. You can recompute the totals from the CSV in one command.

- Data: [`200-repos-anonymized.csv`](200-repos-anonymized.csv) (one row per repository)
- Script: [`200_repos_totals.py`](200_repos_totals.py) (Python standard library only)
- Check: `python3 docs/evidence/200_repos_totals.py --check`

## Totals (role Write, no admin on any of the repositories)

| What Write could do without approval | Repositories | Share |
|---|---|---|
| Publish a GitHub Release | 197 of 200 | 98.5% |
| Reach a secret or credential (read a secret, or run a workflow that uses one) | 156 of 200 | 78.0% |
| Push straight to the default branch | 71 of 200 | 35.5% |

These are lower bounds. Everything the check could not confirm from public data is counted as "not confirmed", never as safe. With a token that has no admin rights, "no" almost never appears for the push question: when a branch has a rule (for example "require a pull request"), the list of who may skip it is only visible to admins, so the answer stays "not confirmed".

Values in the CSV:

- `yes`: the check found a path that needs no approval.
- `no`: the check found that the role cannot.
- `not_confirmed`: something needed to decide could not be read (for example, protection details visible only to admins).
- `not_shown`: the value was left out of that row on purpose (see "Anonymization"). It is never a `yes`.

Columns: `create_github_release`, `push_default_branch` and `reach_credential` (`reach_credential` is yes if the role can read a repository secret from a new workflow on a new branch, or run an existing workflow that uses a credential, OIDC included; otherwise not confirmed if either was unreadable; otherwise no).

## How the sample was drawn

- Date: 2026-11-29 (readings between 14:55 and 16:00 UTC), Ajar 0.2.0, `ajar check OWNER/REPO --json`, read-only, with an ordinary GitHub account that had no admin rights on any of the repositories.
- Search: `is:public fork:false archived:false pushed:>2026-08-01`, plus a star band.
- Star bands (four, 50 repositories each): 100-999, 1,000-4,999, 5,000-19,999 and 20,000 or more. The labels in the CSV are `100-999`, `1k-4.9k`, `5k-20k` and `>20k`.
- Drawing:
  - the two lower bands: creation days drawn at random between 2008-01-01 and 2026-11-28, each drawn day taken whole (no day had more than 100 repositories), so every repository has the same chance;
  - the two upper bands: the whole population, enumerated by creation-date ranges (6,260 and 1,807 repositories);
  - candidates of each band were shuffled with a fixed seed and checked in that order until 50 had a release workflow.
- Fixed seeds: `20261129` (base) and derived strings per band and purpose.
- Inclusion: a workflow file in `.github/workflows` of the default branch with at least one release signal: a `release` trigger; `push` with `tags`; `gh release create` or `gh release upload`; semantic-release, goreleaser or jreleaser; or a release action from a fixed list.
- Exclusion: forks, archived repositories, repositories not pushed since 2026-08-01, repositories without a release workflow. Nothing was excluded after the check ran.
- Funnel: 9,070 candidates, 409 checked, 331 with workflows, 200 with a release workflow, 200 in the sample.
- Owners: 134 organizations and 66 personal accounts.
- Execution: 200 checks, one at a time, 0 read failures, 4,537 API calls, about 61 minutes.
- Repeatability: 10 repositories drawn at random were read again 17 to 60 minutes later; every status and every decision came out the same.

## Checked by hand, without the tool

20 of the 200 were also judged without Ajar: the raw API data and workflow files were read by two AI agents that did not see Ajar's output, and one more AI pass re-judged each disagreement. This was not a human review.

- Release creation: 20 correct, 0 wrong.
- Direct push to the default branch: 5 correct, 0 wrong, 15 could not be decided from public data (Ajar also said "not confirmed" on those 15).
- Secrets or credentials: 15 correct, 0 wrong, 5 could not be decided.
- No bug was found in the code. One naming issue: `run_release_automation = yes` can come from a job that uses a secret on a release event without publishing anything.

## Anonymization

The repository names, owners, URLs, descriptions, languages, dates and exact star counts are not published, and neither are the 20 hand-checked repositories. Nothing in this folder lets you look a repository up.

- Row order is shuffled; the `id` is not the sampling order.
- Stars appear only as one of the four bands.
- Two fields that were measured are not in the CSV at all, because together with the others they made too many rows rare: the owner type (organization or personal) and `run_release_automation`.
- Rare rows: for every row, the CSV was checked so that its published values match at least 5 of the 200 real rows. 16 rows did not, and were treated by leaving one value out (`not_shown`): 9 rows without `reach_credential`, 3 without `create_github_release`, and 4 without `stars_band`. Only values that were not `yes` were ever left out, so the three totals above still come out exactly.

## Names

The repository names are withheld so that this page does not publish the weak points of other projects. They are available in private to the GenHacks judges, on request. What is public is a fingerprint of the list, so the list cannot change after the fact.

- SHA-256 of the canonical list: `26291f73d33d291b10aea1ec67f48658a340c98ebb47239e2121b57d78b70017`
- Canonical format: one `owner/repo` per line, lowercase, sorted in plain byte order (`LC_ALL=C sort`), UTF-8, LF line endings, a line break after the last line (200 lines, no header, no blank line).
- To check a list you receive: `sha256sum 200-repos-names.txt` must print the value above.
- The list is the set of the 200 repositories behind the CSV. The CSV rows are shuffled with a random seed, so the `id` does not point to a name; the hash covers the set, not the order of the table.

## Check it with your own sample

The 200 names are withheld, so you cannot rerun exactly these 200. You can draw a new sample with the same criteria and compare the totals. [`fresh_sample.py`](fresh_sample.py) does the whole method and prints the totals in the same definitions as `200_repos_totals.py`. With `--show-names` it also prints each sampled repository and its three answers, to the terminal of whoever runs it only (nothing is written to disk).

```
python3 docs/evidence/fresh_sample.py --n 50 --seed 20261214
```

- Needs a login (`gh auth login`) or `GITHUB_TOKEN`, and `ajar-cli` installed (or a checkout). Read-only: every request is a GET. Nothing is written to disk.
- It draws the same four star bands (`--n` is split evenly), screens candidates for a release workflow with the same fixed signals, runs `ajar check --json` on each one and counts the role Write. A check that fails counts as `not_confirmed`, and the failures are printed.
- Names are printed only if you pass `--show-names`, to your own terminal. By default it prints the SHA-256 of the sorted list of names (same format as above), so two people can confirm they drew the same repositories without sharing names.
- Cost: about 23 core API calls per repository for the check (29/11: mean 22.8; 2026-12-15: 19.0), plus one per screened candidate, plus about 160 search calls (paced to the search limit; the upper star bands are listed in full). With a login, 50 repositories took 1,066 core calls and 25 minutes. When a limit is reached the script waits for the reset and goes on. Without any token it refuses to start (60 calls per hour is not enough).
- The same seed gives the same drawing only on the same UTC day (creation days are drawn up to yesterday) and only if GitHub's search index is unchanged (stars and push dates move), so a seed alone does not reproduce a past sample; the printed hash is how you tell.

Our own run, as it came out ([`fresh-sample-2026-12-15.txt`](fresh-sample-2026-12-15.txt)): date 2026-12-15 (UTC), seed `20261214`, `--n 50` (13, 13, 12 and 12 per band), ajar-cli 0.2.0 (the code already had H12 undone, as in commit 43d8553; the version number changed to 0.2.1 only afterwards, in fd8ee30), ordinary read-only token, 8,588 candidates, 117 screened, 50 in the sample, 0 read failures.

| What Write could do without approval | 2026-12-15, 50 repositories | 2026-12-15, 200 repositories (second sample) | 2026-11-29, 200 repositories |
|---|---|---|---|
| Publish a GitHub Release | 50 of 50 (100%) | 190 of 200 (95.0%) | 197 of 200 (98.5%) |
| Reach a secret or credential | 40 of 50 (80.0%) | 153 of 200 (76.5%) | 156 of 200 (78.0%) |
| Push straight to the default branch | 20 of 50 (40.0%) | 76 of 200 (38.0%) | 71 of 200 (35.5%) |

With 50 repositories one standard error is about 6 points, so all three are within that of the 200-repository run.

Second sample of 200 ([`fresh-sample-200-2026-12-15.txt`](fresh-sample-200-2026-12-15.txt)): seed `20261215`, `--n 200` (50 per star band), ajar-cli 0.2.1, ordinary read-only token, 9,377 candidates, 440 screened, 0 read failures, 96 minutes. Only 3 repositories are in common with the 200 of 2026-11-29. With 200 repositories one standard error is about 3 points, and the three totals are within that of the first 200. `not_confirmed` is 10, 47 and 124 (release, credential, push) and never counts as safe; no answer was `no`. Push is high in `not_confirmed` because branch protection can only be read by an admin. The name hash is in the file, so anyone who draws the same repositories can compare.

The first run of this script, on 2026-12-14, gave 47 of 50 (94%) for credentials. That run counted the workflow token (`GITHUB_TOKEN`) with a write permission as a credential, by a rule added on 2026-12-12 and undone on 2026-12-14 ([adversarial-review-2026-12.md](adversarial-review-2026-12.md), H12). Its output stays in the history of this folder. The seed was the same, but the run above started after midnight UTC, so the drawing of creation days changed and the sample is a different one (the name hashes differ). On this same sample, the code with that rule gave 43 of 50 (86%) with one read failure, against 40 of 50 without it: the rule accounted for 3 or 4 of the 50, and the rest of the gap to 94% is the other sample.

## What this does and does not show

- It shows what the configuration of public repositories allows a Write collaborator to do, read from the GitHub API. It does not test it by writing: write tests are in [predicted-vs-real.md](predicted-vs-real.md).
- The `reach_credential` answers assume GitHub Actions is enabled. The check cannot read that setting without admin, and the repositories have active workflows, but it was not verified.
- The sample covers only repositories with a release workflow, on one day. It is not all public repositories, and configurations change.
- The names are not published, so you cannot rerun exactly these 200. You can rerun the method on a new sample (see "Check it with your own sample") or on any repository: `ajar check OWNER/REPO`.
