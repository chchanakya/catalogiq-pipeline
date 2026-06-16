from __future__ import annotations

import os
import sys
from pyspark.sql import SparkSession


DELTA_JARS = "io.delta:delta-spark_2.12:3.2.1"


def get_spark(app_name: str = "catalogiq-ingest") -> SparkSession:
    # Point Spark workers at the same Python interpreter running this driver
    # so driver and worker versions always match (avoids PYTHON_VERSION_MISMATCH)
    python_exec = sys.executable
    os.environ.setdefault("PYSPARK_PYTHON", python_exec)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", python_exec)

    return (
        SparkSession.builder
        .master("local[*]")
        .appName(app_name)
        .config("spark.jars.packages", DELTA_JARS)
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.pyspark.python", python_exec)
        .config("spark.pyspark.driver.python", python_exec)
        # suppress verbose Spark logs — keep console readable
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )


def read_arxiv_jsonl(spark: SparkSession, path: str, sample: int | None = None):
    """
    Read the ArXiv JSONL snapshot into a Spark DataFrame.

    The file is one JSON object per line (NOT a JSON array), so we use
    spark.read.json() which handles this format natively.

    sample: if set, extract only the first N lines into a temp file first
    so Spark never has to scan the full 5GB file for dev runs.
    """
    if sample:
        import tempfile
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", delete=False, prefix="arxiv_sample_"
        )
        with open(path, "r", encoding="utf-8") as src:
            for i, line in enumerate(src):
                if i >= sample:
                    break
                tmp.write(line)
        tmp.flush()
        tmp.close()
        read_path = tmp.name
    else:
        read_path = path

    return spark.read.json(read_path)


def extract_primary_category(categories: str | None) -> str:
    """
    ArXiv categories is a space-separated string e.g. 'cs.LG cs.CL hep-ph'.
    Extract the first code as the partition key.
    Returns 'unknown' if null or empty.
    """
    if not categories:
        return "unknown"
    return categories.strip().split()[0]
