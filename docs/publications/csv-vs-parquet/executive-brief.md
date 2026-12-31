# CSV versus Parquet in an analytical read path

On 100,000 synthetic order items, Zstandard Parquet occupied 20.8% of the CSV size and delivered a 3.01 ms median full scan, compared with 16.44 ms for CSV. Uncompressed Parquet delivered the lowest observed median at 2.47 ms and required the most storage. Across four variants and three query shapes, all 240 measurements matched the validated results.

Separate storage constraints from read latency when selecting a file format. The two metrics favored different Parquet variants in this campaign. Validate at production data widths, row-group sizes and realistic caching or remote-storage conditions before using these ratios in a capacity plan.

[Case study and evidence](README.md)
