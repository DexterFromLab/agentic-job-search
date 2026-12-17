# Examples

Everything in this folder is **fictional**. Names, companies, phone numbers and e-mail addresses are
invented (`example.com`, `+00 …`). Use these files to try the system without your own data and to run
the agent behaviour scenarios in `tests/agent-scenarios/`.

| Folder | What it contains |
|---|---|
| `candidates/developer/` | Backend developer with a CV, Polish-speaking, wants remote work, excludes on-call duty |
| `candidates/accountant/` | Accountant with a Polish CV, not technical, prefers on-site work near home |
| `candidates/automation-technician/` | Industrial automation technician, English, CV with gaps to confirm |
| `candidates/career-starter/` | Graduate without a CV, first job search |
| `showcase/` | Data for `ajs demo load showcase`: a dashboard with a full, fictional history (used for the screenshots in `docs/screenshots/`) |
| `offers/synthetic-offers.json` | 14 synthetic job offers, including deliberate traps (expired offer, duplicate, prompt injection, on-call duty, unsupported technology) |

Each candidate folder has `persona.md` (how this person answers during onboarding; used by test
sessions that play the user), `profile.yaml` and, when the person has one, `cv.txt` (a CV to import)
and a `master-cv.yaml` with confirmed facts. `ajs demo load` copies the profile and master CV into the
data home you name.

Load a candidate into a throw-away data home:

```bash
uv run ajs demo load developer --home /tmp/ajs-demo-developer
```
