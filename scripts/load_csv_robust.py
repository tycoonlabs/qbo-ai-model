#!/usr/bin/env python3
"""
EXTREMELY ROBUST CSV LOADER FOR POSTGRESQL
===========================================
Handles severe data quality issues including:
- Rows with 1 to 10,000+ columns
- Malformed/corrupted data
- Missing columns
- Parse errors
- Duplicates

Goal: Load as close to 7.3M rows as possible, accepting incomplete data
rather than rejecting rows entirely.
"""

import sys
import csv
import logging
import argparse
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_batch
from tqdm import tqdm

# Increase CSV field size limit to handle extremely large fields (10MB)
csv.field_size_limit(10 * 1024 * 1024)

# Expected CSV columns (28 columns)
EXPECTED_COLUMNS = [
    'AccountRef_name', 'AccountRef_value', 'CurrencyRef_name', 'CurrencyRef_value',
    'DepositToAccountRef_name', 'DepositToAccountRef_value', 'EntityRef_name',
    'EntityRef_type', 'EntityRef_value', 'Id', 'Line', 'Line_1_Account_ID',
    'Line_1_Amount', 'Line_1_Category', 'Line_1_Description', 'Line_1_Detail_Type',
    'MetaData_CreateTime', 'MetaData_LastUpdatedTime', 'PaymentType', 'PrintStatus',
    'PrivateNote', 'PurchaseEx_any', 'SyncToken', 'TotalAmt', 'TransactionType',
    'TxnDate', 'domain', 'sparse'
]

NUM_EXPECTED_COLS = len(EXPECTED_COLUMNS)

# Database connection parameters
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}


class ErrorTracker:
    """Track and report various types of errors during loading."""

    def __init__(self, max_examples=10):
        self.max_examples = max_examples
        self.oversized_rows = 0
        self.undersized_rows = 0
        self.parse_errors = 0
        self.skipped_rows = 0
        self.oversized_examples = []
        self.undersized_examples = []
        self.parse_error_examples = []
        self.skipped_examples = []

    def add_oversized(self, row_num, num_cols, sample_data):
        """Record oversized row (>28 columns)."""
        self.oversized_rows += 1
        if len(self.oversized_examples) < self.max_examples:
            self.oversized_examples.append({
                'row': row_num,
                'cols': num_cols,
                'sample': sample_data[:100]  # First 100 chars
            })

    def add_undersized(self, row_num, num_cols, sample_data):
        """Record undersized row (<28 columns)."""
        self.undersized_rows += 1
        if len(self.undersized_examples) < self.max_examples:
            self.undersized_examples.append({
                'row': row_num,
                'cols': num_cols,
                'sample': sample_data[:100]
            })

    def add_parse_error(self, row_num, error_msg, sample_data):
        """Record parse error."""
        self.parse_errors += 1
        if len(self.parse_error_examples) < self.max_examples:
            self.parse_error_examples.append({
                'row': row_num,
                'error': str(error_msg),
                'sample': sample_data[:100]
            })

    def add_skipped(self, row_num, reason, sample_data):
        """Record skipped row."""
        self.skipped_rows += 1
        if len(self.skipped_examples) < self.max_examples:
            self.skipped_examples.append({
                'row': row_num,
                'reason': reason,
                'sample': sample_data[:100]
            })

    def write_error_log(self, filepath):
        """Write detailed error log to file."""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write("ROBUST CSV LOADER - ERROR REPORT\n")
            f.write("=" * 80 + "\n")
            f.write(f"Generated: {datetime.now().isoformat()}\n\n")

            # Oversized rows
            f.write(f"\nOVERSIZED ROWS (>28 columns): {self.oversized_rows:,}\n")
            f.write("-" * 80 + "\n")
            for ex in self.oversized_examples:
                f.write(f"Row {ex['row']:,}: {ex['cols']} columns\n")
                f.write(f"  Sample: {ex['sample']}\n\n")

            # Undersized rows
            f.write(f"\nUNDERSIZED ROWS (<28 columns): {self.undersized_rows:,}\n")
            f.write("-" * 80 + "\n")
            for ex in self.undersized_examples:
                f.write(f"Row {ex['row']:,}: {ex['cols']} columns\n")
                f.write(f"  Sample: {ex['sample']}\n\n")

            # Parse errors
            f.write(f"\nPARSE ERRORS: {self.parse_errors:,}\n")
            f.write("-" * 80 + "\n")
            for ex in self.parse_error_examples:
                f.write(f"Row {ex['row']:,}: {ex['error']}\n")
                f.write(f"  Sample: {ex['sample']}\n\n")

            # Skipped rows
            f.write(f"\nSKIPPED ROWS: {self.skipped_rows:,}\n")
            f.write("-" * 80 + "\n")
            for ex in self.skipped_examples:
                f.write(f"Row {ex['row']:,}: {ex['reason']}\n")
                f.write(f"  Sample: {ex['sample']}\n\n")

    def get_total_errors(self):
        """Get total number of errors."""
        return self.oversized_rows + self.undersized_rows + self.parse_errors + self.skipped_rows


