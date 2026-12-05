// ==============================================================================
// AtmoGraph Neo4j 5.x Cypher Schema Constraints & Performance Indexes
// Compatible with Neo4j 5.15 Community Edition (idempotent IF NOT EXISTS)
// ==============================================================================

// 1. Uniqueness Constraints (automatically back B-Tree / RANGE lookup indexes)
CREATE CONSTRAINT supply_chain_node_id_unique IF NOT EXISTS
FOR (n:SupplyChainNode)
REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT disruption_alert_id_unique IF NOT EXISTS
FOR (a:DisruptionAlert)
REQUIRE a.alert_id IS UNIQUE;

// 2. Node Property & Composite Indexes for Fast Traversal and Entity Linking
CREATE INDEX supply_chain_node_country_idx IF NOT EXISTS
FOR (n:SupplyChainNode)
ON (n.country);

CREATE INDEX supply_chain_node_type_idx IF NOT EXISTS
FOR (n:SupplyChainNode)
ON (n.node_type);

CREATE INDEX supply_chain_node_risk_status_idx IF NOT EXISTS
FOR (n:SupplyChainNode)
ON (n.risk_level, n.status);

CREATE INDEX nlp_entity_name_type_idx IF NOT EXISTS
FOR (e:NLPEntity)
ON (e.name, e.type);

CREATE INDEX disruption_alert_severity_published_idx IF NOT EXISTS
FOR (a:DisruptionAlert)
ON (a.severity, a.published_at);

// 3. Relationship Property Indexes for Disrupted Corridor Queries
CREATE INDEX ships_to_active_disruption_idx IF NOT EXISTS
FOR ()-[r:SHIPS_TO]-()
ON (r.active_disruption);

CREATE INDEX supplies_to_active_disruption_idx IF NOT EXISTS
FOR ()-[r:SUPPLIES_TO]-()
ON (r.active_disruption);

// 4. Fulltext Search Index for Multi-Keyword Supply Chain Entity Discovery
CREATE FULLTEXT INDEX supply_chain_search_idx IF NOT EXISTS
FOR (n:SupplyChainNode)
ON EACH [n.name, n.country, n.location, n.key_output];
