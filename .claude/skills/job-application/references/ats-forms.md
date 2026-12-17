# Application forms and ATS quirks

Read this before any form work: discovery, filling, handing a form to the user, or reading a submission result. The browser module (`uv run ajs apply fill|submit`) enforces most of these rules in code; this file tells you what to expect and what to check yourself when the user fills a form by hand. Background: `methodology/lessons-learned.md`, section "Forms and ATS".

## Before touching a form

- **Is it the right job?** The job title on the form must match the offer. Postings sometimes link to another role's form. A mismatch stops the application; report it.
- **Account-based boards:** where the user is logged in, an "Apply" button may send their stored profile CV at once. Never click it to discover the form. Discovery stops before any control that could submit.
- **New application system for this user?** Run one pilot application with the user watching before relying on automation for that system.
- **Knock-out questions first:** read the whole form before filling. A knock-out question you cannot answer truthfully ends the application early, before anything is typed.

## While filling (browser module, or guiding the user)

| Rule | Why |
|---|---|
| One pinned work tab; background tabs only; never raise or focus the window | The user works on the same computer; a window that grabs focus puts their typing into a form |
| Fill by label, never by field position | Positions shift when a dropdown opens |
| Never press Escape inside a modal; close lists by clicking outside | Escape closes the whole application dialog |
| Skip social-login buttons, newsletter sign-ups, off-screen fields (honeypots) | Each one caused a failed or silently rejected application |
| The CV goes only into the CV/resume upload, never into a photo or image field | Wrong field, broken application |
| Referrer fields name another person, or stay empty | The candidate's own name there is wrong |
| Unlabeled or unreadable required fields are hidden questions: stop, take a screenshot, ask | Inspection misses questions without labels |
| A form counts as open only when a name or e-mail field is visible | A form with only a file input visible looked "ready" when it was not |
| Read back every contact value (name, e-mail, phone) and compare with the profile | Browser autofill corrupted an e-mail address once |
| Uploaded CV must be the package's file (same hash), not a file with the same name | Every variant had the same file name once |
| Respect field limits (characters, number formats, input masks) before handing over | A cover text over the limit was cut |
| Only required consents ticked; optional ones per `policies.optional_consents`; manual review over AI screening when offered | Pre-checked marketing consents slipped through once |

## Handing the form to the user

- Before saying "the form is waiting for you", check that the tab still exists and shows this employer's form with this job title.
- Tell the user exactly what is left for them: log in, solve the captcha, review the consents, click send. Never do those yourself.

## After submitting

| Signal | Meaning |
|---|---|
| A confirmation page or a "thank you" URL, and the form is gone | Likely confirmed; record the evidence |
| A confirmation e-mail from the employer's application system | Confirmed |
| The page says "success" but the form is still filled in | False success; often an invisible captcha stopped it |
| An "upload missing" or generic error right after a captcha appeared | Suspect the captcha first; ask the user to look |
| Nothing visible after a long wait on a slow system | Unknown: record as unconfirmed and check mail |

Unconfirmed means: the application stays a draft, the next step is checking mail and asking the user to look at the page. Never click submit again.

Evidence is stored by the services per submission (`<data home>/artifacts/applications/<application id>/<submission id>/`: field snapshot, screenshots, result). For a submission the user made by hand, the evidence is what they reported, recorded with `--user-reported`.

## E-mails during applying

- Verification links ("confirm your e-mail to finish your application"): click only when the link's domain matches the employer's application system, and only with the user's yes.
- Invitations to create a candidate account: ignore; the user may create one themselves if they want.
- Security codes and password resets: never open or use them; tell the user.

## Vendor-specific notes

Quirks seen with specific application systems. They change over time; when one does not match what you see, trust the page and tell the user.

| System | Quirk | Workaround |
|---|---|---|
| Teamtailor | Some forms require confirming the e-mail through a link before the application is complete | Check mail for the verification link (domain check above), with the user's yes |
| Traffit | Selectize-style dropdowns and number fields with input masks | Pick options by visible text; type numbers digit by digit and read back the value |
| Workday | Checkboxes need focus and Space rather than a click | Verify the checked state after setting it |
| Greenhouse | Dropdown answers must match option labels exactly | Use the exact label text from the form |
| Various | Submit buttons rendered as links; checkboxes built from div elements; captchas on some hosted forms | Expect them; captchas are always the user's |

New quirks are recorded locally (`uv run ajs rules add --kind lesson …`) and, if general, proposed upstream with a mock fixture (`methodology/learning-loop.md`).