def setup_logging(log_file=None):
    """Configure logging to console and optionally to file."""
    logger = logging.getLogger('robust_loader')
    logger.setLevel(logging.INFO)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # File handler (optional)
    if log_file:
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)

    return logger


def connect_db(max_retries=5):
    """Connect to PostgreSQL database with retry logic."""
    import time

    for attempt in range(max_retries):
        try:
            conn = psycopg2.connect(**DB_CONFIG)
            return conn
        except psycopg2.OperationalError as e:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)  # Exponential backoff
            else:
                raise ConnectionError(f"Failed to connect after {max_retries} attempts: {e}")


def parse_timestamp(value):
    """Parse timestamp string to datetime object. Returns None on failure."""
    if not value or not isinstance(value, str) or value.strip() == '':
        return None

    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except:
        try:
            return datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
        except:
            return None


def parse_date(value):
    """Parse date string to date object. Returns None on failure."""
    if not value or not isinstance(value, str) or value.strip() == '':
        return None

    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except:
        return None


def parse_numeric(value):
    """Parse numeric string to float. Returns None on failure."""
    if not value or not isinstance(value, str) or value.strip() == '':
        return None

    try:
        # Remove common formatting characters
        clean = value.strip().replace(',', '').replace('$', '')
        return float(clean)
    except:
        return None


def clean_text(value):
    """Clean text value. Returns None for empty/null values."""
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    return value if value else None


