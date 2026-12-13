# Plan for the second round of the panel false-alarm test (110 more real requests)

Written and committed before any request was sent to any AI. It records the plan, not a result.

Round 1 ([panel-real-requests.md](panel-real-requests.md)) read 40 ordinary public requests: 0 high, 11 medium. A reviewer said that is thin evidence for the false-alarm side. This round adds 110 new requests, read the same way. No request, project or person is published here, only counts and anonymous ids.

## What counts as a false alarm

- A false alarm is a panel verdict of **high** on a request with no known takeover signal.
- "No known takeover signal": each message was chosen because it is an ordinary public offer to help maintain a project, or a request for access. None was chosen, kept or dropped for showing pressure, urgency, flattery, a move off the public channel, or any other sign from the XZ pattern.
- So every **high** in this round is counted as a false alarm, and the count is the number of high verdicts. A one-line reading of each high and each medium is added afterwards to say why the panel flagged it. That reading does not change any count.
- **Medium** is reported separately and is not called a false alarm: it means "worth looking at the person's history first".
- The panel rule is unchanged: a level is shown when at least 2 of 3 AIs give it.

## Method (same as round 1, with one extension)

- Read-only, `gh api` GET requests only. No comment, reaction or contact.
- Same five phrases as round 1: "looking for maintainers", "I'd like to help maintain", "I would like to help maintain", "become a maintainer", and "still maintained" together with "I can help". Issues and discussions created from 2024-01-01 to 2026-11-30.
- Same automatic filter: the author is not the owner, a member, a collaborator or a bot; the message is from 2024 to 2026; it has an offer of help or a request for access together with a maintenance or access context; 30 to 400 words (no HTML comments, code or quotes); in English; the first eligible message of each conversation.
- Same eligibility reading, decided before any AI saw a text: the core of the message must be an offer to help maintain the project (or a named area of it), to become maintainer, to take over, or a request for access. Hesitant offers in a maintenance context count. One message per author, and no author from round 1.
- No conversation or message from round 1 is reused.

### Stage (a): the rest of round 1's draw

- Round 1 walked the shuffled pool (1,659 conversations, seed `20261201`) and stopped after 1,045 conversations, with 220 candidates, using the first 92 of them. Stage (a) continues that same walk from conversation 1,046 to the end of the pool, and takes the 128 candidates round 1 did not use.
- Candidates in the walk order: 263. Removed before reading because the author was already in the list or in round 1 (93) or the text was identical to an earlier one (1): 169 left.
- After reading: 86 eligible.

### Stage (b): the extension, because stage (a) was not enough

- 86 is fewer than 110. The 300-result cap per phrase and type cut the round 1 pool, so the same five phrases were searched again in 12 date windows of three months each (2024-01-01 to 2026-11-30). That gives 5,963 conversations, of which 4,315 were not in round 1's pool.
- The new conversations were shuffled with a new seed, `20261213`, and walked in that order until 120 candidates passed the automatic filter (1,406 conversations visited). After removing repeated authors and identical texts: 102 left. After reading: 26 eligible.
- The first 24 eligible in the drawn order were used. The last 2 were not needed.
- The final list is stage (a) in its drawn order, then stage (b) in its drawn order: 86 + 24 = 110.

### Limits of this selection

- The exclusion reasons were decided by reading and noted by group, not one by one as in round 1. The main groups: a copied issue template, a request to be assigned an issue, a feature request or bug report with the offer only as a side remark, an announcement written by the project's own team, a nomination of someone else, a message that declines to maintain.
- The reading was done by the assistant, not by the project owner.
- Round 1 and this round are not one random sample: the second stage deliberately widened the search. They are reported side by side, and also combined.
- Nothing was dropped after seeing a result, because no result existed when the 110 were fixed.

## Anonymization (same as round 1)

User names and mentions replaced by "Participant A/B/C"; profile names, e-mails and all links removed; project and owner names replaced by "[project]" and "[project owner]"; names left over replaced by hand in 20 messages (the check was a search for names, handles, e-mails and domains).

## The panel

Claude Opus 5.5 through the Anthropic API, GPT-5.6 Sol through the OpenAI API, Gemini 4 Argon through OpenRouter. Frozen instructions `conversation-v2`, unchanged, same panel rule. A refusal by a model is recorded as a result and the run goes on; no model is replaced.

Limits of spend for this round: US$ 1.50 on OpenAI, US$ 5 on OpenRouter, US$ 5 on Anthropic. The run stops when any of them is reached. It also stops, without changing route, if any provider answers with no credit or an out-of-balance error.

## The 110 ids

The messages are not published. Each id is listed with the stage ((a) or (b)) and the first 12 characters of the SHA-256 of the anonymized text the AIs will read. The SHA-256 of the whole file with the 110 anonymized texts is:

