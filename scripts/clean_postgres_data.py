#!/usr/bin/env python3
"""
PostgreSQL Data Cleaning Pipeline for QBO Transaction Data
===========================================================
Reads raw data from PostgreSQL, applies Python-based cleaning operations,
and writes cleaned data back to PostgreSQL.

Features:
- Batch processing with configurable batch sizes
- Progress tracking with tqdm
- JSON parsing for category extraction
- Comprehensive exclusion rules
- Duplicate removal
- Data quality reporting
- Robust error handling
- Resumable processing

Author: QBO AI Team
Date: 2025
"""

import argparse
import ast
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import psycopg2
from psycopg2.extras import execute_batch
from tqdm import tqdm

# Configure logging
def setup_logging(log_level: str = "INFO") -> None:
    """Setup logging configuration."""
    log_dir = Path('logs')
    log_dir.mkdir(exist_ok=True)

    logging.basicConfig(
        level=getattr(logging, log_level),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_dir / 'postgres_cleaning.log'),
            logging.StreamHandler()
        ]
    )


logger = logging.getLogger(__name__)


class PostgresDataCleaner:
    """PostgreSQL-based data cleaning pipeline for QBO transactions."""

    def __init__(
        self,
        host: str = 'localhost',
        port: int = 5432,
        database: str = 'qbo_transactions',
        user: str = 'qbo_user',
        password: str = 'qbo_password_dev',
        read_batch_size: int = 10000,
        write_batch_size: int = 5000,
        resume: bool = False
    ):
        """
        Initialize PostgreSQL data cleaner.

        Args:
            host: PostgreSQL host
            port: PostgreSQL port
            database: Database name
            user: Database user
            password: Database password
            read_batch_size: Rows to fetch at a time
            write_batch_size: Rows to insert at a time
            resume: If True, don't truncate cleaned table
        """
        self.host = host
        self.port = port
        self.database = database
        self.user = user
        self.password = password
        self.read_batch_size = read_batch_size
        self.write_batch_size = write_batch_size
        self.resume = resume

        self.conn = None

        # Statistics
        self.stats = {
            'total_records': 0,
            'records_excluded': 0,
            'records_cleaned': 0,
            'duplicates_removed': 0,
            'exclusions_by_reason': {},
            'numeric_categories_fixed': 0,
            'numeric_categories_remaining': 0,
            'json_parse_errors': 0,
            'processing_time': 0,
            'unique_categories': set()
        }

        # Exclusion patterns (from config)
        self.exclusion_rules = {
            'deposits': {
                'field': 'transaction_type',
                'pattern': r'^Deposit$',
                'reason': 'Deposit transaction'
            },
            'withdrawals': {
                'field': 'line_1_description',
                'pattern': r'\bwithdrawal\b',
                'reason': 'Withdrawal'
            },
            'atm': {
                'field': 'line_1_description',
                'pattern': r'atm withdrawal|atm deposit',
                'reason': 'ATM transaction'
            },
            'transfers': {
                'field': 'line_1_description',
                'pattern': r'\btransfer\b|\btrnsfr\b|online transfers',
                'reason': 'Transfer'
            },
            'wires': {
                'field': 'line_1_description',
                'pattern': r'incoming wire|wire out',
                'reason': 'Wire transaction'
            },
            'ask_client': {
                'field': 'line_1_category',
                'pattern': r'ask client',
                'reason': 'Ask Client category'
            }
        }

    def connect(self) -> None:
        """Establish database connection."""
        try:
            logger.info(f"Connecting to PostgreSQL at {self.host}:{self.port}/{self.database}")
            self.conn = psycopg2.connect(
                host=self.host,
                port=self.port,
                database=self.database,
                user=self.user,
                password=self.password
            )
            logger.info("Database connection established")
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise

    def disconnect(self) -> None:
        """Close database connection."""
        if self.conn:
            self.conn.close()
            logger.info("Database connection closed")

    def get_total_rows(self) -> int:
        """Get total number of rows in raw table."""
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
            total = cur.fetchone()[0]
        return total

    def extract_category_from_json(self, line_account_id: Optional[str]) -> Optional[str]:
        """
        Extract category name from Line JSON.

        Args:
            line_account_id: JSON string containing account details

        Returns:
            Extracted category name or None
        """
        if not line_account_id or pd.isna(line_account_id):
            return None

        try:
            # Handle both JSON and string representations
            line_account_id = str(line_account_id).strip()

            # Try to parse as JSON
            if line_account_id.startswith('{') or line_account_id.startswith('['):
                try:
                    data = json.loads(line_account_id)

                    # Navigate through various possible JSON structures
                    if isinstance(data, dict):
                        # Look for AccountBasedExpenseLineDetail -> AccountRef -> name
                        if 'AccountBasedExpenseLineDetail' in data:
                            account_ref = data['AccountBasedExpenseLineDetail'].get('AccountRef', {})
                            if 'name' in account_ref:
                                return account_ref['name']

                        # Look for direct AccountRef -> name
                        if 'AccountRef' in data:
                            account_ref = data['AccountRef']
                            if isinstance(account_ref, dict) and 'name' in account_ref:
                                return account_ref['name']

                        # Look for direct name field
                        if 'name' in data:
                            return data['name']

                    elif isinstance(data, list) and len(data) > 0:
                        # Handle array of objects
                        first_item = data[0]
                        if isinstance(first_item, dict):
                            return self.extract_category_from_json(json.dumps(first_item))

                except json.JSONDecodeError:
                    # Try ast.literal_eval for Python dict format (single quotes)
                    try:
                        data = ast.literal_eval(line_account_id)
                        if isinstance(data, dict):
                            # Look for AccountBasedExpenseLineDetail -> AccountRef -> name
                            if 'AccountBasedExpenseLineDetail' in data:
                                account_ref = data['AccountBasedExpenseLineDetail'].get('AccountRef', {})
                                if 'name' in account_ref:
                                    return account_ref['name']
                            # Look for direct AccountRef -> name
                            if 'AccountRef' in data:
                                account_ref = data['AccountRef']
                                if isinstance(account_ref, dict) and 'name' in account_ref:
                                    return account_ref['name']
                    except (ValueError, SyntaxError):
                        pass

            # Fall back to regex pattern matching for string representations
            # Match patterns like: 'name': 'Category Name'
            name_match = re.search(r"['\"]name['\"]:\s*['\"]([^'\"]+)['\"]", line_account_id)
            if name_match:
                return name_match.group(1)

            # Match patterns like: "name": "Category Name"
            name_match = re.search(r'"name":\s*"([^"]+)"', line_account_id)
            if name_match:
                return name_match.group(1)

        except Exception as e:
            self.stats['json_parse_errors'] += 1
            if self.stats['json_parse_errors'] <= 10:  # Log first 10 errors
                logger.debug(f"JSON parse error: {e} - Content: {line_account_id[:100]}")
            return None

        return None

    def is_numeric_category(self, category: Optional[str]) -> bool:
        """Check if category is numeric."""
        if not category or pd.isna(category):
            return False
        return bool(re.match(r'^\d+\.?\d*$', str(category).strip()))

    def apply_exclusion_rules(self, row: pd.Series) -> Tuple[bool, Optional[str]]:
        """
        Apply exclusion rules to a row.

        Args:
            row: DataFrame row

        Returns:
            Tuple of (is_excluded, exclusion_reason)
        """
        for rule_name, rule in self.exclusion_rules.items():
            field = rule['field']
            pattern = rule['pattern']
            reason = rule['reason']

            if field not in row or pd.isna(row[field]):
                continue

            value = str(row[field]).lower().strip()

            if re.search(pattern, value, re.IGNORECASE):
                return True, reason

        return False, None

    def clean_batch(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Clean a batch of data.

        Args:
            df: Batch dataframe

        Returns:
            Cleaned dataframe
        """
        # Create a copy to avoid modifying the original
        cleaned = df.copy()

        # Extract category from JSON for numeric categories
        cleaned['category_corrected'] = cleaned.apply(
            lambda row: (
                self.extract_category_from_json(row['line'])
                if self.is_numeric_category(row['line_1_category'])
                else row['line_1_category']
            ),
            axis=1
        )

        # Track numeric category fixes
        numeric_before = cleaned['line_1_category'].apply(self.is_numeric_category).sum()
        numeric_after = cleaned['category_corrected'].apply(self.is_numeric_category).sum()
        self.stats['numeric_categories_fixed'] += (numeric_before - numeric_after)
        self.stats['numeric_categories_remaining'] += numeric_after

        # Fallback to original if extraction failed
        cleaned['category_corrected'] = cleaned['category_corrected'].fillna(cleaned['line_1_category'])

        # Create combined text (description + private note)
        cleaned['line_1_description'] = cleaned['line_1_description'].fillna('').astype(str)
        cleaned['private_note'] = cleaned['private_note'].fillna('').astype(str)
        cleaned['combined_text'] = (
            cleaned['line_1_description'] + ' ' + cleaned['private_note']
        ).str.strip()

        # Apply exclusion rules
        exclusion_results = cleaned.apply(self.apply_exclusion_rules, axis=1)
        cleaned['is_excluded'] = exclusion_results.apply(lambda x: x[0])
        cleaned['exclusion_reason'] = exclusion_results.apply(lambda x: x[1])

        # Track exclusions
        excluded_count = cleaned['is_excluded'].sum()
        self.stats['records_excluded'] += excluded_count

        # Count exclusions by reason
        for reason in cleaned[cleaned['is_excluded']]['exclusion_reason'].dropna().unique():
            self.stats['exclusions_by_reason'][reason] = \
                self.stats['exclusions_by_reason'].get(reason, 0) + \
                (cleaned['exclusion_reason'] == reason).sum()

        # Add cleaned_at timestamp
        cleaned['cleaned_at'] = datetime.now()

        # Track unique categories
        for cat in cleaned[~cleaned['is_excluded']]['category_corrected'].dropna().unique():
            self.stats['unique_categories'].add(cat)

        return cleaned

    def prepare_table(self) -> None:
        """Prepare the cleaned table (truncate or skip based on resume flag)."""
        with self.conn.cursor() as cur:
            if self.resume:
                logger.info("Resume mode: keeping existing data in transactions_cleaned")
            else:
                logger.info("Truncating transactions_cleaned table")
                cur.execute("TRUNCATE TABLE qbo.transactions_cleaned")
                self.conn.commit()

    def read_data_batches(self):
        """
        Generator to read data in batches from PostgreSQL.

        Yields:
            DataFrame batches
        """
        offset = 0
        total_rows = self.get_total_rows()

        with tqdm(total=total_rows, desc="Reading & Cleaning", unit="rows") as pbar:
            while True:
                query = f"""
                    SELECT *
                    FROM qbo.transactions_raw
                    ORDER BY id
                    LIMIT {self.read_batch_size}
                    OFFSET {offset}
                """

                df = pd.read_sql(query, self.conn)

                if len(df) == 0:
                    break

                self.stats['total_records'] += len(df)

                # Clean the batch
                cleaned_df = self.clean_batch(df)

                yield cleaned_df

                pbar.update(len(df))
                offset += self.read_batch_size

    def write_batch(self, df: pd.DataFrame) -> None:
        """
        Write a batch of cleaned data to PostgreSQL.

        Args:
            df: Cleaned dataframe to write
        """
        if len(df) == 0:
            return

        # Prepare column list (excluding 'id' which is auto-generated)
        columns = [col for col in df.columns if col != 'id']

        # Prepare INSERT query
        placeholders = ', '.join(['%s'] * len(columns))
        columns_str = ', '.join(columns)

        insert_query = f"""
            INSERT INTO qbo.transactions_cleaned ({columns_str})
            VALUES ({placeholders})
            ON CONFLICT (qbo_id, line_1_description, txn_date, total_amt) DO NOTHING
        """

        # Convert dataframe to list of tuples
        records = []
        for _, row in df.iterrows():
            # Handle NaN values and convert to Python types
            record = []
            for col in columns:
                value = row[col]
                if pd.isna(value):
                    record.append(None)
                elif isinstance(value, (np.integer, np.floating)):
                    record.append(float(value) if isinstance(value, np.floating) else int(value))
                elif isinstance(value, pd.Timestamp):
                    record.append(value.to_pydatetime())
                else:
                    record.append(value)
            records.append(tuple(record))

        # Execute batch insert
        with self.conn.cursor() as cur:
            execute_batch(cur, insert_query, records, page_size=self.write_batch_size)

        self.conn.commit()

    def remove_duplicates(self) -> None:
        """Remove duplicates from cleaned table."""
        logger.info("Removing duplicates based on (line_1_description, line_1_amount, txn_date, entity_ref_name)")

        with self.conn.cursor() as cur:
            # First, count duplicates
            cur.execute("""
                SELECT COUNT(*)
                FROM (
                    SELECT id
                    FROM (
                        SELECT
                            id,
                            ROW_NUMBER() OVER (
                                PARTITION BY
                                    line_1_description,
                                    line_1_amount,
                                    txn_date,
                                    entity_ref_name
                                ORDER BY loaded_at, id
                            ) as rn
                        FROM qbo.transactions_cleaned
                        WHERE is_excluded = FALSE
                    ) t
                    WHERE rn > 1
                ) dup
            """)

            duplicate_count = cur.fetchone()[0]
            self.stats['duplicates_removed'] = duplicate_count

            if duplicate_count > 0:
                logger.info(f"Found {duplicate_count:,} duplicates to remove")

                # Delete duplicates
                cur.execute("""
                    DELETE FROM qbo.transactions_cleaned
                    WHERE id IN (
                        SELECT id
                        FROM (
                            SELECT
                                id,
                                ROW_NUMBER() OVER (
                                    PARTITION BY
                                        line_1_description,
                                        line_1_amount,
                                        txn_date,
                                        entity_ref_name
                                    ORDER BY loaded_at, id
                                ) as rn
                            FROM qbo.transactions_cleaned
                            WHERE is_excluded = FALSE
                        ) t
                        WHERE rn > 1
                    )
                """)

                self.conn.commit()
                logger.info(f"Removed {duplicate_count:,} duplicates")
            else:
                logger.info("No duplicates found")

    def create_indexes(self) -> None:
        """Create indexes on cleaned table for query optimization."""
        logger.info("Creating indexes on cleaned table")

        with self.conn.cursor() as cur:
            indexes = [
                "CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_category_corrected ON qbo.transactions_cleaned(category_corrected)",
                "CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_excluded ON qbo.transactions_cleaned(is_excluded)",
                "CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_txn_date ON qbo.transactions_cleaned(txn_date)",
                "CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_combined_text ON qbo.transactions_cleaned USING gin(to_tsvector('english', combined_text))"
            ]

            for idx_query in indexes:
                try:
                    cur.execute(idx_query)
                except Exception as e:
                    logger.warning(f"Index creation warning: {e}")

            self.conn.commit()

        logger.info("Indexes created successfully")

    def generate_report(self) -> str:
        """Generate data quality report."""
        # Get final counts from database
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT
                    COUNT(*) as total,
                    COUNT(*) FILTER (WHERE is_excluded = FALSE) as clean_count,
                    COUNT(*) FILTER (WHERE is_excluded = TRUE) as excluded_count
                FROM qbo.transactions_cleaned
            """)
            row = cur.fetchone()
            total_in_db = row[0]
            clean_count = row[1]
            excluded_count = row[2]

        self.stats['records_cleaned'] = clean_count

        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("POSTGRESQL DATA CLEANING REPORT")
        report_lines.append("=" * 80)
        report_lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append(f"Database: {self.database} @ {self.host}:{self.port}")
        report_lines.append("")

        # Processing statistics
        report_lines.append("PROCESSING STATISTICS")
        report_lines.append("-" * 80)
        report_lines.append(f"Total records processed:        {self.stats['total_records']:>15,}")
        report_lines.append(f"Records written to cleaned:     {total_in_db:>15,}")
        report_lines.append(f"Records excluded:               {excluded_count:>15,} ({excluded_count/self.stats['total_records']*100:>5.1f}%)")
        report_lines.append(f"Clean records (for training):   {clean_count:>15,} ({clean_count/self.stats['total_records']*100:>5.1f}%)")
        report_lines.append(f"Duplicates removed:             {self.stats['duplicates_removed']:>15,}")
        report_lines.append(f"Processing time:                {self.stats['processing_time']:>15.2f} seconds")
        report_lines.append(f"Read batch size:                {self.read_batch_size:>15,} rows")
        report_lines.append(f"Write batch size:               {self.write_batch_size:>15,} rows")
        report_lines.append("")

        # Exclusion breakdown
        report_lines.append("EXCLUSIONS BY REASON")
        report_lines.append("-" * 80)
        if self.stats['exclusions_by_reason']:
            for reason, count in sorted(
                self.stats['exclusions_by_reason'].items(),
                key=lambda x: x[1],
                reverse=True
            ):
                pct = count / self.stats['total_records'] * 100
                report_lines.append(f"  {reason:<35} {count:>10,} ({pct:>5.1f}%)")
        else:
            report_lines.append("  No exclusions applied")
        report_lines.append("")

        # Category statistics
        report_lines.append("CATEGORY STATISTICS")
        report_lines.append("-" * 80)
        report_lines.append(f"Unique categories:              {len(self.stats['unique_categories']):>15,}")
        report_lines.append(f"Numeric categories fixed:       {self.stats['numeric_categories_fixed']:>15,}")
        report_lines.append(f"Numeric categories remaining:   {self.stats['numeric_categories_remaining']:>15,}")
        report_lines.append(f"JSON parse errors:              {self.stats['json_parse_errors']:>15,}")
        report_lines.append("")

        # Data quality metrics
        report_lines.append("DATA QUALITY METRICS")
        report_lines.append("-" * 80)

        retention_rate = clean_count / self.stats['total_records'] * 100 if self.stats['total_records'] > 0 else 0
        exclusion_rate = excluded_count / self.stats['total_records'] * 100 if self.stats['total_records'] > 0 else 0

        report_lines.append(f"Retention rate:                 {retention_rate:>15.1f}%")
        report_lines.append(f"Exclusion rate:                 {exclusion_rate:>15.1f}%")

        # Warnings
        warnings = []
        if exclusion_rate > 30:
            warnings.append(f"! High exclusion rate: {exclusion_rate:.1f}%")
        if self.stats['json_parse_errors'] > 1000:
            warnings.append(f"! Many JSON parse errors: {self.stats['json_parse_errors']:,}")
        if self.stats['numeric_categories_remaining'] > clean_count * 0.01:
            warnings.append(f"! Many numeric categories still remaining: {self.stats['numeric_categories_remaining']:,}")

        if warnings:
            report_lines.append("")
            report_lines.append("WARNINGS")
            report_lines.append("-" * 80)
            for warning in warnings:
                report_lines.append(f"  {warning}")

        report_lines.append("")
        report_lines.append("=" * 80)
        report_lines.append("CLEANING COMPLETED SUCCESSFULLY")
        report_lines.append("=" * 80)
        report_lines.append("")
        report_lines.append("Next steps:")
        report_lines.append("  1. Review category distribution: SELECT category_corrected, COUNT(*) FROM qbo.transactions_cleaned WHERE is_excluded = FALSE GROUP BY 1 ORDER BY 2 DESC LIMIT 20;")
        report_lines.append("  2. Check numeric categories: SELECT * FROM qbo.transactions_cleaned WHERE is_excluded = FALSE AND category_corrected ~ '^\\d+\\.?\\d*$' LIMIT 10;")
        report_lines.append("  3. Export for ML pipeline: Use scripts/export_data.py")
        report_lines.append("")

        return "\n".join(report_lines)

    def run(self) -> None:
        """Run the complete data cleaning pipeline."""
        start_time = datetime.now()

        try:
            # Connect to database
            self.connect()

            # Prepare cleaned table
            self.prepare_table()

            # Process data in batches
            logger.info(f"Starting batch processing (read: {self.read_batch_size}, write: {self.write_batch_size})")

            write_buffer = []
            rows_in_buffer = 0

            for cleaned_batch in self.read_data_batches():
                write_buffer.append(cleaned_batch)
                rows_in_buffer += len(cleaned_batch)

                # Write when buffer reaches write_batch_size
                if rows_in_buffer >= self.write_batch_size:
                    combined_df = pd.concat(write_buffer, ignore_index=True)
                    self.write_batch(combined_df)
                    write_buffer = []
                    rows_in_buffer = 0

            # Write remaining data in buffer
            if write_buffer:
                combined_df = pd.concat(write_buffer, ignore_index=True)
                self.write_batch(combined_df)

            logger.info("Data cleaning completed")

            # Remove duplicates
            self.remove_duplicates()

            # Create indexes
            self.create_indexes()

            # Calculate processing time
            end_time = datetime.now()
            self.stats['processing_time'] = (end_time - start_time).total_seconds()

            # Generate and print report
            report = self.generate_report()
            print("\n" + report)

            # Save report to file
            report_path = Path('logs') / 'postgres_cleaning_report.txt'
            with open(report_path, 'w') as f:
                f.write(report)
            logger.info(f"Report saved to {report_path}")

        except Exception as e:
            logger.error(f"Error in cleaning pipeline: {e}", exc_info=True)
            raise
        finally:
            self.disconnect()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Clean QBO transaction data in PostgreSQL using Python",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic usage with defaults
  python clean_postgres_data.py

  # Custom batch sizes
  python clean_postgres_data.py --read-batch-size 20000 --write-batch-size 10000

  # Resume mode (don't truncate existing data)
  python clean_postgres_data.py --resume

  # Debug mode with verbose logging
  python clean_postgres_data.py --log-level DEBUG

  # Custom database connection
  python clean_postgres_data.py --host localhost --port 5432 --database qbo_transactions
        """
    )

    # Database connection arguments
    parser.add_argument(
        '--host',
        default='localhost',
        help='PostgreSQL host (default: localhost)'
    )
    parser.add_argument(
        '--port',
        type=int,
        default=5432,
        help='PostgreSQL port (default: 5432)'
    )
    parser.add_argument(
        '--database',
        default='qbo_transactions',
        help='Database name (default: qbo_transactions)'
    )
    parser.add_argument(
        '--user',
        default='qbo_user',
        help='Database user (default: qbo_user)'
    )
    parser.add_argument(
        '--password',
        default='qbo_password_dev',
        help='Database password (default: qbo_password_dev)'
    )

    # Processing arguments
    parser.add_argument(
        '--read-batch-size',
        type=int,
        default=10000,
        help='Number of rows to fetch at a time (default: 10000)'
    )
    parser.add_argument(
        '--write-batch-size',
        type=int,
        default=5000,
        help='Number of rows to insert at a time (default: 5000)'
    )
    parser.add_argument(
        '--resume',
        action='store_true',
        help='Resume mode: keep existing data in cleaned table (default: truncate)'
    )

    # Logging arguments
    parser.add_argument(
        '--log-level',
        default='INFO',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help='Logging level (default: INFO)'
    )

    args = parser.parse_args()

    # Setup logging
    setup_logging(args.log_level)

    logger.info("=" * 80)
    logger.info("PostgreSQL Data Cleaning Pipeline")
    logger.info("=" * 80)

    try:
        # Initialize and run cleaner
        cleaner = PostgresDataCleaner(
            host=args.host,
            port=args.port,
            database=args.database,
            user=args.user,
            password=args.password,
            read_batch_size=args.read_batch_size,
            write_batch_size=args.write_batch_size,
            resume=args.resume
        )

        cleaner.run()

        logger.info("Pipeline completed successfully!")
        sys.exit(0)

    except KeyboardInterrupt:
        logger.warning("Pipeline interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Pipeline failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
