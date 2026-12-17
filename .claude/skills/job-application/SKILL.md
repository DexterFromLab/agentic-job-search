---
name: job-application
description: Turns an accepted offer into an application package (approved CV version, optional letter, audited form answers, target URL), sends the user to the dashboard to approve that exact package, and then, depending on the autonomy level, hands over the form for the user to send, fills it in the visible browser without submitting, or submits it with the guarded command; records the result only with evidence. Use when the user accepted a shortlist, asks to apply to an offer, says they sent an application themselves, or a submission result is unclear.
when_to_use: >-
  "Apply to these", "prepare the application for offer 12", "I sent it", "did the application go through?", an e-mail-only application. Not for writing the CV (cv-tailoring) or reading replies (recruitment-inbox).
argument-hint: "[offer id or application id]"
allowed-tools: Bash(uv run ajs *), Read, Write, Edit, Grep, Glob
---

# Job application

Prepare exactly what will be sent, let the user approve that exact content in the dashboard, send it the way the user chose, and record "sent" only with evidence. Nothing leaves this machine without the user's approval.

## Use / do not use

- Use: an offer the user accepted for applying; "I applied to X" (record it); an unclear submission result.
- Do not use: to write or fix the CV or letter (`cv-tailoring`); to answer recruiters (`recruitment-inbox`); to contact someone for a referral (the user does that; you can draft).

## Preconditions

- The offer is still open (`uv run ajs sources check-live ID`) and the user accepted it (plan decision answered, or an explicit request now).
- A CV version for this offer is rendered as a PDF (LaTeX, the browser module, or a PDF the user printed and you attached with `uv run ajs cv attach-pdf`), ATS-checked and audited clean or accepted (`cv-tailoring`). A letter, if needed, is approved by the user.
- `policies.autonomy` from `uv run ajs profile get policies.autonomy`. `integrations.browser` tells you whether the browser module is installed.
- Read [references/form-questions.md](references/form-questions.md) before writing answers, and [references/ats-forms.md](references/ats-forms.md) before any form work in a browser.

## Procedure

1. **Create the application.** `uv run ajs apps create --offer ID`. It refuses with exit 2 when the user stopped this company (`ajs companies stop`), when the company or its group is in a recruitment process with the candidate or rejected them within `policies.reapply_cooldown_days` (any role), when the same role there was applied for within that period, or when the open-application limit per company is reached. An offer that already has an application is refused with exit 1. Tell the user why in one sentence. Applying anyway is the user's decision: with their explicit yes, do what the message says (an exception on the offer, `uv run ajs offers update ID --set user_exception="<their words>"`, or a profile change they confirm). A stop is lifted only by `ajs companies resume` on their word. Never work around a check.
2. **Find the channel.** Employer form (which application system?), a job board that needs an account, e-mail only, or a referral. Login walls and account creation are the user's: list the offer for them, never create an account. For a referral, draft the message; the user sends it.
3. **Collect the questions without submitting anything.** Read the form page (the posting link, a fetched page, or what the user pastes or shows). With the browser module, form discovery happens inside `uv run ajs apply fill`, which never submits. On boards where the user is logged in, "Apply" may send immediately: never click it to look at the form.
4. **Answer.** Write `<data home>/drafts/answers/<application_id>.json` following `form-questions.md`: standard answers from the profile, facts from the master CV, consents per `policies.optional_consents`. A knock-out question whose truthful answer is far below the requirement means the application is pointless: stop, mark the offer skipped with the reason (`uv run ajs offers update ID --set triage_status=skipped --set notes="…"`), and tell the user. Open questions get two or three plain sentences that the user approves. Unknown kinds of questions become one closed question for the user, with a recommendation, phrased as a principle when it will recur.
5. **Prepare the package.** `uv run ajs apply prepare APP --cv-version V [--letter FILE] [--answers FILE] --target-url URL`. It refuses (exit 2) a CV version or letter whose claim audit has flags the user has not accepted or was not run, a CV that failed the ATS text check, a stopped company, a LinkedIn or XING target, and an application that was or may have been sent. It audits the answers against the master CV and shows problems as warnings on the approval page. Then it seals the package with a hash and creates a pending decision that points to the Approvals page. Exit 2: read the reason, fix the content (never the check), prepare again. Only the user accepts claim-audit flags (`ajs cv audit V --accept --reason "<their words>"`). Any later change to the CV, letter, answers or URL creates a new package that needs a new approval.
6. **Ask for approval.** Check that the dashboard is running (`uv run ajs dashboard status`); if not, start it (`uv run ajs dashboard start`) unless the user asked you not to. Tell the user what is in the package (CV path, letter, answers in two lines) and where to approve it: the address from `uv run ajs apply status APP`. You never approve, request approval through a script, or open the dashboard with browser or web tools (the guard blocks it).
7. **Send, according to the user's choice and autonomy:**
   - **The user sends** (always possible; the only way with `prepare_only`): give the link, the full path of the CV file, and the answers as a plain list ready to paste. The approval page and the Applications page give them a send kit (form link, CV download, letter and answers to copy) and an **I have sent it** button, which records the sending. If they tell you instead, record it: `uv run ajs apply mark-sent APP --user-reported "<what the user said, with date>"` (or plain `mark-sent APP` if they approved the package for sending themselves). Check `uv run ajs apply status APP` first: never record it twice.
   - **You fill, the user sends** (`fill_forms` or higher, browser module installed): `uv run ajs apply fill APP` fills the form in the visible browser and never submits. Before saying "the form is ready", check that the tab still shows this employer's form for this job title. The user reviews every field, handles login, captcha and consents, and clicks send. Then `mark-sent` as above.
   - **Guarded submit** (`submit_with_approval`, an approval for automation in the dashboard): `uv run ajs apply submit APP`. It checks the approval against the current package hash, the job title, the contact data and the consents, consumes the approval, submits once, and stores evidence. For a type of application system you have not used with this user, do one pilot application while the user watches before relying on it.
   - **E-mail application:** draft a short message in the candidate's register with the CV attached; show the exact text; send only after a yes to that text (the user sends it, or you send it with the connected mailbox). Record with `mark-sent --user-reported`.
