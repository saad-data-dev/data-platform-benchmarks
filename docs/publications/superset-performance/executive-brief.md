# Superset chart caching

On a three-chart dashboard over 100,000 order items, a warm Redis chart cache reduced the median opening time from 2,273 ms to 1,935 ms, or 15%. The chart API requests alone were 57% to 63% faster. All 40 visits returned exact results.

Measure the full page as well as the chart requests before estimating the user benefit of a cache. Check the cache keys too: Superset 5.0 still writes results without an expiry when a chart timeout is -1. This test used one local browser and small queries, so it does not predict behavior under concurrency or at larger volumes.

[Case study and evidence](README.md)
