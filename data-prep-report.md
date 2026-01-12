 Data Preparation and Model Feasibility Report

  Financial Transaction Categorization - In-House Build Assessment

  ---
  Executive Summary

  Task Confirmation: This is a multi-class text classification problem where we predict Line_1_Category (Chart of Account) based primarily on transaction descriptions and metadata from 7M QuickBooks records.

  High-Level Strategy:
  1. Profile → Understand class distribution, text patterns, and data quality issues
  2. Clean → Apply exclusion rules and normalize text features
  3. Engineer → Extract temporal, monetary, and entity-based features
  4. Validate → Split data strategically to ensure robust model evaluation

  Complexity Assessment: MEDIUM-HIGH

  ---
  Phase A: Exploratory Data Analysis (EDA)

  Rationale

  EDA is the foundation of any ML project. Without understanding your data's true nature—class distribution, text quality, missing values, outliers—you risk building a model on faulty assumptions. For a 7M record dataset, this phase prevents costly mistakes
  downstream.

  Key Questions to Investigate

  1. How many unique Line_1_Category values exist? What's their frequency distribution?
  2. Is there severe class imbalance (e.g., 80% of data in top 10 categories)?
  3. What percentage of Line_1_Description and PrivateNote fields are null or empty?
  4. What's the average text length in description fields?
  5. How many records will be excluded based on your filtering rules?
  6. Are there temporal patterns (transaction volume by month/year)?

  Actionable Code

  import pandas as pd
  import numpy as np
  import matplotlib.pyplot as plt
  import seaborn as sns
  from collections import Counter
  import re

  # ============================================================
  # 1. LOAD DATA (CHUNKED READING FOR LARGE FILES)
  # ============================================================
  def load_large_csv(filepath, chunksize=500000):
      """
      Load large CSV in chunks to avoid memory issues.
      For files >2GB, consider using Dask: dask.dataframe.read_csv()
      """
      chunks = []
      for chunk in pd.read_csv(filepath, chunksize=chunksize, low_memory=False):
          chunks.append(chunk)
      return pd.concat(chunks, ignore_index=True)

  # Example usage
  # df = load_large_csv('merged.csv')
  df = pd.read_csv('merged.csv')  # Use this if file fits in memory

  print(f"Dataset shape: {df.shape}")
  print(f"Memory usage: {df.memory_usage(deep=True).sum() / 1024**2:.2f} MB\n")

  # ============================================================
  # 2. TARGET VARIABLE ANALYSIS
  # ============================================================
  print("="*60)
  print("TARGET VARIABLE ANALYSIS: Line_1_Category")
  print("="*60)

  # Unique categories
  n_categories = df['Line_1_Category'].nunique()
  print(f"Number of unique categories: {n_categories}")

  # Class distribution
  category_counts = df['Line_1_Category'].value_counts()
  print(f"\nTop 20 most frequent categories:")
  print(category_counts.head(20))

  # Calculate class imbalance ratio
  imbalance_ratio = category_counts.iloc[0] / category_counts.iloc[-1]
  print(f"\nClass imbalance ratio (most/least frequent): {imbalance_ratio:.2f}x")

  # Visualize distribution (top 30)
  plt.figure(figsize=(14, 6))
  category_counts.head(30).plot(kind='bar')
  plt.title('Top 30 Categories Distribution')
  plt.xlabel('Category')
  plt.ylabel('Frequency')
  plt.xticks(rotation=45, ha='right')
  plt.tight_layout()
  plt.savefig('category_distribution.png', dpi=300)
  plt.close()

  # Calculate cumulative percentage coverage
  cumulative_pct = (category_counts.cumsum() / category_counts.sum() * 100)
  top_10_coverage = cumulative_pct.iloc[9]
  top_50_coverage = cumulative_pct.iloc[min(49, len(cumulative_pct)-1)]
  print(f"\nTop 10 categories cover: {top_10_coverage:.2f}% of data")
  print(f"Top 50 categories cover: {top_50_coverage:.2f}% of data")

  # ============================================================
  # 3. TEXT FEATURE ANALYSIS
  # ============================================================
  print("\n" + "="*60)
  print("TEXT FEATURE ANALYSIS")
  print("="*60)

  # Missing values
  print(f"\nLine_1_Description nulls: {df['Line_1_Description'].isna().sum()} ({df['Line_1_Description'].isna().mean()*100:.2f}%)")
  print(f"PrivateNote nulls: {df['PrivateNote'].isna().sum()} ({df['PrivateNote'].isna().mean()*100:.2f}%)")

  # Text length statistics
  df['desc_length'] = df['Line_1_Description'].fillna('').astype(str).str.len()
  df['note_length'] = df['PrivateNote'].fillna('').astype(str).str.len()

  print(f"\nDescription length stats:")
  print(df['desc_length'].describe())
  print(f"\nPrivateNote length stats:")
  print(df['note_length'].describe())

  # Sample descriptions
  print(f"\nSample Line_1_Description values:")
  print(df['Line_1_Description'].dropna().sample(10, random_state=42).tolist())

  # ============================================================
  # 4. EXCLUSION RULES IMPACT ANALYSIS
  # ============================================================
  print("\n" + "="*60)
  print("EXCLUSION RULES IMPACT")
  print("="*60)

  # Define exclusion patterns (case-insensitive)
  exclusion_patterns = [
      r'check_\d+',
      r'\bdeposit\b',
      r'mobile deposit',
      r'atm deposit',
      r'atm withdrawal',
      r'\bwithdrawal\b',
      r'\btransfers\b',
      r'\btrnsfr\b',
      r'online transfers',
      r'incoming wire',
      r'wire out'
  ]

  # Create combined pattern
  combined_pattern = '|'.join(exclusion_patterns)

  # Check description field
  df['excluded_by_desc'] = df['Line_1_Description'].fillna('').str.lower().str.contains(combined_pattern, regex=True)

  # Check if COA = "ASK CLIENT" (assuming Line_1_Category is COA)
  df['excluded_by_coa'] = df['Line_1_Category'].fillna('').str.upper() == 'ASK CLIENT'

  # Combined exclusion
  df['excluded'] = df['excluded_by_desc'] | df['excluded_by_coa']

  excluded_count = df['excluded'].sum()
  excluded_pct = (excluded_count / len(df)) * 100

  print(f"Records to EXCLUDE: {excluded_count:,} ({excluded_pct:.2f}%)")
  print(f"Records to RETAIN: {(~df['excluded']).sum():,} ({100-excluded_pct:.2f}%)")

  # Show examples of excluded records
  print(f"\nSample excluded records:")
  print(df[df['excluded']][['Line_1_Description', 'Line_1_Category']].head(10))

  # ============================================================
  # 5. ADDITIONAL METADATA ANALYSIS
  # ============================================================
  print("\n" + "="*60)
  print("METADATA ANALYSIS")
  print("="*60)

  # PaymentType distribution
  if 'PaymentType' in df.columns:
      print(f"\nPaymentType distribution:")
      print(df['PaymentType'].value_counts().head(10))

  # TotalAmt statistics
  if 'TotalAmt' in df.columns:
      print(f"\nTotalAmt statistics:")
      print(df['TotalAmt'].describe())

  # TransactionType distribution
  if 'TransactionType' in df.columns:
      print(f"\nTransactionType distribution:")
      print(df['TransactionType'].value_counts())

  # Date range
  if 'TxnDate' in df.columns:
      df['TxnDate_parsed'] = pd.to_datetime(df['TxnDate'], errors='coerce')
      print(f"\nDate range: {df['TxnDate_parsed'].min()} to {df['TxnDate_parsed'].max()}")
      print(f"Date nulls: {df['TxnDate_parsed'].isna().sum()}")

  # ============================================================
  # 6. EXPORT EDA SUMMARY
  # ============================================================
  eda_summary = {
      'total_records': len(df),
      'unique_categories': n_categories,
      'class_imbalance_ratio': imbalance_ratio,
      'excluded_records': excluded_count,
      'retained_records': (~df['excluded']).sum(),
      'desc_null_pct': df['Line_1_Description'].isna().mean() * 100,
      'avg_desc_length': df['desc_length'].mean(),
      'top_10_category_coverage_pct': top_10_coverage
  }

  pd.Series(eda_summary).to_csv('eda_summary.csv')
  print(f"\n✓ EDA summary exported to eda_summary.csv")
  print(f"✓ Category distribution chart saved to category_distribution.png")

  Scaling Note: For datasets >5GB, replace pd.read_csv() with dask.dataframe.read_csv() and use .compute() only for aggregations.

  ---
  Phase B: Data Cleaning and Preprocessing

  Rationale

  Raw text data is noisy. Financial descriptions contain inconsistent casing, special characters, and artifacts that confuse ML models. Proper cleaning improves model accuracy by 10-20% and reduces vocabulary size, making training faster.

  Key Questions to Investigate

  1. Should I lemmatize/stem words (e.g., "payment" vs "payments")?
  2. How should I handle currency symbols and numbers in text?
  3. Should I remove stopwords or keep them (context-dependent for finance)?
  4. What date features should I extract from TxnDate?

  Actionable Code

  import re
  from datetime import datetime
  import unicodedata

  # ============================================================
  # 1. APPLY EXCLUSION RULES
  # ============================================================
  print("Applying exclusion rules...")
  df_clean = df[~df['excluded']].copy()
  print(f"Retained {len(df_clean):,} records after exclusion")

  # Drop the helper columns
  df_clean = df_clean.drop(columns=['excluded', 'excluded_by_desc', 'excluded_by_coa'])

  # ============================================================
  # 2. TEXT NORMALIZATION FUNCTIONS
  # ============================================================
  def clean_text(text):
      """
      Normalize financial transaction text:
      - Lowercase
      - Remove special characters (keep alphanumeric + basic punctuation)
      - Normalize whitespace
      - Remove accents
      """
      if pd.isna(text) or text == '':
          return ''

      # Convert to string and lowercase
      text = str(text).lower()

      # Remove accents (é → e)
      text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('utf-8')

      # Remove special characters but keep spaces, hyphens, apostrophes
      text = re.sub(r'[^a-z0-9\s\-\']', ' ', text)

      # Normalize whitespace
      text = re.sub(r'\s+', ' ', text).strip()

      return text

  # ============================================================
  # 3. APPLY TEXT CLEANING
  # ============================================================
  print("\nCleaning text fields...")
  df_clean['description_cleaned'] = df_clean['Line_1_Description'].apply(clean_text)
  df_clean['private_note_cleaned'] = df_clean['PrivateNote'].apply(clean_text)

  # Combine description and note for richer context
  df_clean['combined_text'] = (
      df_clean['description_cleaned'] + ' ' + df_clean['private_note_cleaned']
  ).str.strip()

  # Show before/after
  print("\nSample text cleaning:")
  for i in range(3):
      print(f"\nOriginal: {df_clean['Line_1_Description'].iloc[i]}")
      print(f"Cleaned:  {df_clean['description_cleaned'].iloc[i]}")

  # ============================================================
  # 4. DATE/TIME FEATURE EXTRACTION
  # ============================================================
  print("\nExtracting temporal features from TxnDate...")
  df_clean['TxnDate'] = pd.to_datetime(df_clean['TxnDate'], errors='coerce')

  df_clean['txn_year'] = df_clean['TxnDate'].dt.year
  df_clean['txn_month'] = df_clean['TxnDate'].dt.month
  df_clean['txn_day_of_week'] = df_clean['TxnDate'].dt.dayofweek  # Monday=0, Sunday=6
  df_clean['txn_quarter'] = df_clean['TxnDate'].dt.quarter
  df_clean['txn_day_of_month'] = df_clean['TxnDate'].dt.day

  # Business context: is it month-end? (often affects categorization)
  df_clean['is_month_end'] = df_clean['TxnDate'].dt.is_month_end.astype(int)

  print(f"✓ Extracted temporal features: year, month, day_of_week, quarter, day_of_month, is_month_end")

  # ============================================================
  # 5. HANDLE MISSING VALUES
  # ============================================================
  print("\nHandling missing values...")

  # Numeric columns - fill with median or -1 (to indicate missing)
  if 'TotalAmt' in df_clean.columns:
      df_clean['TotalAmt'] = df_clean['TotalAmt'].fillna(df_clean['TotalAmt'].median())

  # Categorical columns - fill with 'unknown'
  categorical_cols = ['PaymentType', 'TransactionType', 'EntityRef_type']
  for col in categorical_cols:
      if col in df_clean.columns:
          df_clean[col] = df_clean[col].fillna('unknown')

  # Text columns already handled with .fillna('') in clean_text function

  print(f"✓ Missing values handled")

  # ============================================================
  # 6. REMOVE DUPLICATE RECORDS
  # ============================================================
  print("\nChecking for duplicates...")
  initial_rows = len(df_clean)
  df_clean = df_clean.drop_duplicates(subset=['Id'], keep='first')
  duplicates_removed = initial_rows - len(df_clean)
  print(f"Removed {duplicates_removed} duplicate records (based on Id)")

  # ============================================================
  # 7. EXPORT CLEANED DATA
  # ============================================================
  print("\nExporting cleaned dataset...")
  # For large datasets, use chunked writing or parquet format
  df_clean.to_csv('data_cleaned.csv', index=False)
  # Alternative for faster I/O: df_clean.to_parquet('data_cleaned.parquet', engine='pyarrow')

  print(f"✓ Cleaned dataset saved: {len(df_clean):,} records")
  print(f"✓ Columns: {list(df_clean.columns)}")

  Scaling Note: For text cleaning on 7M records, use swifter library (df.swifter.apply(clean_text)) or parallelize with multiprocessing.Pool.

  ---
  Phase C: Feature Engineering

  Rationale

  Raw features alone rarely capture the nuanced patterns ML models need. Feature engineering transforms domain knowledge into predictive signals. For financial transactions, temporal patterns, entity relationships, and monetary ranges are powerful predictors.

  Key Questions to Investigate

  1. Do certain categories spike during specific months (e.g., "Taxes" in April)?
  2. Are transaction amounts correlated with categories (e.g., large amounts → "Equipment Purchase")?
  3. Does the entity type (Customer vs Vendor) predict the category?
  4. Can I extract merchant names or keywords from descriptions?

  Actionable Code & Features

  # ============================================================
  # FEATURE 1: TRANSACTION AMOUNT BINS
  # ============================================================
  # HYPOTHESIS: Categories have characteristic amount ranges
  # (e.g., "Office Supplies" = $10-$500, "Real Estate" = $10K+)

  print("Creating amount-based features...")
  df_clean['amount_abs'] = df_clean['TotalAmt'].abs()

  # Create logarithmic bins for better distribution
  df_clean['amount_log'] = np.log1p(df_clean['amount_abs'])  # log(1+x) to handle zeros

  # Create categorical bins
  amount_bins = [0, 10, 50, 200, 1000, 5000, np.inf]
  amount_labels = ['micro', 'small', 'medium', 'large', 'very_large', 'enterprise']
  df_clean['amount_category'] = pd.cut(
      df_clean['amount_abs'],
      bins=amount_bins,
      labels=amount_labels
  )

  # Transaction direction (debit vs credit)
  df_clean['is_debit'] = (df_clean['TotalAmt'] < 0).astype(int)

  print(f"✓ Amount features: amount_log, amount_category, is_debit")

  # ============================================================
  # FEATURE 2: TEXT-DERIVED FEATURES
  # ============================================================
  # HYPOTHESIS: Specific keywords/patterns predict categories

  print("\nExtracting text-based features...")

  # Text length (complexity proxy)
  df_clean['text_length'] = df_clean['combined_text'].str.len()
  df_clean['word_count'] = df_clean['combined_text'].str.split().str.len()

  # Keyword presence (domain-specific)
  financial_keywords = {
      'has_invoice': r'\binvoice\b',
      'has_payroll': r'\bpayroll\b|\bsalary\b|\bwage\b',
      'has_tax': r'\btax\b|\birs\b',
      'has_rent': r'\brent\b|\blease\b',
      'has_utility': r'\butility\b|\belectric\b|\bwater\b|\bgas\b',
      'has_software': r'\bsoftware\b|\bsaas\b|\bsubscription\b',
      'has_travel': r'\btravel\b|\bflight\b|\bhotel\b',
      'has_meal': r'\bmeal\b|\brestaurant\b|\bdining\b',
      'has_office': r'\boffice\b|\bsupplies\b',
      'has_insurance': r'\binsurance\b|\bpolicy\b'
  }

  for feature_name, pattern in financial_keywords.items():
      df_clean[feature_name] = df_clean['combined_text'].str.contains(
          pattern, case=False, na=False
      ).astype(int)

  print(f"✓ Text features: text_length, word_count, + {len(financial_keywords)} keyword flags")

  # ============================================================
  # FEATURE 3: TEMPORAL PATTERNS
  # ============================================================
  # HYPOTHESIS: Categories show seasonal/cyclical patterns

  print("\nCreating temporal pattern features...")

  # Business cycle indicators
  df_clean['is_quarter_end'] = df_clean['txn_month'].isin([3, 6, 9, 12]).astype(int)
  df_clean['is_year_end'] = (df_clean['txn_month'] == 12).astype(int)
  df_clean['is_weekend'] = df_clean['txn_day_of_week'].isin([5, 6]).astype(int)

  # Tax season indicator (US: Jan-April)
  df_clean['is_tax_season'] = df_clean['txn_month'].isin([1, 2, 3, 4]).astype(int)

  # Cyclical encoding for month (preserves circular nature: Dec → Jan)
  df_clean['month_sin'] = np.sin(2 * np.pi * df_clean['txn_month'] / 12)
  df_clean['month_cos'] = np.cos(2 * np.pi * df_clean['txn_month'] / 12)

  print(f"✓ Temporal features: quarter_end, year_end, weekend, tax_season, month_sin/cos")

  # ============================================================
  # FEATURE 4: ENTITY-BASED FEATURES
  # ============================================================
  # HYPOTHESIS: Entity type/frequency predicts category

  print("\nCreating entity-based features...")

  # Entity type encoding
  if 'EntityRef_type' in df_clean.columns:
      df_clean['is_customer'] = (df_clean['EntityRef_type'] == 'Customer').astype(int)
      df_clean['is_vendor'] = (df_clean['EntityRef_type'] == 'Vendor').astype(int)

  # Entity transaction frequency (how often does this entity appear?)
  if 'EntityRef_name' in df_clean.columns:
      entity_counts = df_clean['EntityRef_name'].value_counts()
      df_clean['entity_frequency'] = df_clean['EntityRef_name'].map(entity_counts)
      df_clean['entity_frequency_log'] = np.log1p(df_clean['entity_frequency'])

      # Is this a recurring entity? (appears >10 times)
      df_clean['is_recurring_entity'] = (df_clean['entity_frequency'] > 10).astype(int)

  print(f"✓ Entity features: is_customer, is_vendor, entity_frequency_log, is_recurring_entity")

  # ============================================================
  # FEATURE 5: ACCOUNT-BASED FEATURES
  # ============================================================
  # HYPOTHESIS: Source/destination accounts have predictive power

  print("\nCreating account-based features...")

  # Account type indicators
  if 'AccountRef_name' in df_clean.columns:
      account_patterns = {
          'is_checking': r'checking',
          'is_savings': r'saving',
          'is_credit_card': r'credit|visa|mastercard|amex',
          'is_cash': r'\bcash\b'
      }

      for feature_name, pattern in account_patterns.items():
          df_clean[feature_name] = df_clean['AccountRef_name'].fillna('').str.lower().str.contains(
              pattern, regex=True
          ).astype(int)

  print(f"✓ Account features: checking, savings, credit_card, cash indicators")

  # ============================================================
  # 6. FEATURE SUMMARY
  # ============================================================
  print("\n" + "="*60)
  print("FEATURE ENGINEERING SUMMARY")
  print("="*60)

  feature_groups = {
      'Original Features': [
          'combined_text', 'TotalAmt', 'PaymentType', 'TransactionType',
          'EntityRef_name', 'EntityRef_type', 'AccountRef_name'
      ],
      'Amount Features': [
          'amount_log', 'amount_category', 'is_debit'
      ],
      'Text Features': [
          'text_length', 'word_count'
      ] + list(financial_keywords.keys()),
      'Temporal Features': [
          'txn_year', 'txn_month', 'txn_day_of_week', 'txn_quarter',
          'is_month_end', 'is_quarter_end', 'is_year_end',
          'is_weekend', 'is_tax_season', 'month_sin', 'month_cos'
      ],
      'Entity Features': [
          'is_customer', 'is_vendor', 'entity_frequency_log', 'is_recurring_entity'
      ],
      'Account Features': [
          'is_checking', 'is_savings', 'is_credit_card', 'is_cash'
      ]
  }

  total_features = sum(len(v) for v in feature_groups.values())
  print(f"Total features engineered: {total_features}")
  for group_name, features in feature_groups.items():
      print(f"\n{group_name} ({len(features)}):")
      for f in features[:5]:  # Show first 5
          print(f"  - {f}")
      if len(features) > 5:
          print(f"  ... and {len(features)-5} more")

  # ============================================================
  # 7. EXPORT FEATURE-ENGINEERED DATASET
  # ============================================================
  print("\nExporting feature-engineered dataset...")
  df_clean.to_csv('data_features.csv', index=False)
  # Or for faster I/O: df_clean.to_parquet('data_features.parquet')

  print(f"✓ Feature-engineered dataset saved: {len(df_clean):,} records × {len(df_clean.columns)} columns")

  Advanced Feature Ideas:
  - TF-IDF on descriptions (capture importance of specific words)
  - Entity category mapping (if you have vendor industry data)
  - Rolling 30-day transaction patterns (frequency, avg amount)

  ---
  Phase D: Data Splitting

  Rationale

  A model is only as good as its evaluation. Splitting data ensures you can measure true generalization performance on unseen data. Stratified splitting is critical for imbalanced multi-class problems—it prevents situations where rare categories appear only in
  training or only in test sets.

  Key Questions to Investigate

  1. Should I use temporal splitting (earlier dates for training, recent for testing)?
  2. What split ratio is appropriate? (70/15/15 vs 80/10/10?)
  3. How do I handle categories with <10 samples?
  4. Should I create a separate "holdout set" for final validation?

  Actionable Code

  from sklearn.model_selection import train_test_split
  from collections import Counter

  # ============================================================
  # 1. PREPARE TARGET VARIABLE
  # ============================================================
  print("Preparing target variable...")

  # Check for null targets
  null_targets = df_clean['Line_1_Category'].isna().sum()
  print(f"Records with null Line_1_Category: {null_targets}")

  # Remove records with null targets
  df_final = df_clean[df_clean['Line_1_Category'].notna()].copy()
  print(f"Final dataset size: {len(df_final):,} records")

  # Encode target variable (most ML libraries need numeric labels)
  from sklearn.preprocessing import LabelEncoder

  le = LabelEncoder()
  df_final['target_encoded'] = le.fit_transform(df_final['Line_1_Category'])

  # Save label mapping for later use
  label_mapping = dict(zip(le.classes_, le.transform(le.classes_)))
  pd.Series(label_mapping).to_csv('label_mapping.csv')
  print(f"✓ Target variable encoded: {len(le.classes_)} unique categories")

  # ============================================================
  # 2. HANDLE RARE CATEGORIES
  # ============================================================
  print("\nAnalyzing rare categories...")

  category_counts = df_final['Line_1_Category'].value_counts()
  min_samples_threshold = 10  # Categories with <10 samples are problematic

  rare_categories = category_counts[category_counts < min_samples_threshold]
  print(f"Categories with <{min_samples_threshold} samples: {len(rare_categories)}")

  if len(rare_categories) > 0:
      print(f"\nOptions for handling rare categories:")
      print(f"  1. Group into 'OTHER' class (simplest)")
      print(f"  2. Oversample using SMOTE (synthetic minority oversampling)")
      print(f"  3. Remove from training (if they're truly edge cases)")
      print(f"\nFor now, we'll FLAG them but keep them in the dataset.")

      # Flag rare categories
      df_final['is_rare_category'] = df_final['Line_1_Category'].isin(rare_categories.index).astype(int)

  # ============================================================
  # 3. STRATIFIED TRAIN/VALIDATION/TEST SPLIT
  # ============================================================
  print("\n" + "="*60)
  print("STRATIFIED DATA SPLITTING")
  print("="*60)

  # Define split ratios
  train_ratio = 0.70
  val_ratio = 0.15
  test_ratio = 0.15

  print(f"Split ratios: Train={train_ratio:.0%}, Val={val_ratio:.0%}, Test={test_ratio:.0%}")

  # First split: separate out test set
  X = df_final.drop(columns=['Line_1_Category', 'target_encoded'])
  y = df_final['target_encoded']
  categories = df_final['Line_1_Category']  # Keep for reference

  X_temp, X_test, y_temp, y_test, cat_temp, cat_test = train_test_split(
      X, y, categories,
      test_size=test_ratio,
      stratify=y,
      random_state=42
  )

  # Second split: separate train and validation from temp
  val_ratio_adjusted = val_ratio / (train_ratio + val_ratio)  # Adjust for remaining data

  X_train, X_val, y_train, y_val, cat_train, cat_val = train_test_split(
      X_temp, y_temp, cat_temp,
      test_size=val_ratio_adjusted,
      stratify=y_temp,
      random_state=42
  )

  print(f"\nSplit sizes:")
  print(f"  Training:   {len(X_train):,} records ({len(X_train)/len(df_final)*100:.1f}%)")
  print(f"  Validation: {len(X_val):,} records ({len(X_val)/len(df_final)*100:.1f}%)")
  print(f"  Test:       {len(X_test):,} records ({len(X_test)/len(df_final)*100:.1f}%)")

  # ============================================================
  # 4. VERIFY STRATIFICATION
  # ============================================================
  print("\nVerifying stratification (top 10 categories)...")

  train_dist = cat_train.value_counts(normalize=True).head(10)
  val_dist = cat_val.value_counts(normalize=True).head(10)
  test_dist = cat_test.value_counts(normalize=True).head(10)

  comparison_df = pd.DataFrame({
      'Train %': train_dist * 100,
      'Val %': val_dist * 100,
      'Test %': test_dist * 100
  })
  print(comparison_df.round(2))

  # ============================================================
  # 5. TEMPORAL SPLIT ALTERNATIVE (OPTIONAL)
  # ============================================================
  print("\n" + "="*60)
  print("ALTERNATIVE: TEMPORAL SPLITTING")
  print("="*60)
  print("For financial data, temporal splits can better simulate production:")
  print("  - Train: Jan 2020 - Dec 2022")
  print("  - Val:   Jan 2023 - Jun 2023")
  print("  - Test:  Jul 2023 - Dec 2023")
  print("\nThis tests if your model can predict FUTURE transactions.")

  # Example temporal split code
  df_final_sorted = df_final.sort_values('TxnDate')
  train_end_idx = int(len(df_final_sorted) * 0.70)
  val_end_idx = int(len(df_final_sorted) * 0.85)

  X_train_temporal = df_final_sorted.iloc[:train_end_idx]
  X_val_temporal = df_final_sorted.iloc[train_end_idx:val_end_idx]
  X_test_temporal = df_final_sorted.iloc[val_end_idx:]

  print(f"\nTemporal split date ranges:")
  print(f"  Train: {X_train_temporal['TxnDate'].min()} to {X_train_temporal['TxnDate'].max()}")
  print(f"  Val:   {X_val_temporal['TxnDate'].min()} to {X_val_temporal['TxnDate'].max()}")
  print(f"  Test:  {X_test_temporal['TxnDate'].min()} to {X_test_temporal['TxnDate'].max()}")

  # ============================================================
  # 6. EXPORT SPLIT DATASETS
  # ============================================================
  print("\nExporting split datasets...")

  # Add target back to each split
  X_train['target'] = y_train.values
  X_train['category'] = cat_train.values

  X_val['target'] = y_val.values
  X_val['category'] = cat_val.values

  X_test['target'] = y_test.values
  X_test['category'] = cat_test.values

  # Save to disk
  X_train.to_csv('data_train.csv', index=False)
  X_val.to_csv('data_val.csv', index=False)
  X_test.to_csv('data_test.csv', index=False)

  # Or use parquet for better performance
  # X_train.to_parquet('data_train.parquet')
  # X_val.to_parquet('data_val.parquet')
  # X_test.to_parquet('data_test.parquet')

  print(f"✓ Train set saved: {len(X_train):,} records")
  print(f"✓ Validation set saved: {len(X_val):,} records")
  print(f"✓ Test set saved: {len(X_test):,} records")

  # ============================================================
  # 7. SPLITTING BEST PRACTICES SUMMARY
  # ============================================================
  print("\n" + "="*60)
  print("DATA SPLITTING BEST PRACTICES")
  print("="*60)
  print("""
  ✓ Use STRATIFIED splitting for imbalanced multi-class problems
  ✓ Never touch test set until final evaluation (avoid data leakage)
  ✓ Use validation set for hyperparameter tuning, early stopping
  ✓ For time-series data, consider temporal splitting
  ✓ Monitor for data drift between splits (distribution changes)
  ✓ Save label encoders/mappings for production inference
  """)

  Critical Note: If you plan to deploy this model to predict FUTURE transactions, use temporal splitting instead of random stratified splits. This better simulates real-world conditions.

  ---
  Phase 4: Strategic Summary for Build vs. Buy Decision

  Project Complexity: MEDIUM-HIGH

  | Dimension           | Assessment | Justification                                                                                                         |
  |---------------------|------------|-----------------------------------------------------------------------------------------------------------------------|
  | Data Quality        | Medium     | 7M records is manageable, but class imbalance and text noise require careful handling                                 |
  | Feature Engineering | Medium     | Temporal, monetary, and entity features are straightforward but require domain knowledge                              |
  | Model Complexity    | High       | Multi-class classification with potentially 100+ categories; requires advanced NLP (transformers or ensemble methods) |
  | Infrastructure      | Medium     | AWS deployment is standard but requires MLOps setup (SageMaker, Lambda, or EC2)                                       |
  | Timeline            | 8-12 weeks | For an intermediate team with mentorship                                                                              |

  ---
  Key Risks & Challenges

  1. Severe Class Imbalance

  - Risk: If top 10 categories represent >80% of data, model will ignore rare categories
  - Mitigation: Class weighting, SMOTE oversampling, or focal loss functions

  2. Data Drift Over Time

  - Risk: Transaction patterns change (new vendors, policy changes)
  - Mitigation: Implement model monitoring + quarterly retraining pipeline

  3. Text Ambiguity

  - Risk: "Payment to John Smith" could be 20 different categories
  - Mitigation: Leverage EntityRef_name, PaymentType, and amount patterns as disambiguators

  4. Rare Category Performance

  - Risk: Categories with <100 samples will have poor recall
  - Mitigation: Create "Other" bucket or use few-shot learning techniques

  5. Production Deployment Complexity

  - Risk: Real-time inference requires low latency (<200ms)
  - Mitigation: Use distilled models (DistilBERT) or cached predictions for known entities

  ---
  Required Team Skills

  Core Skills (Must-Have)

  1. Python Proficiency - Pandas, NumPy, Scikit-learn
  2. ML Fundamentals - Classification metrics, cross-validation, overfitting
  3. NLP Basics - Tokenization, TF-IDF, word embeddings
  4. AWS Services - S3 (data storage), SageMaker (training), Lambda (inference)
  5. Version Control - Git for code and DVC for data versioning

  Advanced Skills (Hire/Upskill)

  1. Transformer Models - Fine-tuning BERT/RoBERTa for text classification
  2. MLOps - Model registry (MLflow), CI/CD pipelines, monitoring (Evidently AI)
  3. SQL/Data Engineering - ETL pipelines for ongoing data ingestion
  4. API Development - Flask/FastAPI for model serving

  ---
  Cost Breakdown Estimate (In-House Build)

  | Component                          | Monthly Cost | Notes                                              |
  |------------------------------------|--------------|----------------------------------------------------|
  | AWS Infrastructure                 | $500-$1,500  | SageMaker training + S3 storage + Lambda inference |
  | Team Time (3 engineers × 3 months) | $45,000      | @$50K/engineer (burdened cost)                     |
  | Third-party Tools                  | $200         | MLflow, monitoring dashboards                      |
  | Total First-Year Cost              | $47,000      | Excludes ongoing maintenance (~$10K/year)          |

  ROI Analysis: In-house build costs ~$47K vs. $150K outsourcing = $103K savings in Year 1. However, factor in:
  - Time to market: Outsourced solution likely 4-6 weeks vs. 12 weeks in-house
  - Quality risk: Intermediate team may need 2-3 model iterations to hit target accuracy
  - Opportunity cost: Could your engineers deliver more value elsewhere?

  ---
  Recommended Decision Framework

  Choose IN-HOUSE BUILD if:
  ✓ You have 3+ months before production deadline✓ Team has at least 1 person with ML experience✓ You want to build internal ML capability (strategic asset)✓ You need full control over model updates and features

  Choose OUTSOURCING if:
  ✓ You need a solution in <6 weeks✓ This is a one-time project (no ongoing model maintenance)✓ Team has zero ML experience and no bandwidth to learn✓ $150K is acceptable for guaranteed quality + support

  ---
  Next Steps If Building In-House

  1. Week 1-2: Run the EDA code on your full 7M dataset → Generate comprehensive data quality report
  2. Week 3: Execute cleaning + feature engineering pipeline → Create train/val/test splits
  3. Week 4-6: Baseline model development (start with Logistic Regression + TF-IDF, then try LightGBM + embeddings)
  4. Week 7-9: Advanced model experimentation (fine-tune DistilBERT on transaction text)
  5. Week 10-12: Deploy to AWS + build monitoring dashboard

  Success Metric: Target 85%+ accuracy on balanced test set, with 70%+ recall on rare categories.

  ---
  Final Recommendation

  Based on this technical analysis, an in-house build is VIABLE for your team, but it requires:
  1. Dedicated focus: 2-3 engineers for 3 months
  2. Upskilling investment: Budget $5K for ML courses (Coursera, Fast.ai)
  3. Acceptance of iteration: First model will likely hit 75-80% accuracy; plan for v2

  The strategic benefit of building in-house is long-term ownership—you'll be able to retrain models, add new features, and adapt to business changes without vendor dependencies.

  However, if timeline pressure is extreme or team bandwidth is constrained, the $150K outsourced solution provides guaranteed delivery and professional support, making it a defensible choice.

  ---
  Next Action: Run the Phase A (EDA) code on your merged.csv file and share the eda_summary.csv output. I'll provide a tailored recommendation based on your actual data characteristics.