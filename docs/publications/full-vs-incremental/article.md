# Measuring the destination cost of full and incremental loads

*By Saad El Fatine*

A decision about full refresh and incremental loading often spans source extraction, transfer and destination writes. I isolated the last step to understand what PostgreSQL does when both strategies already have their inputs available. The experiment used 100,000 synthetic e-commerce order items in a logged, indexed fact table.

Each trial restored the same target state. The full path truncated the target and inserted its new snapshot. The incremental path applied deletes, updates and inserts. Both committed once, and the timer included commit. Source staging, baseline restoration and checks ran outside the timing interval. I compared the final output with the expected snapshot in both directions using EXCEPT ALL. That also checks row multiplicity.

## Recorded latencies

The light case changed 3,000 rows, split evenly across the three operation types. Its full-load median was 242.53 ms and its incremental median was 38.04 ms. At 15,000 changes the medians were 232.96 ms and 63.49 ms. At 30,000 changes they reached 277.63 ms and 105.58 ms. All 48 timed attempts produced the expected state.

![Observed latencies by change rate](figures/latency.png)

The incremental path's median increased with the number of changed rows. Full refresh rewrote all 100,000 rows each time. The measurements describe a warm, serial PostgreSQL workload, with eight repetitions per cell. They do not establish where the strategies would cross over at other change rates.

## Apply the boundary to a production design

If a pipeline can obtain a reliable delta, destination apply cost is one input to the decision. Compare the total cost of capturing, validating and applying those changes with the cost of rebuilding and transferring a full snapshot. Repeated updates can grow table and index footprint. Transactional TRUNCATE can affect concurrent readers. Measure those effects separately when they matter to the service.

The [case study](README.md) contains individual samples, change volumes and reproduction commands.
