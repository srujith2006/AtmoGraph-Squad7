# AtmoGraph – Backend Development

## 1. Project Overview

AtmoGraph is a graph-based global supply-chain analysis project designed to represent supply-chain entities, identify disruptions, and analyze relationships between different entities using Neo4j.

The backend is developed using Python and Neo4j AuraDB. It supports automated data ingestion, JSON validation, entity identification, relationship creation, duplicate detection, dynamic dataset discovery, and risk information management.

**Branch:** `Srujith-backend`  
**Role:** Backend Developer

---

## 2. Technologies Used

- **Python** – Backend development and data processing
- **Neo4j AuraDB** – Graph database
- **Cypher** – Graph queries and relationship management
- **JSON** – Data exchange between NLP processing and backend
- **unittest** – Offline regression testing
- **Git & GitHub** – Version control and collaboration

---

## 3. Project Structure

```text
AtmoGraph-Squad7/
│
├── backend/
│   ├── data/
│   │   ├── articles/
│   │   │   ├── team_output.json
│   │   │   └── test_no_ids.json
│   │   │
│   │   ├── incoming/
│   │   │   ├── article_dataset.json
│   │   │   ├── team_dataset.json
│   │   │   └── team_output_test.json
│   │   │
│   │   └── mock_supply_chain.json
│   │
│   ├── database/
│   │   ├── article_ingest.py
│   │   ├── connection.py
│   │   └── ingest.py
│   │
│   ├── tests/
│   │   └── test_dynamic_ingest.py
│   │
│   ├── utils/
│   │   └── json_validator.py
│   │
│   └── requirements.txt
│
├── .env
├── .gitignore
└── README.md
```

### Directory Responsibilities

| Directory/File | Purpose |
|---|---|
| `database/connection.py` | Establishes and verifies Neo4j connectivity |
| `database/ingest.py` | Handles initial supply-chain graph ingestion |
| `database/article_ingest.py` | Handles article validation, processing, and Neo4j ingestion |
| `utils/json_validator.py` | Validates article JSON structures and records |
| `tests/test_dynamic_ingest.py` | Contains offline regression tests |
| `data/articles/` | Stores the main dataset and reusable test fixtures |
| `data/incoming/` | Receives dynamically generated JSON datasets |
| `data/mock_supply_chain.json` | Initial mock supply-chain dataset |
| `requirements.txt` | Python dependency list |
| `.env` | Stores local database credentials |

**Git tracking note:** The incoming directory is used for locally received or generated datasets. Temporary incoming JSON files should not be committed unless explicitly approved as shared project fixtures. The `.env` file must never be committed.

---

## 4. Week 1 – Graph Database Foundations

### 4.1 Neo4j Database Setup

- Configured Neo4j AuraDB.
- Established Python connectivity using the Neo4j Python driver.
- Configured database credentials using environment variables.
- Implemented connection verification.

### 4.2 Supply Chain Graph Design

Created the following entity types:

- Supplier
- Factory
- Port
- Warehouse
- Retailer

Implemented the following relationships:

- `SUPPLIES_TO`
- `SHIPS_TO`
- `TRANSPORTS_TO`
- `DISTRIBUTES_TO`

### 4.3 Automated Data Ingestion

Created a mock supply-chain dataset in JSON format and implemented Python scripts to automatically insert nodes and relationships into Neo4j.

**Week 1 Result:** Successfully created and populated the initial supply-chain graph.

---

## 5. Week 2 – GMRID JSON Integration and Backend Processing

### 5.1 Understanding the GMRID Dataset

- Studied the GMRID dataset structure and its article records.
- Identified the required fields for backend processing.
- Prepared a JSON structure containing article information, metadata, entities, relationships, and detected risks.
- Preserved the previous sample JSON for reference during development.

### 5.2 GMRID JSON Structure

The input JSON contains the following major fields:

| Field | Description |
|---|---|
| `record_id` | Unique article record identifier |
| `source` | Original dataset source |
| `article` | Complete article text |
| `metadata` | Dataset information and classification |
| `raw_fields` | Original dataset fields |
| `entities` | Extracted entities |
| `relationships` | Relationships between entities |
| `detected_risks` | Identified supply-chain risks |
| `severity_note` | Explanation of severity mapping |
| `risk_review_candidates_previous` | Previous risk review information |
| `detected_risks_initial` | Initial detected risk information |
| `risk_review_candidates` | Risks requiring review |

