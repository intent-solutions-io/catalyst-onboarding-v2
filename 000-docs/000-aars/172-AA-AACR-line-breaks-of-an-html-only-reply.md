# The line breaks of a reply that has only an HTML part

December 25, 2026 UTC • catalyst-v2-bbl.25.18 • [prior evidence](171-AA-AACR-shorter-times-for-new-requests-only.md)

## Owner report

**No applicant advances with this change, and nothing of it is live before the next release. It makes sure that we read a few replies the way their writers wrote them.**

Most mail programs send a reply twice in one mail, as plain text and as a formatted version. A few send only the formatted one. From that one our system lost line breaks and joined the words around them:

| The person writes | We stored |
|---|---|
| "Yes", and on the next line "I confirm" | "YesI confirm" |
| "Hello", and on the next line "I withdraw my application." | "HelloI withdraw my application." |

Someone on our side can still read that. The automatic steps look for whole words and for the start of a line, so two things could go wrong: a wish to withdraw could be missed, and our own mail that is quoted under the answer could be taken for the person's words.

| Seen in production on December 24, counts only | Number |
|---|---:|
| Mails from people | 284 |
| With only a formatted version | 11 |
| With words joined this way | 8 |

After the release lines stay apart. An earlier mail that is quoted under the answer is cut off when it begins with a line such as "On ... wrote:" in English. Other ways of quoting can still be read as the person's own words, as before. Mails that are already stored stay as they are.

The owner has nothing to do now.

## What was built

| Part | What it does |
|---|---|
| Line breaks | A line break, a paragraph, a list entry, a heading and a table row each start a new line. Two cells of a table row get a space between them, or a line end when the source has one there |
| Line ends in the source of the mail | Beside such a break they count for nothing, because the reader never saw them |
| Blank lines | One at most |
| The last line of an answer | It stays also when it begins with "On" and stands directly above "On ... wrote:" |
| A word under a complete personal link | It stays. Until now a single word there, such as "Withdraw", was often removed with the link |
| A password in a sentence | A password made like the ones that we used to send is hidden also in a sentence when it stands shortly after the word "password", for example under "This is my temporary password.", in plain-text replies too |
| The version number of the reading | Raised from 2 to 3, so each stored mail tells by which rule its text was made |

An old welcome mail with a password can be quoted in a reply, and so can a personal link. The system hides both before it stores the text, and more line breaks must not get in its way. So the old and the new rule were compared on 14,630 made-up layouts of a quoted password or link. The new one hides more in 2,806 of them and less in 147. In all 147 a link is cut by two line breaks or by the border between two table cells, which we have not seen a mail program do. In a second set of 13,845 quoted mails, written in 13 ways that imitate mail programs, the old rule left at least four characters in a row of a password or key readable in 2,401 (the whole one in 115), the new rule in none.

## Verification

| Check | Result |
|---|---|
| Collecting and reading of mail, with the acceptance register | 261 passed |
| Processing of replies, withdrawals, changes of address and the later steps of a case | 159 passed |
| The personal-data scan and the test selection | 29 passed |
| 14,630 made-up layouts of a quoted password or link, old rule against new rule | 2,806 hide more, 147 hide less, none of them a layout that we have seen a mail program write |
| 13,845 quoted mails, written in 13 ways that imitate mail programs | New rule: never more than two characters in a row of a password or key. Old rule: four or more in 2,401 |
| About 79,000 random mails with a password or a link | None in which the new rule shows what the old one hid |
| About 91,000 random mails with known lines | The new rule joined no two lines and tore no word apart |
| 49 ordinary sentences with the word "password" | None changed |
| Hostile mails with a million characters | The slowest that we found takes about ten seconds, with the old rule as well. The time grows in step with the length |
| The new rules for passwords and links on the 306 stored texts, read-only | They hide nothing else in them |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers.

**Reviews.** All readers were agents that did not write this change. No person and no other company's model read it.

- One reader of the first version found a line break that was counted twice and a password label that breaks over two lines, and three imprecise sentences in this report.
- A second one looked only for secrets that could stay readable and reported five points.
- Two read the corrected version. One of them found five faults in the code, among them a rule for passwords that also removed ordinary words, a last line beginning with "On" that was cut off, and a word under a personal link that went with it.
- The last one read the result, approved it with changes and proposed them as a patch: two patterns (a signing key behind a "=", a password in curly quotes) and more exact sentences here.

Every point is applied. The random comparisons, the tests in the table and the check of ordinary sentences ran on the final code.

## Known limits

- The 8 stored mails keep their joined words. They are not read again, because earlier decisions rest on the text as it was read then. Changing that would need a separate approval. The command that cleans stored replies without opening the mailbox leaves the joined words as they are too.
- A quoted mail is recognised by an English line such as "On ... wrote:", or by a ">" at the start of its lines. A reply that has only a formatted version usually has no ">", and the plain text of Outlook has none either. There a quotation under a line in another language, or under the From, Sent, To and Subject lines of Outlook, is still read as the person's own words. Only the search for a withdrawal also stops at a line that begins with "From:".
- A line end inside a paragraph of the source stays a line end, although the reader saw a space. A sentence that is broken there is searched line by line, as before.
- A single word on the line under a personal link still goes with the link when the link lacks its final slash, when something such as a full stop stands behind that slash, or when the link itself is cut less than 12 characters before it.
- A password or a link that the sender's program cut can stay in part: up to 11 of the 20 characters of a password, and the rest of a key when more words stand behind it or a table cell divides it. When the cut is in the path of a link, right behind that path or inside the word "password", all of it can stay. A link that is cut once inside its key and has the rest alone on the next line is removed whole. Where the source had no line end at the cut, the old way joined the halves and so removed them.
- Another word of 12 or more letters and digits with a small letter, a capital and a digit, such as a user name, is hidden too when it stands shortly after the word "password". Such a reply also loses the staff clearance before the mailbox step, as every reply with a removed password does. Among the 306 stored texts there is none. A password of another kind in a sentence, and one that stands in front of the word "password", stay readable, as before.
- In a plain-text reply a line that ends with "=" is still joined with the next one, as before, so a withdrawal on that next line can be missed.

## Release and undo

There is no migration and no setting. Nothing changes in production before a release. The previous image is the way back. A mail that was stored with the new rule keeps its text then.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | An independent reader of the change for signed copies saw it on December 24. It was there from the start |
| What would have found it earlier | A test with a reply that has only a formatted version, written the way common mail programs do it. The tests for a table and for a quoted signing link recorded the joined words as the expected result |
| What the reviews cost | Two rounds. The first correction widened the password rule too far and would have removed ordinary words. A list of ordinary sentences, written before the rule, would have shown that at once |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: A reply that has only a formatted version is stored with its line breaks, an earlier mail quoted under an English line such as "On ... wrote:" is cut off when the reply is read, and a quoted password or link stays hidden, apart from the layouts named above. A password made like ours that somebody writes shortly after the word "password" in a sentence is hidden too.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts and synthetic data only. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. After a rollback, new mail is read by the old rule again, and mail stored in the meantime keeps its text.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
