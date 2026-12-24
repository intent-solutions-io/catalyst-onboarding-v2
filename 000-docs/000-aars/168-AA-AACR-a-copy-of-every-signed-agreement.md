# A copy of every signed agreement

December 24, 2026 UTC • catalyst-v2-bbl.26 • [prior evidence](167-AA-AACR-two-corrections-before-the-next-release.md)

## Owner report

**No applicant advances with this change. It keeps a promise: both of our signing mails tell people that they get a copy of what they sign, and no
agreement in this system has ever brought one.** The software for it is written. Nothing of it is live, and no mail has been sent.

### What was missing

Our own mails carry the links to sign, so the signing service is told to mail nobody. That setting also stops the finished copy. After signing, people land
on our thank-you page, which has no download. The first system worked the same way.

| Measure | Result, read-only checks on December 24 |
|---|---:|
| People with an NDA that both sides signed | 106 |
| Of these, with a User Agreement that both sides signed as well | 91 |
| Signed agreements together | 197 |
| Of these, agreements that brought their signer a copy by themselves | 0 |
| Active members who signed in the first system, whose agreements are not recorded here | 34 |
| People who wait for an answer from us about their copy today | 0 |

Our tests did not notice it, because the stand-in for the signing service mailed a copy in a case where the real one does not. The stand-in is corrected.

### What it does now

As soon as our system has confirmed that both sides signed, the person gets one short mail with a private button that opens the signed PDF. It is sent once for the NDA and once for the
User Agreement, to the address that we verified. The button uses the same private key as the signing link this person already had, so nobody
gains access they did not have.

- **It never holds anybody up.** The next agreement, the mailbox and the welcome do not wait for it. If a copy cannot be sent, staff see a note, and that note
  blocks nothing. Only a reply to the mail can hold the next step until somebody has read it, as a reply to a signing mail does today.
- **It is sent once.** When the mail server does not say whether a mail left, the system does not try again. It tells staff. Only when the server clearly did not take the
  mail, for example because it was down, does the system try again an hour later.
- **It checks first.** Right before the mail, the system reads the agreement at the signing service again. If the agreement is no longer complete, ours and signed by exactly the expected people, nothing is sent.
- **The key stays private.** Our system writes it down nowhere. It is in the mail, and the signing service sees it when the person presses the button, as it does with the signing link. If a
  person quotes the mail in a reply, we store the reply without the link, unless their mail program changed the link in an unusual way. The reply itself stays in our mailbox as it came.

### What the owner needs to decide

| Decision | Recommendation | Exact action |
|---|---|---|
| The text of the two mails | Approve as pictured to him on December 24 | A yes. Without it the mails wait and nothing is sent |
| The release that contains this | After the release that already waits for his yes, so that nothing new is added to what he was asked to approve | A separate yes when it is ready |
| Copies for the people who signed before | Send them, a few at a time, after the first new ones have worked | A separate yes. A command for it exists, shows the list first and sends only with a recorded approval. It does not reach the 34 members from the first system: they get theirs on request |
| People whose case was closed or withdrawn after they signed | Give them a copy too, once legal counsel agrees. The system leaves them out until then | An answer from him and counsel |

Names and case references are in a private companion report, not here.

## What was found and corrected

