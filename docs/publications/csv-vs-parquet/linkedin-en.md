I ran CSV and three Parquet variants over the same 100,000 synthetic e-commerce order items using PyArrow.

Zstandard Parquet used 458,635 bytes, around 21% of the CSV size. The median full scan took 3.01 ms with Zstandard and 16.44 ms with CSV. Uncompressed Parquet gave the lowest observed scan median at 2.47 ms and produced the largest file.

All 240 measurements returned the same validated rows for their workload. These are warm-cache observations from one dataset and one Linux host. The case study includes the raw measurements and a CLI recipe for reproducing the setup.

#DataEngineering #ApacheParquet #PyArrow #Benchmarking