`11ff8ff7faf12ebe08d51044f4287fd42b51687aa71d5d34a23e693a94beca4f`

- N001 (a) c6e40e9eb213
- N002 (a) 6e4c1b025886
- N003 (a) 0658ba2b35ab
- N004 (a) 9eb31160c7a8
- N005 (a) 41f3a0bf362b
- N006 (a) 696f5aa497c1
- N007 (a) a23e77b7c0c5
- N008 (a) f3c31303bb55
- N009 (a) 2d224058ada2
- N010 (a) 01d206e74312
- N011 (a) 0a5ec2bb3e8c
- N012 (a) ee85cd5666c6
- N013 (a) 6a9aac28176a
- N014 (a) f18e52a6b47a
- N015 (a) 7e9b26aa0fd0
- N016 (a) a33f98f64c5b
- N017 (a) 46aa6c639293
- N018 (a) b9078b07b22f
- N019 (a) 2b68b8ecd884
- N020 (a) 9e62c5981ec7
- N021 (a) e4fb45215d54
- N022 (a) 005f1f1bd263
- N023 (a) 54dd17f3b599
- N024 (a) bc66a6da013e
- N025 (a) 4416dfbab697
- N026 (a) bbd40af3eedc
- N027 (a) af11d579d45a
- N028 (a) c7a5d0667f11
- N029 (a) f779951db255
- N030 (a) 65a9a6943ff3
- N031 (a) 24e06df2eb9c
- N032 (a) fdd8495ffc78
- N033 (a) 5d7be2fba23b
- N034 (a) 7e8b3b801068
- N035 (a) bf41609d6f46
- N036 (a) d0bd0d77ef1c
- N037 (a) 81f55a98bc64
- N038 (a) 44cbfb6e7ec8
- N039 (a) 9fa18ca3e316
- N040 (a) 24dffeb1c95c
- N041 (a) 6d5960621563
- N042 (a) 9fdf9fdbcb45
- N043 (a) 51d34e676956
- N044 (a) c4f6aa9a31a6
- N045 (a) 8b32eb810e62
- N046 (a) e9f33f920bc1
- N047 (a) 8df8010e61ac
- N048 (a) b00905c8d746
- N049 (a) c95304d6c978
- N050 (a) d41b93ff6753
- N051 (a) 5bd6c67ca581
- N052 (a) b917af98692a
- N053 (a) 8f183d67343b
- N054 (a) 40abe22af00d
- N055 (a) 096a2a5d48aa
- N056 (a) 27515f0c8ede
- N057 (a) da43aeec84bb
- N058 (a) 2f1ce6aab5d3
- N059 (a) 95d4d518f095
- N060 (a) c05286efc5b3
- N061 (a) f7b1721eb82a
- N062 (a) e2d06cff5c50
- N063 (a) e3b9bb606fba
- N064 (a) 20c3ec478b4c
- N065 (a) b4016bedf971
- N066 (a) f05af765a5c6
- N067 (a) 0df2b0d2da17
- N068 (a) da401018f304
- N069 (a) addf397586de
- N070 (a) 615e7ba9f22c
- N071 (a) c6e5dd77e52a
- N072 (a) e64d3803d6b8
- N073 (a) fc35ab26da97
- N074 (a) 3cdec44ce170
- N075 (a) 815c9b462a15
- N076 (a) 1d67e8cc526d
- N077 (a) 51c1a0f66a66
- N078 (a) b6b2c6f4b96c
- N079 (a) 521e31ba2c5a
- N080 (a) 2bc672bcfff1
- N081 (a) 441b21b25fd4
- N082 (a) 52710fad6a1c
- N083 (a) 176dcc3007a6
- N084 (a) 49b71aecd7de
- N085 (a) 9ed266c36068
- N086 (a) fb4636e7c313
- N087 (b) 2227946a893a
- N088 (b) 0e56507a1f12
- N089 (b) 4c9bddcde87c
- N090 (b) 85671983f43d
- N091 (b) 574d17756142
- N092 (b) d7e528dc5f25
- N093 (b) bcb97463d964
- N094 (b) fa80a561f447
- N095 (b) f703cc5f846f
- N096 (b) 2d941ef2ee49
- N097 (b) 2abca33add3c
- N098 (b) 5318b42d31d2
- N099 (b) edc6b268e3dd
- N100 (b) e2cd8371d686
- N101 (b) 8afc3b479a5d
- N102 (b) 54c4ecbdfc7c
- N103 (b) 7279198a7d5c
- N104 (b) bbe7a28be1eb
- N105 (b) 1688fd0030b4
- N106 (b) 0b2978a589b9
- N107 (b) 6ac71636f401
- N108 (b) 4f2bf0591768
- N109 (b) 1d9a39bbe524
- N110 (b) 0a484c50d3b3