def parse_row_robust(row_data, row_num, error_tracker, max_columns=1000):
    """
    Parse a CSV row into database-ready format with EXTREME robustness.

    This function ALWAYS returns a tuple (even if all values are NULL).
    The goal is to load something rather than nothing.

    Args:
        row_data: List of column values
        row_num: Row number (for logging)
        error_tracker: ErrorTracker instance
        max_columns: Skip rows with more than this many columns (too corrupted)

    Returns:
        Tuple of (parsed_values, skip_row)
        - parsed_values: Tuple of 29 values (28 cols + row_num)
        - skip_row: True if row should be skipped entirely
    """
    try:
        num_cols = len(row_data)

        # Skip extremely corrupted rows
        if num_cols > max_columns:
            error_tracker.add_skipped(
                row_num,
                f"Too many columns ({num_cols}), exceeds max ({max_columns})",
                str(row_data[:5])
            )
            return None, True

        # Handle non-standard rows (!=28 columns) using Line JSON detection
        if num_cols != NUM_EXPECTED_COLS:
            if num_cols > NUM_EXPECTED_COLS:
                error_tracker.add_oversized(row_num, num_cols, str(row_data[:5]))
            else:
                error_tracker.add_undersized(row_num, num_cols, str(row_data))

            # The CSV is severely malformed with inconsistent columns
            # Strategy: Find the Line JSON field dynamically and reconstruct around it
            #
            # Key insight: The Line field contains a JSON string with 'Id': and 'Amount':
            # Its position varies depending on row corruption
            #
            # Expected structure (28 cols):
            #   [0-9]: First 10 fields (account_ref_name through entity_ref_value)
            #   [10]: qbo_id (may contain JSON or be a simple ID)
            #   [11]: line (JSON string with 'Id':, 'Amount':, etc.)
            #   [12]: line_1_account_id
            #   [13]: line_1_amount
            #   [14]: line_1_category
            #   [15]: line_1_description
            #   [16]: line_1_detail_type
            #   [17-22]: metadata_create_time through purchase_ex_any
            #   [23]: total_amt (NUMERIC)
            #   [24-27]: TransactionType, TxnDate, domain, sparse
            #
            # Note: In 27-column rows, Line JSON is often at [10] instead of [11]

            # Remove trailing empty column if present
            if row_data and row_data[-1] == '':
                row_data = row_data[:-1]
                num_cols = len(row_data)

            # Find the Line JSON field by searching for key patterns
            line_json_idx = None
            for idx, val in enumerate(row_data):
                val_str = str(val) if val is not None else ''
                if "'Id':" in val_str and "'Amount':" in val_str:
                    line_json_idx = idx
                    break

            if line_json_idx is None:
                # Cannot find Line JSON - skip this row
                error_tracker.add_skipped(
                    row_num,
                    f"Cannot find Line JSON in {num_cols} columns",
                    str(row_data[:5])
                )
                return None, True

            # Extract last 5 columns (end fields)
            # Validate they match expected pattern: [..., date, 'QBO', 'False'/'True']
            last_5 = row_data[-5:]
            is_valid_last_5 = (
                len(last_5) == 5 and
                last_5[2] and len(str(last_5[2])) == 10 and str(last_5[2])[4] == '-' and  # Date format
                last_5[3] == 'QBO' and
                last_5[4] in ['False', 'True']
            )

            if not is_valid_last_5:
                error_tracker.add_skipped(
                    row_num,
                    f"Last 5 columns don't match expected pattern (domain != 'QBO')",
                    f"last_5={last_5}"
                )
                return None, True

            # Build the 28-column row using Line JSON and last 5 as anchors
            # Target structure:
            #   [0-10]:  First 11 fields (all fields before Line JSON, padded/truncated)
            #   [11]:    Line JSON
            #   [12-22]: 11 middle fields (between Line JSON and last 5)
            #   [23-27]: Last 5 fields (total_amt, txn_type, txn_date, domain, sparse)

            # Take ALL fields before Line JSON (this preserves whatever exists)
            # Then pad/truncate to exactly 11 fields
            first_11 = row_data[:line_json_idx]

            if len(first_11) < 11:
                # Pad with None if we have fewer than 11 fields
                first_11 = first_11 + [None] * (11 - len(first_11))
            elif len(first_11) > 11:
                # Truncate if we have more than 11 fields (keep last 11)
                first_11 = first_11[-11:]

            # Line field (JSON)
            line_field = row_data[line_json_idx]

            # Extract middle 11 fields (between Line JSON and last 5)
            # These come from [line_json_idx+1] up to [len-5]
            middle_11 = []
            for i in range(1, 12):
                idx = line_json_idx + i
                if idx < len(row_data) - 5:  # Don't take from last 5
                    middle_11.append(row_data[idx])
                else:
                    middle_11.append(None)

            # Reconstruct as 28 columns: first_11 + line + middle_11 + last_5
            row_data = first_11 + [line_field] + middle_11 + last_5

        # Parse each CSV column directly - simple 1:1 mapping
        # CSV has 28 columns (indices 0-27), we add row_number as 29th field
        parsed = []

        # Columns 0-11: Text fields
        for i in range(12):
            parsed.append(clean_text(row_data[i]) if i < len(row_data) else None)

        # Column 12: Line_1_Amount (numeric)
        parsed.append(parse_numeric(row_data[12]) if 12 < len(row_data) else None)

        # Columns 13-15: Text fields
        for i in range(13, 16):
            parsed.append(clean_text(row_data[i]) if i < len(row_data) else None)

        # Column 16: MetaData_CreateTime (timestamp)
        parsed.append(parse_timestamp(row_data[16]) if 16 < len(row_data) else None)

        # Column 17: MetaData_LastUpdatedTime (timestamp)
        parsed.append(parse_timestamp(row_data[17]) if 17 < len(row_data) else None)

        # Columns 18-22: Text fields
        for i in range(18, 23):
            parsed.append(clean_text(row_data[i]) if i < len(row_data) else None)

        # Column 23: TotalAmt (numeric)
        parsed.append(parse_numeric(row_data[23]) if 23 < len(row_data) else None)

        # Column 24: TransactionType (text)
        parsed.append(clean_text(row_data[24]) if 24 < len(row_data) else None)

        # Column 25: TxnDate (date)
        parsed.append(parse_date(row_data[25]) if 25 < len(row_data) else None)

        # Column 26: domain (text)
        parsed.append(clean_text(row_data[26]) if 26 < len(row_data) else None)

        # Column 27: sparse (text)
        parsed.append(clean_text(row_data[27]) if 27 < len(row_data) else None)

        # Add row_number as 29th field
        parsed.append(row_num)

        # Now parsed has exactly 29 items (28 CSV columns + row_number)

        # Check if row has ANY meaningful data in critical fields
        # Critical fields: qbo_id (8), line_1_description (13), line_1_category (13), total_amt (23)
        has_data = any([
            parsed[8],   # qbo_id
            parsed[13],  # line_1_description
            parsed[14],  # line_1_category
            parsed[12],  # line_1_amount
            parsed[23],  # total_amt
        ])

        if not has_data:
            error_tracker.add_skipped(
                row_num,
                "Row has no data in critical fields (qbo_id, description, category, amount)",
                str(row_data[:5])
            )
            return None, True  # SKIP completely empty rows

        return tuple(parsed), False

    except Exception as e:
        # Catastrophic parse error - SKIP these rows entirely
        error_tracker.add_parse_error(row_num, str(e), str(row_data[:5]))
        return None, True  # Changed to True - SKIP rows with catastrophic errors


