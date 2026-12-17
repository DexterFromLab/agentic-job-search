# Metrics and how not to misread them

Read this before interpreting numbers from `uv run ajs report metrics` or `uv run ajs report segments`. Expect most applications to get no reply, and most replies to be rejections. Numbers like these are normal and noisy; they do not show that the tool or the strategy works or fails. Background: `methodology/principles.md`, principle 18.

## Definitions

| Term | Meaning |
|---|---|
| Application | An application with evidence of sending (status applied or later) |
| Mature cohort | Applications sent at least 14 days ago (`--min-age-days 14`, the default; `--cohort-days` only sets the cohort width). Younger ones have not had time to get a reply |
| Any response | Any recorded reaction: rejection, question, invitation, offer |
| Positive response | Invitation, question that moves the process, or offer |
| No reply | Nothing recorded after `policies.ghosted_after_days` |
| Segment | A group of applications sharing one attribute: source, role family, grade, country, seniority in the title, CV track |

## Small numbers

| Count in the group | How to talk about it |
|---|---|
| Under 10 | Counts only, no percentages. "2 of 7 got a reply." |
| 10 to 30 | Percentages with the count, and a warning that one or two replies change the picture. "4 of 20 (20%), a small sample." |
| Over 30 | Percentages with counts; differences between groups still need to be large to mean anything |

Always show the count next to a percentage. Never compare two percentages from small groups as if one were better.

## Cohorts by age

Compare applications of similar age. Recent applications look worse because replies take time; applications from a quiet period (holidays) look worse for reasons that have nothing to do with the candidate. Report by sending week or by the mature cohort, not by "everything so far".

## Segments are hints

- Default downgrade rule: a segment with at least 15 applications and no response after 14 days drops in priority. It is a signal to discuss, not proof that the segment is hopeless.
- Segments overlap (a role family often means a particular source and country). Do not present two overlapping segments as two findings.
- Lower grades usually get fewer replies; a segment full of C-grade applications says more about selection than about the segment.

## No causal claims

The data cannot tell why something changed. Many things change at once: the market, the season, the CV, the offers chosen. Write "after we switched to tailored CVs, 3 of 12 got replies, against 1 of 15 before; the samples are small and the offers differed" rather than "tailored CVs tripled the reply rate". Never credit or blame this tool, the agent, or one change.

## Market benchmarks

- Use only a benchmark checked at its primary source: what exactly it measures (any reply? interview? offer?), for whom (country, role, seniority), when, and who published it (a vendor selling job-search tools has a bias).
- A statistic's label is often wrong in secondary sources. If the primary source cannot be found, do not cite it.
- Say "within the range reported by <source> for <population>, with these caveats", never "better than average".

## When the pipeline is full

If there are many more good open offers than applications the user can make, adding sources will not change outcomes. Improve selection (grades, segments), documents, and referrals first.

## Honest phrasing examples

- "Too early to say: 6 applications are older than a week; 1 got a reply."
- "Offers from employer career pages got 3 replies out of 14; job boards 1 out of 18. Small samples, and the career-page offers were mostly A-grade."
- "Nothing in this data shows whether the cover letters help."
