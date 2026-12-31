# What a warm chart cache changes when a Superset dashboard opens

*By Saad El Fatine*

I opened the same Superset dashboard 40 times over 100,000 synthetic order items, half with the chart cache disabled and half with a warm Redis cache. The API requests behind the charts became 57% to 63% faster at the median. The dashboard became visible 15% faster.

## Two boundaries

The dashboard has three tables backed by PostgreSQL views. Each visit used a fresh browser context and an existing login. Dashboard time runs from navigation until all three tables show data. Chart API time covers each data request through response download. Visits were paired and their order alternated.

## Make "disabled" mean disabled

A chart timeout of -1 makes Superset 5.0 skip the cache read, but it still writes the result to Redis, without an expiry. I found persistent keys left by an earlier run, then added a cache backend that skips the write and a check on the Redis keys. The published campaign ran after that correction.

## Results

The median dashboard load went from 2,273 ms to 1,935 ms. The warm visit won all 20 pairs, with savings from 4 to 664 ms. Median chart requests went from 482–530 ms to 196–205 ms. Every response matched the exact SQL result.

![Dashboard and chart API latency](figures/dashboard-latency.png)

Most of the opening time remained with a warm cache. That remainder includes page loading, frontend work and request handling, which this experiment does not separate. The queries here are small. Slower queries or concurrent users could change the balance and need their own measurements.

The [case study](README.md) contains the samples, limits and reproduction guide.
