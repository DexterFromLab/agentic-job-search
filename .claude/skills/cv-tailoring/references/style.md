# Writing style for the candidate's documents

Read this before writing summaries, bullets, letters, form answers or replies. Everything sent is the candidate's text: it must sound like them, and they approve the final wording.

## Plain style

- Say what was built or done, for whom, and at what scale. Use a number only when it means something to the reader and the master CV has it.
- No internal names, registry or system codes, architecture jargon, line or commit counts, agent counts, or design-process vocabulary. People do not describe their work that way.
- If the candidate asks "what is X?" about a word in their own document, X does not belong there. Remove it and record a style preference.
- Prefer verbs the candidate would use ("built", "ran", "fixed", "looked after", "trained") over inflated ones ("spearheaded", "orchestrated", "revolutionized").
- Avoid stock phrases that read as generated: "passionate about", "proven track record", "results-driven", "dynamic environment", "leveraged", "synergy", "I am excited to apply".
- No emoji, no decorative symbols, no exclamation marks in professional documents.

## CV

- The headline matches the role family of the offer and is a title the candidate can defend. Never add a seniority title they did not hold.
- The summary: two or three sentences in the offer's language, built from a master summary.
- Bullets: past tense for past roles, present tense for the current one; one idea per bullet; most relevant first.
- Keep the layout simple for application systems: standard section headings, no text in images, no tables for core content.
- Page limit from `policies.cv_max_pages` (or the market norm the user agreed). Cut by selection, never by removing a true caveat.

## Cover letter

- Only when the offer asks for one or the user wants it. Short: three short paragraphs or about 150–250 words, unless the form sets another limit.
- 1: why this role at this employer, concretely (something from the posting). 2: two or three relevant facts from the master CV. 3: the main gap, named honestly ("Where I have less experience: …, and how I would close it"), and availability.
- In the offer's language and the register the candidate prefers (formal or informal address, stored as a local preference rule). Ask once if unknown.
- Fit to the destination: a form field with a character limit gets a version within the limit; text for pasting into a web form is plain, without tables or space-aligned columns.

## Messages to people (recruiters, referrers)

- The candidate's register and form of address; short; no claims beyond the master CV.
- The candidate approves the final text. In text the candidate wrote themselves, fix only typos.
- Ask what the recipient needs before tailoring (a referrer may want a general CV, not a tailored one).

## Public material under the candidate's name

Posts, profile texts and graphics must look like the candidate's own work: no generated stock imagery, no emoji-heavy text, and the candidate rewrites the text in their own words before publishing. Publishing is always their action.

## Learning from edits

When the user corrects style inline ("too much detail", "don't write this"), collect all similar cases in the current documents into one list, propose one general rule, and store it after their yes: `uv run ajs rules add --kind preference --text "…" --reason "…"`.
