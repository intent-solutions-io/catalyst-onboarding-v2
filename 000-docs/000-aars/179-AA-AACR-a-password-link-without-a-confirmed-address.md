# A password link for members who never confirmed an address

December 25, 2026 UTC • catalyst-v2-bbl.25.25 • [prior evidence](178-AA-AACR-letters-that-arrive-after-an-erasure.md)

## Owner report

**When this is released, the 33 active members who never confirmed a private address can choose a new mailbox password alone, like the others. A pause, an open identity question, a mailbox that isn't proven ours or a lost private address still needs a person. Nothing of it is live yet, and no applicant advances with it.**

The page for a forgotten password has been live since December 25. It sends a link to the private address that the member once confirmed. The link works for a day and only once. But 33 members came over from the first system, and that system never asked them to confirm an address. The page answers them like everybody else, sends nothing, and a person has to help.

There is a proof that was there all along. Each of these members signed the User Agreement, and the link for that was mailed to their own address. So whoever signed could read the mail there. The import from the first system kept a fingerprint of that address. The page now compares it with the address we have on file. If the two agree, the link goes there.

| Question | Answer |
|---|---|
| For how many does it work? | For all 33. A read-only check of the live data showed that the fingerprint fits for each one and that nothing else is in the way, also not the check for several cases under one address |
| Can somebody else get the link? | Only somebody who can read the mail of the address that signed the agreement. That is the same condition as for a confirmed address |
| Can the proof be changed? | No. Only the import by the owner's login writes it, and nobody can change it later. The application can't change the address on file either |
| Does it open anything else? | No. The proof is good for this one link. No other mail uses it, and the case stays as it is |
| Does the member see anything new? | No. The page, the mail and their wording stay the same |

**Who is still left out.** Earlier members who have no case in this system at all. Attaching them waits for the lists from the mail host and the first system, and it doesn't open the page by itself, because such a case also needs a confirmed address. They have a task of their own (`catalyst-v2-bbl.25.27`).

**Until then there is a safe way for them too.** An agent first makes sure that the request is the member's own, that they are still a member, and that the mailbox is theirs and nobody has taken the access away. If one of these is open, a person decides, and nothing is changed before. Then it looks up on the signing server which address signed the member's User Agreement, sets a new password and sends a link that opens once, only for that address and only after a code by email. Without such a signature a person decides too. The link was tried with a harmless entry on December 25. No password goes by email, and nobody needs a terminal.

**What comes next.** The change goes live with the next release, together with the letters after an erasure ([report 178](178-AA-AACR-letters-that-arrive-after-an-erasure.md)). That release needs the owner's approval.

## What was built

| Part | What it does |
|---|---|
| `firstgen/mailboxes.py`, `signed_address` | Gives the address on file back when the person's own completed User Agreement was signed from it, and nothing otherwise |
| `provisioning/member_reset.py`, `recovery_address` | The one place that may use it: the confirmed address first, else the proven one. The page, the sending, the use of the link and the setting of the password all ask it again |
| The event `member_reset_requested` | Records which proof was used: `confirmed` or `signed_agreement` |
| Documents [011](../011-PP-PLAN-master-blueprint.md) and [023](../023-AT-DSGN-p5-provisioning-specification.md) | The decision with the other ways, and how the proof works and where it ends |
| Document [039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) | One row that has nothing to do with passwords: it names the owner's standing approval of December 25 for the restore test every 28 days, so that nobody asks him again |

No table, setting, migration or text changes. An address that is confirmed later replaces the proof at once, and a link to the old one stops working.

**Other ways were possible.** A person could check each member, which is what the owner's decision ends. The members could be asked to confirm the address first. But whoever opens such a mail only shows that they can read it, not that they are the member; the signature does show that. And the imported addresses could count as confirmed from now on. Then every other mail and check would use them, and nobody has decided that.

## Verification

| Check | Result |
|---|---|
| The new tests | 13 of 13 passed |
| The existing tests of the password page and of the import | 133 of 133 passed, together with the register of requirements |
| What else the change can reach | Six further modules: the database's roles, the inventory of what we send, the erasure, the earlier mailboxes, the check of a release, and the system's authority. 132 of 132 passed |
| The live data, read-only on December 25 | 33 of 33 proven, and 33 of 33 pass every other check of the page |
| How the signing links reached the members, read-only the same day | The signing service mailed none of these links itself, and nobody signed through an open link. The first system mailed them to the signer. A few agreements are older than that system; the mails with their links were looked up one by one, and each went to the signer |
| The complete suite, hosted | It hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| On the production server | Nothing was changed there. The first real use after the release is checked then |

The tests go through the whole way with an invented member: ask, get the link, choose, sign in with the new password. They also try every way in which the proof is incomplete: another signer, no signer recorded, another envelope, an entry of nobody's case, an agreement that wasn't completed, only the NDA, a company address, and an address that changed after the link was sent. One test uses the real import program instead of prepared rows.

**What the tests found.** Two tests first tried to change the address on file with the login of the application, and the database refused. So the address can't be moved that way, and one test now makes sure of it.

**Reviews.** Four agents that had no part in writing the change read it: one for security and privacy, one for the logic, one for the tests and one for the texts. Security and logic approved it. The other two found conditions without a test of their own, a headline that promised more than the page does, and a wrong instruction for earlier members without a case. Two more agents tried to refute these points, and they held. All are corrected. Two more agents read the finished commit. One approved the code. The other found that the way for earlier members without a case asked only for the signature, and not whether the person is still a member. That and two smaller sentences are corrected. The code hasn't changed since the approval. A last reader checks these corrections on the exact head, and the verdict is recorded on the pull request.

## Known limits

- An earlier member without a case can't use the page (see above).
- Somebody who no longer has the private address needs a person, as before. A change of address needs a proof of its own.
- A member with an open identity question, a pause or a mailbox that isn't proven ours is refused, as before.

## Engineering efficiency

| Point | Evidence |
|---|---|
| What the plan saved | The live data was read first. It showed that one proof covers all 33, so no table, no form and no manual check had to be built |
| What was lost | One test run, because two tests used a login that may not do what they asked |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: An active member from the first system who never confirmed an address gets the password link at the address that signed the User Agreement, and at no other. Every incomplete proof is refused as before.

Verification: The lanes and the review listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None. No table, setting or production text changes.

Privacy: The import has kept a fingerprint of the signer's address since November, and the application now reads it. Nothing new is stored except which of the two proofs was used. Synthetic data in the tests. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. After a release the previous image refuses these members as before; links that were already sent to a proven address then stop working.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
