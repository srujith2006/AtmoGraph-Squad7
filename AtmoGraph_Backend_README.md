# AtmoGraph -- Backend Development

## 1. Project Overview

AtmoGraph is a graph-based global supply-chain analysis project designed
to represent supply-chain entities, identify disruptions, and analyze
relationships between different entities using Neo4j.

The backend is developed using Python and Neo4j AuraDB. It supports
automated data ingestion, JSON validation, entity identification,
relationship creation, duplicate detection, dynamic dataset discovery,
and risk information management.

**Branch:** `Srujith-backend`\
**Role:** Backend Developer

------------------------------------------------------------------------

## 2. Technologies Used

-   **Python** -- Backend development and data processing
-   **Neo4j AuraDB** -- Graph database
-   **Cypher** -- Graph queries and relationship management
-   **JSON** -- Data exchange between NLP processing and backend
-   **unittest** -- Offline regression testing
-   **Git & GitHub** -- Version control and collaboration

------------------------------------------------------------------------

## 3. Project Structure

``` text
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
│   │   │   └── maintech_week4_reviewed.json.json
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
| `data/incoming/` | Receives reviewed or newly generated JSON datasets |
| `data/mock_supply_chain.json` | Initial mock supply-chain dataset |
| `requirements.txt` | Python dependency list |
| `.env` | Stores local database credentials |

**Git tracking note:** The incoming directory is used for locally received or generated datasets. Temporary incoming JSON files should not be committed unless explicitly approved as shared project fixtures. The `.env` file must never be committed.

------------------------------------------------------------------------

## 4. Week 1 -- Graph Database Foundations

### 4.1 Neo4j Database Setup

-   Configured Neo4j AuraDB.
-   Established Python connectivity using the Neo4j Python driver.
-   Configured database credentials using environment variables.
-   Implemented connection verification.

### 4.2 Supply Chain Graph Design

Created the following entity types:

-   Supplier
-   Factory
-   Port
-   Warehouse
-   Retailer

Implemented the following relationships:

-   `SUPPLIES_TO`
-   `SHIPS_TO`
-   `TRANSPORTS_TO`
-   `DISTRIBUTES_TO`

### 4.3 Automated Data Ingestion

Created a mock supply-chain dataset in JSON format and implemented
Python scripts to automatically insert nodes and relationships into
Neo4j.

**Week 1 Result:** Successfully created and populated the initial
supply-chain graph.

------------------------------------------------------------------------

## 5. Week 2 -- GMRID JSON Integration and Backend Processing

### 5.1 Understanding the GMRID Dataset

-   Studied the GMRID dataset structure and its article records.
-   Identified the required fields for backend processing.
-   Prepared a JSON structure containing article information, metadata,
    entities, relationships, and detected risks.
-   Preserved the previous sample JSON for reference during development.

### 5.2 GMRID JSON Structure

The input JSON contains the following major fields:

  Field                               Description
  ----------------------------------- ----------------------------------------
  `record_id`                         Unique article record identifier
  `source`                            Original dataset source
  `article`                           Complete article text
  `metadata`                          Dataset information and classification
  `raw_fields`                        Original dataset fields
  `entities`                          Extracted entities
  `relationships`                     Relationships between entities
  `detected_risks`                    Identified supply-chain risks
  `severity_note`                     Explanation of severity mapping
  `risk_review_candidates_previous`   Previous risk review information
  `detected_risks_initial`            Initial detected risk information
  `risk_review_candidates`            Risks requiring review

Metadata can contain:

-   Date and region
-   Latitude and longitude
-   Found ports
-   Port information availability
-   Year, month, and week
-   Original category
-   Summarized label
-   GPT-generated classification and specific tags
-   Source severity

Optional metadata values can be `null`, and entity, relationship, and
risk arrays can be empty.

### 5.3 JSON Validation

Updated `json_validator.py` to validate the GMRID JSON structure before
database ingestion.

Validation includes:

-   JSON syntax verification.
-   Required field verification.
-   Metadata structure and data-type validation.
-   Entity type and ID validation.
-   Duplicate entity ID and name checks.
-   Relationship type validation.
-   Entity reference verification.
-   Detected risk validation.
-   Risk severity validation.
-   Risk review candidate validation.

Current entity types:

-   `REGION`
-   `LOCATION`
-   `PORT`

Current relationship types include:

-   `EXPERIENCING`
-   `CAUSES`
-   `LOCATED_IN`
-   `AFFECTED_BY`

Supported risk severity levels:

-   `LOW`
-   `MEDIUM`
-   `HIGH`

Supported risk review statuses:

-   `CANDIDATE`
-   `NEEDS_REVIEW`
-   `CONTRADICTED`

### 5.4 Automatic Entity ID Generation

Implemented entity ID preparation in `article_ingest.py`.

-   Existing entity IDs are preserved where available.
-   Missing entity IDs are generated automatically.
-   Deterministic UUID generation is used based on entity information.
-   Repeated entities can be recognized through stable identities.

### 5.5 Neo4j Article Ingestion

Updated `article_ingest.py` to process GMRID article records and store
extracted information in Neo4j AuraDB.

The ingestion process:

1.  Loads the GMRID JSON file.
2.  Validates the input structure.
3.  Prepares entity IDs.
4.  Creates or updates Article nodes.
5.  Stores article metadata.
6.  Creates or updates entity nodes.
7.  Creates Port nodes and preserves port mentions.
8.  Connects articles to their entities.
9.  Creates relationships between extracted entities when endpoints can
    be resolved.
10. Stores detected risk information.
11. Preserves risk review candidates separately.
12. Connects risks to locations when valid references are available.

### 5.6 Metadata Storage

Implemented article metadata storage in Neo4j.

-   Stores complete metadata as a JSON string.
-   Stores important metadata fields separately for easier querying.
-   Preserves source severity independently from detected risk severity.
-   Handles optional metadata values, including `null` values.
-   Preserves raw dataset information.

### 5.7 Transaction-Based Ingestion

Implemented Neo4j transactions for article processing.

-   Successful operations are committed through the transaction
    boundary.
-   Failed operations can trigger rollback.
-   Article-level processing helps prevent partially ingested records.

### 5.8 GMRID Article Testing

Tested the updated backend using the GMRID sample article.

Test record:

-   Record ID: `3390`
-   Source: `GMRID_v3-test.csv`
-   Region: India
-   Port information: Chennai
-   Detected risk: Port congestion
-   Risk severity: HIGH

Successful terminal output confirmed article validation, metadata
processing, entity preparation, and database ingestion.

**Week 2 Result:** Successfully validated and ingested a GMRID article
record into Neo4j AuraDB.

------------------------------------------------------------------------

## 6. Week 3 -- Dynamic Batch Ingestion and Backend Improvements

### 6.1 Batch JSON Validation

Updated `json_validator.py` to support validation of multiple article
records in a single JSON file.

Implemented:

-   Batch JSON loading.
-   Record-level validation.
-   Required field verification.
-   Metadata and raw field validation.
-   Entity and relationship validation.
-   Detected risk and review candidate validation.
-   Validation error reporting.

Tested the validator using the complete Main Tech dataset.

**Validation Result:**

  Metric                Result
  ------------------- --------
  Total records          1,147
  Valid records          1,147
  Invalid records            0
  Validation errors          0

### 6.2 Batch Article Ingestion

Updated `article_ingest.py` to support batch processing of the Main Tech
JSON output.

Implemented:

-   Loading the complete JSON dataset.
-   Validating records before ingestion.
-   Processing multiple article records.
-   Creating Article nodes.
-   Creating and connecting entity nodes.
-   Processing detected risks.
-   Preserving risk review candidates separately.
-   Creating relationships when endpoints can be resolved.
-   Reporting unresolved or ambiguous relationships.
-   Tracking successful and failed records.
-   Transaction-based processing for individual article records.

### 6.3 Main Tech Dataset Integration

Integrated the latest JSON output supplied by the Main Tech teammate.

The dataset contained 1,147 article records with extracted entities,
relationships, metadata, and risk information.

**Batch Ingestion Result:**

  Metric                             Result
  -------------------------------- --------
  Total records                       1,147
  Successful records                  1,147
  Failed records                          0
  Relationship/location warnings        467

All 1,147 records were processed successfully. Relationship and location
warnings represent endpoints that could not be confidently resolved;
they do not represent failed article records.

### 6.4 Dynamic JSON File Discovery

Implemented automatic JSON file discovery in `article_ingest.py`.

Features include:

-   Automatically discovers eligible JSON files in
    `backend/data/incoming`.
-   Supports multiple JSON files in one execution.
-   Processes files in a predictable sorted order.
-   Excludes test, fixture, sample, backup, and old-copy filenames from
    automatic discovery.
-   Supports explicitly supplied JSON file paths.
-   Falls back to `team_output.json` when no eligible incoming files are
    available.
-   Provides a validation-only mode that does not connect to Neo4j.

**Multiple-file validation test:**

  Dataset                      Records
  ------------------------ -----------
  `article_dataset.json`             1
  `team_dataset.json`            1,147
  **Total**                  **1,148**

**Result:** Successfully discovered and validated two eligible JSON
files containing 1,148 valid article records.

### 6.5 Entity Resolution Improvements

Improved endpoint resolution to avoid incorrectly creating or connecting
entities.

Implemented:

-   Normalized entity-name matching.
-   Input entity ID matching.
-   Risk endpoint matching.
-   Stable entity identity handling.
-   Duplicate candidate elimination.
-   Ambiguity detection.
-   Unmatched endpoint detection.

The resolver returns one of three statuses:

  Status        Meaning
  ------------- --------------------------------------------------
  `resolved`    Exactly one matching entity or risk was found
  `ambiguous`   Multiple distinct matching candidates were found
  `unmatched`   No matching candidate was found

**Entity resolution test results:**

  Test case         Expected    Actual
  ----------------- ----------- -----------
  Chennai           resolved    resolved
  Singapore         ambiguous   ambiguous
  Unknown City      unmatched   unmatched
  Port congestion   resolved    resolved

**Result:** 4 out of 4 entity resolution tests passed.

Ambiguous and unmatched endpoints are not automatically converted into
guessed entities.

### 6.6 Duplicate Article Detection

Implemented article identity and duplicate detection using deterministic
article keys and content fingerprints.

The backend uses:

-   Source and record ID for article identity.
-   Normalized article text and metadata date for content
    fingerprinting.
-   Payload fingerprints to identify changes in the complete input.
-   Article key aliases to maintain identity references.
-   ArticleEvidence nodes to preserve source-payload evidence.

Supported ingestion outcomes include:

  -----------------------------------------------------------------------
  Status                              Meaning
  ----------------------------------- -----------------------------------
  `inserted`                          New article inserted

  `already_existing`                  Existing article with unchanged
                                      payload

  `updated`                           Existing article with changed
                                      payload

  `rejected_duplicate`                Same article content detected under
                                      a different record ID
  -----------------------------------------------------------------------

**Duplicate detection tests:**

  Test scenario                          Expected result        Actual result
  -------------------------------------- ---------------------- ---------------
  Same article with same ID              `already_existing`     Passed
  Same article with different ID         `rejected_duplicate`   Passed
  Same ID with changed article content   `updated`              Passed

All three duplicate-handling scenarios passed.

### 6.7 Transaction Rollback Testing

Tested ingestion operations using explicit Neo4j transactions followed
by rollback.

Verified:

-   Article insertion operations can execute inside a transaction.
-   Duplicate detection works within a transaction.
-   Article update handling works within a transaction.
-   Test changes can be rolled back explicitly.
-   No permanent test records are created by these rollback tests.

**Result:** Transaction rollback tests completed successfully.

### 6.8 Legacy Article Compatibility

Investigated the existing Neo4j graph to verify compatibility between
older article records and the newer ingestion implementation.

Initial graph inspection identified:

  Property                             Existing records
  ---------------------------------- ------------------
  Total Article nodes                             1,147
  Unique record IDs                               1,147
  Records with source                             1,147
  Records with text                               1,147
  Records with metadata JSON                      1,147
  Records with original JSON                          0
  Records with article key                            0
  Records with content fingerprint                    0

All 1,147 existing articles used the source `GMRID_v3-test.csv` and had
unique record IDs.

The legacy compatibility test confirmed that the newer ingestion
implementation could adopt an existing Article node rather than creating
a duplicate. Record `3390` was successfully updated during the
compatibility test.

**Week 3 Result:** Dynamic batch ingestion, automatic file discovery,
stable ID generation, entity resolution, duplicate detection, and legacy
article compatibility were implemented and tested.

------------------------------------------------------------------------

## 7. Week 4 -- Backend Validation and Verification

### 7.1 Main Tech Dataset Validation

Validated the reviewed Main Tech JSON dataset before database
processing.

  Metric                    Result
  ----------------------- --------
  Total article records      1,147
  Valid article records      1,147
  Invalid records                0
  Validation errors              0

The dataset passed validation and was ready for Neo4j ingestion.

### 7.2 Existing Article Update and Ingestion Verification

Executed the batch ingestion process using the Week 4 reviewed dataset.

**Ingestion summary:**

  Status                 Count
  -------------------- -------
  Inserted                   0
  Already existing           0
  Updated                1,147
  Rejected duplicate         0
  Failed                     0

All 1,147 existing Article nodes were successfully updated with the
latest processed information. No duplicate articles were inserted and no
records failed.

### 7.3 Article Identity Verification

Verified that every Article node had an article key and content
fingerprint, and that all article keys were unique.

  Metric                                Result
  ----------------------------------- --------
  Total Article nodes                    1,147
  Articles with article key              1,147
  Articles with content fingerprint      1,147
  Unique article keys                    1,147

**Result:** All articles had complete identity fields, with no duplicate
article keys.

### 7.4 Graph Node Verification

Checked the graph after Week 4 ingestion.

  Node label                      Total nodes
  ----------------------------- -------------
  Article                               1,147
  ArticleEvidence                       1,147
  ArticleRelationshipEvidence             403
  Entity                                  309
  ExtractedRelationship                    51
  Factory                                   1
  Location                                129
  Organization                              4
  Port                                    153
  Region                                   70
  Retailer                                  1
  Risk                                     27
  RiskReviewCandidate                   3,892
  Shipment                                  2
  Supplier                                  1
  Warehouse                                 1

The graph inspection confirmed that article, evidence, entity, risk, and
review-candidate data were present in Neo4j.

### 7.5 Risk Review Candidate Verification

Verified the uniqueness and ID coverage of all risk review candidates.

  Metric                   Result
  ---------------------- --------
  Total candidates          3,892
  Candidates with IDs       3,892
  Unique candidate IDs      3,892

**Result:** All 3,892 risk review candidates had IDs, and every
candidate ID was unique.

### 7.6 Evidence and Detected Risk Verification

Verified the evidence nodes and their connections to articles.

  Metric                             Result
  -------------------------------- --------
  Evidence relationships              1,147
  Unique ArticleEvidence nodes        1,147
  Articles connected to evidence      1,147

Detected risk verification:

  Metric                            Result
  ------------------------------- --------
  Article-to-risk relationships      1,119
  Unique Risk nodes connected           21
  Articles with detected risks         483

These checks confirmed that article evidence and detected risk
information were stored and connected in the graph.

### 7.7 Extracted Relationship Verification

Inspected extracted relationships and their source and target endpoints.

  Metric                                      Result
  ----------------------------------------- --------
  Total extracted relationships                  606
  Relationships with source resolved             403
  Relationships with target resolved             403
  Complete relationships                         403
  Relationships with unresolved endpoints        203

The 203 unresolved endpoint records were examined and classified as:

  Category                      Count
  ------------------------- ---------
  Entity references               133
  Extracted relationships          51
  Risk references                  19
  **Total**                   **203**

The 51 extracted relationships with unresolved or ambiguous endpoints
were preserved for review instead of creating potentially incorrect
graph connections. Their original JSON and relationship IDs were
retained.

### 7.8 Graph Structure Inspection

Inspected the Neo4j graph using Cypher queries and the Neo4j schema
visualization.

Verified:

-   Article-to-evidence connections.
-   Article-to-entity connections.
-   Article-to-risk connections.
-   Risk review candidate connections.
-   Extracted relationship evidence.
-   Existing supply-chain graph relationships.

**Week 4 Result:** Successfully validated and updated all 1,147 Main
Tech records, verified article identities and graph data, checked
evidence and risk connections, and preserved unresolved relationships
for future review. The ingestion completed with zero failures.

------------------------------------------------------------------------

## 8. Development Notes

-   This README tracks backend-specific development.
-   The main project README is maintained separately on the main branch.
-   Database credentials must remain in local environment variables.
-   Relationship types must follow consistent naming conventions.
-   Cypher `MERGE` is used for matching or creating nodes and
    relationships.
-   The backend is designed to consume structured JSON output from the
    NLP component.
-   Ambiguous or unmatched relationship endpoints are retained for
    review rather than being connected through guesses.

------------------------------------------------------------------------

## 9. Upcoming Backend Work

The core Week 1--4 backend development and verification tasks are
completed. Potential next improvements include:

1.  Improve entity resolution for ambiguous and unmatched endpoints.
2.  Add live news or API data integration when the project integration
    plan is ready.
3.  Prepare backend API integration with the frontend.
4.  Continue testing with new JSON datasets from the NLP component.
5.  Monitor graph consistency as new datasets are ingested.

------------------------------------------------------------------------

**AtmoGraph -- Backend Development**

-   **Week 1:** Graph Database Foundations -- Completed
-   **Week 2:** GMRID JSON Integration and Backend Processing --
    Completed
-   **Week 3:** Dynamic Batch Ingestion and Backend Improvements --
    Completed
-   **Week 4:** Backend Validation and Verification -- Completed
