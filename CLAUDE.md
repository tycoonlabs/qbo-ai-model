# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# CRITICAL: Always use UV for package management

**Package Management:**
- Install packages: `uv pip install <package>`
- Create venv: `uv venv`

**Running Scripts:**
Since this is a scripts-based project (not a Python package), activate the venv first:
```bash
source .venv/bin/activate  # Activate venv
python scripts/script_name.py  # Run script
```

Do NOT use `uv run python` - it expects a package structure we don't have.

## Project Overview

This repository contains a machine learning feasibility study for classifying QuickBooks financial transactions into Chart of Account categories. The project analyzes 7.3M transaction records to evaluate build vs. buy decisions for an AI categorization model.

**Key Challenge:** Extreme multi-class classification with 35,824 unique categories, severe class imbalance (6,573:1 ratio), and long-tail distribution (top 10 categories = 17.5% of data).

## Repository Structure

```
qbo-ai-model/
├── merged.csv                          # 6.3GB dataset with 7.3M transaction records
├── qbo_10K_sample_original.csv         # 10K sample for quick exploration
├── eda_analysis.py                     # Main EDA script for analyzing full dataset
├── eda_results.json                    # Cached analysis results from full dataset
├── BUILD_VS_BUY_RECOMMENDATION.md      # Primary deliverable: comprehensive feasibility report
├── data-prep-report.md                 # Technical data preparation guide
└── .claude/
    └── commands/
        └── evalute-data.md             # Slash command for generating ML feasibility analysis
```

## Data Schema

**Source:** QuickBooks transaction exports (CSV format, 28 columns)

**Key Columns:**
- `Line_1_Category` - Target variable (Chart of Account category to predict)
- `Line_1_Description` - Primary text feature for classification (avg 39 chars)
- `PrivateNote` - Secondary text feature (avg 135 chars, 11.4% missing)
- `TotalAmt` - Transaction amount ($-102 to $1.2M, high variance)
- `TxnDate` - Transaction date (Sep 2001 - Aug 2025)
- `PaymentType` - Cash, CreditCard, Check, etc.
- `EntityRef_name` - Vendor/customer name (51% missing)
- `TransactionType` - Purchase, Deposit, etc.

**Data Quality Issues:**
- 12% duplicate records
- 51% missing `TxnDate` and `EntityRef_name`
- Inconsistent category naming ("Meals & Entertainment" vs "Meals and entertainment")
- Numeric categories suggesting data entry errors ("100.0", "25.0", "500.0")

## Running Analysis Scripts

### Environment Setup (Using UV)

```bash
# Install UV package manager
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create and activate virtual environment
uv venv
source venv/bin/activate  # macOS/Linux
# OR: venv\Scripts\activate  # Windows

# Install dependencies
uv pip install pandas numpy scikit-learn lightgbm transformers torch
```

### Run Full EDA on 7.3M Dataset

```bash
# Analyzes ~1M sampled records from merged.csv
# Outputs: eda_results.json (6KB JSON with statistics)
# Runtime: ~5-10 minutes depending on system
python eda_analysis.py
```

**What it analyzes:**
- Target variable distribution (35,824 categories)
- Class imbalance metrics
- Exclusion rules impact (filters checks, deposits, withdrawals, "Ask Client")
- Text feature quality (missing values, length statistics)
- Metadata patterns (date ranges, transaction types, amounts)
- Data quality issues (duplicates, missing columns)

### Understanding the Exclusion Rules

The model excludes transactions matching these patterns (see `.claude/commands/evalute-data.md`):
- Description contains: "Check_###", "Deposit", "ATM Withdrawal", "Wire Transfer", etc.
- Category equals: "Ask Client" or "ASK CLIENT"

**Impact:** ~12.5% of records excluded, leaving 87.5% for model training

## Key Analysis Results

From `eda_results.json` (cached from last run):

```json
{
  "target_variable": {
    "unique_categories": 35824,           // Extremely high cardinality
    "class_imbalance_ratio": 6573.0,      // Most frequent / least frequent
    "cumulative_coverage": {
      "top_10_categories": 17.51,         // Only 17.5% of data!
      "top_100_categories": 45.47         // Still under 50%
    }
  },
  "exclusion_analysis": {
    "retention_percentage": 87.53         // 87.5% retained after filters
  },
  "data_quality": {
    "duplicate_percentage": 11.96         // 12% duplicates found
  }
}
```

**Interpretation:** This is not a standard multi-class classification problem. It requires advanced techniques like hierarchical classification, transformer models (BERT/DistilBERT), or a recommendation/ranking approach.

