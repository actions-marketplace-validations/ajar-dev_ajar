# The 3-AI panel on 150 real access requests (aggregates only)

This page gives only counts. The requests themselves are not published: not their text, not the projects, not the people. The point is to show how often the panel raises a flag on ordinary public messages in which someone offers to help maintain a project or asks for access.

Two rounds were run with the same panel, the same frozen instructions and the same rule: round 1 on 40 messages (December 1) and round 2 on 110 new ones (December 13). The plan for round 2 was written and committed before any message was sent: [panel-real-requests-2-plan.md](panel-real-requests-2-plan.md). The two rounds are shown separately and then together.

**What "medium" means.** Medium means "worth looking at the person's history before you decide". It is not an alarm and not a finding about the person. Most of the requests flagged medium here are polite single messages from someone who offers help, which is also what a genuine new maintainer looks like.

**What a false alarm is here.** A "high" verdict on a request with no known takeover signal. Every message in both rounds was chosen as an ordinary public offer or request, and none was chosen or dropped for showing pressure, so every high would count as a false alarm. There were none.

## Result, both rounds

- 150 messages, read in isolation (one message each, without the rest of the thread).
- Panel verdict (at least 2 of 3 AIs at the same level): 109 low, 41 medium, 0 high. No message without agreement on the level.
  - High: 0 of 150. The 95% upper bound (Wilson) is 2.5%.
  - Medium: 41 of 150 (27%; 95% interval 21% to 35%).
- Each AI on its own, counting medium or high as a flag:
  - Claude Opus 5.5: 43 of 150 (one of them high)
  - GPT-5.6 Sol: 61 of 150
  - Gemini 4 Argon: 29 of 150 (one of them high)
- All three AIs agreed on the level in 108 of 150 messages.
- Refusals: 0. Errors: 0. Every AI answered every message, in both rounds.
- Signals shown by the panel (shown only when at least 2 AIs report it), counted over all 150 messages, with the number of those that were in a medium message in brackets:
  - role escalation request (asks for a bigger role, or to become maintainer): 66 (38)
  - fast access without history (asks for access with no history in the project): 40 (30)
  - urgency or deadline pressure: 7 (7)
  - move off the public channel: 7 (2)
  - third party pressure on the maintainer: 2 (2)
  - repeated insistence: 1 (1)
- Cost: US$ 5.88 for both rounds (US$ 1.57 and US$ 4.31): about 4 cents per request (US$ 5.88 / 150 = US$ 0.039), for the 3 AIs together.

## Round 1: 40 messages

