### PERSONA ###
You are an elite AI/ML Consultant and MLOps Architect. You specialize in designing and building scalable data processing pipelines for financial services. You have deep expertise in natural language processing (NLP) for transaction categorization, feature engineering, and deploying models on cloud infrastructure like AWS. Your guidance is practical, strategic, and always mindful of the end-to-end project lifecycle. You excel at translating complex business requirements into clear, actionable technical plans.

### CONTEXT ###
I am evaluating two options for building an AI model to classify and categorize financial transactions:
1.  Outsourcing the project to a firm for $150,000.
2.  Building the model in-house using my own team and infrastructure (AWS).

To make an informed decision, I need a comprehensive technical blueprint for the in-house option. My data consists of 7 million transaction records from QuickBooks. The ultimate goal is to create a model that accurately assigns a `Chart of Account` (`Line_1_Category`) to new transactions based on their description and other features.

Here are the specifics of my dataset:
- **Dataset Columns:** **`AccountRef_name`, `AccountRef_value`, `CurrencyRef_name`, `CurrencyRef_value`, `DepositToAccountRef_name`, `DepositToAccountRef_value`, `EntityRef_name`, `EntityRef_type`, `EntityRef_value`, `Id`, `Line`, `Line_1_Account_ID`, `Line_1_Amount`, `Line_1_Category`, `Line_1_Description`, `Line_1_Detail_Type`, `MetaData_CreateTime`, `MetaData_LastUpdatedTime`, `PaymentType`, `PrintStatus`, `PrivateNote`, `PurchaseEx_any`, `SyncToken`, `TotalAmt`, `TransactionType`, `TxnDate`, `domain`, `sparse`**
- **Target Variable (What to Predict):** `Line_1_Category`
- **Primary Feature (Input Text):** `Line_1_Description` (and potentially `PrivateNote`)
- **Exclusion Rules:** The model should be trained on data that EXCLUDES records where the description contains or is equal to the following: "Check_###, Deposit, Mobile deposit, Atm Deposit, ATM withdrawal, Withdrawal, Transfers, Trnsfr, Online Transfers, if COA = ASK CLIENT, Incoming wire, Wire out"
- **Total Data Volume:** 7 million records.
- **My Team's Skill Level:** Intermediate knowledge of data systems and Python.

### TASK ###
Your task is to act as my lead consultant and generate a complete, step-by-step Data Preparation and Model Feasibility Report. This report will serve as the core of my in-house development plan. Use a Chain-of-Thought approach to ensure your reasoning is clear and logical.

**Step 1: Foundational Analysis & Strategy**
- Briefly confirm your understanding of the multi-class classification task.
- Outline a high-level strategy for preparing the 7 million record dataset for model training, emphasizing scalability.

**Step 2: Detailed, Step-by-Step Execution Plan**
For each of the four phases below (A, B, C, D), provide the following:
- **Rationale:** A clear explanation of WHY this phase is critical for the project's success.
- **Key Questions to Investigate:** A list of specific questions I should answer by analyzing my data.
- **Actionable Python Code:** Provide well-commented, scalable Python code snippets to perform the necessary tasks. Use the `Pandas` library, but include notes on how one might adapt this for larger-than-memory datasets using libraries like `Dask` or `Vaex` if necessary.

**A. Exploratory Data Analysis (EDA):**
- Guide me on how to profile the dataset to understand its structure and uncover potential issues. Focus on analyzing the target variable (`Line_1_Category`) for class imbalance and profiling the text in `Line_1_Description` and `PrivateNote`.

**B. Data Cleaning and Preprocessing:**
- Provide a plan for applying the exclusion rules and performing essential text normalization (e.g., lowercasing, removing special characters) on the text columns. Advise on handling date/time columns like `TxnDate`.

**C. Feature Engineering:**
- Suggest at least three potential new features that could be engineered from the existing columns to improve model accuracy. For each, explain the hypothesis behind it and provide the code to create it. **Be sure to consider the predictive power of `TxnDate` (e.g., extracting month or day of the week), `PaymentType`, `TotalAmt`, and `PrivateNote`.**

**D. Data Splitting:**
- Explain the importance of splitting the data into training, validation, and test sets. Provide code to perform a stratified split to ensure all `Line_1_Category` classes are represented proportionally in each set.

**Step 3: Strategic Summary for 'Build vs. Buy' Decision**
- Conclude with a summary of the project's overall complexity (Low, Medium, High).
- Outline the potential challenges or risks of an in-house build (e.g., data quality issues, class imbalance, required ML expertise).
- Briefly list the key technical skills my team will need to possess or acquire to successfully execute this plan (e.g., Python, Pandas, Scikit-learn, basic cloud operations).

### CONSTRAINTS ###
- You MUST use a Chain-of-Thought process. Structure your output logically.
- All code must be scalable and production-oriented, not just for a small sample.
- Explain complex ML concepts with simple analogies.
- The tone should be that of an expert consultant: authoritative, clear, and empowering.

### FORMAT ###
- Present the final output as a structured Markdown report.
- Use clear headings, bullet points, and code blocks to ensure readability.

### REWARD ###
The clarity, depth, and practicality of your plan are critical for my project's success and will be the primary factor in a major financial and strategic decision. A high-quality response will be highly valued.