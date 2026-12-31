# Architecture decisions

| Decision | Rationale |
| --- | --- |
| Single Python distribution with explicit packages | The CLI dispatches to generators, connectors, runners, metrics and reporting. Add a scenario through the suite registry. Add a suite by supplying its own registry, connector behavior and configuration before exposing it through the CLI. |
| SQL in the typed scenario registry | The first suite shares common SQL and has one explicit dialect expression. Keeping the executable registry in the package avoids two diverging copies. The top-level benchmark directory is the suite entry point for readers. |
| CSV interchange with checksummed manifests | Both native loaders accept streaming CSV. Human inspection and byte-identical regeneration are straightforward. Generated files stay outside Git. |
| A fresh schema or database per load | A failed attempt cannot overwrite an earlier successful load. Failed loads can leave isolated objects. Inspect storage and explicitly approve cleanup before removing databases or volumes. |
| Separate tuned layout | PostgreSQL gets targeted B-tree indexes. ClickHouse gets monthly order partitions and workload-specific sorting keys. Layouts with distinct mechanics can be studied against their own reference. |
| Atomic batch checkpoints | Restarts preserve completed measurement batches. Final JSON and CSV can be materialized again from checkpoints. Only run one process per campaign. |
| Arrow file benchmark adapter | CSV and Parquet share the same typed scanner and canonical streaming digest. File campaigns share the CLI, campaign directory and statistics conventions, with separate file-specific telemetry and reporting. |
| Record unavailable telemetry as absent | Equivalent SQL results do not imply comparable instrumentation. Keep client, engine and container metrics labeled by their measurement boundary. |
| Roadmap entries without placeholder modules | Planned suites are documented with testable questions. Empty modules and synthetic performance claims would obscure what is available. |
| Thin Make targets and local CI | The Makefile delegates to the normal CLI. One CI job validates formatting, analytical equivalence in both layouts and a small report run. |

Automation lives in the CLI, Makefile and CI workflow. A separate scripts directory would duplicate those entry points.

The reference public interface is the repository-root CLI. Configuration files and Compose assets are versioned in the repository. The editable Python package is the execution entry point rather than a standalone wheel containing infrastructure files.
