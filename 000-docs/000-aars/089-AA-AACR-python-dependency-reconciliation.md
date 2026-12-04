# Python dependency reconciliation

**A01.1 · PR #213 · December 4, 2026 · Merged**

| Record | Reference |
|---|---|
| Bead and active branch | `catalyst-v2-6p7` · `dependabot/pip/python-dependencies-9a867f5f30` |
| Original head | `f922bd9c20605b2bfe653a36665f2608e6c5de74` |
| Starting main | `3b54168607e95318da02c2d5a88730f2b1c0c773` |
| Final head and tree | `01913083fe3068122c3b56f18d3e4ac5722b0418` · `137fc9f7228a983474df824f1ae79ed78474fbda` |
| Guarded merge verified on main | `7b05d156b010eee4c5f23125553613a8bda74f28` |

## Findings, root cause and correction

The original nine-update PR was 26 commits behind main. Shard 1 recorded 674 passes and one failure. Its test expected streaming refusal while constructing a context. PydanticAI 2.77 invokes the subclass override at async context entry. A real regression in the test's interface assumption was independently established. The original failure supplies no evidence of network traffic.

The regression now exercises the SDK entry point, requires the same refusal code, fails on a yielded response, and records zero calls to a synthetic provider. The production guard and acceptance gates are intact. The old SDK was a fallback if the new interface could not preserve the safety invariant.

The proposed browser client 1.65.2 was incompatible with the existing 1.64.1 server pin. A controlled trial pinned the verified Microsoft 1.65.2 image. All six cases still failed because the new client driver could not load libatomic.so.1 in the existing Python test image. The final tree restores the full 1.64.1 client/server pair, byte-for-byte with main. Deferred Bead catalyst-v2-46y covers qualification of a future browser update. Eight direct upgrades remain, including Ruff 0.17.6. For Django it selected the December 2 security patch 5.2.20 instead of the November release the original group proposed. Independent review downloaded and checked both distribution hashes. The regenerated locks changed only the Django stanza from the preceding candidate.

[Failed original job](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/46664364287/job/142702130620) · [SDK dispatch](https://github.com/pydantic/pydantic-ai/blob/v2.77.0/pydantic_ai_slim/pydantic_ai/models/__init__.py#L1287-L1304) · [Django release notes](https://docs.djangoproject.com/en/5.2/releases/5.2.20/)

## Engineering verification

| Check | Final result |
|---|---|
| `PYTEST_ARGS='-q tests/test_live_safety.py' scripts/test.sh` | 34 passed, 6 warnings in 117.46s (0:01:57) |
| `scripts/browser_check.sh` | 6 passed, 2 warnings in 124.66s (0:02:04) |
| `scripts/check-docs.sh` | Lint and document index passed. |
| Hosted CI | PASS: all 2989 tests executed exactly once across 4 shards; all 340 acceptance groups passed |
| Image | Build and scan passed. Main-only attestation skipped on the PR. |
| Independent release operations | Approved final tree and verified provider refusal semantics, registry digest, current documentation and Django distribution hashes. |

## Governance, production and remaining risk

PR #213 occupied the existing slot after PR #212. The guard merged it, main matched the reviewed tree, and the Bead was closed and synchronized. The completed branch was cleaned up. No separate owner decision remains on the dependency disposition.

The SDK still emits a deprecation warning for the supported usage accessor; migration must precede its eventual removal. Synthetic and hosted checks cannot establish live provider compatibility. No production deployment, feature activation or applicant mutation was requested or verified. Rollback requires review of the earlier image's security exposure.

[PR](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/213) · [Merge](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/7b05d156b010eee4c5f23125553613a8bda74f28) · [CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47440266483) · [Image](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47440266450)
