# The monthly production restore and its receipt

One command restores a real backup set into a throwaway target, checks it, removes it and writes the receipt the
release gate asks for. A release with a fresh receipt needs no owner exception.

`scripts/production_restore.sh` does the work, and its header lists every option. This page says what the receipt
proves, who does which part, what has to be true first and how to run it.

**Status on December 25, 2026.** The first real backup set was restored on the production host. Every table and document
matched the set, and the roles, the migrations and the journal went back. The run then stopped at the repeated erasures: a
letter had arrived after one of them. So there is no receipt. The change `catalyst-v2-9kg.128` lets a person decide about
such a letter and the system carry that out (item 4 below). It has to be released before the next run.
The effect journal has still never been copied off the host. Until both are done, each release needs an
[owner exception](guarded-rollout.md#owner-exception-for-a-missing-or-stale-restore-drill-receipt).

## What the receipt proves

| Proved by a receipt | Not proved by it |
|---|---|
| The set's manifest has the digest you gave, and every table and document matches it | The set's name, age and commit, and the journal it names: all come from its own `receipt.json`, which that digest does not cover |
| The effect journal put back is a complete copy, of the journal the set names, and no older than the set | That this copy, or the set, came from off the host: that rests on steps 1 and 3 |
| Recorded erasures were applied again and the post-restore review ran | An application serving the restored data |
| The target and everything restored into it were removed | The opening of a sealed agreement: its key is never in a backup |
| | A release of the restore hold, or the rebuild of a lost host |

A receipt holds references, digests, times and durations. It has no name, address, count or key. It carries the identity
of the effect journal the set names, and `check-rollout` compares that with the live journal. So a receipt from a
synthetic drill, a failed run or another system is refused, as long as nobody altered the set's `receipt.json`. The
approval and the machine are recorded as the operator gave them; nothing verifies them.

## Who does what

| Part | Who |
|---|---|
| Approve restoring production data. The isolated restore test every 28 days has a standing approval of December 25, 2026 ([011](../../000-docs/011-PP-PLAN-master-blueprint.md) section 4.6, `2026-12-25-standing-operations`). Every other restore needs its own recorded go (011 section 5) | The owner |
| Decrypt the journal copy that comes from the off-host store | The isolated verifier. No other machine holds that key |
| Decrypt a set that comes from the off-host store, which has a different key | Not settled. No approved procedure yet brings one to the production host, and its plaintext may exist nowhere else |
| Run the command, check the receipt and remove the private copies made for the run | The engineering agent |
| Track the next due date and the checklist, with nothing secret in either | The operations assistant |
| Keep an independent recovery key for the journal copy | A person the owner names. The owner may do it |

A monthly run needs nothing from the key holder. The isolated verifier decrypts the journal copy for it. The independent
key matters when the production host and the verifier are both lost, so it must stay off every machine and out of every
vault an agent can reach. An agent, a service account and an assistant that works inside the owner's own account cannot
hold it. The key holder's only task is one short test: decrypt a synthetic file when the key is enrolled, and again
once a year.

## Before the first run

1. The receiver has completed one verified cycle of the journal copy. See
   [ciphertext-only journal custody](README.md#ciphertext-only-independent-journal-custody).
2. The owner has approved the restore of production data on the production host. Document 026 section 6 allows it nowhere
   else. `--recovery-host` exists for a machine that a later owner approval names. A receipt stays on the machine that
   wrote it, so one from a recovery host never counts for a release of the production host.
3. The erasure key is at hand, and the head that the last erasure, handoff or letter decision printed. If no erasure was
   ever made, the head is `none`.
   If the key was ever rotated, the file with the earlier keys is at hand too
   ([027](../../000-docs/027-OD-OPNS-secret-rotation-runbook.md) says how it is kept).
4. No letter that arrived after an erasure is still undecided. The replay stops at one with
   `replay_mail_scope_unreconciled`, and so does a real recovery. `manage.py catalyst_erase --subject <reference>
   --later-mail-list` shows them for one erased person. How to treat each is a privacy decision for that case, and
   document 026 section 16 says how it is carried out. Use a set taken by a release that has erasure migration 0013,
   because the restore runs the code of the commit that took the set, and a journal copy made after the last decision.
5. Nobody with a confirmed second address has been erased. After such an erasure the replay refuses every later set with
   the same code (`catalyst-v2-9kg.133`).

## Run it every 28 days

The release gate accepts a receipt for 35 days. A run every 28 days leaves a week to repair one that failed.

1. Choose the newest completed set, taken in the last 7 days. Read its manifest digest from the receipt kept with the
   off-host copy, never from the set. The command only reads the set, so give it one that is on the host where it is.
   Once a procedure brings an off-host set to this host, use one at least every third run: only that shows a recovery
   works after the host is lost. Until then, report that part as not run.
2. Put the tool in a private directory on the production host. The two scripts and the receipt check come from the
   reviewed commit that holds them. The stack definition comes from the commit that took the set, which the set's
   `receipt.json` names. It is normally the commit production serves:

   ```bash
   put() { ssh "$HOST" "install -d -m 0700 '$DIR' && tar -x -C '$DIR'"; }
   git archive "$TOOL_COMMIT" scripts/production_restore.sh scripts/production_stack.sh \
     deploy/staging/adapters/health_receipts.py | put
   git archive "$SET_COMMIT" deploy/production/compose.yaml deploy/staging/egress-deny | put
   ```

3. Recover the journal copy through the verifier, as step 6 of the custody procedure describes. It arrives in a private
   directory on the production host. The recovery step writes the receipt beside it on this host, so the receipt shows a
   complete copy and not where the copy was kept.
4. Put the erasure key in a private file under `/dev/shm`, and the earlier keys in a second one if there are any.
5. Run the command as root, from the directory of step 2, with the image of the commit that took the set and the recorded
   approval. `CATALYST_DRILL_RECEIPTS` is in the protected stack environment. The health check reads that directory too,
   so one that exists keeps its owner and mode. Add `--erasure-previous-keys` if there are earlier keys. The command
   needs 5 GB free, or four times the set's size if that is more, both in the temporary directory and in Docker's own:

   ```bash
   cd "$DIR" && { [ -d "$CATALYST_DRILL_RECEIPTS" ] || install -d -m 0700 "$CATALYST_DRILL_RECEIPTS"; }
   scripts/production_restore.sh --image "$SET_IMAGE" --set "$SET" --manifest-sha256 "$DIGEST" \
     --journal "$COPY" --erasure-key "$KEY" --erasure-head "$HEAD" --approval-ref "$APPROVAL" \
     --receipts "$CATALYST_DRILL_RECEIPTS"
   ```

6. Check the receipt with the rule the release uses. `$LIVE_JOURNAL_ID` is `journal.id` in the output of
   `manage.py catalyst_release readback effects`. Exit 0 means accepted:

   ```bash
   python3 deploy/staging/adapters/health_receipts.py production-restore "$CATALYST_DRILL_RECEIPTS" "$LIVE_JOURNAL_ID"
   ```

7. Remove the private copies you made for the run: a decrypted off-host set, the journal copy and the erasure keys. The
   command removes only its own copies, and says so on every way out. Never remove one of the host's own backup sets.

Keep the output private. It holds no row and no address, but a refused erasure replay names the internal references of the
cases it stopped at. Never paste it into a pull request, an issue or the shared task record.

The run starts a database and one-off commands on an internal network. No web, worker, fetcher, mail or provider process
starts and no port is published, so the serving application is untouched and nothing can be sent. Each container is
limited to 2 GB of memory and is stopped before a serving one if the host runs out.

The time it reports starts with an empty host and the decrypted inputs in place. It leaves out fetching and decrypting an
off-host set, so add that time before you compare it with the recovery objective.

## When it does not pass

- **Exit 2.** It refused before it started anything, and the message says why.
- **Exit 1.** A check failed or the run was interrupted. No receipt was written. The command still removes its target, and
  prints `LEFT BEHIND` if it could not show that all of it is gone. After that line, or after a kill it could not catch,
  containers, volumes and networks named `catalyst-restorecheck-*` can remain, and directories named
  `catalyst-restorecheck.*` in the temporary directory and in `/dev/shm`. They hold real data and the erasure keys:
  remove them before the next run, which refuses to start until they are gone.
- Never write, edit or copy a receipt by hand, and never use one from a rehearsal.
- A release that cannot wait for a repaired run needs a new
  [owner exception](guarded-rollout.md#owner-exception-for-a-missing-or-stale-restore-drill-receipt).
