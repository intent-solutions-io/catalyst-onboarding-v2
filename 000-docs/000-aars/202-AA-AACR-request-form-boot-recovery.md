# 202. Restore the public form after a slow network start

## Owner report

The public request form and the return from signing were unavailable for about
23 hours. Each route failed 694 consecutive external checks. The checks cannot
tell us how many people tried to use the form. The application was healthy.
Its host proxy tried to bind a private address before the network supplied it,
exited and never tried again.

Starting the existing proxy restored service on December 30. All 30 external
observations in the following half hour succeeded. We checked the form in
desktop and mobile browsers. We submitted zero applications, sent zero
messages and changed no applicant record. No live signing was exercised.

The proposed service policy waits briefly for the network and retries failed
starts. In isolation the form recovered after a delay longer than the incident's
startup delay. We also proved that installing and removing the policy can leave
the serving process alone. The owner authorized one reviewed change and its
installation. No further owner decision is required within that scope. The
remaining live proof must come from the next real boot. A restricted companion
holds operational evidence and the approval record.

## 1. Objective and scope

Restore the availability of intake and signing without changing the access
boundary in [002 §7, REQ-026](../002-PP-PROD-product-requirements.md#7-traceability-matrix).
Incident `catalyst-v2-737` covered restoration. `catalyst-v2-ck7` covers prevention.
See [status 006](../006-LS-STAT-status.md), [register 090](../090-RA-REFF-remediation-register.md#operational-recovery-integration)
and [release control 032](../032-OD-CHNG-release-control-and-host-requests.md).

## 2. Results

The live application continued to serve revision `cab5bee`. One start of
the existing service restored access. Eight external GETs including path
variants and two assets returned 200. Both asset hashes matched. From
21:39 through 22:09 UTC, the independent monitor recorded 15 successes per
route. Two scheduled host checks passed. No further proxy restart occurred
in that window. The release, credentials, agreements and routing stayed unchanged.

## 3. Design and tradeoffs

The [eight-line policy](../../deploy/production/proxy-boot/caddy.service.d/50-catalyst-network.conf)
uses the existing service manager. Starting the network service alone did
not guarantee an address. A trial of the general online target held up boot
indefinitely. A 20-second readiness check lets other services proceed on
failure. The 15-second retry interval exceeds the verified start limit window.
An early readiness signal can still precede a successful bind. Failure of
the proxy itself gets the same retry. An intentional stop stays in effect.

## 4. Verification evidence

Isolated boots used systemd 255, the matched proxy package and vendor service,
synthetic network readiness, two test listeners and no external network.
The candidate policy matched the bytes exercised during the incident trial.

| Trial | Observation |
|---|---|
| Original service | It stayed failed after the missing address appeared. |
| Network ready during startup | Both listeners served 200 without a retry. |
| No address | General boot reached the multi-user target in 20 seconds. The service kept retrying. |
| Long delay | The incident trial supplied the address after 708 seconds. Both listeners recovered during retry 20. |
| Readiness precedes address | A real bind failed. Both listeners recovered once the address appeared. |
| Abnormal exit and operator stop | The crash recovered on one retry. The stop held beyond the retry interval. |
| Install, repeat and rollback | The same invocation served both routes. Repeating the install left the receipt untouched. |
| Conflicting input | The installer refused an unsafe directory, a missing receipt, a different invocation and a competing lock. |

The [installer tests](../../tests/test_proxy_boot.py) include failures during
unit verification, manager reload, process readback and receipt publication.
All 153 selected tests passed in the isolated Python 3.14 and PostgreSQL lane.

```sh
PYTEST_ARGS="--tb=short -q tests/test_proxy_boot.py tests/test_staging_proxy.py tests/test_acceptance.py tests/test_select_tests.py tests/test_release_package.py" scripts/test.sh
systemd-analyze verify default.target caddy.service
```

The systemd command ran inside the isolated boot environment. The first
fixture for the removal trial had the wrong owner. The installer refused it.
We fixed only the disposable fixture and verified the refusal of the remaining
incomplete state before testing removal. No production restart, reboot, form
submission or provider write was part of these checks.

## 5. Findings and root cause

The application and its local readiness endpoint could stay healthy throughout
the proxy failure. The external monitor detected both broken routes. Alert
acceptance alone did not establish acknowledgement or restore service. The
initial start preceded completion of the incident entry and the estate procedure
review. That sequence is recorded in the restricted companion. The subsequent
policy change has its own prior authority and install controls. The available
evidence does not establish what initiated the original reboot.

## 6. Lessons and acceptance

Use the public form and signing return as independent recovery checks. Retain
the existing alerts because retries cannot fix a broken configuration or an
unavailable network. Reconcile persistent failures through technical incident
response. A successful start on a healthy network cannot establish recovery
from a delayed address on the actual host.

## 7. Operational impact

The [installer](../../deploy/production/proxy-boot/install.py) checks the exact
policy, vendor unit, dependency, boot transaction, effective settings and
serving invocation. It rereads systemd unit definitions and publishes the
install receipt. There is no second scheduler, new subscription, database
change, proxy configuration change or application deployment. A permanent
fault can generate repeated attempts and logs until an operator intervenes.

## 8. Rollback and validation

Follow the [installation and rollback procedure](../../deploy/production/proxy-boot/README.md).
Preserve the evidence, withdraw only the verified addition and reread unit
definitions. Confirm the original settings, same running process, unchanged
configuration, readiness and both public paths. Reverting the Git change alone
leaves the host configuration in place.

## 9. Next steps and authority

Verified owner decision `CK7-20261230-2241Z`, December 30, 2026, 22:41 UTC,
allows one incident branch `fix/catalyst-v2-ck7-proxy-boot` from
`b26a2d5426eaef743516f8fd9a5c6a76aed700f4`. The prior review-notice work
stays parked unchanged. The decision covers independent security and
reliability acceptance, guarded integration and verified service-policy
installation through completion, revocation or session end, no later than
December 31 at 22:41 UTC. Return to the parked branch afterward.

Awaiting review at publication. [PR #411](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/411)
and the shared Bead carry the exact candidate revision, review dispositions,
hosted results, integration receipt and separate installation status under
[009 §2.3](../009-DR-STND-developer-workflow-and-quality-contract.md#23-numbered-remediation-pre-merge-acceptance).
Operations retains the first subsequent boot observation under `catalyst-v2-701`.
There is no authority to initiate that boot.

## SDLC and CI/CD efficiency

December 30 UTC. The focused run from 22:51 to 22:54 took 234 seconds including
container setup, with 186 seconds in pytest. It overlapped independent boot,
crash and stop trials. The earlier 144 intake checks exercised the deployed
source and support the incident diagnosis only. The selector requested the
whole suite for an unmapped deployment file. Hosted CI owns that full run.
The local checks covered the installer, proxy, acceptance and selection
inventories and release packaging. No migration, grant or provider contract
changed. The PR records hosted timings and findings when available. There is
no local measure of billed runner time or cache savings.

## PR handoff

Business acceptance: A late private address can recover without a manual start. A deliberate stop is respected. Retain the first actual boot observation separately.

Verification: Isolated delayed and failed boots, both listeners, abnormal exit, deliberate stop, installation and rollback, focused PostgreSQL lane and independent public GETs after restoration.

Migration: No application schema, data, role, permission, route or provider change. The host installation is separate.

Privacy: Only synthetic listeners and aggregate outcomes are public. Keep the original configuration, service identity, host evidence and operational receipts restricted.

Release prerequisites: Verify independent acceptance, guarded integration, approved merged bytes, target identity, running invocation, configuration backups and successful preflight. No application release.

Rollback and external effects: Preserve evidence, withdraw only the verified policy, reread manager definitions and verify the same process and public paths. No reboot or applicant action.