## Strategic Recommendations

The `BUILD_VS_BUY_RECOMMENDATION.md` report evaluates three options:

1. **Full In-House Build:** $169K, 6-9 months, HIGH risk
2. **Full Outsource:** $150K initial + $80-160K/year ongoing, MEDIUM risk
3. **Hybrid MVP (RECOMMENDED):** $40K for 3-month MVP covering top 500 categories, LOW risk

**Key Decision:** Start with simplified MVP focusing on ~500 consolidated categories that cover 90% of data, then evaluate whether to scale in-house or outsource advanced features.

## ML Architecture Considerations

Given the extreme multi-class problem, the recommended architecture is:

```
Stage 1: High-Frequency Classifier (Top 500 categories)
  → TF-IDF + LightGBM baseline (70% accuracy target)
  → Fine-tuned DistilBERT ensemble (75-80% accuracy target)

Stage 2: Rare Category Handler
  → Similarity search for categories 501-2000
  → Return top-5 suggestions for manual review

Stage 3: Fallback
  → Flag as "Ask Client" with confidence scores
```

## Development Workflow

### Quick EDA on Sample Data
```bash
# Use 10K sample for rapid exploration
python -c "
import pandas as pd
df = pd.read_csv('qbo_10K_sample_original.csv')
print(f'Shape: {df.shape}')
print(f'Categories: {df[\"Line_1_Category\"].nunique()}')
print(df[\"Line_1_Category\"].value_counts().head(10))
"
```

### Category Consolidation Process
To reduce 35,824 → ~500 categories:
1. Export unique categories: `python eda_analysis.py` (see results in JSON)
2. Create `category_mapping.csv` with columns: `original_category`, `consolidated_category`, `category_group`
3. Use fuzzy matching (Python `fuzzywuzzy`) for automated consolidation
4. Manual review top 1,000 categories with domain experts

### Baseline Model Template
See `BUILD_VS_BUY_RECOMMENDATION.md` Section 8.3 for complete LightGBM baseline code.

```python
# Key steps:
# 1. Load data and apply category mapping
# 2. TF-IDF on combined text (description + private note)
# 3. Add metadata features (amount, date, payment type)
# 4. Train LightGBM with stratified split
# 5. Evaluate with classification_report (macro avg F1-score)
```

## Common Tasks

### Update EDA Results
```bash
# Re-run analysis if merged.csv changes
python eda_analysis.py
# Check eda_results.json for updated statistics
```

### Generate New Feasibility Report
```bash
# Use the slash command (requires Claude Code)
/evalute-data
```

### Validate Data Quality
```python
import pandas as pd
import json

# Load cached results
with open('eda_results.json') as f:
    results = json.load(f)

# Check critical metrics
print(f"Unique categories: {results['target_variable']['unique_categories']}")
print(f"Class imbalance: {results['target_variable']['class_imbalance_ratio']}:1")
print(f"Top 10 coverage: {results['target_variable']['cumulative_coverage']['top_10_categories']}%")
```

## Critical Context for ML Development

1. **Don't try to classify all 35,824 categories** - This is computationally infeasible and unnecessary. Focus on top 500 categories covering 90% of data.

2. **Category consolidation is essential** - Similar categories like "Meals & Entertainment", "Meals and entertainment", "M&E" must be merged. Budget 2-3 weeks for this manual work.

3. **Expect 75% accuracy, not 95%** - Due to extreme class imbalance and ambiguous descriptions ("Payment to John Smith" could be 20 categories), achievable accuracy is 75-80% top-1, or 85-90% top-5.

4. **Use pre-trained models** - Don't train embeddings from scratch. Fine-tune DistilBERT or use sentence-transformers for text features.

5. **Temporal splitting recommended** - For production deployment, use temporal train/test splits (e.g., 2020-2023 train, 2024 test) rather than random splits, since you want to predict future transactions.

## Project Context

This is a feasibility study and decision-support project, not active model development. The deliverables are:
- Comprehensive data analysis (EDA)
- Technical feasibility assessment
- Build vs. buy recommendation with cost/timeline estimates
- Implementation roadmap for MVP approach

**No model training code exists yet** - this repository contains analysis and planning artifacts only.

## Slash Commands

### `/evalute-data`
Generates a comprehensive ML feasibility report with:
- Data analysis findings
- Technical complexity assessment
- Build vs. buy options comparison
- Implementation roadmap with code examples
- Cost/timeline estimates

See `.claude/commands/evalute-data.md` for the full prompt template.
