import pandas as pd
import numpy as np
import json
from datetime import datetime
import warnings
import re
import csv
import sys

# Increase CSV field size limit
csv.field_size_limit(sys.maxsize)

warnings.filterwarnings('ignore')

print("Starting QuickBooks Transaction EDA Analysis...")
print("=" * 60)

# Configuration
SAMPLE_SIZE = 1000000  # 1M records for comprehensive analysis
CHUNK_SIZE = 50000     # Process in chunks to avoid memory issues
RANDOM_STATE = 42

# Initialize results dictionary
eda_results = {
    'analysis_timestamp': datetime.now().isoformat(),
    'file_info': {},
    'sampling_info': {},
    'target_variable': {},
    'exclusion_analysis': {},
    'text_features': {},
    'metadata': {},
    'data_quality': {}
}

# Step 1: Get total row count and column info
print("\n1. Getting dataset dimensions...")
total_rows = 0
chunk_count = 0
columns = None

# Use wc -l for accurate count since file has inconsistent delimiters
print("Counting total rows (this may take a moment)...")
with open('merged.csv', 'r') as f:
    total_rows = sum(1 for line in f) - 1  # Subtract header

# Read just first few rows to get columns
df_head = pd.read_csv('merged.csv', nrows=5, on_bad_lines='skip')
columns = df_head.columns.tolist()
print(f"Columns detected: {len(columns)}")

print(f"Total rows in dataset: {total_rows:,}")

eda_results['file_info']['total_rows'] = total_rows
eda_results['file_info']['file_size_gb'] = 6.3
eda_results['file_info']['column_count'] = len(columns) if columns else 0

# Step 2: Load a sample using chunked reading
print(f"\n2. Loading {SAMPLE_SIZE:,} record sample for detailed analysis...")
print("Using chunked sampling approach for large file...")

# Read sequential chunks and sample from each
samples = []
rows_read = 0
chunk_count = 0
# Calculate sample rate
sample_rate = SAMPLE_SIZE / total_rows

for chunk in pd.read_csv('merged.csv', chunksize=100000, on_bad_lines='skip', engine='python'):
    chunk_count += 1
    if rows_read >= SAMPLE_SIZE:
        break

    # Sample proportionally from this chunk
    n_samples = min(int(len(chunk) * sample_rate * 1.1), len(chunk), SAMPLE_SIZE - rows_read)
    if n_samples > 0:
        chunk_sample = chunk.sample(n=n_samples, random_state=RANDOM_STATE + chunk_count)
        samples.append(chunk_sample)
        rows_read += n_samples

    if chunk_count % 10 == 0:
        print(f"  Processed {chunk_count} chunks, sampled {rows_read:,} rows so far...")

# Combine all samples
df_sample = pd.concat(samples, ignore_index=True)
# Ensure we have exactly SAMPLE_SIZE records
if len(df_sample) > SAMPLE_SIZE:
    df_sample = df_sample.sample(n=SAMPLE_SIZE, random_state=RANDOM_STATE)

print(f"Sample loaded: {len(df_sample):,} rows, {len(df_sample.columns)} columns")

eda_results['sampling_info']['sample_size'] = len(df_sample)
eda_results['sampling_info']['sampling_rate'] = len(df_sample) / total_rows

# Step 3: Analyze target variable (Line_1_Category)
print("\n3. Analyzing target variable 'Line_1_Category'...")

# Check if column exists
if 'Line_1_Category' not in df_sample.columns:
    print("Warning: Line_1_Category column not found!")
    print("Available columns:", df_sample.columns.tolist()[:10])
    unique_categories = 0
