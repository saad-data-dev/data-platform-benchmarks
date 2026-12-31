# Security policy

The benchmark is intended for local synthetic workloads. Compose binds ports to IPv4 loopback. The example passwords are disposable local defaults. Set distinct values in a private `.env` when using a shared host, before first initialization of the persistent volumes. Changing `.env` alone after initialization does not rotate stored database credentials.

Report suspected vulnerabilities privately to the maintainer through the profile linked in the README. Include affected versions and a concise impact description. Exclude credentials, host identifiers and private data from logs or evidence. The maintainers can enable GitHub private vulnerability reporting after the repository is published.
