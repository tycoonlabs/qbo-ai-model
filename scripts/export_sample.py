#!/usr/bin/env python3
"""
Export random sample from qbo.transactions_cleaned for analysis.

Usage:
    python scripts/export_sample.py [--size SIZE] [--output PATH]
"""

import psycopg2
import csv
import logging
import argparse
import sys
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Database configuration
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}


def export_random_sample(sample_size=10000, output_file=None):
    """
    Export random sample from transactions_cleaned table.

    Parameters:
    -----------
    sample_size : int
        Number of records to sample (default: 10000)
    output_file : str
        Output CSV file path (default: qbo_{size}_sample.csv)

    Returns:
    --------
    dict : Statistics about the export
    """
    if output_file is None:
        output_file = f'qbo_{sample_size}_sample.csv'

    logger.info(f"Extracting {sample_size:,} random records...")
    logger.info(f"Output file: {output_file}")

    # Connect to database
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    # Check total available records
    cur.execute("SELECT COUNT(*) FROM qbo.transactions_cleaned")
    total_available = cur.fetchone()[0]

    if sample_size > total_available:
        logger.warning(f"Sample size ({sample_size:,}) exceeds available records ({total_available:,})")
        logger.warning(f"Reducing sample size to {total_available:,}")
        sample_size = total_available

    # Extract random sample
    logger.info("Querying database...")
    cur.execute(f"""
        SELECT
            id,
            csv_row_number,
            line_id,
            description,
            category_name,
            amount,
            detail_type,
            account_id,
            billable_status,
            tax_code,
            customer_name,
            customer_id,
            class_name,
            class_id,
            entity_name,
            entity_type,
            entity_id,
            payment_method,
            line_num
        FROM qbo.transactions_cleaned
        ORDER BY RANDOM()
        LIMIT {sample_size}
    """)

    # Fetch all results
    logger.info("Fetching records...")
    rows = cur.fetchall()

    # Write to CSV
    logger.info(f"Writing to {output_file}...")
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)

        # Write header
        writer.writerow([
            'id', 'csv_row_number', 'line_id', 'description', 'category_name',
            'amount', 'detail_type', 'account_id', 'billable_status', 'tax_code',
            'customer_name', 'customer_id', 'class_name', 'class_id',
            'entity_name', 'entity_type', 'entity_id', 'payment_method', 'line_num'
        ])

        # Write data
        for row in rows:
            writer.writerow(row)

    # Get sample statistics
    logger.info("Calculating statistics...")

    # Import pandas for quick analysis
    try:
        import pandas as pd
        df = pd.read_csv(output_file)

        stats = {
            'total_records': len(df),
            'unique_categories': df['category_name'].nunique(),
            'unique_descriptions': df['description'].nunique(),
            'min_amount': df['amount'].min() if 'amount' in df else None,
            'max_amount': df['amount'].max() if 'amount' in df else None,
            'avg_amount': df['amount'].mean() if 'amount' in df else None,
            'output_file': output_file,
            'file_size_mb': len(open(output_file).read()) / 1024 / 1024
        }

        # Get top categories
        stats['top_categories'] = df['category_name'].value_counts().head(10).to_dict()

    except ImportError:
        logger.warning("Pandas not available, skipping detailed statistics")
        stats = {
            'total_records': len(rows),
            'output_file': output_file
        }

    # Close connection
    cur.close()
    conn.close()

    return stats


def print_summary(stats):
    """Print export summary."""
    logger.info("\n" + "="*80)
    logger.info("SAMPLE EXPORT COMPLETE")
    logger.info("="*80)
    logger.info(f"Total records:          {stats['total_records']:,}")

    if 'unique_categories' in stats:
        logger.info(f"Unique categories:      {stats['unique_categories']:,}")
        logger.info(f"Unique descriptions:    {stats['unique_descriptions']:,}")

        if stats['min_amount'] is not None:
            logger.info(f"")
            logger.info(f"Amount range:           ${stats['min_amount']:,.2f} to ${stats['max_amount']:,.2f}")
            logger.info(f"Average amount:         ${stats['avg_amount']:,.2f}")

        if 'top_categories' in stats:
            logger.info(f"")
            logger.info(f"Top 10 categories in sample:")
            for cat, count in stats['top_categories'].items():
                logger.info(f"  {cat[:50]:<50} {count:>5,} records")

    logger.info(f"")
    logger.info(f"Output file:            {stats['output_file']}")
    if 'file_size_mb' in stats:
        logger.info(f"File size:              {stats['file_size_mb']:.2f} MB")
    logger.info("="*80)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Export random sample from cleaned transaction data'
    )
    parser.add_argument(
        '--size',
        type=int,
        default=10000,
        help='Number of records to sample (default: 10000)'
    )
    parser.add_argument(
        '--output',
        help='Output CSV file path (default: qbo_{size}_sample.csv)'
    )

    args = parser.parse_args()

    try:
        stats = export_random_sample(
            sample_size=args.size,
            output_file=args.output
        )

        print_summary(stats)

        sys.exit(0)

    except Exception as e:
        logger.error(f"Export failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
