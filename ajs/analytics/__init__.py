"""Read-only analytics of the job search: funnel, cohorts, segments and the report.

- :mod:`.data` turns applications into per-application records (reusing core facts),
- :mod:`.funnel` counts replies, positive outcomes, rejections, silence and timing,
- :mod:`.cohorts` groups by send date and decides which cohorts are old enough to judge,
- :mod:`.segments` compares reply rates by segment with Wilson intervals,
- :mod:`.report` assembles everything with plain-language caveats (Markdown or JSON).

Salary normalization lives in core (:mod:`ajs.services.salary`, ``ajs salary normalize``).
"""

from .report import build_report, render_markdown
from .stats import wilson_interval

__all__ = ["build_report", "render_markdown", "wilson_interval"]