else:
    # Count unique categories
    unique_categories = df_sample['Line_1_Category'].nunique()
    print(f"Unique categories: {unique_categories}")

    # Get class distribution
    category_counts = df_sample['Line_1_Category'].value_counts()
    category_percentages = (df_sample['Line_1_Category'].value_counts(normalize=True) * 100).round(2)

    # Top 30 categories
    top_30_categories = {}
    for cat, pct in category_percentages.head(30).items():
        top_30_categories[str(cat)] = {
            'count': int(category_counts[cat]),
            'percentage': float(pct)
        }

    # Class imbalance ratio
    most_frequent_count = category_counts.iloc[0]
    least_frequent_count = category_counts.iloc[-1]
    imbalance_ratio = most_frequent_count / least_frequent_count if least_frequent_count > 0 else float('inf')

    print(f"Class imbalance ratio: {imbalance_ratio:.2f}")
    print(f"Most frequent category: '{category_counts.index[0]}' ({category_percentages.iloc[0]:.2f}%)")
    print(f"Least frequent category: '{category_counts.index[-1]}' ({category_percentages.iloc[-1]:.4f}%)")

    # Cumulative coverage
    cumulative_coverage = {}
    for n in [10, 20, 30, 50, 100]:
        if n <= len(category_percentages):
            coverage = category_percentages.head(n).sum()
            cumulative_coverage[f'top_{n}_categories'] = round(float(coverage), 2)
            print(f"Top {n} categories cover {coverage:.2f}% of data")

    eda_results['target_variable']['unique_categories'] = unique_categories
    eda_results['target_variable']['class_imbalance_ratio'] = round(float(imbalance_ratio), 2) if imbalance_ratio != float('inf') else 'inf'
    eda_results['target_variable']['top_30_categories'] = top_30_categories
    eda_results['target_variable']['cumulative_coverage'] = cumulative_coverage

# Step 4: Apply exclusion rules
print("\n4. Applying exclusion rules...")

if 'Line_1_Description' in df_sample.columns and 'Line_1_Category' in df_sample.columns:
    # Original count
    original_count = len(df_sample)

    # Define exclusion patterns for Line_1_Description
    exclusion_patterns = [
        r'check\s*\d+',  # check followed by numbers
        r'check#\d+',    # check# followed by numbers
        r'deposit',
        r'mobile deposit',
        r'atm deposit',
        r'atm withdrawal',
        r'withdrawal',
        r'transfers?',
        r'trnsfr',
        r'online transfers?',
        r'incoming wire',
        r'wire out'
    ]

    # Create combined pattern (case-insensitive)
    combined_pattern = '|'.join(exclusion_patterns)

    # Apply exclusions
    mask_description = df_sample['Line_1_Description'].fillna('').str.contains(
        combined_pattern, case=False, regex=True, na=False
    )
    mask_category = df_sample['Line_1_Category'].fillna('').str.upper().isin(['ASK CLIENT', 'ASK CLIENT '])

    total_excluded_mask = mask_description | mask_category
    df_filtered = df_sample[~total_excluded_mask].copy()

    # Calculate exclusion statistics
    excluded_by_description = mask_description.sum()
    excluded_by_category = mask_category.sum()
    total_excluded = total_excluded_mask.sum()
    retained_count = len(df_filtered)

    exclusion_pct = (total_excluded / original_count) * 100
    retention_pct = (retained_count / original_count) * 100

    print(f"Records excluded by description patterns: {excluded_by_description:,} ({excluded_by_description/original_count*100:.2f}%)")
    print(f"Records excluded by 'Ask Client' category: {excluded_by_category:,} ({excluded_by_category/original_count*100:.2f}%)")
    print(f"Total records excluded: {total_excluded:,} ({exclusion_pct:.2f}%)")
    print(f"Records retained: {retained_count:,} ({retention_pct:.2f}%)")

    eda_results['exclusion_analysis']['original_count'] = original_count
    eda_results['exclusion_analysis']['excluded_by_description'] = int(excluded_by_description)
    eda_results['exclusion_analysis']['excluded_by_category'] = int(excluded_by_category)
    eda_results['exclusion_analysis']['total_excluded'] = int(total_excluded)
    eda_results['exclusion_analysis']['retained_count'] = retained_count
    eda_results['exclusion_analysis']['exclusion_percentage'] = round(exclusion_pct, 2)
    eda_results['exclusion_analysis']['retention_percentage'] = round(retention_pct, 2)

    # Recalculate category distribution after filtering
    filtered_category_counts = df_filtered['Line_1_Category'].value_counts()
    filtered_category_pcts = (df_filtered['Line_1_Category'].value_counts(normalize=True) * 100).round(2)

    top_10_after_filtering = {}
    for cat, pct in filtered_category_pcts.head(10).items():
        top_10_after_filtering[str(cat)] = {
            'count': int(filtered_category_counts[cat]),
            'percentage': float(pct)
        }

    eda_results['target_variable']['top_10_categories_after_filtering'] = top_10_after_filtering
    eda_results['target_variable']['unique_categories_after_filtering'] = df_filtered['Line_1_Category'].nunique()
