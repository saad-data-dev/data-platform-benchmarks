# Destination-side loading cost

At 100,000 rows and change rates of 3%, 15% and 30%, incremental PostgreSQL loading delivered lower observed median time from staged input to committed target. The 30% case measured 105.58 ms incremental and 277.63 ms full refresh. All 48 samples matched the expected snapshot.

Use these observations to evaluate destination load cost independently from source extraction, CDC, transport and read availability. The workload ran serially with fresh starting states. Long-running bloat and concurrency need separate measurements.

[Case study and evidence](README.md)