def truncate_table(logger):
    """Truncate qbo.transactions_raw table before loading."""
    conn = connect_db()
    cursor = conn.cursor()

    try:
        logger.info("Truncating qbo.transactions_raw table...")
        cursor.execute("TRUNCATE TABLE qbo.transactions_raw")
        conn.commit()
        logger.info("Table truncated successfully")
    except Exception as e:
        logger.error(f"Failed to truncate table: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


def count_csv_rows(csv_path, logger):
    """Count total rows in CSV file for progress bar."""
    logger.info(f"Counting rows in {csv_path}...")
    try:
        with open(csv_path, 'r', encoding='utf-8', errors='replace') as f:
            # Quick count
            count = sum(1 for _ in f) - 1  # Subtract header
        logger.info(f"Found {count:,} data rows")
        return count
    except Exception as e:
        logger.warning(f"Could not count rows: {e}. Progress bar will be approximate.")
        return None


def load_csv_robust(csv_path, batch_size=5000, max_columns=1000,
                    error_log='errors.log', truncate=True, logger=None):
    """
    Load CSV file into PostgreSQL database with EXTREME robustness.

    Args:
        csv_path: Path to CSV file
        batch_size: Number of rows per batch insert
        max_columns: Skip rows with more than this many columns (default: 1000)
        error_log: Path to error log file
        truncate: Whether to truncate table before loading
        logger: Logger instance

    Returns:
        Dictionary with loading statistics
    """
    if logger is None:
        logger = setup_logging()

    logger.info("="*80)
    logger.info("ROBUST CSV LOADER - STARTING")
    logger.info("="*80)
    logger.info(f"CSV file: {csv_path}")
    logger.info(f"Batch size: {batch_size:,}")
    logger.info(f"Max columns: {max_columns:,}")
    logger.info(f"Error log: {error_log}")

    # Truncate table if requested
    if truncate:
        truncate_table(logger)

    # Initialize error tracker
    error_tracker = ErrorTracker()

    # Count total rows
    total_lines = count_csv_rows(csv_path, logger)

    # Connect to database
    conn = connect_db()
    cursor = conn.cursor()

    # Prepare INSERT statement
    insert_sql = sql.SQL("""
        INSERT INTO qbo.transactions_raw (
            account_ref_name, account_ref_value, currency_ref_name, currency_ref_value,
            deposit_to_account_ref_name, deposit_to_account_ref_value, entity_ref_name,
            entity_ref_type, entity_ref_value, qbo_id, line, line_1_account_id,
            line_1_amount, line_1_category, line_1_description, line_1_detail_type,
            metadata_create_time, metadata_last_updated_time, payment_type, print_status,
            private_note, purchase_ex_any, sync_token, total_amt, transaction_type,
            txn_date, domain, sparse, row_number
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
    """)

    # Statistics
    stats = {
        'total_rows': 0,
        'loaded_rows': 0,
        'duplicate_rows': 0,
        'skipped_rows': 0,
        'batch_errors': 0
    }

    batch = []
    rows_before_insert = 0

    try:
        logger.info("Starting CSV processing...")

        with open(csv_path, 'r', encoding='utf-8', errors='replace') as f:
            # Use csv.reader with error handling
            reader = csv.reader(f, delimiter=',', quotechar='"',
                              doublequote=True, skipinitialspace=False)

            # Skip header
            try:
                header = next(reader)
                logger.info(f"CSV header: {len(header)} columns")
            except Exception as e:
                logger.error(f"Failed to read header: {e}")
                raise

            # Progress bar
            pbar = tqdm(total=total_lines, desc="Loading",
                       unit="rows", unit_scale=True,
                       bar_format='{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]')

            row_num = 2  # Start at 2 (1 is header)

            for row in reader:
                stats['total_rows'] += 1
                pbar.update(1)

                # Update progress bar description with stats
                if stats['total_rows'] % 10000 == 0:
                    pbar.set_postfix({
                        'loaded': f"{stats['loaded_rows']:,}",
                        'errors': f"{error_tracker.get_total_errors():,}",
                        'skipped': f"{stats['skipped_rows']:,}"
                    })

                # Parse row with extreme robustness
                try:
                    parsed_row, skip = parse_row_robust(
                        row, row_num, error_tracker, max_columns
                    )

                    if skip:
                        stats['skipped_rows'] += 1
                        row_num += 1
                        continue

                    if parsed_row is not None:
                        batch.append(parsed_row)
                    else:
                        stats['skipped_rows'] += 1

                except Exception as e:
                    # Should never happen, but just in case
                    error_tracker.add_parse_error(row_num, str(e), str(row[:5]))
                    stats['skipped_rows'] += 1

                row_num += 1

                # Insert batch when full
                if len(batch) >= batch_size:
                    rows_before_insert = stats['loaded_rows']
                    try:
                        execute_batch(cursor, insert_sql, batch, page_size=batch_size)
                        conn.commit()

                        # Count how many were actually inserted (accounting for duplicates)
                        cursor.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
                        current_count = cursor.fetchone()[0]
                        inserted = current_count - rows_before_insert

                        stats['loaded_rows'] = current_count
                        stats['duplicate_rows'] += (len(batch) - inserted)

                        batch = []

                    except Exception as e:
                        logger.error(f"Batch insert error at row ~{row_num}: {e}")
                        conn.rollback()
                        stats['batch_errors'] += 1

                        # Try individual inserts for this batch
                        logger.info("Attempting individual inserts for failed batch...")
                        individual_success = 0
                        for single_row in batch:
                            try:
                                cursor.execute(insert_sql, single_row)
                                conn.commit()
                                individual_success += 1
                            except:
                                conn.rollback()

                        stats['loaded_rows'] += individual_success
                        stats['skipped_rows'] += (len(batch) - individual_success)
                        batch = []

            # Insert remaining rows
            if batch:
                rows_before_insert = stats['loaded_rows']
                try:
                    execute_batch(cursor, insert_sql, batch, page_size=len(batch))
                    conn.commit()

                    cursor.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
                    current_count = cursor.fetchone()[0]
                    inserted = current_count - rows_before_insert

                    stats['loaded_rows'] = current_count
                    stats['duplicate_rows'] += (len(batch) - inserted)

                except Exception as e:
                    logger.error(f"Final batch insert error: {e}")
                    conn.rollback()
                    stats['batch_errors'] += 1

                    # Try individual inserts
                    individual_success = 0
                    for single_row in batch:
                        try:
                            cursor.execute(insert_sql, single_row)
                            conn.commit()
                            individual_success += 1
                        except:
                            conn.rollback()

                    stats['loaded_rows'] += individual_success
                    stats['skipped_rows'] += (len(batch) - individual_success)

            pbar.close()

        # Store error tracker in stats
        stats['error_tracker'] = error_tracker
        stats['oversized_rows'] = error_tracker.oversized_rows
        stats['undersized_rows'] = error_tracker.undersized_rows
        stats['parse_errors'] = error_tracker.parse_errors

    except Exception as e:
        logger.error(f"Fatal error during CSV loading: {e}")
        raise
    finally:
        cursor.close()
        conn.close()

    # Write error log
    logger.info(f"\nWriting error log to {error_log}...")
    error_tracker.write_error_log(error_log)

    return stats


def print_final_report(stats, logger):
    """Print comprehensive final report."""
    logger.info("\n")
    logger.info("="*80)
    logger.info("ROBUST CSV LOADING COMPLETE")
    logger.info("="*80)

    total = stats['total_rows']
    loaded = stats['loaded_rows']
    duplicates = stats['duplicate_rows']
    oversized = stats['oversized_rows']
    undersized = stats['undersized_rows']
    parse_errors = stats['parse_errors']
    skipped = stats['skipped_rows']

    logger.info(f"Total rows in CSV:              {total:>12,}")
    logger.info(f"Successfully loaded:            {loaded:>12,} ({loaded/total*100:>5.1f}%)")
    logger.info(f"Duplicates skipped:             {duplicates:>12,} ({duplicates/total*100:>5.1f}%)")
    logger.info(f"Malformed (>28 cols):           {oversized:>12,} ({oversized/total*100:>5.1f}%)")
    logger.info(f"Malformed (<28 cols):           {undersized:>12,} ({undersized/total*100:>5.1f}%)")
    logger.info(f"Parse errors:                   {parse_errors:>12,} ({parse_errors/total*100:>5.1f}%)")
    logger.info(f"Skipped (too corrupted):        {skipped:>12,} ({skipped/total*100:>5.1f}%)")

    if stats.get('batch_errors', 0) > 0:
        logger.info(f"Batch errors (recovered):       {stats['batch_errors']:>12,}")

    logger.info("="*80)

    # Success rate
    success_rate = (loaded / total * 100) if total > 0 else 0
    if success_rate >= 90:
        logger.info(f"SUCCESS: {success_rate:.1f}% of rows loaded successfully!")
    elif success_rate >= 80:
        logger.info(f"PARTIAL SUCCESS: {success_rate:.1f}% of rows loaded.")
    else:
        logger.warning(f"LOW SUCCESS RATE: Only {success_rate:.1f}% of rows loaded.")

    logger.info("="*80)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Extremely Robust CSV Loader for PostgreSQL',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Load with default settings
  python scripts/load_csv_robust.py --csv merged.csv

  # Load with custom batch size and max columns
  python scripts/load_csv_robust.py --csv merged.csv --batch-size 10000 --max-columns 500

  # Load without truncating table (append mode)
  python scripts/load_csv_robust.py --csv merged.csv --no-truncate
        """
    )

    parser.add_argument('--csv', required=True, help='CSV file to load')
    parser.add_argument('--batch-size', type=int, default=5000,
                       help='Batch size for inserts (default: 5000)')
    parser.add_argument('--max-columns', type=int, default=1000,
                       help='Skip rows with more than this many columns (default: 1000)')
    parser.add_argument('--log-errors', default='errors.log',
                       help='Error log file (default: errors.log)')
    parser.add_argument('--no-truncate', action='store_true',
                       help='Do not truncate table before loading (append mode)')
    parser.add_argument('--verbose', action='store_true',
                       help='Enable verbose logging')

    args = parser.parse_args()

    # Setup logging
    logger = setup_logging()

    if args.verbose:
        logger.setLevel(logging.DEBUG)

    # Check if CSV exists
    csv_path = Path(args.csv)
    if not csv_path.exists():
        logger.error(f"CSV file not found: {csv_path}")
        sys.exit(1)

    # Load CSV
    try:
        stats = load_csv_robust(
            csv_path=csv_path,
            batch_size=args.batch_size,
            max_columns=args.max_columns,
            error_log=args.log_errors,
            truncate=not args.no_truncate,
            logger=logger
        )

        # Print final report
        print_final_report(stats, logger)

        logger.info(f"\nDetailed error log written to: {args.log_errors}")
        logger.info("\nCSV loading completed successfully!")

    except KeyboardInterrupt:
        logger.warning("\n\nLoading interrupted by user.")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\nCSV loading failed: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        sys.exit(1)


if __name__ == '__main__':
    main()
