# Job search review: {{period}}

<!--
Template used by the strategy-review skill. Claude fills it in the candidate's language and
saves it to <data home>/drafts/reviews/<YYYY-MM-DD>.md. Every number comes from
`uv run ajs report metrics --cohort-days 7`, `uv run ajs report segments` or
`uv run ajs status`; every percentage is shown with its count. No causal claims.
Read .claude/skills/strategy-review/references/metrics-and-pitfalls.md first.
-->

## In short

{{Two or three sentences: what happened, what it may suggest, what you recommend deciding.}}

## Activity this period

| | Count |
|---|---|
| New offers added | {{n}} |
| Offers graded (A / B / C / X) | {{a}} / {{b}} / {{c}} / {{x}} |
| Applications sent (with evidence) | {{n}} |
| Sending not confirmed yet | {{n}} |
| Interviews held / scheduled | {{n}} / {{n}} |

## Outcomes (mature cohort: sent at least 7 days ago)

| | Count | Share |
|---|---|---|
| Applications in the cohort | {{n}} | |
| Any response | {{n}} | {{% or "too few to say"}} |
| Positive (invitation, question, offer) | {{n}} | {{%}} |
| Rejections | {{n}} | {{%}} |
| No reply yet | {{n}} | {{%}} |

Median days to first response: {{value, or "not enough data"}}.

## Segments (hints, not proof)

| Segment | Applications | Responses | Note |
|---|---|---|---|
| {{e.g. source: employer pages}} | {{n}} | {{n}} | {{e.g. mostly A-grade offers}} |

Segments with at least 15 applications and no response after 14 days: {{list or "none"}}.

## Pipeline

- Open offers by grade: A {{n}}, B {{n}}, C {{n}}
- Shortlisted, not prepared: {{n}}
- Packages waiting for your approval: {{n}}
- Overdue reviews: {{n}}
- Holds and open decisions: {{list}}

## Rules and decisions tidy-up

- Rules retired or replaced: {{list, with reasons}}
- Contradictions found: {{list, with the question asked}}
- Decisions closed: {{list}}

## Market comparison (optional)

{{Only benchmarks verified at their primary source, with population, date and caveats; otherwise omit this section.}}

## Recommendations

1. {{Change}}: {{evidence with counts}}. Trade-off: {{…}}.
   Options: a) {{…}} (Recommended) b) {{…}} c) {{…}}
2. {{…}}

## Decided

- {{decision}}: {{answer}}, recorded as decision #{{id}} / rule #{{id}} / profile key {{key}}

## Next review

{{date}}, or earlier if {{condition}}.
