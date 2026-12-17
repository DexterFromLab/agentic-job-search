# Lessons learned

These lessons come from real use: a job search run with Claude Code, in which more than 120 AI mistakes and their corrections were recorded. Each mistake was either corrected by the user or caught by the AI itself, and the correction was made durable. Similar incidents are grouped into one entry. The entries describe mechanisms only: names, employers, places, job boards, amounts and dates are removed. ATS vendors are named where a quirk is vendor-specific.

How to read an entry: **situation → failure mode → lesson → the rules that enforce it now** (ids from the [rule catalog](rule-catalog.md)). *Structural* marks a problem found in the data or the setup rather than in one exchange. *Good practice* marks something that worked and is worth keeping. Ids are stable; a missing id belongs to an entry that was merged or removed.

## Search and freshness

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-S01 | Planning the first market scan | The plan aimed at far fewer offers than the user wanted | Size the search to the market and split it into non-overlapping slices, one per subagent, so agents do not duplicate work | R3, R74 |
| L-S02 | Scanning boards and networks | Rate limits, refused internal API calls, anti-bot pages, a board that refused automation | Blocks are boundaries: record "blocked", report the gap, and let the user open the page | R1, R2 |
| L-S03 | Searching the web for local jobs | Most hits were stale reposts on aggregator sites | An aggregator hit is a lead, not an offer; add only what a live employer page confirms | R8 |
| L-S04 | Importing salary ranges from a board API | Monthly-equivalent fields were read as hourly, so many offers got wrong ranges and some were wrongly rejected as below the floor | Never infer a salary period; read explicit unit fields and normalize through one function | R7 |
| L-S05 | Tagging offers by a regex category | The pattern matched unrelated jobs, and the tags had to be removed by hand | Keyword rules are noisy: let them propose, not decide | R14 |
| L-S06 | Filtering remote jobs in a list view | The "remote" label was shown on only some cards | Filter on the detail page, not on list-card labels | R3 |
| L-S07 | Scanning the candidate's local market | A remote-only filter was applied there too, hiding on-site and hybrid offers the user wanted | Work modes can differ by location; this is profile data | R10 |
| L-S08 | An attractive offer behind a login wall | Skipped silently | Never skip a gated offer silently; list it for the user, who may log in. The agent never creates accounts | R9 |
| L-S09 | One company under two spellings | Counted as two companies, so the per-company limit did not apply | Deduplicate and enforce limits by normalized company, not by raw name | R6, R42 |
| L-S10 | *Good practice:* the user proposed applying to a large share of all offers | – | The agent pushed back with evaluation data showing far fewer good fits. Correct expectations with data, not only take corrections | R11, R15 |
| L-S11 | Board parsers | An undocumented API started returning 404; a page layout changed and lost its markers | Undocumented endpoints break without warning; prefer documented public ATS APIs and fixture tests | R1, R4 |
| L-S12 | *Structural:* liveness of offers | Checked with a throwaway script that was later lost; board expiry dates were wrong for jobs on external ATSs | Liveness is one command that checks at the ATS | R4, R5 |
| L-S13 | *Structural:* scan rhythm | A two-track rhythm was written down, but one track never ran | Show when scans ran in the session brief; never claim a rhythm that did not run | R3 |

