#!/usr/bin/env python3
"""Verify cleaned data structure and quality."""

import pandas as pd
from pathlib import Path

# Load cleaned data
data_path = Path("/Users/zvikabadalov/workspaces/data/qbo-ai-model/data/interim/data_cleaned.parquet")
df = pd.read_parquet(data_path)

print("=" * 80)
print("CLEANED DATA VERIFICATION")
print("=" * 80)
print(f"\nShape: {df.shape}")
print(f"Columns ({len(df.columns)}): {list(df.columns)}")

print("\n" + "=" * 80)
print("DATA TYPES")
print("=" * 80)
print(df.dtypes)

print("\n" + "=" * 80)
print("CONSOLIDATED CATEGORIES")
print("=" * 80)
print(f"Total unique categories: {df['consolidated_category'].nunique()}")
print("\nTop 20 categories by frequency:")
print(df['consolidated_category'].value_counts().head(20))

print("\n" + "=" * 80)
print("TEXT FIELDS")
print("=" * 80)
print(f"Combined text average length: {df['combined_text'].str.len().mean():.1f}")
print(f"Combined text max length: {df['combined_text'].str.len().max()}")

# Sample records
print("\n" + "=" * 80)
print("SAMPLE RECORDS")
print("=" * 80)
sample_cols = ['Line_1_Description_clean', 'consolidated_category', 'Line_1_Amount']
print(df[sample_cols].head(10))

print("\n" + "=" * 80)
print("MISSING VALUES")
print("=" * 80)
missing = df.isnull().sum()
missing_pct = (missing / len(df) * 100).round(2)
missing_df = pd.DataFrame({'Count': missing, 'Percentage': missing_pct})
missing_df = missing_df[missing_df['Count'] > 0].sort_values('Count', ascending=False)
print(missing_df)

print("\n" + "=" * 80)
print("AMOUNT STATISTICS")
print("=" * 80)
print(df[['Line_1_Amount', 'TotalAmt']].describe())