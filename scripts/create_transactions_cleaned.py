#!/usr/bin/env python3
"""
Create transactions_cleaned table by filtering out non-valuable records from transactions_raw.

Filters out:
1. Generic descriptions (Check, Deposit, Transfer, Withdrawal, Wire)
2. Invalid categories (Ask Client, Uncategorized, NULL/empty, numeric-only)

Preserves transactions_raw as the source of truth.
"""

import psycopg2
from psycopg2 import sql
import logging
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}


def create_cleaned_table(conn):
    """Create the transactions_cleaned table with same schema as raw."""
    logger.info("Creating transactions_cleaned table...")

    with conn.cursor() as cur:
        # Drop if exists
        cur.execute("DROP TABLE IF EXISTS qbo.transactions_cleaned CASCADE")

        # Create new table with same structure as raw
        cur.execute("""
            CREATE TABLE qbo.transactions_cleaned (
                LIKE qbo.transactions_raw INCLUDING ALL
            )
        """)

        # Add index on category for faster queries
        cur.execute("""
            CREATE INDEX idx_transactions_cleaned_category
            ON qbo.transactions_cleaned(line_1_category)
        """)

        # Add index on description for faster queries
        cur.execute("""
            CREATE INDEX idx_transactions_cleaned_description
            ON qbo.transactions_cleaned(line_1_description)
        """)

        conn.commit()
        logger.info("✓ Table created successfully")


def populate_cleaned_table(conn):
    """Populate transactions_cleaned with filtered data."""
    logger.info("Populating transactions_cleaned table...")

    with conn.cursor() as cur:
        # Count total raw records
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
        total_raw = cur.fetchone()[0]
        logger.info(f"Total records in transactions_raw: {total_raw:,}")

        # Insert filtered records
        logger.info("Inserting filtered records (this may take a few minutes)...")
        cur.execute("""
            INSERT INTO qbo.transactions_cleaned
            SELECT *
            FROM qbo.transactions_raw
            WHERE
                -- Filter OUT non-valuable descriptions
                NOT (
                    line_1_description ILIKE 'Check %'
                    OR line_1_description ILIKE '%Check #%'
                    OR line_1_description = 'Deposit'
                    OR line_1_description ILIKE 'Mobile deposit%'
                    OR line_1_description ILIKE 'ATM Deposit%'
                    OR line_1_description ILIKE '%Withdrawal%'
                    OR line_1_description ILIKE '%ATM Withdrawal%'
                    OR line_1_description ILIKE '%Transfer%'
                    OR line_1_description ILIKE '%Trnsfr%'
                    OR line_1_description ILIKE '%Online Transfer%'
                    OR line_1_description ILIKE '%Wire Out%'
                    OR line_1_description ILIKE '%Incoming Wire%'
                    OR line_1_description ILIKE '%Wire In%'
                )
                -- Filter OUT non-valuable categories
                AND NOT (
                    line_1_category = 'Ask Client'
                    OR line_1_category = 'ASK CLIENT'
                    OR line_1_category ILIKE '%Uncategorized%'
                    OR line_1_category IS NULL
                    OR TRIM(line_1_category) = ''
                    OR line_1_category ~ '^[0-9.]+$'  -- Numeric-only categories
                )
        """)

        # Count inserted records
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_cleaned")
        total_cleaned = cur.fetchone()[0]

        conn.commit()

        # Report results
        filtered_out = total_raw - total_cleaned
        logger.info(f"")
        logger.info(f"=" * 80)
        logger.info(f"FILTERING COMPLETE")
        logger.info(f"=" * 80)
        logger.info(f"Total raw records:          {total_raw:>10,}")
        logger.info(f"Records in cleaned table:   {total_cleaned:>10,} ({total_cleaned*100.0/total_raw:>5.1f}%)")
        logger.info(f"Records filtered out:       {filtered_out:>10,} ({filtered_out*100.0/total_raw:>5.1f}%)")
        logger.info(f"=" * 80)


def verify_cleaned_data(conn):
    """Verify the cleaned data quality."""
    logger.info("")
    logger.info("Verifying cleaned data quality...")

    with conn.cursor() as cur:
        # Check for numeric categories (should be 0)
        cur.execute("""
            SELECT COUNT(*) FROM qbo.transactions_cleaned
            WHERE line_1_category ~ '^[0-9.]+$'
        """)
        numeric_cats = cur.fetchone()[0]

        # Check for NULL/empty categories (should be 0)
        cur.execute("""
            SELECT COUNT(*) FROM qbo.transactions_cleaned
            WHERE line_1_category IS NULL OR TRIM(line_1_category) = ''
        """)
        null_cats = cur.fetchone()[0]

        # Sample some categories to show variety
        cur.execute("""
            SELECT line_1_category, COUNT(*) as cnt
            FROM qbo.transactions_cleaned
            GROUP BY line_1_category
            ORDER BY cnt DESC
            LIMIT 10
        """)

        logger.info("")
        logger.info("=" * 80)
        logger.info("DATA QUALITY CHECK")
        logger.info("=" * 80)
        logger.info(f"Numeric-only categories:    {numeric_cats:>10,} (should be 0)")
        logger.info(f"NULL/empty categories:      {null_cats:>10,} (should be 0)")
        logger.info("")
        logger.info("Top 10 categories in cleaned data:")
        for category, count in cur.fetchall():
            logger.info(f"  {category:40} {count:>10,} rows")
        logger.info("=" * 80)


def main():
    """Main execution function."""
    logger.info("")
    logger.info("=" * 80)
    logger.info("CREATING TRANSACTIONS_CLEANED TABLE")
    logger.info("=" * 80)
    logger.info("")

    try:
        # Connect to database
        conn = psycopg2.connect(**DB_CONFIG)
        logger.info("✓ Connected to database")

        # Create table
        create_cleaned_table(conn)

        # Populate with filtered data
        populate_cleaned_table(conn)

        # Verify results
        verify_cleaned_data(conn)

        conn.close()
        logger.info("")
        logger.info("✓ Process completed successfully")
        logger.info("")

    except Exception as e:
        logger.error(f"Error: {e}")
        raise


if __name__ == "__main__":
    main()
