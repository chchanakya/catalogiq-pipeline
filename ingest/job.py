"""
ArXiv ingest job.

Reads the JSONL snapshot, validates records, writes a partitioned raw Delta table.

Usage:
    python -m ingest.job --input /path/to/arxiv-metadata-oai-snapshot.json
    python -m ingest.job --input /path/to/... --sample 1000   # dev run
    python -m ingest.job --input /path/to/... --output /custom/output/path
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time

from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from ingest.reader import get_spark, read_arxiv_jsonl

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

DEFAULT_OUTPUT = os.path.join(os.path.dirname(__file__), "..", "data", "raw")


def run(input_path: str, output_path: str, sample: int | None) -> None:
    log.info(f"Starting ingest | input={input_path} sample={sample or 'ALL'}")
    spark = get_spark("catalogiq-ingest")

    t0 = time.time()
    df = read_arxiv_jsonl(spark, input_path, sample=sample)

    # ------------------------------------------------------------------ #
    # Normalise column names: rename hyphenated source keys to snake_case  #
    # Spark reads JSON keys as-is, so 'journal-ref' becomes a column named #
    # `journal-ref` which requires backtick quoting everywhere. Rename now. #
    # ------------------------------------------------------------------ #
    df = (
        df
        .withColumnRenamed("journal-ref", "journal_ref")
        .withColumnRenamed("report-no", "report_no")
    )

    # ------------------------------------------------------------------ #
    # Drop records missing required fields                                  #
    # id, title, abstract, categories are the minimum needed for enrichment #
    # ------------------------------------------------------------------ #
    before = df.count()
    df = df.filter(
        F.col("id").isNotNull()
        & F.col("title").isNotNull()
        & F.col("abstract").isNotNull()
        & F.col("categories").isNotNull()
    )
    after = df.count()
    dropped = before - after
    if dropped > 0:
        log.warning(f"Dropped {dropped} records missing required fields")

    # ------------------------------------------------------------------ #
    # Derive partition column from first category code                      #
    # e.g. "cs.LG cs.CL" → "cs.LG"                                        #
    # ------------------------------------------------------------------ #
    extract_primary = F.udf(
        lambda cats: cats.strip().split()[0] if cats else "unknown",
        StringType(),
    )
    df = df.withColumn("primary_category", extract_primary(F.col("categories")))

    # ------------------------------------------------------------------ #
    # Add ingest metadata                                                   #
    # ------------------------------------------------------------------ #
    df = df.withColumn("ingested_at", F.current_timestamp())

    # ------------------------------------------------------------------ #
    # Write partitioned raw Delta table                                     #
    # ------------------------------------------------------------------ #
    log.info(f"Writing raw Delta table → {output_path}")
    (
        df.write
        .format("delta")
        .mode("overwrite")
        .partitionBy("primary_category")
        .save(output_path)
    )

    elapsed = time.time() - t0
    final_count = spark.read.format("delta").load(output_path).count()
    log.info(f"Ingest complete | records={final_count} elapsed={elapsed:.1f}s")
    spark.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="CatalogIQ ArXiv ingest job")
    parser.add_argument("--input", required=True, help="Path to arxiv-metadata-oai-snapshot.json")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="Output path for raw Delta table")
    parser.add_argument("--sample", type=int, default=None, help="Read only first N records (dev mode)")
    args = parser.parse_args()

    os.makedirs(args.output, exist_ok=True)
    run(args.input, args.output, args.sample)


if __name__ == "__main__":
    main()
