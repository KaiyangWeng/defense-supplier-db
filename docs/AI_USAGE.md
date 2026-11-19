# How We Used AI

The course allows AI use as long as we explain it clearly. This log records each significant task where we used AI (Claude Code), what it produced, what team members changed, and how we checked the result.

| Date | Team member | Task | What Claude produced | What the team member did or changed | How it was verified |
|---|---|---|---|---|---|
| 2026-11-18 | Sijing Deng | Repo setup | Project README, CLAUDE.md sections (team table, git workflow, timeline), GitHub issues #5–#13 for weeks 1–2 | Caught that the wrong README (from another project) had been uploaded; decided which CLAUDE.md sections to keep; supplied teammates' GitHub usernames | Reviewed the README and CLAUDE.md in a pull request before merging |
| 2026-11-18 | Sijing Deng | Scope research (#6) | Step-by-step research plan; a first-pass evaluation of each candidate NAICS code against the official definitions; interpretation of USAspending results; `etl/explore_usaspending.py` to summarize the download | Read the official Census NAICS definitions; ran every USAspending search and the download; made the scope decisions (New England for award data, Massachusetts for matching, 5 NAICS codes) | Claude's NAICS reasoning was checked against the Census definition text; every figure in `docs/DATA_CLEANING.md` comes from USAspending search results or the script's output on the downloaded data; the script was first tested on small hand-made files with known answers |