else:
    print("Warning: Required columns for exclusion analysis not found")
    df_filtered = df_sample

# Step 5: Analyze text features
print("\n5. Analyzing text features...")

text_stats = {}

if 'Line_1_Description' in df_sample.columns:
    # Missing values
    desc_missing = df_sample['Line_1_Description'].isna().sum()
    desc_missing_pct = (desc_missing / len(df_sample)) * 100

    # Text length statistics
    desc_lengths = df_sample['Line_1_Description'].fillna('').str.len()

    text_stats['Line_1_Description'] = {
        'missing_percentage': round(desc_missing_pct, 2),
        'avg_length': round(desc_lengths.mean(), 2),
        'median_length': round(desc_lengths.median(), 2),
        'max_length': int(desc_lengths.max()),
        'min_length_non_empty': int(desc_lengths[desc_lengths > 0].min()) if (desc_lengths > 0).any() else 0
    }

    # Sample descriptions
    non_empty_desc = df_sample['Line_1_Description'].dropna()
    if len(non_empty_desc) > 0:
        sample_descriptions = non_empty_desc.sample(min(10, len(non_empty_desc))).tolist()
        text_stats['sample_descriptions'] = sample_descriptions[:5]

    print(f"Line_1_Description missing: {desc_missing_pct:.2f}%")
    print(f"Line_1_Description avg length: {desc_lengths.mean():.1f} chars")

if 'PrivateNote' in df_sample.columns:
    note_missing = df_sample['PrivateNote'].isna().sum()
    note_missing_pct = (note_missing / len(df_sample)) * 100

    note_lengths = df_sample['PrivateNote'].fillna('').str.len()

    text_stats['PrivateNote'] = {
        'missing_percentage': round(note_missing_pct, 2),
        'avg_length': round(note_lengths.mean(), 2),
        'median_length': round(note_lengths.median(), 2),
        'max_length': int(note_lengths.max()),
        'min_length_non_empty': int(note_lengths[note_lengths > 0].min()) if (note_lengths > 0).any() else 0
    }

    print(f"PrivateNote missing: {note_missing_pct:.2f}%")
    print(f"PrivateNote avg length: {note_lengths.mean():.1f} chars")

eda_results['text_features'] = text_stats

# Step 6: Analyze metadata
print("\n6. Analyzing metadata...")

metadata_stats = {}

if 'TxnDate' in df_sample.columns:
    # Date range
    df_sample['TxnDate'] = pd.to_datetime(df_sample['TxnDate'], errors='coerce')
    date_min = df_sample['TxnDate'].min()
    date_max = df_sample['TxnDate'].max()
    date_range_days = (date_max - date_min).days if pd.notna(date_min) and pd.notna(date_max) else 0

    print(f"Date range: {date_min} to {date_max} ({date_range_days} days)")

    metadata_stats['date_range'] = {
        'min_date': str(date_min) if pd.notna(date_min) else None,
        'max_date': str(date_max) if pd.notna(date_max) else None,
        'range_days': date_range_days
    }

if 'PaymentType' in df_sample.columns:
    # Payment type distribution
    payment_type_dist = df_sample['PaymentType'].value_counts().head(10).to_dict()
    payment_type_dist = {str(k): int(v) for k, v in payment_type_dist.items()}
    metadata_stats['payment_type_distribution'] = payment_type_dist
    print(f"Unique payment types: {df_sample['PaymentType'].nunique()}")

if 'TransactionType' in df_sample.columns:
    # Transaction type distribution
    transaction_type_dist = df_sample['TransactionType'].value_counts().head(10).to_dict()
    transaction_type_dist = {str(k): int(v) for k, v in transaction_type_dist.items()}
    metadata_stats['transaction_type_distribution'] = transaction_type_dist
    print(f"Unique transaction types: {df_sample['TransactionType'].nunique()}")

