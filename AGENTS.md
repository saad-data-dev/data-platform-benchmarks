# Data Platform Benchmarks

Build reproducible, synthetic experiments for data engineering and architecture. Preserve exact SQL result equivalence and document how the experiments are controlled.

- Run from the repository root. Modules live under `src/data_platform_benchmarks`, with Compose assets in `infrastructure`, profiles in `configs`, tests in `tests` and public material in `docs`.
- Use typed, readable Python and the locked uv environment. Reuse registries and adapters. Run `uv sync --locked`, `make lint test`, and `make integration` with healthy services.
- Use only synthetic inputs. Keep secrets and large datasets out of Git. Bind services to loopback. Preserve existing volumes and other projects. Obtain authorization before large runs, Stress, destructive cleanup, publication, or remote pushes.
- Validate outputs before timing. Retain individual successes and failures, warm-up and cache settings, engine versions, resource controls and source provenance. Label client, server and container measurements. Never invent results or claim fairness without comparable conditions.
- Write public content, reports and code comments in English. Keep the French LinkedIn translation as the requested publication exception.
- To finalize a module, run checks and a real Quick campaign, audit artifacts and reproduction steps, document limitations, prepare communication drafts, and update the roadmap.