| Found | Corrected |
|---|---|
| Decision P4-D-14 left the copy to the signing service. That cannot work while our own mails carry the links, which is how production has always run | The specification says who sends the copy in each mode (`021` section 11 and the new section 22) |
| The stand-in for the signing service mailed people in a mode in which the real one mails nobody, and one test asserted exactly that | The stand-in follows the source of the installed version. The test now asserts the opposite |
| The first idea was to put the links into the User Agreement mail and the welcome mail | Not done: the welcome is stored word for word before it is sent, so a private key in it would be stored too |
| The second idea was to link to the signing service's own "completed" page | Not done: that page has a button that publishes a share link. The mail links to the document itself |
| A reply that quotes one of our signing mails was stored with the private key in it, also before this change | New replies are stored without it, apart from the rare forms named under the known limits. Replies that are already stored are not changed. That is a separate step in production with its own yes |
| The first version skipped everybody who signs a document that we took over from the first system. Some of those are still open | Somebody who signs one from now on gets the copy too. One that was finished before we took it over is left to the command |
| Every new kind of mail counts as history that can stop later steps when its outcome is unknown | The copy is on the list of ordinary mail, and its note is on the list of notes that stop nothing. Tests hold both |
| A copy that waits counted as open work in one place: the takeover of a case from the first system. There it would have refused the next agreement and the mailbox, although nothing should wait for it. The review before the merge found this | It no longer counts there. A test takes over a User Agreement while the copy of the NDA waits |
| A mail server that is down for a few minutes, or a problem with its certificate, would have cost everybody whose copy was due at that moment their copy for good | The mail layer now says when the server certainly did not take a mail. Only such a copy can be sent later: after an outage by itself, and by the command after a problem that needs a person or after a hold of these mails |
| A single word right under a quoted link, such as "Withdraw", would have been removed from the stored reply together with the link. A later version of the rule still took short lines under the address of another website that ends in `/sign/in`, for example | A line under a complete link stays exactly as the person wrote it, and so does a word that a mail without line breaks leaves right behind the link. Every key of the signing service has 21 characters, and the system counts them. It goes on to the next line only when the key ends exactly there |
| When a mail program broke the link over two lines, a part of the private key could stay in the stored reply. When two mail gateways had rewritten it one after the other, the whole key stayed | The key goes in one piece in both cases. The tests hold eleven forms of a quoted link, each with four different lines under it |
| After a restore, a copy that was just being sent could have been sent again by the command | The restore review records it as "may have left", and nothing sends it again |
| The report and the specification claimed too much in several places: what a bounce does, where the key can be seen, what a restore repeats, what going back to the previous image holds up, what was tried on the real service, and what the command checks | Corrected in both |

**Why one more mail of our own and not the signing service's.** The service could mail the finished copy itself if we switched its mails on again. It would then also mail the company's
signer twice for every member, and the rule that the service mails nobody is part of what other checks read. Attaching the PDF was the other
choice. That would put agreements into every mail server on the way and into every sent copy.

## Verification

| Check | Result |
|---|---|
| The copy itself, the mail layer and the start-up guards | 116 passed |
| Agreements taken over from the first system, and what the system may decide by itself | 36 passed |
| All inbound mail with the removal of quoted links, and the staff clearance of a mailbox | 191 passed |
| Again with the cases that the last full reading asked for: the link tests, with the acceptance register, the test selection, the personal-data scan and the effect register | 136 passed |
| The review after a restore, with the mail layer. After it only comments changed there | 54 passed |
| The readback of a release, the reference receipt and the source waits | 113 passed |
| The history of correspondence and its read-only role | 438 passed |
| On earlier versions of this branch: outcomes, lifecycle and rollback, custody and recovery, reminders, closing and countersignature | 298 passed |
| Quoted links put together at random and compared character by character | 76,157 compared, none wrong |
| Faults put in on purpose, 22 in the copy and 8 in the link rule | Every one was caught |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

Further sets ended at the time limit of the machine without a failure and are not counted, among them the reply handling, the takeover of an existing mailbox and most of the password reset.

The automated checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers. The production reads were read-only. One thing was tried on the real signing service, also by
reading only: the download link of a finished, made-up test document that was already there. The right key opened it, a wrong key did not. Nothing was created or changed.

**Not run and not proved.** No copy has been sent to anybody.

**Reviews.** All readers were agents that did not write the code. No review by a person or by another company's model was made. Six of them read the first version, and three more tried
to refute what they had found. Fifteen points stood. One stopped the merge: a copy that waited would have refused the next agreement and the mailbox in a case taken over from the first system.
Three new readers then read the corrected version, three more the one after it, and two the next one. They had twelve, sixteen and twelve further points, most about the removal of the private
link from stored replies and about sentences that claimed too much. One had to be corrected before the first commit: a made-up key in a test looked like a real one to the secret scan, which would
have failed the hosted check. Each point is corrected or named under the known limits.

