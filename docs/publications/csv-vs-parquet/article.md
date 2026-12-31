# What CSV, Snappy and Zstandard cost on the same analytical data

*By Saad El Fatine*

Choosing a storage format often mixes three questions. How much space does a file occupy? How quickly can an application read it? How much of the difference comes from the codec? I tested each question with the same 100,000 synthetic e-commerce order items. The dataset contained five integer columns, including the order and product IDs, quantity, and revenue in cents.

## Keep the workload constant

I used PyArrow 20.0.0 for both readers and explicitly assigned the same integer schema to CSV and Parquet. The same source CSV fed three Parquet files with seven row groups each. They used uncompressed pages, Snappy, and Zstandard level 3, with dictionary encoding disabled for all three. That kept the physical grouping and encoding setup stable across codecs.

The workload had three shapes. The full scan read every row and column. The projection read just revenue. The range scan returned 5,000 order items with their order IDs and revenue. I checked each workload's result across every file variant by hashing its exact ordered values in bounded batches. The benchmark rechecked every timed result in the same way.

Each format and workload had one warm-up and 20 timed observations. The main reading metric covers scanner setup and batch delivery. Conversion and digest computation are outside that metric. The report also records end-to-end time including the digest. All 240 timed samples succeeded.

## Measure bytes and time separately

The CSV occupied 2,208,822 bytes. Without compression, the Parquet file occupied 4,007,080 bytes. That observation makes sense for these compact text representations of small integers versus fixed-width integer payloads. Snappy reduced the Parquet file to 1,233,984 bytes. Zstandard brought it down to 458,635 bytes, around 21% of the CSV size.

The order of the read times was different from the order of the file sizes. CSV's full scan took 16.44 ms at the median, and Zstandard Parquet took 3.01 ms. Uncompressed Parquet had the lowest full-scan median, at 2.47 ms. It also led the projection and order-range scans. Zstandard still delivered the smallest representation and processed the range query in 1.73 ms median, compared with 10.86 ms for CSV.

![File sizes for the four measured variants](figures/storage.png)

The ratio to CSV combines storage representation and compression. To inspect the codec effect more directly, divide the uncompressed Parquet size by the compressed variant's size. For Zstandard in this campaign the ratio was 8.74. That value covers the whole file, including metadata.

## Apply the result to the access pattern

This warm-cache experiment characterizes a local PyArrow workload on a specific integer dataset. Disk throughput, remote reads, row-group statistics, dictionary encoding, and wider or less compressible data could change the ranking. Two of the strongest follow-up dimensions are the mix of projected columns and whether readers typically filter along the file's physical ordering.

For a workflow that repeatedly scans a local file, latency and CPU behavior deserve their own measurement. For a storage-constrained workflow or one that transfers files over a network, size can play a larger role. Measure each workload with the representation, codec and file layout it would use in production. The [case study](README.md) includes campaign settings, individual requests and reproduction commands.
