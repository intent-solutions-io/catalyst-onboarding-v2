# The signing link once more for somebody who writes back after the closing email

December 25, 2026 UTC • catalyst-v2-bbl.25.13 • [prior evidence](172-AA-AACR-line-breaks-of-an-html-only-reply.md)

## Owner report

**No applicant advances with this change, and nothing of it is live. After the release, whoever writes back after the closing email gets the signing link again without anybody having to think of it.**

Our closing email tells people that a reply is enough to carry on. A reply did open the application again. The rest was missing:

| After a reply to the closing email | Today | After the release |
|---|---|---|
| The application opens again | By itself | By itself |
| The reply gets its answer | From us | From us |
| The signing link comes again | Only if somebody here thought of it | By itself, usually within an hour after the reply is answered and closed, never at night |
| One reminder and one closing date follow | No | Yes: the reminder counts from the day the link left, the closing from the day the reminder left |

So somebody could wait for a link that never came. And whoever fell silent a second time stayed open without end.

It is the same email with the same text, for the same document. It goes out for the first two times that somebody comes back to the same agreement. At the third time a person decides how it goes on. For an application that came from the first system, a person decides from the first time on.

No signing link goes out again for somebody who writes back to withdraw, who has signed in the meantime, or whose agreement was cancelled or replaced. Whoever wants to withdraw gets the usual email to confirm it. If they never confirm, the application closes again after the quiet days, with one more closing email. The page on which we read and close the reply says that a link is waiting.

Only a few people have come back this way so far, and most of them have signed since. This change is for everybody who comes back after the release. Until then somebody here still has to think of the link, also for the 17 applications that were closed when this was written while an agreement waited for the signature.

The task is not met word for word in three points. It asked for the link without any step on our side. But a reply usually says something that needs an answer, so the link waits for that answer. It asked that a reply with a question brings no link; here the link follows once the question is answered and the reply is closed. And it asked for the link under both checks against duplicate mail. It passes only while the system decides from its own records, which it does until March 31, 2027 at the latest.

A list of sentences that the system may settle by itself was considered. It was left out, because one wrong match would hide a message from everybody.

It goes live with a later release, which needs the owner's yes. He has nothing to do now.

## What was built

| Part | What it does |
|---|---|
| A note of the return | When a reply opens an application again and an agreement still waits for its signature, the system records it once |
| The ordinary signing reminder | It runs once more, right away. It already waits for an open reply, a pause, quiet hours and an open question about the address, so no second mechanism was needed |
| Numbers | Each return names the number of its link. The check against duplicate mail lets a link after the ordinary reminder's pass only if such a note exists for this very agreement |
| The closing date | Its key ends with the number of that link, so a second and a third closing can be planned. Until now there could be only one |
| Withdrawals | Whoever came back to stop gets no link, but still a closing date, in case the withdrawal is never confirmed |

Sending the link directly at the reply was the other way. It was not taken, because that step doesn't know quiet hours.

## Verification

| Check | Result |
|---|---|
| The repeated link, the reminders and the closing dates of a signature | 56 passed |
| The check against duplicate mail, while the system decides from its own records | 112 passed |
| Settling notes, the staff pages and the reminders of taken-over applications | 94 passed |
| Our own signature, held releases and the reminders of questions | 177 passed |
| The later steps of a case, the source role, kept addresses, the acceptance register, the personal-data scan and the test selection | 188 passed |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers.

**Reviews.** Two readers, both agents that did not write this change, examined it. No person and no other company's model read it.

- One followed ten situations through the code, for example a reply during the night, a withdrawal, a signature in between and a second return. In none of them do two links leave for one return, and no mail leaves while a reply still waits for us.
- The other compared the tests and the texts with the rules of the change. It found no fault in the code, but four missing tests and several sentences that promised too much.

Every point is applied, and the four tests are added. Before that, three independent drafts of the solution were compared by a fourth agent; the chosen one is smaller than all three.

## Known limits

- Somebody has to settle the reply first, a person or Bob. That is on purpose.
- When the system no longer decides from its own records (March 31, 2027 at the latest), the check against duplicate mail holds every link after a return (021 section 23).
- After a third return the note for a person also holds our own countersignature. If the person signs in the meantime, it leaves only when somebody closes the note. The note says so.
- A wish to stop is found only by the words we search for, such as "withdraw". Somebody who says no in other words gets the link, unless whoever reads the reply pauses the application first. The page says so.
- Applications that were taken over from the first system get a note for a person instead of the link, because the duplicate check doesn't let later links pass for them.
- A reply that comes after the second closing date is planned cancels that date, and nothing plans another. That was so before, and it has its own task.
- Somebody who answers the email with the signing link, not the closing email, doesn't open the application again. A person sees that mail, as before.
- Applications that came back before this change get nothing by themselves. They are looked after by hand.

## Release and undo

There is no migration, no setting and no new email text. Nothing changes in production before a release. After a rollback, the previous version cancels a repeated link that is still planned, and holds one that is already on its way with a note for a person. Nobody is told about a cancelled one, so list the cases with the event `signing_return_recorded` before a rollback and look after them by hand.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | While the closing rules were read for the change before last, on December 24. The promise in the closing email and the missing link were never tested together |
| What would have found it earlier | A test that plays the whole way: closed, reply, link, signature. The old test ended when the application was open again |
| What the reviews cost | One round with two readers. They found no fault in the code, but wrong promises in the texts and four missing tests |
| Design | Three independent drafts and one judge. The chosen one is smaller than all three: it uses the existing reminder instead of a new mail |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: Whoever answers the closing email while an agreement still waits for the signature gets the approved signing mail once more after the reply is settled, then one reminder and one closing date, for two returns; nobody gets it who withdrew, signed or lost the agreement in the meantime.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts and synthetic data only. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. After a release the approved signing mail can go out again for the same envelope: at most two repeated links for each agreement, plus one reminder each. After a rollback the previous image cancels or holds what is still planned.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
