# Keep the request form reachable after a slow boot

Catalyst operations owns the host service policy. The public form and the return
from signing depend on this proxy. One listener needs a private network address.
Starting the daemon that manages the network can precede address assignment.
If the proxy starts too early, the failed bind takes down every listener.

The [drop-in](caddy.service.d/50-catalyst-network.conf) orders the proxy after
the network daemon. Each start waits up to 20 seconds for readiness. A failed
check, failed bind or abnormal exit gets another attempt after 15 seconds.
This spacing exceeds the verified 10-second start limit interval. An explicit
stop stays stopped. The bounded check avoids a dependency on a target that can
wait indefinitely. No listener becomes less restrictive.

## Authorize and verify the package

Use [release control](../../../000-docs/032-OD-CHNG-release-control-and-host-requests.md)
and [the engineering contract](../../../000-docs/009-DR-STND-developer-workflow-and-quality-contract.md).
Require separate authority for a host policy installation. Retain the decision,
operator, command, attempts, identities, hashes and output in restricted custody.
This procedure grants no access and performs no application deployment.

1. Check the reviewed head, fetched main parent, integrated tree, checks and
   independent acceptance. Stop if the authorization, host, inputs, review or
   deployed application has changed. Confirm no other administrator is making
   changes. A manager reload can also load unrelated pending unit changes.
2. From the verified main commit, export only this installer and policy. Use
   an authenticated transfer into a fresh administrator-only directory.
   Compare the archive hash and both extracted files with the approved Git
   objects before execution. The revision argument records that external
   verification. A supplied revision alone cannot establish provenance.

   ```sh
   revision=$(git rev-parse --verify 'origin/main^{commit}')
   package=deploy/production/proxy-boot
   git archive "$revision" "$package/install.py" \
     "$package/caddy.service.d/50-catalyst-network.conf" > proxy-boot.tar
   test "$(git get-tar-commit-id < proxy-boot.tar)" = "$revision"
   sha256sum proxy-boot.tar
   ```

3. Save and hash the current proxy configuration and included file privately.
   Validate the configuration as the service user. Record the running process,
   invocation, service settings, dependency health, application readiness and
   successful external GETs for the form and signing return. Never submit a
   form or use a real signing link to test the policy.

## Apply without interrupting service

Use the approved administrative route. From the extracted package directory,
use the same verified revision in each command. Check first.

```sh
/usr/bin/python3 -I install.py --check --revision "$revision"
```

On `current`, verify the existing receipt and finish. On `would-install`,
retain the reported invocation privately as `invocation`. Proceed only for the
same healthy invocation. Stop on any other result. A changed vendor service,
extra override, missing network, unsafe file, conflicting receipt or pending
manager change needs investigation.

```sh
/usr/bin/python3 -I install.py --apply --revision "$revision" --invocation "$invocation"
/usr/bin/python3 -I install.py --check --revision "$revision"
```

The [installer](install.py) serializes its own executions. It checks the boot
transaction before and after staging, asks systemd to reread unit definitions
and checks the running process and effective settings. It never signals the
proxy. Only then does it publish the host install receipt for
`catalyst-proxy-boot`. Verify the recorded repository, path, revision,
destination and hash against the merged source and installed bytes. Check both
configuration hashes, the same process and invocation, the restart count,
application readiness, public paths and the next scheduled health observation.
Remove the temporary package after preserving evidence.

## Failure, rollback and next boot

If verification or receipt publication fails, the installer attempts to
withdraw its exact addition and reread the original unit. A host interruption
can leave an incomplete pair. Stop on a missing half, changed bytes, changed
service or uncertain result. Retain evidence and reconcile before retrying.
Do not manufacture a receipt or overwrite a file.

For an authorized rollback, confirm exclusive ownership, the original absence
of the policy, the same proxy invocation and exact installed bytes. Preserve
the receipt and policy privately. Withdraw only the verified new drop-in,
run `systemctl daemon-reload`, verify the original service settings, hashes,
process, readiness and public responses, then retire the matching receipt
from the live receipt directory. Investigate any discrepancy before continuing.
Rolling back restores the risk of a failed bind remaining down. No service
restart or network change belongs in this procedure.

At the next separately authorized boot, compare the network and proxy journal
times, retries, application readiness, public GETs and monitor results. If
retries continue, check network readiness, bind errors and configuration
validation immediately. Escalate unresolved availability through the established
technical incident route. Never open the private listener to work around a
failure. A running process alone cannot prove recovery of the public form.
