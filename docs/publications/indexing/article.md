# What B-tree and BRIN indexes bought on the same PostgreSQL table

*By Saad El Fatine*

A workload with date-range reads and frequent writes makes index selection a measurable design decision. I compared four PostgreSQL tables loaded with the same 100,000 synthetic order items. All had the same primary key. Three added a date B-tree, a customer/date B-tree, or a date BRIN with 16 pages per range.

## Compare equivalent queries and committed writes

The read scenarios counted order items and summed exact revenue for a three-day date range, one customer's items over one year, and a broad date range. Each write scenario started from a restored baseline and committed either a 1,000-row insert or a 1,000-row update of the indexed date. I checked read results against an exact digest and used a bidirectional EXCEPT ALL comparison to verify the whole table after each write. All 120 samples succeeded.

Read timings include dispatch through result fetch. Write timings include commit. The index build, baseline restore and correctness checks are recorded separately or outside the timed workload. Actual plans came from separate EXPLAIN ANALYZE runs.

## The access path depended on the query

The date B-tree cut the three-day median from 8.05 ms on the primary-key baseline to 0.94 ms. The composite B-tree measured 0.72 ms for the customer/date query versus 9.14 ms for the baseline. The date BRIN used only 24 KiB and measured 1.24 ms for the three-day query. Its behavior reflects the physical date ordering of the heap, which makes block-range summaries selective on this input.

![Read latency by workload](figures/read-latency.png)

The faster targeted reads also came with different write costs. The composite B-tree had the highest insert median in the campaign, 6.57 ms versus 4.17 ms without a secondary index. The date update rose from 16.53 ms to 20.02 ms in the same comparison. PostgreSQL used different access paths as the predicates changed, and the build observations show a separate storage and creation cost.

## Choose the physical design for the workload

Look at read selectivity alongside insert frequency and which indexed values change. A compact BRIN is a candidate when the physical ordering matches the predicate. A composite B-tree is a candidate when queries routinely filter on its leading column. This experiment used warm local tables, one client and six samples per cell. Concurrent writes, table churn and changing physical correlation merit separate measurements.

The [case study](README.md) contains sample-level data, plans and reproduction commands.
