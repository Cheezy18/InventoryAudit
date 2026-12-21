# QSR Inventory Audit and Anomaly Detection System

A Python-based inventory auditing system designed for Quick Service Restaurants (QSR) to identify discrepancies between system-calculated stock and actual physical inventory. The system analyzes inventory transactions, detects anomalies, identifies possible causes of stock mismatches, and generates detailed audit reports.

## Problem Statement

QSR stores maintain inventory records based on purchases, consumption, wastage, returns, and other stock movements. However, the calculated stock in the inventory system may differ from the actual physical stock.

This project aims to identify such discrepancies, detect unusual inventory movements, and suggest possible reasons to help store managers investigate and resolve inventory mismatches.

## Key Features

- **Expected Stock Calculation:** Calculates expected inventory using opening stock, incoming transactions, and outgoing transactions.
- **Stock Reconciliation:** Compares calculated stock against actual physical stock to identify shortages and surpluses.
- **Duplicate Transaction Detection:** Identifies duplicate transaction IDs and potentially duplicated transaction records.
- **Data Validation:** Validates transaction types, quantities, dates, required fields, and stock records.
- **Unit Conversion:** Standardizes compatible measurement units such as KG, G, MG, L, ML, and PCS.
- **Negative Stock Detection:** Identifies situations where outgoing transactions exceed available inventory.
- **Unusual Consumption Detection:** Uses a historical median-based threshold to identify unusually high consumption transactions.
- **Inventory Anomaly Detection:** Identifies unknown inventory items and items without transaction history.
- **Wastage and Loss Analysis:** Tracks recorded wastage, damaged stock, expired inventory, and theft entries.
- **Severity Classification:** Categorizes identified issues into HIGH, MEDIUM, and LOW severity levels.
- **Mismatch Reporting:** Generates detailed reports with possible reasons and recommended corrective actions.

## Technologies Used

- Python
- JSON
- Logging
- Git & GitHub
- Docker

## Project Structure

```text
InventoryAudit/
│
├── main.py
├── transactions.json
├── physical_stock.json
├── mismatch_report.json
├── inventory_audit.log
├── Dockerfile
├── .dockerignore
├── requirements.txt
├── README.md
└── .gitignore
```

## Input Files

### 1. transactions.json

Contains inventory transaction records.

Example:

```json
[
  {
    "id": "T001",
    "item": "Chicken",
    "type": "PURCHASE",
    "quantity": 50,
    "unit": "KG",
    "date": "2026-12-10"
  },
  {
    "id": "T002",
    "item": "Chicken",
    "type": "CONSUMPTION",
    "quantity": 10,
    "unit": "KG",
    "date": "2026-12-10"
  }
]
```

Supported transaction types:

| Incoming Transactions | Outgoing Transactions |
|---|---|
| PURCHASE | CONSUMPTION |
| RETURN_IN | WASTAGE |
| ADJUSTMENT_IN | RETURN_OUT |
| | DAMAGE |
| | EXPIRED |
| | THEFT |
| | ADJUSTMENT_OUT |

### 2. physical_stock.json

Contains opening stock and actual physical stock quantities.

Example:

```json
[
  {
    "item": "Chicken",
    "opening": 100,
    "physical": 135,
    "unit": "KG"
  }
]
```

## Stock Calculation Logic

Expected stock is calculated using:

**Expected Stock = Opening Stock + Incoming Transactions − Outgoing Transactions**

The difference between physical stock and expected stock is calculated as:

**Difference = Physical Stock − Expected Stock**

Based on the difference:

- Negative difference: Possible stock shortage or loss.
- Positive difference: Stock surplus.
- Zero difference: No stock discrepancy.

## Unusual Consumption Detection

The system uses a median-based statistical approach to detect unusually high consumption.

1. Collect consumption transactions for each inventory item.
2. Require at least three valid consumption records.
3. Calculate the historical median consumption.
4. Calculate the threshold:

   `Threshold = max(Median × 2, 1.0)`

5. Flag individual consumption transactions exceeding the threshold as unusual.

This approach helps identify potential overconsumption, incorrect transaction entries, or unusual kitchen usage.

## Severity Classification

Identified discrepancies are classified based on their severity.

