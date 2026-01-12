#!/usr/bin/env python3
"""
Script to fix numeric categories in QBO transaction data using AccountRef mappings.
Generated from line_json_analysis.py
"""

import pandas as pd
import ast
import logging
from typing import Dict, Optional

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def load_account_ref_catalog(catalog_path: str) -> Dict[str, str]:
    """Load AccountRef ID to Name mapping from catalog."""
    catalog_df = pd.read_csv(catalog_path)
    return dict(zip(catalog_df['account_ref_id'].astype(str),
                   catalog_df['account_ref_name']))

def parse_line_json_safe(line_data: str) -> Optional[Dict]:
    """Safely parse Line JSON data."""
    if pd.isna(line_data) or line_data == '':
        return None

    try:
        # Try ast.literal_eval first
        return ast.literal_eval(line_data)
    except:
        try:
            # Try JSON with quote replacement
            import json
            json_str = line_data.replace("'", '"')
            return json.loads(json_str)
        except:
            return None

def fix_category(row: pd.Series, account_ref_mapping: Dict[str, str]) -> str:
    """
    Fix category for a single row.

    Args:
        row: DataFrame row
        account_ref_mapping: Dict mapping AccountRef IDs to names

    Returns:
        Fixed category name or original if cannot fix
    """
    try:
        # First try to parse Line JSON
        line_json = parse_line_json_safe(row['Line'])

        if line_json and 'AccountBasedExpenseLineDetail' in line_json:
            detail = line_json['AccountBasedExpenseLineDetail']
            if 'AccountRef' in detail and 'name' in detail['AccountRef']:
                # Best case: get name directly from JSON
                return detail['AccountRef']['name']
            elif 'AccountRef' in detail and 'value' in detail['AccountRef']:
                # Second best: lookup in mapping
                ref_id = str(detail['AccountRef']['value'])
                if ref_id in account_ref_mapping:
                    return account_ref_mapping[ref_id]

        # Fallback: try to use Line_1_Account_ID with mapping
        if pd.notna(row.get('Line_1_Account_ID')):
            account_id = str(row['Line_1_Account_ID'])
            if account_id in account_ref_mapping:
                return account_ref_mapping[account_id]

    except Exception as e:
        logger.debug(f"Could not fix category: {e}")

    # Return original if cannot fix
    return row['Line_1_Category']

def fix_categories_in_dataframe(df: pd.DataFrame,
                               catalog_path: str) -> pd.DataFrame:
    """
    Fix all numeric categories in DataFrame.

    Args:
        df: DataFrame with transaction data
        catalog_path: Path to account_ref_catalog.csv

    Returns:
        DataFrame with fixed categories
    """
    logger.info("Loading AccountRef catalog...")
    account_ref_mapping = load_account_ref_catalog(catalog_path)
    logger.info(f"Loaded {len(account_ref_mapping):,} AccountRef mappings")

    logger.info("Fixing categories...")
    df['Line_1_Category_Fixed'] = df.apply(
        lambda row: fix_category(row, account_ref_mapping),
        axis=1
    )

    # Count fixes
    fixes_made = (df['Line_1_Category'] != df['Line_1_Category_Fixed']).sum()
    logger.info(f"Fixed {fixes_made:,} categories out of {len(df):,} records")

    return df

# Example usage
if __name__ == "__main__":
    # Load data
    df = pd.read_csv('merged.csv', nrows=10000)

    # Fix categories
    df_fixed = fix_categories_in_dataframe(
        df,
        'data/processed/account_ref_catalog.csv'
    )

    # Save fixed data
    df_fixed.to_csv('data/processed/transactions_fixed.csv', index=False)

    # Show sample of fixes
    changed_mask = df['Line_1_Category'] != df_fixed['Line_1_Category_Fixed']
    if changed_mask.any():
        print("\nSample of fixed categories:")
        sample = df_fixed[changed_mask].head(5)
        for _, row in sample.iterrows():
            print(f"  Before: {row['Line_1_Category']}")
            print(f"  After:  {row['Line_1_Category_Fixed']}")
            print(f"  Transaction: {row['Line_1_Description']}")
            print()