Two last readers read only the corrections that followed. One attacked the rule for quoted links with texts of their own, and one read every changed sentence. Both approved the merge once a few sentences say
exactly what the code does and name one more rare limit. That is done. After their reading no code changed. Four of the touched files only got the standard format that the commit check asks for,
and their syntax trees are the same as before.

## Release and undo

Merging changes nothing in production. A release brings one migration that adds two templates with unapproved placeholder text. Until the real text is loaded and approved, each copy waits, and
it costs nothing and holds nobody. After that every newly completed agreement brings its copy. A mail that has been sent cannot be taken back.

The previous image is the way back after a release. It knows neither this action, nor its note, nor this kind of mail:

- An open note about a copy that did not leave would hold that person's later steps there, and staff could not close it. So every such note is closed on the new image before going back.
- Copies that still wait stay where they are. The health check reports a backlog. If such a case is closed there, its data can be erased only after the new image runs again.
- While such a copy waits, a case that we took over from the first system gets no next agreement and no mailbox there. No command on that image clears it, so the case waits until the new image runs again.
- Somebody who got a copy is not held up while production decides from its own case records, which it does until March 31, 2027 at the latest. That does not cover cases that we took over from the first
  system, nor the full history check. Those would wait.

There is no switch for this mail alone. A pause of the case stops it for one person. The operator's hold stops it for everybody, together with the rest of the onboarding mail.

Known limits:

- If production is ever restored to an earlier point, the system no longer knows what it sent after that point. Somebody whose agreement was confirmed after it gets the copy a second time by itself.
  A copy that was waiting at that point is not sent again by itself. The command lists it and would send it again, even if it left in the meantime.
- A copy that bounces is not noticed on the case. The bounce is filed as unmatched mail, as it already is for a signing link, and the copy counts as sent. Matching such mail to its case is separate work.
- When the signing service or the mail server does not answer for about two hours, when the mail server refuses our sign-in or has a wrong certificate, or when the mails that go through Django's mailer are held on purpose, this one among them, staff get a note, and the command sends the copy later.
- When the mail server refuses the mail for good, staff get a note and the system does not send that copy again. Staff then give the person the document another way.
- A person with a second application under the same address gets no copy from the system, not by the command either. Staff get a note and give the person the document another way.
- A stored reply keeps the private link, or a part of it, when a mail program or gateway changed it in an unusual way, for example broke it more than once. `016` section 3.5 has the exact limits.
- Under a link that was cut off, or under another address with `/sign/` in it, the first word of the next line can be missing from the stored reply. That happens only when both together have exactly the length of a key. The
  original stays in our mailbox.
- Copies that wait for approved text report nothing. The release steps therefore include approving both texts.
- The mail says that no reply is needed. A reply that comes anyway is filed for a person, like a reply to a signing mail, and holds the next automatic step until somebody has settled it.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | By checking what our approved texts promise against what the system does. A question about a copy had been answered by hand, and nobody had asked whether it was a pattern |
| A wrong claim caught before publication | The first draft of this report said that the copies stopped on December 4. The signing service's own log shows that no agreement of this system ever brought one |
| What would have found it earlier | A stand-in that follows the real service. Its setting for "mail nobody" was tested only for the signing link |
| Design first | Four specialists read the design before any code was written. They ruled out both first ideas, so no code was thrown away |
| Void or repeated work | The first run of the new tests found five faults, all in the tests. One of them showed that the new test file pushed the test selection over its limit, so it no longer depends on the mailbox package |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: Once released and with approved text, every newly completed agreement queues one mail to its signer with a private link to the signed document, and no onboarding step waits for it. The known limits apply.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: correspondence 0034 adds two message templates with unapproved placeholder text. It changes no table and is reversible.

Privacy: Synthetic test data only. Counts from production, no applicant reference, private path or host. Our system writes the private link nowhere but the mail. Replies that are stored from the release on lose it in its usual forms (the limits are in 016 section 3.5), and replies that are already stored stay as they are. The original of a reply or a bounce stays in the company mailbox, link included.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release and of the text of both mails, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. After a release with approved text, a completed agreement sends one mail to its signer, which cannot be taken back. The operator's hold or a revert stops further mails. Close every open note about a copy before going back to the previous image. There, a case taken over from the first system waits for as long as its copy waits.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
