#!/usr/bin/env python3
"""
Load QuickBooks transaction data from CSV into PostgreSQL transactions_json table.
Extracts JSON objects from CSV, parses them, and loads into normalized schema.

Usage:
    python scripts/load_transactions_json.py [--csv PATH] [--batch-size SIZE] [--drop-existing]
"""

import csv
import json
import psycopg2
from psycopg2 import sql
import logging
import argparse
from datetime import datetime
from tqdm import tqdm
import sys

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Increase CSV field size limit for large JSON fields
csv.field_size_limit(10 * 1024 * 1024)

# Database configuration
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}


def create_json_table(conn, drop_existing=False):
    """
    Create qbo.transactions_json table with optimized schema.

    Parameters:
    -----------
    conn : psycopg2.connection
        Database connection
    drop_existing : bool
        Whether to drop existing table before creating
    """
    logger.info("Creating qbo.transactions_json table...")

    with conn.cursor() as cur:
        # Create schema if not exists
        cur.execute("CREATE SCHEMA IF NOT EXISTS qbo")

        # Drop if requested
        if drop_existing:
            logger.warning("Dropping existing qbo.transactions_json table...")
            cur.execute("DROP TABLE IF EXISTS qbo.transactions_json CASCADE")

        # Create table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS qbo.transactions_json (
                id SERIAL PRIMARY KEY,
                csv_row_number INTEGER,

                -- Core transaction fields from JSON
                line_id TEXT,
                description TEXT,
                amount NUMERIC(15,2),
                detail_type TEXT,

                -- Category/Account (most important for ML)
                category_name TEXT,
                account_id TEXT,

                -- Additional context
                billable_status TEXT,
                tax_code TEXT,
                customer_name TEXT,
                customer_id TEXT,
                class_name TEXT,
                class_id TEXT,

                -- Deposit-specific fields
                entity_name TEXT,
                entity_type TEXT,
                entity_id TEXT,
                payment_method TEXT,
                line_num INTEGER,

                -- Full JSON for reference
                line_json JSONB,

                -- Metadata
                loaded_at TIMESTAMP DEFAULT NOW()
            )
        """)

        # Create indexes for performance
        logger.info("Creating indexes...")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_description ON qbo.transactions_json(description)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_category ON qbo.transactions_json(category_name)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_amount ON qbo.transactions_json(amount)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_detail_type ON qbo.transactions_json(detail_type)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_line_json ON qbo.transactions_json USING GIN(line_json)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_tj_csv_row ON qbo.transactions_json(csv_row_number)")

    conn.commit()
    logger.info("✓ Table and indexes created successfully")


def extract_json_from_row(row):
    """
    Try to find and extract JSON from any column in the row.

    Strategy:
    1. Check column 10 (if row is well-formed)
    2. Search all columns for JSON-like content

    Returns:
    --------
    str or None : JSON text if found, None otherwise
    """
    # Strategy 1: Check column 10 (Line column in standard CSV)
    if len(row) > 10 and row[10] and row[10].strip().startswith('{'):
        return row[10]

    # Strategy 2: Search all columns for JSON
    for col in row:
        if col and len(col) > 50 and col.strip().startswith('{') and "'Id':" in col:
            return col

    return None


def parse_json_record(json_text):
    """
    Parse JSON and extract all relevant fields.

    Parameters:
    -----------
    json_text : str
        JSON string from CSV

    Returns:
    --------
    dict or None : Extracted fields, or None if parsing fails
    """
    try:
        # Replace single quotes with double quotes for valid JSON
        data = json.loads(json_text.replace("'", '"'))

        result = {
            'line_id': data.get('Id'),
            'description': data.get('Description'),
            'amount': data.get('Amount'),
            'detail_type': data.get('DetailType'),
            'line_num': data.get('LineNum'),
        }

        # Extract AccountBasedExpenseLineDetail fields
        if 'AccountBasedExpenseLineDetail' in data:
            detail = data['AccountBasedExpenseLineDetail']

            if 'AccountRef' in detail:
                result['account_id'] = detail['AccountRef'].get('value')
                result['category_name'] = detail['AccountRef'].get('name')

            result['billable_status'] = detail.get('BillableStatus')

            if 'TaxCodeRef' in detail:
                result['tax_code'] = detail['TaxCodeRef'].get('value')

            if 'CustomerRef' in detail:
                result['customer_id'] = detail['CustomerRef'].get('value')
                result['customer_name'] = detail['CustomerRef'].get('name')

            if 'ClassRef' in detail:
                result['class_id'] = detail['ClassRef'].get('value')
                result['class_name'] = detail['ClassRef'].get('name')

        # Extract DepositLineDetail fields
        elif 'DepositLineDetail' in data:
            detail = data['DepositLineDetail']

            if 'AccountRef' in detail:
                result['account_id'] = detail['AccountRef'].get('value')
                result['category_name'] = detail['AccountRef'].get('name')

            if 'Entity' in detail:
                result['entity_id'] = detail['Entity'].get('value')
                result['entity_name'] = detail['Entity'].get('name')
                result['entity_type'] = detail['Entity'].get('type')

            if 'PaymentMethodRef' in detail:
                result['payment_method'] = detail['PaymentMethodRef'].get('value')

        # Store full JSON as JSONB
        result['line_json'] = json.dumps(data)

        return result

    except Exception as e:
        logger.debug(f"Failed to parse JSON: {e}")
        return None


def load_from_csv(csv_path, batch_size=5000, drop_existing=False):
    """
    Load JSON objects from CSV into PostgreSQL.

    Parameters:
    -----------
    csv_path : str
        Path to CSV file
    batch_size : int
        Number of records to insert per batch
    drop_existing : bool
        Whether to drop existing table before loading

    Returns:
    --------
    dict : Statistics about the load
    """
    logger.info(f"Loading JSON objects from {csv_path}...")
    logger.info(f"Batch size: {batch_size:,}")

    # Connect to database
    conn = psycopg2.connect(**DB_CONFIG)

    # Create table
    create_json_table(conn, drop_existing=drop_existing)

    # Prepare INSERT statement
    insert_sql = sql.SQL("""
        INSERT INTO qbo.transactions_json (
            csv_row_number, line_id, description, amount, detail_type,
            category_name, account_id, billable_status, tax_code,
            customer_name, customer_id, class_name, class_id,
            entity_name, entity_type, entity_id, payment_method,
            line_num, line_json
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
    """)

    # Statistics tracking
    stats = {
        'total_rows': 0,
        'json_found': 0,
        'json_parsed': 0,
        'loaded': 0,
        'failed': 0,
        'start_time': datetime.now()
    }

    batch = []

    # Count total rows for progress bar
    logger.info("Counting rows...")
    with open(csv_path, 'r') as f:
        total_rows = sum(1 for _ in f) - 1  # Subtract header
    logger.info(f"Found {total_rows:,} rows to process")

    # Process CSV
    with open(csv_path, 'r') as f:
        reader = csv.reader(f)
        next(reader)  # Skip header

        with conn.cursor() as cur:
            for row_num, row in enumerate(tqdm(reader, total=total_rows, desc="Processing"), start=2):
                stats['total_rows'] += 1

                # Find JSON in row
                json_text = extract_json_from_row(row)

                if json_text:
                    stats['json_found'] += 1

                    # Parse JSON
                    parsed = parse_json_record(json_text)

                    if parsed:
                        stats['json_parsed'] += 1

                        # Prepare for INSERT
                        batch.append((
                            row_num,
                            parsed.get('line_id'),
                            parsed.get('description'),
                            parsed.get('amount'),
                            parsed.get('detail_type'),
                            parsed.get('category_name'),
                            parsed.get('account_id'),
                            parsed.get('billable_status'),
                            parsed.get('tax_code'),
                            parsed.get('customer_name'),
                            parsed.get('customer_id'),
                            parsed.get('class_name'),
                            parsed.get('class_id'),
                            parsed.get('entity_name'),
                            parsed.get('entity_type'),
                            parsed.get('entity_id'),
                            parsed.get('payment_method'),
                            parsed.get('line_num'),
                            parsed.get('line_json')
                        ))

                        # Insert batch when full
                        if len(batch) >= batch_size:
                            try:
                                cur.executemany(insert_sql, batch)
                                conn.commit()
                                stats['loaded'] += len(batch)
                                batch = []
                            except Exception as e:
                                logger.error(f"Batch insert failed: {e}")
                                conn.rollback()
                                stats['failed'] += len(batch)
                                batch = []

            # Insert remaining records
            if batch:
                try:
                    cur.executemany(insert_sql, batch)
                    conn.commit()
                    stats['loaded'] += len(batch)
                except Exception as e:
                    logger.error(f"Final batch insert failed: {e}")
                    conn.rollback()
                    stats['failed'] += len(batch)

    conn.close()

    stats['end_time'] = datetime.now()
    stats['duration'] = (stats['end_time'] - stats['start_time']).total_seconds()

    # Print summary
    print_summary(stats)

    return stats


def print_summary(stats):
    """Print load summary statistics."""
    logger.info("\n" + "="*80)
    logger.info("LOAD COMPLETE")
    logger.info("="*80)
    logger.info(f"Total CSV rows:      {stats['total_rows']:,}")
    logger.info(f"JSON objects found:  {stats['json_found']:,} ({stats['json_found']/stats['total_rows']*100:.1f}%)")
    logger.info(f"JSON objects parsed: {stats['json_parsed']:,}")
    logger.info(f"Records loaded:      {stats['loaded']:,}")
    logger.info(f"Failed:              {stats['failed']:,}")
    logger.info(f"Duration:            {stats['duration']:.1f} seconds")
    logger.info(f"Load rate:           {stats['loaded']/stats['duration']:.0f} records/second")
    logger.info("="*80)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Load QuickBooks transactions from CSV to PostgreSQL'
    )
    parser.add_argument(
        '--csv',
        default='merged.csv',
        help='Path to CSV file (default: merged.csv)'
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=5000,
        help='Number of records per batch (default: 5000)'
    )
    parser.add_argument(
        '--drop-existing',
        action='store_true',
        help='Drop existing table before loading'
    )

    args = parser.parse_args()

    try:
        stats = load_from_csv(
            csv_path=args.csv,
            batch_size=args.batch_size,
            drop_existing=args.drop_existing
        )

        # Exit with success if loaded > 0
        sys.exit(0 if stats['loaded'] > 0 else 1)

    except Exception as e:
        logger.error(f"Load failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
