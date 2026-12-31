# Comparing Pandas, Polars and SQL once the inputs are ready

*By Saad El Fatine*

Choosing where a transformation runs changes the work a pipeline performs. A DataFrame library can work with records already resident in application memory. A PostgreSQL query operates on server-side tables and sends the result to the client. I wanted to compare those paths using the same e-commerce data, the same exact output and a timing boundary that a reader could reproduce.

## Verify the result first

My test data has 100,000 order items and 313,500 rows across six related tables. Each approach read the same CSV inputs. I used four operations that occur in analytical pipelines: a filter and projection, a product aggregation, a two-join rollup, and a top-ten-per-channel window. The date and order identifier make window rank ties deterministic. Monetary values are integer cents.

For each operation, I compared the complete ordered result across Pandas, Polars and PostgreSQL before recording a time. PostgreSQL can return an integer sum as a Decimal type. The validator normalizes its representation and checks the exact value. This matters most for transformations where a change in join cardinality or grouping can make an implementation appear fast by returning the wrong rows.

## Separate preparation from transformation

Pandas and Polars parsed CSV into typed DataFrames. PostgreSQL loaded the same source with COPY into a fresh schema, including key constraints, commits, ANALYZE and row-count checks. That preparation happened outside the timed transformations. It took approximately 0.314 seconds for Pandas, 0.045 seconds for Polars and 3.427 seconds for PostgreSQL. Those are single observations for different setup pathways. They describe initial preparation and should be amortized according to how often a workflow reloads its data.

The timed boundary ends with a list of Python tuples for every approach. Pandas executes eager operations. Polars plans and collects a lazy query over resident frames. The PostgreSQL timing includes server work, local container network transport and driver decoding on an existing connection. I excluded output digest computation from the latency measurement and validated every observed result after timing.

## Output size and query shape both matter

Each of the twelve method-and-transformation combinations had 20 measured observations, all successful. The filter returned 11,541 items, while the join and rollup returned only 18 grouped results. For that join and rollup, Pandas measured a median of 53.69 ms, Polars 13.59 ms, and PostgreSQL 61.45 ms. For the window workflow, the medians were 22.02 ms, 17.06 ms and 73.25 ms respectively.

![Observed transformation latencies by method](figures/latency.png)

Polars had the lowest observed median on every tested workload in this setup. Its values describe the lazy path with one Polars thread. For PostgreSQL I disabled parallel gather workers within the session and recorded the database container limits. The Quick campaign yields a useful local comparison of API paths, with too few observations to characterize rare tail events.

## Decide which work belongs where

Use source location and output consumption as first-order design criteria. If your data already lives in PostgreSQL, pushing down a selective query or compact aggregate can save transfer and duplicating input state. If the pipeline operates on prepared local frames, the right library choice can avoid both network and database load overhead. Timings shift when tables, storage, cardinalities and required outputs change.

The [case study](README.md) links to the raw requests, preparation timings, and exact reproduction commands.
