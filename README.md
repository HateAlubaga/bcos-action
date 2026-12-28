# BCOS v2 Scan Action

Reusable GitHub Action that runs the **real**
[`tools/bcos_engine.py`](https://github.com/Scottcjn/Rustchain/blob/main/tools/bcos_engine.py)
from [Scottcjn/Rustchain](https://github.com/Scottcjn/Rustchain) and reports a
BCOS v2 trust score on pull requests.

The target installation name is:

```yaml
- uses: Scottcjn/bcos-action@v1
```

Until the action is published under `Scottcjn`, use the standalone repository:

```yaml
- uses: HateAlubaga/bcos-action@main
```

## Usage

```yaml
name: BCOS v2 scan
on:
  pull_request:
    types: [opened, synchronize, reopened]

permissions:
  contents: read
  pull-requests: write

jobs:
  bcos:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - id: bcos
        uses: HateAlubaga/bcos-action@main
        with:
          tier: L1
          reviewer: ''
          node-url: https://rustchain.org
          path: .
      - run: echo "score=${{ steps.bcos.outputs.trust_score }} cert=${{ steps.bcos.outputs.cert_id }}"
```

### L2 with a reviewer

```yaml
      - uses: HateAlubaga/bcos-action@main
        with:
          tier: L2
          reviewer: ${{ github.event.pull_request.user.login }}
```

The engine returns `tier_met=false` for L2 when no reviewer is supplied.

## Inputs

| Input | Default | Purpose |
| --- | --- | --- |
| `tier` | `L1` | `L0`, `L1`, or `L2`. Invalid values fail the step. |
| `reviewer` | `''` | Human reviewer handle; the engine requires it for L2. |
| `node-url` | `https://rustchain.org` | RustChain node used for verify links and authorized attestation. |
| `path` | `.` | Directory to scan. |
| `engine-ref` | pinned Rustchain commit | Source of the real `tools/bcos_engine.py`. Pinning avoids silent upstream changes. |
| `github-token` | `${{ github.token }}` | Token for the PR comment. Needs `pull-requests: write`. |
| `post-comment` | `true` | Create or update one marker-tagged comment on `pull_request`. |
| `install-tools` | `true` | Install Semgrep, pip-audit, CycloneDX and pip-licenses. |
| `anchor-on-merge` | `false` | Submit and anchor on merged PRs. Also requires `rtc-admin-key`. |
| `rtc-admin-key` | `''` | Secret matching the node's `RC_ADMIN_KEY`. Never printed. |

## Outputs

| Output | Meaning |
| --- | --- |
| `trust_score` | Score from 0 to 100 calculated by `bcos_engine.py`. |
| `cert_id` | `BCOS-<first 8 bytes of commitment>`, derived by the engine. |
| `tier_met` | `true` or `false`, using engine thresholds L0=40, L1=60, L2=80. |
| `commitment` | 64-character BLAKE2b commitment from the engine report. |
| `report_path` | Path to the raw engine JSON report on the runner. |

The scan step exits non-zero when `tier_met` is false, after writing all outputs.
If you only want an advisory scan, add `continue-on-error: true`.

## PR comment

On `pull_request`, the action creates one comment marked
`<!-- bcos-action:v2 -->` and updates it on subsequent runs. It contains a
shields.io score badge, tier status, certificate ID, and the seven-component
breakdown. The badge is a static shields.io image, not a hosted RustChain badge.
Visual rendering on GitHub has not been verified here.

## Attestation and anchoring

RustChain's node code exposes:

- `POST /bcos/attest` — stores an attestation; requires `X-Admin-Key` **or** an
  Ed25519 signature over the commitment.
- `POST /api/v1/bcos/anchor` — writes a zero-value RustChain ledger memo;
  requires `X-Admin-Key`.

There is no public unauthenticated anchor endpoint. Accordingly:

- `anchor-on-merge` defaults to `false`.
- Without `rtc-admin-key`, the anchor script states that nothing was submitted
  and exits. It does not print a success message.
- With an admin key, the action submits the engine report and then anchors the
  returned certificate, printing only node-returned `cert_id` and `tx_hash`.

Example for a maintainer-controlled repository:

```yaml
on:
  pull_request:
    types: [closed]

jobs:
  anchor:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: HateAlubaga/bcos-action@main
        with:
          tier: L1
          anchor-on-merge: 'true'
          rtc-admin-key: ${{ secrets.RTC_ADMIN_KEY }}
```

Live attestation/anchoring against `rustchain.org` has not been exercised,
because it requires the node operator's admin credential.

## Security notes

- Inputs are passed through environment variables, not interpolated into shell
  source. `tier` is checked against `L0/L1/L2` before the engine runs.
- The engine is downloaded from an immutable commit by default. `engine-ref`
  can be changed, so review it before overriding.
- The action uses no third-party GitHub Actions. It requires `python3`, `curl`,
  and `git` on the runner.
- `rtc-admin-key` is read from the environment and sent only as `X-Admin-Key`
  to `node-url`. Do not point `node-url` at an untrusted host when supplying it.
- PR comments require `pull-requests: write`; scanning itself needs only
  `contents: read`.
- A passing action is evidence from the configured tools, not a human security
  audit. L2 still requires real human review.

## Local verification

```bash
python3 -m unittest discover -s tests -v
BCOS_ENGINE_PATH=/path/to/Rustchain/tools/bcos_engine.py \
  python3 -m unittest discover -s tests -v
python3 -m py_compile src/*.py
python3 -c "import yaml,sys; yaml.safe_load(open('action.yml')); print('action.yml OK')"
```

## License

MIT. See [LICENSE](LICENSE).
