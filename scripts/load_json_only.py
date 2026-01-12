#!/usr/bin/env python3
"""
Extract JSON objects from corrupted CSV and load into PostgreSQL.
Ignores tabular structure, focuses only on JSON parsing.
"""

import csv
import json
import psycopg2
from psycopg2 import sql
import logging
from datetime import datetime
from tqdm import tqdm

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

csv.field_size_limit(10 * 1024 * 1024)

DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}

def create_json_table(conn):
    """Create a clean table for JSON-based data."""
    logger.info("Creating qbo.transactions_json table...")

    with conn.cursor() as cur:
        # Drop if exists
        cur.execute("DROP TABLE IF EXISTS qbo.transactions_json CASCADE")

        # Create new table
        cur.execute("""
            CREATE TABLE qbo.transactions_json (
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

        # Create indexes
        cur.execute("CREATE INDEX idx_description ON qbo.transactions_json(description)")
        cur.execute("CREATE INDEX idx_category ON qbo.transactions_json(category_name)")
        cur.execute("CREATE INDEX idx_amount ON qbo.transactions_json(amount)")
        cur.execute("CREATE INDEX idx_detail_type ON qbo.transactions_json(detail_type)")
        cur.execute("CREATE INDEX idx_line_json ON qbo.transactions_json USING GIN(line_json)")

    conn.commit()
    logger.info("✓ Table created successfully")

def extract_json_from_row(row):
    """Try to find and extract JSON from any column in the row."""
    # Strategy 1: Check column 10 (if row is well-formed)
    if len(row) > 10 and row[10] and row[10].strip().startswith('{'):
        return row[10]

    # Strategy 2: Search all columns for JSON
    for col in row:
        if col and len(col) > 50 and col.strip().startswith('{') and "'Id':" in col:
            return col

    return None

def parse_json_record(json_text):
    """Parse JSON and extract all relevant fields."""
    try:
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

        # Store full JSON
        result['line_json'] = json.dumps(data)

        return result

    except Exception as e:
        logger.debug(f"Failed to parse JSON: {e}")
        return None

def load_from_csv(csv_path):
    """Load JSON objects from CSV into PostgreSQL."""
    logger.info(f"Loading JSON objects from {csv_path}...")

    conn = psycopg2.connect(**DB_CONFIG)

    # Create table
    create_json_table(conn)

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

    stats = {
        'total_rows': 0,
        'json_found': 0,
        'json_parsed': 0,
        'loaded': 0,
        'failed': 0
    }

    batch = []
    batch_size = 5000

    with open(csv_path, 'r') as f:
        reader = csv.reader(f)
        next(reader)  # Skip header

        # Count total rows for progress bar
        logger.info("Counting rows...")
        total_rows = sum(1 for _ in open(csv_path)) - 1
        logger.info(f"Found {total_rows:,} rows")

        # Reset file
        f.seek(0)
        next(reader)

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

                        # Insert batch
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

            # Insert remaining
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

    logger.info("\n" + "="*80)
    logger.info("LOAD COMPLETE")
    logger.info("="*80)
    logger.info(f"Total CSV rows: {stats['total_rows']:,}")
    logger.info(f"JSON objects found: {stats['json_found']:,} ({stats['json_found']/stats['total_rows']*100:.1f}%)")
    logger.info(f"JSON objects parsed: {stats['json_parsed']:,}")
    logger.info(f"Records loaded: {stats['loaded']:,}")
    logger.info(f"Failed: {stats['failed']:,}")

if __name__ == '__main__':
    import sys
    csv_path = sys.argv[1] if len(sys.argv) > 1 else 'merged.csv'
    load_from_csv(csv_path)
