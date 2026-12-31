# What a 72% Redis hit rate meant for one PostgreSQL workload

*By Saad El Fatine*

A cache changes the path a request takes. A hit can replace database work with a small Redis lookup. A miss adds a lookup and a fill to the database query. To measure the combined effect, I replayed the same sequence of customer summary requests with direct PostgreSQL reads and Redis cache-aside against an indexed e-commerce database.

The data contained 100,000 synthetic order items and 12,500 customers. Each summary returned the number of orders and exact line revenue in integer cents. I computed SQL reference answers before timing and checked the result of every measured request. Four paired trials executed 200 requests in each mode. In each trial, 160 requests were drawn from a pool of 16 frequent keys and 40 went to unique customers outside the pool. Leading mode alternated across trials, while each Redis trial started with a fresh key prefix.

The two paths ran against PostgreSQL 17.5 under Docker and Redis 8.0.5 on the Linux loopback interface. Redis persistence was disabled and its memory limit was 64 MiB. I timed client latency, including network and result encoding or decoding. The test uses pre-warmed PostgreSQL and serial request replay.

The cache recorded 576 hits out of 800 lookups, a 72% hit rate. PostgreSQL queries fell from 800 attempts to 224. Median client latency fell from 0.998 ms to 0.124 ms and p95 fell from 4.998 ms to 1.527 ms. All 1,600 requests returned the verified reference result.

One tempting conclusion is that any miss was faster than a direct read because the miss median was 0.759 ms. The miss subset contains a different mix of customers and query costs. The paired comparison over all requests supports the mode-level result. The separate hit and miss distributions characterize the paths under that key mix.

![Redis cache hit rate by paired trial](figures/hit-rate.png)

For a real application, start with a trace representative of repeated accesses and their associated query costs. Track hit rate and database demand alongside overall latency. Include write invalidation, expiry and concurrency in separate experiments when those mechanisms matter. The [case study](README.md) provides the request-level data and a reproduction guide.
