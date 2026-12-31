I built Data Platform Benchmarks to compare analytical workloads with reproducible data, validated SQL results and a clear measurement boundary.

My first PostgreSQL vs ClickHouse experiment covered 15 queries over synthetic e-commerce data. Every scenario matched across both engines at 10,000 and 100,000 order items.

At 10,000 items, PostgreSQL had the lower observed median client latency on 12 of 15 scenarios. At 100,000 items, ClickHouse had the lower observed median on 14. The high-cardinality grouping query at 100,000 items measured 53.74 ms on PostgreSQL and 11.22 ms on ClickHouse.

These are local observations from a shared Linux host, with three repetitions per query and engine and different resource settings. They illustrate how much the answer can depend on data volume and query shape.

The accompanying case study includes individual samples, the synthetic data generator, SQL validation and reproduction instructions. I would be interested in how other teams separate driver latency from server execution in analytical benchmarks.

#DataEngineering #PostgreSQL #ClickHouse #Benchmarking