| Severity | Description |
|---|---|
| HIGH | Major stock discrepancies, negative stock, invalid records, or unusual consumption |
| MEDIUM | Stock shortages, surpluses, duplicate transactions, or other anomalies |
| LOW | Missing transaction history, date issues, or informational unit conversions |

## Output Reports

The system generates the following outputs:

**1. mismatch_report.json**

A structured report containing:

- Issue number and description
- Inventory item
- Expected stock
- Physical stock
- Stock difference
- Severity level
- Possible reason
- Recommended corrective action

**2. inventory_audit.log**

Maintains application logs, including audit execution details, warnings, and errors.

**3. Console Report**

Displays a detailed inventory audit report and severity summary directly in the terminal.

## How to Run Using Python

### Prerequisites

- Python 3.x
- Git (optional, for repository management)

### Installation

Clone the repository:

```bash
git clone https://github.com/Cheezy18/InventoryAudit.git
```

Navigate to the project directory:

```bash
cd InventoryAudit
```

### Execution

Place `transactions.json` and `physical_stock.json` in the project directory.

Run the Python program:

```bash
python main.py
```

The program will analyze the inventory records, display the mismatch report, and generate `mismatch_report.json` and `inventory_audit.log`.

## Docker Implementation

The project is containerized using Docker to provide a consistent environment for running the inventory audit application.

### Prerequisites

- Docker Desktop
- Docker Engine
- WSL 2 (for Windows users using the WSL 2 backend)

### Docker Files

**1. Dockerfile**

Defines the instructions required to build the application image.

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY transactions.json .
COPY physical_stock.json .

CMD ["python", "main.py"]
```

**2. .dockerignore**

Excludes unnecessary files and directories from the Docker build context.

```text
__pycache__/
*.pyc
.git/
.gitignore
```

**3. requirements.txt**

The application currently uses Python standard-library modules, so no external Python packages are required. The file is kept empty.

### Build Docker Image

Run the following command from the project directory:

```bash
docker build -t inventory-audit .
```

This builds a Docker image named `inventory-audit`.

### Run Docker Container

Run the application inside a Docker container:

```bash
docker run --name inventory-container inventory-audit
```

The container executes `main.py` and displays the inventory audit report in the terminal.

### Docker Volume Mounting

A bind mount connects the local project directory to the `/app` directory inside the container.

Run the following command in Windows PowerShell:

```powershell
docker run --name inventory-container -v "${PWD}:/app" inventory-audit
```

This allows the container to access the project files and persist generated output files in the local project directory.

The generated `mismatch_report.json` and `inventory_audit.log` can therefore be accessed directly from the host machine.

### Environment Variables

Environment variables can be passed to a Docker container during execution.

```powershell
docker run --name inventory-container `
  -e APP_NAME=InventoryAudit `
  -e APP_ENV=Production `
  -v "${PWD}:/app" `
  inventory-audit
```

The variables `APP_NAME` and `APP_ENV` demonstrate Docker runtime environment configuration. The current Python application does not read or use these variables.

### Verify Container Configuration

Inspect the container configuration:

```bash
docker inspect inventory-container
```

Check the container status:

```bash
docker ps -a
```

Verify generated files in PowerShell:

```powershell
Test-Path .\mismatch_report.json
Test-Path .\inventory_audit.log
```

A `True` result confirms that the files exist in the local project directory.

**Note:** This application is a batch-processing program. The container exits after completing the inventory audit. An exit code of `0` indicates successful execution.

## Possible Causes of Inventory Discrepancies

The system suggests possible causes such as:

- Missing purchase or consumption entries
- Duplicate transaction records
- Unrecorded kitchen wastage
- Spoilage and expired inventory
- Damaged stock
- Incorrect opening stock
- Unauthorized stock removal
- Incorrect measurement units
- Data entry errors

The suggested reasons are potential explanations and should be verified through further investigation.

## Future Enhancements

- Integration with POS and supplier invoice systems.
- Daily consumption analysis based on historical trends.
- Recipe-based theoretical consumption comparison.
- Chronological stock balance validation.
- Batch-level inventory and expiry tracking.
- Multi-store inventory monitoring.
- Interactive inventory audit dashboard.
- Advanced statistical anomaly detection.

## Author

**Selvaraghavan S**

GitHub: [@Cheezy18](https://github.com/Cheezy18)

---

*This project was developed to improve inventory accuracy, identify stock inconsistencies, and support better inventory management in Quick Service Restaurant operations.*