Metadata can contain:

- Date and region
- Latitude and longitude
- Found ports
- Port information availability
- Year, month, and week
- Original category
- Summarized label
- GPT-generated classification and specific tags
- Source severity

Optional metadata values can be `null`, and entity, relationship, and risk arrays can be empty.

### 5.3 JSON Validation

Updated `json_validator.py` to validate the GMRID JSON structure before database ingestion.

Validation includes:

- JSON syntax verification.
- Required field verification.
- Metadata structure and data-type validation.
- Entity type and ID validation.
- Duplicate entity ID and name checks.
- Relationship type validation.
- Entity reference verification.
- Detected risk validation.
- Risk severity validation.
- Risk review candidate validation.

Current entity types:

- `REGION`
- `LOCATION`
- `PORT`

Current relationship types include:

- `EXPERIENCING`
- `CAUSES`
- `LOCATED_IN`
- `AFFECTED_BY`

Supported risk severity levels:

- `LOW`
- `MEDIUM`
- `HIGH`

Supported risk review statuses:

- `CANDIDATE`
- `NEEDS_REVIEW`
- `CONTRADICTED`

### 5.4 Automatic Entity ID Generation

Implemented entity ID preparation in `article_ingest.py`.

- Existing entity IDs are preserved where available.
- Missing entity IDs are generated automatically.
- Deterministic UUID generation is used based on entity information.
- Repeated entities can be recognized through stable identities.

### 5.5 Neo4j Article Ingestion

Updated `article_ingest.py` to process GMRID article records and store extracted information in Neo4j AuraDB.

The ingestion process:

1. Loads the GMRID JSON file.
2. Validates the input structure.
3. Prepares entity IDs.
4. Creates or updates Article nodes.
5. Stores article metadata.
6. Creates or updates entity nodes.
7. Creates Port nodes and preserves port mentions.
8. Connects articles to their entities.
9. Creates relationships between extracted entities when endpoints can be resolved.
10. Stores detected risk information.
11. Preserves risk review candidates separately.
12. Connects risks to locations when valid references are available.

### 5.6 Metadata Storage

Implemented article metadata storage in Neo4j.

- Stores complete metadata as a JSON string.
- Stores important metadata fields separately for easier querying.
- Preserves source severity independently from detected risk severity.
- Handles optional metadata values, including `null` values.
- Preserves raw dataset information.

### 5.7 Transaction-Based Ingestion

Implemented Neo4j transactions for article processing.

- Successful operations are committed through the transaction boundary.
- Failed operations can trigger rollback.
- Article-level processing helps prevent partially ingested records.

### 5.8 GMRID Article Testing

Tested the updated backend using the GMRID sample article.

Test record:

- Record ID: `3390`
- Source: `GMRID_v3-test.csv`
- Region: India
- Port information: Chennai
- Detected risk: Port congestion
- Risk severity: HIGH

Successful terminal output confirmed article validation, metadata processing, entity preparation, and database ingestion.

**Week 2 Result:** Successfully validated and ingested a GMRID article record into Neo4j AuraDB.

---

## 6. Week 3 – Dynamic Batch Ingestion and Backend Improvements

### 6.1 Batch JSON Validation

Updated `json_validator.py` to support validation of multiple article records in a single JSON file.

Implemented:

- Batch JSON loading.
- Record-level validation.
- Required field verification.
- Metadata and raw field validation.
- Entity and relationship validation.
- Detected risk and review candidate validation.
- Validation error reporting.

Tested the validator using the complete Main Tech dataset.

**Validation Result:**

| Metric | Result |
|---|---:|
| Total records | 1,147 |
| Valid records | 1,147 |
| Invalid records | 0 |
| Validation errors | 0 |

### 6.2 Batch Article Ingestion

Updated `article_ingest.py` to support batch processing of the Main Tech JSON output.

Implemented:

- Loading the complete JSON dataset.
- Validating records before ingestion.
- Processing multiple article records.
- Creating Article nodes.
- Creating and connecting entity nodes.
- Processing detected risks.
- Preserving risk review candidates separately.
- Creating relationships when endpoints can be resolved.
- Reporting unresolved or ambiguous relationships.
- Tracking successful and failed records.
- Transaction-based processing for individual article records.

### 6.3 Main Tech Dataset Integration

