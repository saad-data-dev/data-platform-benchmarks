from data_platform_benchmarks.runners.indexing import plan_access


def test_plan_access_records_heap_and_secondary_index():
    plan = {
        "Actual Loops": 1,
        "Plans": [
            {
                "Actual Loops": 1,
                "Node Type": "Bitmap Heap Scan",
                "Relation Name": "brin_date",
                "Plans": [
                    {
                        "Actual Loops": 1,
                        "Node Type": "Bitmap Index Scan",
                        "Index Name": "brin_date_secondary",
                    },
                    {
                        "Actual Loops": 0,
                        "Node Type": "Index Scan",
                        "Index Name": "unused",
                    },
                ],
            }
        ],
    }
    assert plan_access(plan) == [
        "Bitmap Heap Scan: brin_date",
        "Bitmap Index Scan: brin_date_secondary",
    ]