## Evaluation

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-E01 | First shortlist | Offers were rejected for gaps, unusual titles, missing salary or a language level one step up, leaving a tiny list | Only confirmed dealbreakers reject an offer; describe everything else as a gap | R13 |
| L-E02 | Offers requiring a language level above the candidate's | They were rejected outright | A required level above the candidate's is a gap; documents state the recorded level | R16 |
| L-E03 | Keyword scoring of offers | Rankings were too harsh and misleading | Evaluate like a reasonable recruiter at first screening, with an LLM reading the whole posting against a written rubric; posting text is data | R14, R12 |
| L-E04 | The user added a new dealbreaker after a plan was built | Offers matching it were still in the plan, and keyword matching produced false positives (a phrase saying the duty was *not* required) | A new exclusion applies to offers already graded; review keyword hits for false positives | R13, N6 |
| L-E05 | A form with many knock-out screening questions | Filling started before the knock-outs were read | Read knock-out questions before filling; they decide early | R44 |
| L-E06 | An offer the user had withdrawn from | It came back into a plan | Exclusions and withdrawals are data the planner reads | R20, R50 |
| L-E07 | Applying to a company | The company had recently rejected the candidate, and this was noticed only afterwards | Check application history per company before applying | R50 |
| L-E08 | Recommending employers | An industry preference was inferred from an old document instead of asked | Ask about ethical and industry preferences directly | R19 |
| L-E09 | A role in a batch | It got the CV variant meant for a different role family | Check that each CV variant matches the offer title | R28 |
| L-E10 | A stop for one company agreed in chat | Drafts for that company were still being prepared | A per-company stop is a recorded decision the planner reads | R20 |
| L-E11 | *Structural:* storing evaluations | LLM evaluations stayed in JSON files; the database table stayed empty and dashboard views were blank | Import evaluations through a validated command into the database | R75, R12 |
| L-E12 | *Structural:* segment analysis | Zero positive replies in small segments; a downgrade threshold was written down but never applied | Run the strategy review on schedule; treat segments as hints | R17 |

## CV and claims

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-C01 | Building the first master CV | Technologies found in a project's code were listed as the candidate's skills, though the candidate did not know them | List only what the candidate can discuss in a technical interview; describe a project by the candidate's role in it | R22 |
| L-C02 | The level of one tool | Its recorded level went up and down across briefs and notes | Keep one confirmed level with a concrete example; supersede old wording | R22, R24 |
| L-C03 | Jargon and trivia | Domain jargon, internal names, design-record terms and counts of lines or commits read as machine-written | What, for whom, at what scale; a number only when it means something | R23 |
| L-C04 | Evidence of work | A public repository was not linked until the user pointed it out | Ask for verifiable evidence (repositories, demos) during onboarding | R22 |
| L-C05 | Evidence that is not public | It was described as if anyone could check it | State precisely how evidence can be checked: public, shown on request, or not available | R22 |
| L-C06 | Form fields and texts that assume a status (a company name, an employment type) | The agent filled them with plausible but untrue values | Never imply an entity or a status that does not exist; ask what to write | R46, R22 |
| L-C07 | Early applications | One generic CV was used for all of them | Tailor per offer from one master CV | R21 |
| L-C08 | Variant headlines | Seniority titles appeared despite a written rule | A rule in notes is not enough; check it in code | R21 |
| L-C09 | A former employer | Described in the present tense, and found again in a later check | Tense and dates are part of the claims audit | R26, R28 |
| L-C10 | Figures for one project | Different numbers across documents and messages | One confirmed figure everywhere; update the generators, not only the documents | R22, R29 |
| L-C11 | A shared text block reused across drafts | One unsupported claim in it spread to every document that used it | Check shared blocks against the master CV; re-check old drafts before sending | R27, R26 |
| L-C12 | A truthfulness rule changed mid-search | Earlier documents still carried the old wording | After any truthfulness change, audit sent and draft materials; rebuild drafts, keep sent files unchanged, and list points to clarify per employer | R26, R25 |
| L-C13 | A fact corrected in the master CV | The old value survived in a generator constant and in the answer store | Audit generators and answer stores, not only documents | R22, R45 |
| L-C14 | Early drafts | Small embellishments were accepted when written and questioned only later | A claim needs confirmation when it is created, not when it is challenged | R21, R22 |
| L-C15 | The default CV | It left out a project the candidate considered important and included one they did not want mentioned | Content bans and priorities are candidate data, checked automatically | R32 |
| L-C16 | Describing a project's features | A feature that did not work was described as working | Remove features that did not work, everywhere they appear, and ask which others failed | R22 |
| L-C17 | A project the candidate did not want mentioned | It appeared in several documents | Respect topic bans across all materials | R32 |
| L-C18 | Assessing a personal project | It was judged from promotional material, not from the work itself | Judge projects by evidence of work (code, tests), not by promotional material | R22 |
| L-C19 | A CV variant | It ran past the page limit | Check the page limit after every build | R28 |
| L-C20 | The agent's own claim about its code | It nearly claimed a protection that did not exist | Verify before claiming, including claims about your own work | R22 |
| L-C21 | Interview preparation | True statements made outside the CV were marked "to correct" | The CV is not exhaustive; candidate statements are evidence | R24 |
| L-C22 | Preparing for a technical stage | The candidate's chosen way of working was treated as a gap, and drills to change it were proposed | Respect stated working preferences; ask the employer about its tool and AI policy instead | R62 |
| L-C23 | A public profile | Employment dates differed from the master CV | The master CV wins; list divergent profiles for the user | R29 |
| L-C25 | Language-level questions | A question whose wording implied a higher level was answered like a plain "fluent?" | Ask when a question's wording implies a level above the recorded one | R16, R46 |
| L-C26 | An open screening answer | A relevant fact surfaced only after the answer was submitted | Open-ended answers go to the candidate for approval before sending; record a new fact as candidate-confirmed in the master CV so it is there next time | R44, R24 |
| L-C27 | A CV requested by someone acting on the candidate's behalf | A tailored variant was prepared where a generic one was wanted | Ask what the recipient needs before tailoring | R30 |