8. **Check the result.** `uv run ajs apply status APP`. Confirmed: done. Unconfirmed (no clear confirmation, or a captcha may have stopped it): the application stays a draft with a "sending not confirmed" event; check mail for a confirmation (`recruitment-inbox`) and ask the user to look at the page; never submit again. Failed: report the error in plain words.

## Delegation

None. Forms, the browser, approvals and anything that sends are handled by you with the user. `fact-checker` can audit a letter or a long set of answers before step 5 (brief as in `cv-tailoring`).

## Quality criteria

`methodology/quality-gates.md` G4 (package) and G5 (submission): audited CV, letter and answers; limits and history checked; an approval bound to the package hash; title, contact data and upload verified; only required consents; evidence of the result.

## Constraints

- No submission without the user: either they send it, or a dashboard approval for this exact package exists.
- Human-only: logins, account creation, captchas, data-protection consents beyond the required ones, the final click in personal channels (referrals, professional network messages), contacting people.
- Only required consents are ticked; optional ones follow `policies.optional_consents`; "manual review" is chosen over automated AI screening when a form offers the choice.
- Click e-mail verification links only when the domain matches the employer's application system; ignore invitations to create accounts.
- Contact data in forms must match the profile and master CV exactly.

## If something is missing

- No browser module, or `prepare_only`: the user sends; you give the link, the CV path and the answers list.
- No mail connector: e-mail applications are sent by the user from their mailbox with your draft.
- The form needs a login or an account: list it for the user ("this one needs you to log in or create an account; here is the link").
- The offer closed meanwhile: archive it with the evidence and tell the user.

## Record in state

The application (`ajs apps create`), the package (`ajs apply prepare`), the result (`ajs apply submit` or `ajs apply mark-sent`), skipped offers with reasons, new standard answers the user confirmed (`uv run ajs profile set standard_answers.<key> "…"`), and new question principles as local rules or profile keys after the user's yes.

## Report to the user

Per application, one line: offer, status (waiting for your approval / ready for you to send / sent and confirmed / not confirmed yet, checking mail), and what you need from them. For a batch, counts from `uv run ajs apps list --json`.