Integrated the latest JSON output supplied by the Main Tech teammate.

The dataset contained 1,147 article records with extracted entities, relationships, metadata, and risk information.

**Batch Ingestion Result:**

| Metric | Result |
|---|---:|
| Total records | 1,147 |
| Successful records | 1,147 |
| Failed records | 0 |
| Relationship/location warnings | 467 |

All 1,147 records were processed successfully. Relationship and location warnings represent endpoints that could not be confidently resolved; they do not represent failed article records.

### 6.4 Dynamic JSON File Discovery

Implemented automatic JSON file discovery in `article_ingest.py`.

Features include:

- Automatically discovers eligible JSON files in `backend/data/incoming`.
- Supports multiple JSON files in one execution.
- Processes files in a predictable sorted order.
- Excludes test, fixture, sample, backup, and old-copy filenames from automatic discovery.
- Supports explicitly supplied JSON file paths.
- Falls back to `team_output.json` when no eligible incoming files are available.
- Provides a validation-only mode that does not connect to Neo4j.

**Multiple-file validation test:**

| Dataset | Records |
|---|---:|
| `article_dataset.json` | 1 |
| `team_dataset.json` | 1,147 |
| **Total** | **1,148** |

**Result:** Successfully discovered and validated two eligible JSON files containing 1,148 valid article records.

### 6.5 Entity Resolution Improvements

Improved endpoint resolution to avoid incorrectly creating or connecting entities.

Implemented:

- Normalized entity-name matching.
- Input entity ID matching.
- Risk endpoint matching.
- Stable entity identity handling.
- Duplicate candidate elimination.
- Ambiguity detection.
- Unmatched endpoint detection.

The resolver returns one of three statuses:

| Status | Meaning |
|---|---|
| `resolved` | Exactly one matching entity or risk was found |
| `ambiguous` | Multiple distinct matching candidates were found |
| `unmatched` | No matching candidate was found |

**Entity resolution test results:**

| Test case | Expected | Actual |
|---|---|---|
| Chennai | resolved | resolved |
| Singapore | ambiguous | ambiguous |
| Unknown City | unmatched | unmatched |
| Port congestion | resolved | resolved |

**Result:** 4 out of 4 entity resolution tests passed.

Ambiguous and unmatched endpoints are not automatically converted into guessed entities.

### 6.6 Duplicate Article Detection

Implemented article identity and duplicate detection using deterministic article keys and content fingerprints.

The backend uses:

- Source and record ID for article identity.
- Normalized article text and metadata date for content fingerprinting.
- Payload fingerprints to identify changes in the complete input.
- Article key aliases to maintain identity references.
- ArticleEvidence nodes to preserve source-payload evidence.

Supported ingestion outcomes include:

| Status | Meaning |
|---|---|
| `inserted` | New article inserted |
| `already_existing` | Existing article with unchanged payload |
| `updated` | Existing article with changed payload |
| `rejected_duplicate` | Same article content detected under a different record ID |

**Duplicate detection tests:**

| Test scenario | Expected result | Actual result |
|---|---|---|
| Same article with same ID | `already_existing` | Passed |
| Same article with different ID | `rejected_duplicate` | Passed |
| Same ID with changed article content | `updated` | Passed |

All three duplicate-handling scenarios passed.

### 6.7 Transaction Rollback Testing

Tested ingestion operations using explicit Neo4j transactions followed by rollback.

Verified:

- Article insertion operations can execute inside a transaction.
- Duplicate detection works within a transaction.
- Article update handling works within a transaction.
- Test changes can be rolled back explicitly.
- No permanent test records are created by these rollback tests.

**Result:** Transaction rollback tests completed successfully.

### 6.8 Legacy Article Compatibility

Investigated the existing Neo4j graph to verify compatibility between the older article records and the newer ingestion implementation.

Existing graph inspection identified:

| Property | Existing records |
|---|---:|
| Total Article nodes | 1,147 |
| Unique record IDs | 1,147 |
| Records with source | 1,147 |
| Records with text | 1,147 |
| Records with metadata JSON | 1,147 |
| Records with original JSON | 0 |
| Records with article key | 0 |
| Records with content fingerprint | 0 |

All 1,147 existing articles use the source `GMRID_v3-test.csv` and have unique record IDs.

The newer ingestion implementation was tested against two existing records:

| Record ID | Ingestion status | Matching Article nodes