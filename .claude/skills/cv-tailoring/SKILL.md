---
name: cv-tailoring
description: Creates a truthful CV variant and, when needed, a cover letter for one job offer from the candidate's confirmed master CV facts, renders it, checks page count, ATS readability and claims, and shows it to the user for their wording approval. Also runs truthfulness audits of sent and draft documents after a fact or rule changes, and keeps external profiles consistent with the master CV. Use when an offer was accepted for an application, when the user asks for a CV or letter for a role, or when a claim in documents turned out to be wrong.
when_to_use: >-
  "Make a CV for this offer", "write a cover letter", "is my CV OK for this role?", "I never said I was an expert in X", "update my profile on the job site to match". Not for the application form itself (job-application).
argument-hint: "[offer id]"
allowed-tools: Bash(uv run ajs *), Read, Write, Edit, Grep, Glob
---

# CV tailoring

Select, order and rephrase the candidate's confirmed facts so the CV speaks to one offer, without adding anything. The candidate must be able to defend every line in an interview.

## Use / do not use

- Use: an offer accepted in the plan; a direct request for a CV or letter; a truthfulness correction; a consistency check of external profiles.
- Do not use: to prepare the application package or fill forms (`job-application`); to change facts the user did not confirm.

## Preconditions

- The offer exists (`uv run ajs offers show ID --json`) and, ideally, has an evaluation with `cv_track`, strengths and gaps.
- The master CV has the needed facts confirmed (`uv run ajs cv show --unconfirmed`). Unconfirmed facts are not used; ask about them if they matter for this offer.
- Read [references/truthfulness.md](references/truthfulness.md) before writing any spec, letter or answer, and [references/style.md](references/style.md) before writing summaries, bullets or letters.

## Procedure