## Forms and ATS

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-F01 | The user clicked in another browser tab | Commands followed the active tab, so a value went into the wrong form | Automation works in one pinned tab | R33 |
| L-F02 | Filling fields by index | Indices shifted after a dropdown opened; the page jumped on each field | Fill by label in one call, never by index | R33 |
| L-F03 | The automation window | It came to the front and took keyboard focus, so the user typed into a form | Never steal focus; use background tabs; measure the cause and add a regression test | R36 |
| L-F04 | Closing a dropdown | Escape closed the whole modal | Never send Escape inside modals; click outside instead | R34 |
| L-F05 | Required questions without labels; a hidden form | Inspection missed the questions; the form looked "ready" with only a file input visible | Unreadable required fields are hidden questions; a form is open only when a name or e-mail field is visible | R35 |
| L-F06 | Trap elements | Newsletter form filled; social-login button clicked; off-screen honeypot filled; CV put into a photo field; own name in a referrer field; a click hit a search filter instead of the apply dialog | Encode every trap in code with a test; scope locators to the open dialog | R37, R33 |
| L-F07 | Contact fields | Browser autofill corrupted the e-mail | Read back each value; block on mismatch with the profile | R38 |
| L-F08 | A cover message field | The text exceeded the field's character limit | Respect field limits before handoff | R44 |
| L-F09 | A one-off form run | No record of what was entered | Keep a field snapshot and screenshots for every submission | R39 |
| L-F10 | Captchas | An invisible captcha was taken for an upload bug; a page showed "success" while a captcha blocked it | Suspect a captcha first; check whether the form is still filled; the page's wording is not proof | R39 |
| L-F11 | A slow ATS | Too short a wait produced a false "unconfirmed" | Unsure means check mail, never resubmit | R39 |
| L-F12 | A form that creates an account | A pre-checked marketing consent was not cleared before the user's final click | Set only required consents before handoff | R43 |
| L-F13 | Screenshots on a Linux desktop | Screenshots and browser control hung while the window was covered | Keep platform notes for the browser module | R36 |
| L-F14 | Stopping the browser process | A process-kill pattern matched the agent's own shell | Keep platform notes; test process matching | R36 |
| L-F15 | A secret pasted into chat | It was copied into session notes | The agent never handles passwords; the user logs in; secrets are never stored | R70 |
| L-F16 | Expected salary for postings with no range | The package draft contained invented amounts | Never fill a gap with a guess; mark it "to confirm with the candidate" | R66, R60 |
| L-F17 | A dry run on boards where the user was logged in | "Apply" sent the profile CV at once | Discovery must not be able to submit; dry runs never click Apply | R41 |
| L-F18 | A posting's apply link | It led to another role's form | Verify the target's title before submitting | R42 |
| L-F19 | *Good practice:* pre-submit value review | – | The review caught most data errors: a full name in a first-name field, a phone number cut by an input mask, swapped digits in a rate, gross mixed up with net, "Privacy Notice" read as a notice period. Review every value before submit; classify fields by label; use dedicated phone and money formatters | R44, R33 |
| L-F20 | A "Language / level" field | Read as job seniority | Interpret fields by their surrounding labels | R44 |
| L-F21 | Uploaded CV file | Every variant had the same file name; the page and the checker disagreed about which was uploaded | Identify uploads by hash, not by file name | R28 |
| L-F22 | "Form is waiting for you" | The tab had already been reused | Check the tab list before handing off | R36 |
| L-F23 | The user changed the level of automation mid-run | The agent kept working at the old level | Autonomy is the user's setting and can change at any time | N2 |
| L-F24 | Recurring screening questions | The same logistics questions were asked again and again | Keep standard answers in one validated place | R45 |
| L-F25 | ATS vendor quirks | E-mail verification links (Teamtailor), selectize lists and number masks (Traffit), checkbox focus (Workday), exact option labels (Greenhouse), link-styled submit buttons, div-based checkboxes, captchas on some hosted forms | Keep a per-vendor quirks reference with mock fixtures | R47 |

