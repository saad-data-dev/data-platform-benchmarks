# Analytical transformation paths

The benchmark verified four equivalent transformations on 100,000 synthetic order items. A two-join rollup measured 53.69 ms median in Pandas, 13.59 ms in Polars and 61.45 ms in PostgreSQL SQL, from prepared input through receipt of the complete Python output. All 240 timed samples succeeded.

Use the results to evaluate pipelines with matching input and output boundaries. The in-process transforms assume resident frames. The SQL path starts from database tables and includes transport back to Python. The report keeps initial preparation separate so teams can account for one-time costs according to reload and reuse patterns.

[Case study and evidence](README.md)
