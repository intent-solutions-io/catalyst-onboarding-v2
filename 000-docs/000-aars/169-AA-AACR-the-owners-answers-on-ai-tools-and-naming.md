# The owner's answers on AI tools and on naming the company

December 24, 2026 UTC • catalyst-v2-dy7.12.9 • [prior evidence](168-AA-AACR-a-copy-of-every-signed-agreement.md)

## Owner report

**No applicant advances with this change. It writes three answers that the owner gave on December 23 into the list of approved answers, so that nobody has to ask him for them again.** Nothing of it is live.

| Question | Answer that is now on the list |
|---|---|
| May I put your agreements into an AI tool? | Not without our written permission. They are confidential. Our plain summaries on the website are public, and an AI assistant may be used with those |
| Which AI tools are approved for the training materials? | None at the moment for confidential preparation materials. The materials of the Partner Academy stay out of Claude and other AI tools, unless we approve one in writing |
| May I name Intent Solutions on my CV or on my own channel? | Yes, if the connection is described accurately. Without our written approval not with our logo, and not in a way that suggests that we employ or endorse the person or the channel. LinkedIn was settled on December 9 |

**Every sentence of the three answers is taken word for word from a reply that the owner approved on December 23.** The full texts are in the pull request.

The people who had asked got these answers by mail on December 23 and 24. The list still said that a person has to answer the first question, and it said nothing about the other two.

What it changes in practice is small. The automatic assistant may send an approved answer by itself only when a mail is nothing but one of the questions on a fixed list, with at most a greeting and a thank-you. Five wordings are new on that list:
"Can I upload the agreement to ChatGPT?", "May I upload the agreement to an AI tool?", "Which AI tools are approved for the training materials?", and "Can I" or "May I mention Intent Solutions on my CV?". No question about a personal channel is on it, so a person always answers that one.
Few real mails look like that. Every other mail with such a question still goes to a person, who can look up the approved words in the list. The staff screen does not show them.

The owner has nothing to do for this change. It goes live with a later release, which needs his yes. It is not part of the release that waits for his answer today.

## What was found and corrected

| Found | Corrected |
|---|---|
| The entry on agreements and AI tools had been a proposal since December 9 and sent every such question to a person | It is approved now |
| No entry on AI tools for training materials | New entry, made of one sentence from each of two approved replies |
| The entry on certificates covers LinkedIn only | New entry for a CV and a personal channel, made of two sentences from each of two approved replies. The older entry stays as it is |
| The tests used the entry on AI tools as their example of an answer that must never be sent | They use the entry on exam prices, which is not approved on purpose: a person answers those questions |

A question that names terms, a clause, the NDA or the User Agreement still goes to a person before any entry is read. A test holds that for two such questions that mention an AI tool.

## Verification

| Check | Result |
|---|---|
| The answers and the assistant's mail, with the acceptance register, the test selection and the personal-data scan | 141 passed |
| Every sentence of the three answers, compared by a program with the replies that were approved and sent | All ten found word for word |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers.

**Not run and not proved.** No answer has been sent from these entries.

**Reviews.** All readers were agents that did not write the change. No review by a person or by another company's model was made. One read the first version and approved it.
Two more asked for corrections, and one of them stopped the merge: two of the three answers were a merged wording of the agent instead of the words that the owner had approved. Every sentence now comes from an approved reply.
A fourth reader compared the final version with those replies and followed the path of a mail through the code. That reader found no mail that would now be answered in a way this report does not name, and approved the change once two
sentences of the pull request said exactly what the code does. After that reading nothing but texts changed.

## Release and undo

Merging changes nothing in production. There is no migration and no setting. The recorded approval of the model that drafts an answer names no entry, so it stays valid. The previous image is the way back: there these questions go to a person, as they do today.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | The same questions reached the owner twice. The proposal had waited since December 9, and the task that had added it was closed, so nothing followed the open decision |
| What would have found it earlier | A task that stays open until a proposal is decided |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: The three decisions of December 23 are approved entries. The assistant may send them only for a mail that is nothing but one of the five listed questions, with at most a greeting and a thank-you, and every other such mail still goes to a person.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Public answers and synthetic questions only. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. Reverting the commit sends these questions to a person again. A mail that the assistant has sent cannot be taken back.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