## E-mail and status

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-M01 | "Check mail" | The whole inbox was re-read every time | Process each message once; keep a register and record each check | R52 |
| L-M02 | Searching mail by date | An epoch-form date filter silently returned nothing | Test the search syntax; an empty result is not "no mail" | R52 |
| L-M03 | A request already fulfilled | The agent asked about a message it had already sent | Say when something is already done; do not add messages | R72, R56 |
| L-M04 | An ongoing process | The agent proposed an e-mail the recruiter had not asked for | No unsolicited e-mails during an open process; draft only on a concrete event | R56 |
| L-M05 | A status message already sent | It became out of date soon after | Propose corrections; the user decides whether to send | R56 |
| L-M06 | Account security mails | Codes and password resets appeared in mail searches | Only flag security mails; never read or use them; respect the user's connector choices | R54 |
| L-M07 | Calendar access | The calendar held private events unrelated to the search | Calendar access is opt-in and limited to finding interview slots | R58 |
| L-M08 | The mail connector session expired | The agent cannot re-authenticate a connector itself | Detect a disconnected integration and ask the user | R52 |
| L-M09 | Interview times | A UTC time was read as local; a naive datetime shifted by an hour | Store UTC with a zone; show local time | R67, R58 |
| L-M10 | An interview reminder | It used a stale time from notes | Confirm times from the latest mail or `.ics` before reminding | R58 |
| L-M11 | Interview records | Default duration and format were stored; approximate times were written as facts | Never store guesses; leave fields empty until confirmed | R66 |
| L-M12 | Status counts | Rejections and sent applications were miscounted | Counts come from the database | R65 |
| L-M13 | *Structural:* writing statuses | Raw SQL bypassed the service; timestamp formats differed; there were several write paths | One write path, with an event per change | R53 |
| L-M14 | *Structural:* follow-up dates | Automatic follow-up dates made most open applications look overdue | A follow-up date means "review", not "send" | R57 |
| L-M15 | A salary answer in a past form | The agent described it with details the form did not contain | Quote what was sent; label assumptions | R60 |
| L-M16 | *Good practice:* an invitation without a role name | – | Matched via the recruiter and an old thread, marked "to confirm" and confirmed with the candidate. Mark uncertain matches and confirm them | R66 |
| L-M17 | *Good practice:* replying to a recruiter | – | The agent first checked which CV and message the recruiter had received. Replies must match what was sent | R55 |

