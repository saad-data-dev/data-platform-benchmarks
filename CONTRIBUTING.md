# Contributing

Use Python 3.13 through uv and work from the repository root. Run `uv sync --locked`, `make lint test` and, with the local databases running, `make integration`. Run Quick for changes affecting ingestion, SQL, sampling or reporting.

Add scenarios through the suite registry with deterministic ordering, exact result comparisons, and a clear description of projected rows and columns. Keep instrumented operations outside the timing boundary unless their cost is part of the workload. Add regression tests for changed correctness or reporting semantics. Update the decision record and roadmap when behavior or status changes.

Include reproduction commands and context with real benchmark evidence. Large datasets, runtime credentials and raw work directories belong outside version control. A curated small evidence bundle can accompany a public case study. Write public project content and code in English. The French LinkedIn draft is the translation requested for outreach.