1. **Read the inputs.** The offer, its evaluation, the profile (`candidate.document_languages`, `policies.cv_max_pages`), the master CV, `do_not_mention`, and active local rules about style and claims.
2. **Unusual offer?** If the fit is partial or the role is unusual, first show the user a two-column table "They require / You have" (from the posting and the master CV). The user fills the gaps in their own words. Only what they confirm goes into the master CV (with their yes), and only then into the variant.
3. **Write the variant spec** in `<data home>/drafts/cv/<offer_id>-<label>.yaml`: the document language (the offer's language unless the user decided otherwise), a headline the candidate can defend that matches the offer's role family, the summary (a summary id, or that summary rephrased without new facts), the experience and project bullets that matter for this offer in a useful order, the relevant skills, and the sections to show. The spec format is described in `uv run ajs cv variant --help`.
4. **Create the variant.** `uv run ajs cv variant --offer ID --spec FILE`. It refuses (exit 2) when the spec references unknown or unconfirmed facts, or when rephrasing adds a technology, number, date, title, employer, certificate or higher language level. Fix the spec by removing or rewording; never by adding a fact to the master CV that the user did not confirm.
5. **Render and check.** `uv run ajs cv render VERSION` (engine `auto` uses LaTeX when available, then the browser module, otherwise HTML only; see "PDF without LaTeX" below), then `uv run ajs cv ats-check VERSION` and `uv run ajs cv audit VERSION`. Over the page limit: shorten by selecting less, never by dropping a true caveat. ATS check failed: simplify (fewer columns, standard headings) or use `--engine browser`. Audit flagged: read each flag; reword or remove; if a flag is a false alarm because the claim is a confirmed master fact, show it to the user and, with their yes, record the acceptance as `uv run ajs cv audit --help` describes.
6. **Cover letter** (only when the offer asks for one or the user wants it): draft in `<data home>/drafts/letters/<offer_id>.md`, in the offer's language, from confirmed facts only, following `style.md`. Name the main gap honestly. Respect any length limit of the target form. Before packaging, check it against the master CV yourself or with `fact-checker`.
7. **Show the user.** Full paths of the PDF or HTML and the letter, in two or three lines: what you emphasized, what you left out, which gap is named, page count, checks passed. The final wording is theirs: apply their edits (fix only typos in text they wrote themselves) and rebuild.
8. **Hand over.** The approved CV version and letter go to `job-application` (`uv run ajs apply prepare`).

### After a fact or rule changes (retroactive audit)

When the user corrects a claim ("I only know Kubernetes at a basic level, never write expert"), or a truthfulness rule changes:

1. Fix the master CV (with the user's wording), `uv run ajs cv validate`, and store the rule if it should last: `uv run ajs rules add --kind lesson --text "…" --reason "user correction"`.
2. `uv run ajs cv audit --sent` audits every sent and draft document. Sent documents are locked and stay as they were sent.
3. Rebuild affected drafts (new variants), and give the user a per-company list "what they received / what is true / what to say if asked", for interviews.
4. Report the counts from the audit output.

### External profiles (consistency)

After a master CV change, list the public profiles the user keeps (professional network, job boards) that may now differ, with the specific differences. If the user wants them updated: propose the exact text and the user applies it themselves; then check the result from text or a screenshot the user gives you. Never edit a profile on a professional network (LinkedIn, XING and similar) through a browser tool: their terms forbid automated use and it puts the user's account at risk. Sharing, publishing or notifying their network stays with the user.

## Delegation

`fact-checker` for an independent audit when it matters: the first CVs of a new user, any document after a truthfulness correction, or a letter with many claims. Brief template:

```
Mode: document
Document(s): <full paths of the rendered CV text (cv.txt) and the letter draft>
CV version id: <V> (run `uv run ajs cv audit V --json` and use its output)
Master CV: <data home>/profile/master-cv.yaml (read-only)
Offer: <title, company, offer id> (for context only)
Return: the findings JSON in your final message
```

It changes nothing and returns JSON; save it to `<data home>/drafts/audits/<V>.fact-check.json` if you need it later. Treat its findings as leads: check each one against the master CV before changing anything or telling the user. See `methodology/quality-gates.md` G3 and G8.

## Quality criteria

`methodology/quality-gates.md` G3: only confirmed facts, page limit kept, ATS text readable, zero unresolved audit flags, headline matching the offer, plain style.

## Constraints

- A variant never adds facts; the master CV changes only with the user's confirmation.
- Never re-render a locked (sent) version; create a new variant instead.
- Topics in `do_not_mention` appear nowhere.
- The certified language level, never a higher one. Seniority titles only if the user held them.
- The user approves the wording of anything sent in their name.

## PDF without LaTeX

Application forms need the CV as a PDF. Any one of three ways works:

1. LaTeX is installed: `uv run ajs cv render VERSION` makes the PDF.
2. The browser module is installed (installing it needs the user's yes: `uv sync --extra browser`, then `uv run playwright install chromium`): the same `uv run ajs cv render VERSION` prints the PDF with Chromium in the background. `--engine browser` forces it.
3. Nothing installed: `render` makes `cv.html`. Give the user its full path. They open it in their browser, choose Print → Save as PDF, and in More settings (Safari: Show Details) untick "Headers and footers". Then register their file: `uv run ajs cv attach-pdf VERSION FILE`. It checks that the file is this CV, then runs the ATS check and the claim audit. Exit 1: another file, a scan, or a header/footer still printed; ask them to print again. Exit 2: the version was sent, is locked or is in a sealed package; make a new version.

Mention the options once, recommend the simplest for this user, and do not push installs.

## If something is missing

- No LaTeX: see "PDF without LaTeX" above.
- No evaluation for the offer: read the offer yourself and pick the summary that fits; consider grading it first (`job-evaluation`).
- Important facts unconfirmed: ask the user about those specific facts now, in one short message; record each yes with `uv run ajs cv confirm ID… --evidence "…"`.
- Render or check commands fail with an error you cannot fix by changing the spec: report the exact error to the user in plain words and stop; do not edit generated files by hand.

## Record in state

CV versions via `ajs cv variant` and `ajs cv render`; audit status via `ajs cv audit`; master CV changes (confirmed by the user); new style or claim preferences as local rules (`uv run ajs rules add --kind preference …`); accepted audit flags and the user's wording decisions as decisions.

## Report to the user

Paths to the documents, a two-line description of the tailoring, the named gap, check results in plain words ("2 pages, readable by application systems, no claims beyond your CV"), and what you need from them (wording OK? anything to change?).
