# 189b. Mailbox investigation: timeline and root causes

## Timeline

| Date (2026) | Precision | Event |
|---|---|---|
| April to May | Event | The first cohort receives accounts on the earlier mail platform. No company agreement exists yet |
| July 25 | Event | A mailbox script outside Catalyst is added. It has no membership or agreement check |
| July 28 | Event | One roster run recreates the retained accounts on the new mail host. It accounts for 47 of today's 81 mailboxes outside active membership |
| August 1 to September 22 | Mixed | 27 more of the 81 are created. Most have no approval record |
| September 28 | Event | The signing service issues the first NDA |
| September 30 | Event | It issues the first real User Agreement. The first-generation system starts creating mailboxes after both signatures |
| November 3 | Event | Catalyst V2 takes over provisioning |
| December 18 | Event | An audit finds the group without paperwork. The follow-up is tracked in catalyst-v2-bbl.23 |
| December 27 | Event | Report 187 classifies all 218 accounts |
| December 28 | Event | This investigation traces their origins, with dates or bounds where evidence allows |

## What the history shows

**The gap comes from the period before agreements existed.** 74 of the 81 mailboxes predate the first NDA.
Every one of the 127 active members' mailboxes was created after both agreements were completed: 33 by the
first-generation system and 94 by Catalyst V2. The other seven of the 81 were created after both signatures or lack
an exact date.

From December 18 to December 28 the host grew from 198 to 218 mailboxes. All 20 new ones came from
Catalyst V2 requests.

## Root causes

| No. | Cause | Evidence | Confidence | Can it happen today |
|---|---|---|---|---|
| 1 | Mailboxes were issued before the company had agreements to sign | Creation dates against the first agreements | High | No, for the Catalyst route |
| 2 | A mailbox tool outside Catalyst has no membership or agreement check | Its change history from July to December | High | Yes, until catalyst-v2-bbl.23 is done |
| 3 | Nobody regularly compared the mail host with the membership record | No such comparison existed before the December audits | High | Yes |
| 4 | Leaving did not automatically close access | Comparison of departure records with mailbox state | High | Yes |
| 5 | Approvals were given in conversation and not recorded | No approval record for most individual creations | Medium, because logs are incomplete | Yes, outside Catalyst |
| 6 | Addresses were reassigned, and some people received a second one | Export, notices and correspondence compared | High for reassignment, medium for the rest | Yes, outside Catalyst |

### Why it was not found earlier

Until December the mail host's list and the membership record were never put side by side. Each looked
complete on its own. The December 18 audit found the paperwork gap. Report 187 added ownership. Neither
dated the accounts, so the common origin stayed hidden.

### Causes examined and not supported

- **Retries or parallel runs creating duplicates.** No duplicate mailbox traces to a Catalyst retry.
- **Catalyst V2 skipping an agreement.** All 94 of its active member mailboxes followed both signatures.
- **Unauthorized creation.** No evidence was found. The available evidence cannot rule out misuse.
