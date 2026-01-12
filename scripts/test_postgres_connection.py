#!/usr/bin/env python3
"""
Quick test script to verify PostgreSQL connection and table setup.
Run this before executing the main cleaning pipeline.
"""

import psycopg2
import sys

def test_connection():
    """Test database connection and table structure."""
    print("Testing PostgreSQL connection...")
    print("-" * 60)

    try:
        # Connect
        conn = psycopg2.connect(
            host='localhost',
            port=5432,
            database='qbo_transactions',
            user='qbo_user',
            password='qbo_password_dev'
        )
        print("✓ Connection successful")

        cur = conn.cursor()

        # Test raw table
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
        raw_count = cur.fetchone()[0]
        print(f"✓ Raw table exists: {raw_count:,} rows")

        # Test cleaned table
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_cleaned")
        cleaned_count = cur.fetchone()[0]
        print(f"✓ Cleaned table exists: {cleaned_count:,} rows")

        # Check raw table columns
        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'qbo'
            AND table_name = 'transactions_raw'
            ORDER BY ordinal_position
        """)
        raw_columns = cur.fetchall()
        print(f"✓ Raw table has {len(raw_columns)} columns")

        # Check cleaned table columns
        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'qbo'
            AND table_name = 'transactions_cleaned'
            ORDER BY ordinal_position
        """)
        cleaned_columns = cur.fetchall()
        print(f"✓ Cleaned table has {len(cleaned_columns)} columns")

        # Verify required columns exist
        required_cols = [
            'line_1_account_id', 'line_1_category', 'line_1_description',
            'private_note', 'transaction_type', 'entity_ref_name',
            'line_1_amount', 'txn_date'
        ]

        raw_col_names = [col[0] for col in raw_columns]
        missing_cols = [col for col in required_cols if col not in raw_col_names]

        if missing_cols:
            print(f"⚠ Missing columns in raw table: {missing_cols}")
        else:
            print("✓ All required columns present")

        # Sample some data
        cur.execute("""
            SELECT
                id,
                line_1_category,
                line_1_description,
                transaction_type
            FROM qbo.transactions_raw
            LIMIT 3
        """)
        samples = cur.fetchall()

        print("\nSample data from raw table:")
        print("-" * 60)
        for sample in samples:
            print(f"ID: {sample[0]}, Category: {sample[1]}, Type: {sample[3]}")
            print(f"  Description: {sample[2][:60]}...")

        # Check for numeric categories
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_raw
            WHERE line_1_category ~ '^\d+\.?\d*$'
        """)
        numeric_count = cur.fetchone()[0]
        numeric_pct = (numeric_count / raw_count * 100) if raw_count > 0 else 0
        print(f"\nNumeric categories: {numeric_count:,} ({numeric_pct:.1f}%)")

        # Check for deposits
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_raw
            WHERE transaction_type = 'Deposit'
        """)
        deposit_count = cur.fetchone()[0]
        deposit_pct = (deposit_count / raw_count * 100) if raw_count > 0 else 0
        print(f"Deposits: {deposit_count:,} ({deposit_pct:.1f}%)")

        cur.close()
        conn.close()

        print("\n" + "=" * 60)
        print("✓ All tests passed! Ready to run clean_postgres_data.py")
        print("=" * 60)

        return True

    except psycopg2.Error as e:
        print(f"\n✗ Database error: {e}")
        return False
    except Exception as e:
        print(f"\n✗ Error: {e}")
        return False


if __name__ == "__main__":
    success = test_connection()
    sys.exit(0 if success else 1)
