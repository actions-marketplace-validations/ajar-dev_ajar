# Changelog

## 0.2.1 (2026-12-14)

- The workflow token (`GITHUB_TOKEN`) with a write permission is no longer counted as a credential. This undoes the review item H12 (see `docs/evidence/adversarial-review-2026-12.md`); only a stored secret or OIDC counts. 0.2.0 still has the H12 rule.
- Browser extension prototype (`extension/`): shows what the chosen role reaches, according to Ajar, on GitHub's organization invite screen.
- `docs/evidence/fresh_sample.py`: draws a new sample with the criteria of the 200-repository measurement and prints only totals.

## 0.2.0 (2026-12-13)

- First release on PyPI (`ajar-cli`).
