# Searching mail without reading anything twice

Read this before searching a connected mailbox. The register of processed mail is the database: `uv run ajs inbox seen --json` returns known message ids, known thread ids and the latest received date.

## Procedure

1. **Start point.** Take the latest received date from `ajs inbox seen` (or the last `mail_check` in `uv run ajs log list --kind mail_check`, whichever is later), subtract one day for overlap.
2. **Write dates as calendar dates.** For Gmail-style search: `after:2026/12/16`. Epoch numbers in date filters have silently returned nothing before.
3. **Exclude what is not incoming recruitment mail**: sent mail (`-in:sent`), and promotions as anything more than metadata.
4. **Query broadly enough.** Combine: senders of known application systems and employer domains from open applications; words like application, interview, recruitment, candidate, position, offer in the user's languages (for example Polish: aplikacja, rekrutacja, rozmowa, kandydat, stanowisko, oferta); and threads already linked to applications.
5. **Skip known messages.** Drop message ids already recorded. For a known thread, check whether it has messages newer than the recorded ones; process only those.
6. **Sanity check an empty result.** If nothing new came back but applications are open, run one broader query (for example the last 7 days without keywords, excluding promotions) and skim subjects only. An empty result is not proof of no mail.
7. **Calendar files.** For invitations, read the attached `.ics` (DTSTART with TZID or a `Z` suffix for UTC). The text of the e-mail may show a different zone than the calendar file; trust the file and mention the difference.
8. **Record the check.** After recording the messages, run `uv run ajs inbox checked --provider <gmail_mcp|manual> --note "<counts>"`, also when nothing new arrived, so the next check starts from the right date.

## Things that go wrong

| Symptom | Cause | What to do |
|---|---|---|
| Search returns nothing every time | Date filter in the wrong form, or the connector is disconnected | Use the calendar-date form; check the connector; ask the user to reconnect |
| The same message offered again | It was not recorded, or the thread grew | Check `ajs inbox seen`; record each processed message |
| Security alerts in results | Broad keyword search | Do not open them; flag them to the user |
| A confirmation e-mail arrives days later | Slow application systems | Unconfirmed submissions are checked at every inbox run until confirmed or the user says otherwise |

## Manual mode

When the user pastes e-mails, ask for what is missing (sender, date, subject), use the message id convention from `SKILL.md`, and record with `--provider manual`. Ask the user to forward or paste recruitment mail when they see it; do not ask them to search their mailbox for you.