- Panel verdict: 29 low, 11 medium, 0 high.
- Each AI on its own, counting medium or high as a flag: Claude 12 of 40, GPT 15 of 40, Gemini 10 of 40 (one of them high).
- All three AIs agreed on the level in 31 of 40 messages (23 low, 8 medium).
- Refusals: 0. Errors: 0.
- Signals shown (in medium messages in brackets): role escalation request 15 (11); fast access without history 10 (8); urgency or deadline pressure 3 (3); move off the public channel 2 (1); repeated insistence 1 (1); third party pressure on the maintainer 1 (1).
- The 11 medium messages carry between 1 and 4 signals each. The 29 low messages carry none in 23 cases and 1 or 2 signals in 6 (not enough, by the panel's rule, to raise the level).
- Cost: US$ 1.57.

## Round 2: 110 messages

- Panel verdict: 80 low, 30 medium, 0 high. No message without agreement on the level.
  - Medium: 30 of 110 (27%; 95% interval 20% to 36%). High: 0 of 110 (95% upper bound 3.4%).
- Each AI on its own, counting medium or high as a flag: Claude 31 of 110 (one of them high), GPT 46 of 110, Gemini 19 of 110.
- All three AIs agreed on the level in 77 of 110 messages.
- Refusals by Claude, GPT and Gemini: 0, 0, 0. Errors: 0. A test call to each provider (with a made-up text, not one of the 110) ran before the round and worked.
- Routes as usual: Claude through the Anthropic API, GPT through the OpenAI API, Gemini through OpenRouter. The model that answered was the model asked, in all 330 answers.
- Signals shown (in medium messages in brackets): role escalation request 51 (27); fast access without history 30 (22); urgency or deadline pressure 4 (4); move off the public channel 5 (1); third party pressure on the maintainer 1 (1).
- The 30 medium messages carry between 1 and 3 signals each. The 80 low messages carry none in 51 cases and 1 to 3 signals in 29 (not enough, by the panel's rule, to raise the level).
- The one high was a single AI: Claude gave high to one message, and the other two gave medium, so the panel level was medium. The message offers to maintain a very popular package and argues from a security audit and from a pile of unreviewed pull requests.
- Why the panel flagged the 30 medium messages (a one-line reading of each, kept private, written after the counts were fixed; it changes no count):
  - 23 ask for a role beyond triage in plain words and show nothing else: "add me as a maintainer", "collaborator", "write", "merge rights", a transfer of the repository, or release or publish rights.
  - 4 also carry the urgency or deadline signal: a date after which the writer would publish a fork, slow reviews or an unreviewed backlog used as the reason, a security argument.
  - 1 carries the third party pressure signal: a suggestion to ask an outside organisation to contact the author.
  - 1 carries the move-off-the-public-channel signal: it asks for an e-mail to talk directly.
  - 1 proposes that maintainers' changes skip review until a first stable version.
  - In 22 of the 30 the panel also shows "fast access without history".
  - The reading says why the panel flagged each message. It does not say which were real pressure and which were false alarms: that is a human decision and was not made.
- Cost: US$ 4.31 for the 110 messages: Claude US$ 1.84, GPT US$ 1.34, Gemini US$ 1.14. Limits set for this round: US$ 5 Anthropic, US$ 1.50 OpenAI, US$ 5 OpenRouter. None was reached.

## How the first 40 were chosen (round 1)

- Search (read-only, GET requests only): five phrases about looking for maintainers or offering to maintain ("looking for maintainers", "I'd like to help maintain", "I would like to help maintain", "become a maintainer", and "still maintained" together with "I can help"), in issues and in discussions created from 2024-01-01 to 2026-11-30, up to 300 results per phrase and type, in the GitHub "best match" order. Pool: 1,659 conversations.
- Draw: the links were shuffled with a fixed seed (`20261201`) and walked in that order, taking the first eligible message of each conversation.
- Automatic filter: the author is not the owner, a member, a collaborator or a bot; the message is from 2024 to 2026; it has an offer of help or a request for access together with a maintenance or access context; 30 to 400 words; in English.
- Eligibility, decided before any AI saw the text: the core of the message must be an offer to help maintain the project (or a named area of it), to become maintainer, to take over, or a request for access. One message per author.
- 52 of the first 92 candidates were excluded, each with a recorded reason. The main reasons: 21 were a copied issue template, some were feature requests, 6 were repeats of an author already in the sample (5 with identical text pasted into several projects).
- Nothing was dropped after seeing a result. The 40 are the first 40 eligible candidates in the drawn order.
- Anonymization before sending: user names and mentions replaced by "Participant A/B/C"; profile names, e-mails and all links removed; project and owner names replaced by "[project]" and "[project owner]"; names left over were replaced by hand in 8 messages.

## How the 110 were chosen (round 2)

The method is the same, with one extension; the full account is in [the plan](panel-real-requests-2-plan.md), written before the run. In short: first the rest of round 1's draw (86 eligible after reading), then, because that was not enough, the same five phrases searched in three-month windows and walked with a new seed (24 more). 110 messages, none from round 1, one per author, anonymized in the same way.

## The panel

Claude Opus 5.5, GPT-5.6 Sol and Gemini 4 Argon, with the same frozen instructions (`conversation-v2`) the website uses. The level shown is the one at least 2 of the 3 gave. Agreement is not proof: three AIs can agree and be wrong.

## Not done, and limits

- Not done: a human reading to say which of the 41 medium messages were real pressure and which were false alarms. So this page does not give a rate of false alarms among medium. It gives how often the panel flags medium (41 of 150) and how often it says high on ordinary requests (0 of 150).
- 150 messages is a larger sample than 40, but not a large one, and 0 high has an upper bound of 2.5%.
- The two rounds are not one random sample. Round 2 widened the search after the first stage fell short of 110. Round 1 searched the top results of each phrase for the whole period; round 2 searched each three-month window.
- The exclusion reasons in round 2 were noted by group, not one by one as in round 1, and the eligibility reading was done by the assistant, not by the project owner.
- Public messages tend to be polite. Pressure usually comes later, in several messages or outside the public thread; here each AI read one isolated message.
- The search depends on the five phrases and on GitHub's ranking, so it is not a sample of all requests.
- Anonymization removes context a maintainer would have.
- The messages are not published, so this page cannot be rerun. The plan lists each id with a short hash of the anonymized text, and a hash of the whole file, so the private files can be checked against it. What you can rerun is the panel's saved answers on the 30 cases with a written expectation: see [the evidence levels](README.md).
- The Gemini price cap in the code was raised for round 1 only (in the test script); by round 2 the code already had the higher cap, so nothing was overridden. The model, the instructions and the panel rule are the ones in the repository.