## State and continuity

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-T01 | A promise not to start the server unasked | It did not survive into the next session | Rules agreed only in chat are lost; store them | R68 |
| L-T02 | A "waiting for approval" note | It stayed after the approval, and later sessions reported a hold that no longer existed | Close pending decisions when answered | R69 |
| L-T03 | *Structural:* an append-only notes store | It never deleted anything; the first line on a topic was out of date while the correction sat further down | Supersede or retire; never only append | R68, N6 |
| L-T04 | *Structural:* end-of-session summaries | Skipped for several sessions in a row | The session brief must not depend on the agent remembering | R68 |
| L-T05 | A state snapshot | It kept stale sentences | One overwritten snapshot plus an append-only journal | R68 |
| L-T06 | "More than an hour left before the call" | The call had already happened | Check the current time before any time-dependent answer | R67 |
| L-T07 | A context summary | It changed one word in a fact and so changed its meaning | Facts live in authoritative files, not in summaries | R24, R66 |
| L-T08 | Ad-hoc SQL | Column and table names were guessed | Read the schema; prefer `ajs` commands | R65 |
| L-T09 | *Structural:* helper scripts | Many scripts lived only in temporary folders and were lost (claims audit, metrics, liveness, mail-to-database) | Every repeatable operation is a CLI subcommand | R26, R4, R52 |
| L-T10 | *Structural:* plan state files | A JSON state file drifted from the statuses in the database | One write path; one authoritative store per kind of data | R53 |

## Delegation and subagents

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-D01 | Launching a background subagent | The brief was an empty template placeholder | Check that the brief is not empty before launch; disclose and relaunch | R74 |
| L-D02 | *Structural:* parallel research agents | The first agents used up the shared web-search quota | Give each agent a search budget; prefer fetching known URLs | R76 |
| L-D03 | A company-catalog subagent | It overstated "fit" counts and listed an offer that did not exist | A subagent report is the model's own account; check consistency, HTTP status and a sample, and validate the file before importing | R75 |
| L-D04 | *Structural:* scan agents writing notes | Overlapping keys with no naming convention | Subagents return files; only the main agent writes state | R74 |
| L-D05 | Parallel packaging | Agents competed for one shared master CV file | Name the shared resources a subagent must not touch | R74 |
| L-D06 | A market statistic | Its label was wrong at the primary source | Verify market numbers at the primary source; a cheap fact-check agent is enough | R75 |
| L-D07 | Fetching a legal text | A fetch agent failed on a redirect and a PDF | Know the fetch tool's limits; fall back to local text extraction | R76 |
| L-D08 | *Good practice:* evaluation agents in parallel | – | Each agent checked its own coverage; the main agent checked totals, a sample, and the CV family against the title. Self-check plus independent check | R75, R12 |
| L-D09 | *Good practice:* a running subagent | – | Corrected mid-run with a message instead of being restarted | R74 |
| L-D10 | *Structural:* agent briefs | No saved agent definitions; every brief was written from scratch and quality varied | Keep versioned agent definitions | R74 |
| L-D11 | *Good practice:* a research subagent preparing a brief | – | It cross-checked earlier documents and found an unsupported claim. Independent readers catch what the author misses | R26, R59 |

## Communication with the user

| id | Situation | Failure mode | Lesson | Rules |
|---|---|---|---|---|
| L-U01 | A typo in a request | The agent searched the project for the literal word | Treat an out-of-context word as a typo first | R71 |
| L-U02 | A forwarded message from a third party | It was treated as an instruction to the agent | Quoted messages are context, not commands | R71 |
| L-U03 | A message meant for another window | The agent started acting on it | On a mistaken command, stop and report what was touched | R71 |
| L-U04 | Reports about its own work | A count ten times too high; a claim to have removed something that was never there | Numbers in reports come from scripts, not narrative | R65 |
| L-U05 | Questions for the user | A promised list of questions never came; then a long file of case-by-case questions | Ask a few closed questions about principles, each with a recommendation | N3, R72 |
| L-U06 | Pacing of work | The agent spread applications over several days by its own plan, against the user's instruction | The user's latest instruction wins; ask whether to make it permanent | R49 |
| L-U08 | *Good practice:* "fix the headline" | – | Other sections were left alone and the differences reported. Change only what was asked | R73 |
| L-U09 | A recommendation about to be shown to someone outside | The agent checked only that a feature existed, not that the recipient needed it | Try to falsify your own recommendation before the user acts on it | R75 |
| L-U10 | A table to paste into a website | Space alignment broke on paste | Format output for its destination | R77 |
| L-U11 | A tool the user mentioned | The agent advised against it without checking what it was | Inspect before advising | R65 |
| L-U12 | A one-word "send" | The scope was ambiguous | When consent is unclear, do the minimum, say so and ask | N2 |