if 'TotalAmt' in df_sample.columns:
    # TotalAmt statistics
    total_amt_clean = pd.to_numeric(df_sample['TotalAmt'], errors='coerce')
    if not total_amt_clean.isna().all():
        total_amt_stats = {
            'mean': round(float(total_amt_clean.mean()), 2),
            'median': round(float(total_amt_clean.median()), 2),
            'std': round(float(total_amt_clean.std()), 2),
            'min': round(float(total_amt_clean.min()), 2),
            'max': round(float(total_amt_clean.max()), 2),
            'q25': round(float(total_amt_clean.quantile(0.25)), 2),
            'q75': round(float(total_amt_clean.quantile(0.75)), 2)
        }
        metadata_stats['total_amount_statistics'] = total_amt_stats
        print(f"TotalAmt mean: ${total_amt_stats['mean']:,.2f}")

eda_results['metadata'] = metadata_stats

# Step 7: Data quality issues
print("\n7. Checking for data quality issues...")

# Check for completely missing columns
missing_cols = df_sample.columns[df_sample.isna().all()].tolist()

# Check for high missing value columns (>50%)
high_missing = {}
for col in df_sample.columns[:30]:  # Check first 30 columns to avoid too much output
    missing_pct = (df_sample[col].isna().sum() / len(df_sample)) * 100
    if missing_pct > 50:
        high_missing[col] = round(missing_pct, 2)

# Check for duplicate rows (on subset of columns to avoid memory issues)
key_cols = ['Line_1_Category', 'Line_1_Description', 'TxnDate', 'TotalAmt']
key_cols = [c for c in key_cols if c in df_sample.columns]
if key_cols:
    duplicate_count = df_sample[key_cols].duplicated().sum()
    duplicate_pct = (duplicate_count / len(df_sample)) * 100
else:
    duplicate_count = 0
    duplicate_pct = 0

eda_results['data_quality'] = {
    'columns_completely_missing': missing_cols,
    'columns_high_missing_over_50pct': high_missing,
    'duplicate_rows': int(duplicate_count),
    'duplicate_percentage': round(duplicate_pct, 2)
}

print(f"Columns with >50% missing: {len(high_missing)}")
print(f"Duplicate rows: {duplicate_count:,} ({duplicate_pct:.2f}%)")

# Save results to JSON
print("\n8. Saving results to eda_results.json...")
with open('eda_results.json', 'w') as f:
    json.dump(eda_results, f, indent=2, default=str)

print("\nAnalysis complete! Results saved to eda_results.json")
print("=" * 60)

# Print summary
print("\nKEY FINDINGS SUMMARY:")
print("-" * 40)
print(f"• Total records: {total_rows:,}")
print(f"• Sample analyzed: {len(df_sample):,} records")

if 'Line_1_Category' in df_sample.columns and unique_categories > 0:
    print(f"• Unique categories: {unique_categories}")

    if 'imbalance_ratio' in locals() and imbalance_ratio != float('inf'):
        print(f"• Class imbalance ratio: {imbalance_ratio:.2f}")
    else:
        print("• Class imbalance: Very high")

    if 'exclusion_analysis' in eda_results and 'exclusion_percentage' in eda_results['exclusion_analysis']:
        print(f"• Data excluded by rules: {eda_results['exclusion_analysis']['exclusion_percentage']:.2f}%")

    if 'unique_categories_after_filtering' in eda_results['target_variable']:
        print(f"• Categories after filtering: {eda_results['target_variable']['unique_categories_after_filtering']}")

    if 'top_10_categories_after_filtering' in eda_results['target_variable']:
        print(f"\nTop 10 categories (after filtering):")
        for i, (cat, info) in enumerate(eda_results['target_variable']['top_10_categories_after_filtering'].items(), 1):
            print(f"  {i}. {cat}: {info['percentage']:.2f}%")
    elif 'top_30_categories' in eda_results['target_variable']:
        print(f"\nTop 10 categories:")
        for i, (cat, info) in enumerate(list(eda_results['target_variable']['top_30_categories'].items())[:10], 1):
            print(f"  {i}. {cat}: {info['percentage']:.2f}%")