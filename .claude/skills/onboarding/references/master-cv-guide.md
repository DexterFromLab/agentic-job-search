# Turning a CV into master-cv.yaml

Read this at onboarding stage 4 and whenever you add or change facts. The master CV is the single source of professional facts; every document is built from it. The skeleton that `ajs init` creates shows the full structure; `uv run ajs cv validate` reports every problem with its path.

## Rules

1. **Extract, do not improve.** Copy what the source says. Do not upgrade titles, add technologies, merge roles, or turn estimates into numbers.
2. **Everything starts unconfirmed.** Every item you take from an old CV gets `confirmed: false`. Only the user's confirmation sets `confirmed: true`, with a short `evidence` note (how it was confirmed, or a link).
3. **Stable ids.** Lower case, digits, `-`, `_`, `.` (for example `exp-acme-2021`, `b-acme-api`, `skill-python`, `cert-nvq3`). Never reuse or rename an id that a CV version already used; add a new one instead.
4. **Dates** as `YYYY-MM` when known, `YYYY` otherwise, `present` for an ongoing role. Ask for months; never invent them.
5. **Leave unknowns empty.** A missing date, level or issuer stays empty and becomes an open question.
6. **Keep the user's voice.** Bullets describe what the person did, for whom, and at what scale, in plain words. A number only when the user confirms it and it means something.

## Sections

| Section | What goes in | Watch for |
|---|---|---|
| `person` | Name, headline, location, e-mail, phone | Contact data only as the user gives it. The headline must be a title they can defend. |
| `summaries` | One or more short summaries, each with an id and language | Different summaries serve different role families (`cv_track` in evaluations refers to these ids). |
| `experience` | Roles: title, organization, location, start, end, bullets | Official title, not an inflated one. Past roles in past tense. |
| `projects` | Side, study or open-source work: name, note, url, bullets | State availability honestly ("private, can demo"). A proof of concept is a PoC. |
| `education` | Degree, institution, field, dates | |
| `certifications` | Name, issuer, date, expires | Expired certificates keep their `expires` date and are never shown as current. |
| `skills` | Name, category, level (`basic`, `intermediate`, `advanced`, `expert`), years, aliases | The level is what the user could discuss in an interview. Years per skill, never the career total. |
| `languages` | Name and level (`A1`–`C2` or `native`) | The certified level, or the user's own honest assessment. Practical fluency goes into `evidence`, never a higher level. |
| `links` | Portfolio, repository, profile links | Only links the user wants on documents. |
| `do_not_mention` | Topics, projects or figures the user never wants in any document | Generated documents are audited against this list. |

## After writing

1. `uv run ajs cv validate`; fix every error, read the warnings.
2. Confirm facts with the user in small groups (see `interview-guide.md`); record each yes with `uv run ajs cv confirm ID… --evidence "…"` (`--children` also confirms the bullets of a role or project). When the user said the whole CV is true, use `uv run ajs cv confirm --all --except ID… --evidence "…"` after applying the exceptions they named.
3. `uv run ajs cv show --unconfirmed`; anything still listed is not used in documents until confirmed.
4. Tell the user in plain words what is recorded and what is still open.

## Later changes

- Change a fact only when the user asks or confirms. Before a large rewrite, keep a dated copy of `master-cv.yaml` in `<data home>/drafts/` (the database backup does not include the YAML files).
- After a change that makes earlier claims wrong (a lower skill level, a shorter period), run the retroactive check in `cv-tailoring` (`uv run ajs cv audit --sent`).
