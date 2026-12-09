# 🌐 AtmoGraph
### Supply Chain Ripple Effect Predictor

**WEEK 02 | DATA STRUCTURING & RELATIONSHIP EXTRACTION**

## 1. Project Overview

AtmoGraph aims to identify supply chain disruptions, understand their impact, and represent connections between companies, locations, shipments, and potential risks using structured data.

## 2. Week 2 Development Focus

This week's work focused on transforming basic article-based JSON data into a more meaningful and structured format for backend integration.

## 3. Key Technical Contributions

**A. Entity Identification**
- Identified important entities from the given news article.
- Organized geographical locations and organizations.
- Added structured entity information.

**B. Relationship Extraction**

Introduced meaningful relationship types:

- `LOCATED_IN`
- `AFFECTED_BY`
- `CAUSES`
- `EXPERIENCING`

These relationships help represent connections between supply chain entities and disruptions.

**C. Risk-to-Entity Mapping**
- Connected detected risks with relevant entities.
- Identified affected shipments and organizations.
- Added location information wherever supported by the article.

**D. Risk Assessment**
- Introduced LOW, MEDIUM and HIGH severity categories.
- Added supporting article evidence for detected risks.
- Used MEDIUM as an estimated classification where appropriate.

## 4. Sample Article Analysis

**Article:** Port Congestion in Singapore

The sample article describes:
- Port congestion in Singapore.
- Delayed semiconductor shipments.
- Supply chain disruptions affecting Samsung and Intel.

This information was structured into entities, relationships and detected risks.

## 5. Technology & Tools

- Python
- JSON
- Google Colab
- GitHub

## 6. Backend Integration Objective

The updated JSON structure is intended to support the backend team in converting extracted information into Neo4j graph database nodes and relationships.

## 7. Week 2 Outcome

The initial JSON structure was improved with meaningful relationship extraction, entity-based risk mapping and evidence-supported risk information.

**Current Status:** Week 2 data structuring and JSON enhancement completed.

---

*AtmoGraph | Technical Development Documentation | Week 2*


## Week 3: Dataset Processing and Relationship Extraction
---

## Week 3: NLP & GNN Core Modules

### NLP Module (`atmo_graph_week3_nlp.py`)
- **Text & Record Processing:** Processes supply-chain disruption records and extracts structured signals such as entities, risk indicators, and relationship context.
- **Pipeline Compatibility:** Designed to pass extracted NLP fields cleanly into downstream graph building and delay-estimation stages.

### GNN & Ripple Module (`atmo_graph_week3_gnn.py`)
- **Supply Chain Graph Construction (`build_supply_chain_graph`):** Builds a graph representation connecting records and supply-chain nodes (including shared port links such as `SHARED_PORT`).
- **Row-Level & Ripple Estimation (`process_row`, `compute_downstream_ripple`):** Computes baseline/direct delay predictions and models downstream ripple propagation across connected nodes using a decay factor.

---

## Week 4: Pipeline Integration, Ripple Validation & Output

### End-to-End Module Integration (`atmo_graph_week4_pipeline.py`)
- **Bridging NLP & GNN:** Integrated `atmo_graph_week3_nlp.py` and `atmo_graph_week3_gnn.py` into `atmo_graph_week4_pipeline.py` so disruption records flow from NLP extraction to graph construction, direct delay estimation, and downstream ripple calculation.
- **Safe Data Sanitization (`_to_safe_series`):** Added record normalization and safe field conversion so missing, nested, or mixed-type values in input rows do not break downstream processing.
- **Environment & Path Setup:** Resolved module import/path issues in `/content/` (`sys.path`) so local modules load reliably during notebook/script execution.

### Validation on `GMRID_v3-test.csv` & Saved Output
- **Connected Port Sample Testing:** Verified end-to-end execution on connected sample records from `GMRID_v3-test.csv` sharing port links (`SHARED_PORT`), including pairs across **Shanghai** (`4061`, `835`), **Manila** (`3832`, `3972`), and **Victoria** (`2583`, `686`).
- **Ripple & Risk Output:** Confirmed that connected records produce downstream ripple entries (`downstream_ripple_predictions`) along with direct delay estimates (`predicted_direct_delay_hours`) and risk tiers (`delay_risk_tier`).
- **Artifact Generation:** Saved the verified structured output to `AtmoGraph_Week4_Pipeline_Output.json` (with supporting notebook/commit documentation).

### Scope & Current Status
- Validation in Week 4 was performed on selected connected sample rows from `GMRID_v3-test.csv` rather than a full-dataset benchmark, reflecting current verified runs without extra assumptions.
