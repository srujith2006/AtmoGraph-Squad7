"""Offline regression tests for dynamic article loading and deduplication."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import article_ingest as ingest
from utils.json_validator import validate_dataset


MAIN_TECH_FILE = Path(__file__).resolve().parents[1] / "data" / "articles" / "team_output.json"


def synthetic_article():
    with MAIN_TECH_FILE.open("r", encoding="utf-8") as file:
        article = copy.deepcopy(json.load(file)[0])
    article.pop("record_id", None)
    article["source"] = "Synthetic source"
    article["article"] = "An unseen event affected Quaint Harbor."
    article["entities"] = [
        {"id": "X-11", "name": "Quaint Harbor", "type": "HARBOR"},
        {"name": "Unseen Organization", "type": "ORGANIZATION"},
        {"name": "Twin Name", "type": "PORT"},
        {"name": "Twin Name", "type": "ORGANIZATION"},
    ]
    article["relationships"] = [
        {"source": "Quaint Harbor", "target": "Novel Hazard", "relationship": "THREATENS", "evidence": "new evidence"},
        {"source": "Twin Name", "target": "unmatched descriptive phrase", "relationship": "UNSEEN LINK", "evidence": "review evidence"},
        {"source": "Novel Hazard", "target": "Maritime Blackout", "relationship": "CAUSES", "evidence": "risk to risk"},
        {"source": "Quaint Harbor", "target": "Unseen Organization", "relationship": "MATCH", "evidence": "reserved token fallback"},
    ]
    article["detected_risks"] = [
        {"risk": "Novel Hazard", "location": "Quaint Harbor", "severity": "EXTREME", "evidence": "new evidence"},
        {"risk": "Maritime Blackout", "location": "Quaint Harbor", "severity": "CRITICAL", "evidence": "risk to risk"},
    ]
    article["risk_review_candidates"] = []
    return article


class _Result:
    def __init__(self, row=None):
        self.row = row

    def single(self):
        return self.row


class _ArticleTx:
    """Small stateful Neo4j query double for article status logic only."""
    def __init__(self):
        self.articles = []

    def run(self, query, **params):
        if "RETURN a.article_key AS article_key" in query:
            matches = [a for a in self.articles if
                       a.get("article_key") == params["key"] or
                       params["key"] in a.get("record_keys", []) or
                       (params["record_id"] is not None and
                        a.get("record_id") == params["record_id"] and
                        a.get("source", "") == params["source"]) or
                       a.get("content_fingerprint") == params["fingerprint"]]
            if not matches:
                return _Result()
            return _Result({key: matches[0].get(key) for key in
                            ("article_key", "content_fingerprint", "payload_fingerprint", "record_keys")})
        if "MERGE (a:Article {article_key: $key})" in query:
            self.articles.append(dict(params["properties"]))
        elif "SET a += $properties" in query:
            article = next(a for a in self.articles if
                           a.get("article_key") == params["existing_key"] or
                           (a.get("record_id") == params["record_id"] and
                            a.get("source", "") == params.get("source", "")))
            article.update(params["properties"])
        elif "SET a.record_keys = $record_keys" in query:
            article = next(a for a in self.articles if
                           a.get("article_key") == params["existing_key"] or
                           a.get("record_id") == params["record_id"])
            article["record_keys"] = params["record_keys"]
        return _Result()


class DynamicIngestTests(unittest.TestCase):
    def test_main_tech_dataset_validates_without_mutation(self):
        with MAIN_TECH_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
        before = copy.deepcopy(data)
        valid, errors = validate_dataset(data)
        self.assertEqual(len(valid), 1147)
        self.assertEqual(errors, [])
        self.assertEqual(data, before)

    def test_new_values_and_endpoint_resolution(self):
        article = synthetic_article()
        valid, errors = validate_dataset(article)
        self.assertEqual(len(valid), 1, errors)
        entities, index = ingest.prepare_entities(article["entities"])
        risks = ingest._risk_index(article["detected_risks"])
        self.assertEqual(ingest.resolve_endpoint(index, risks, "X-11")[1], "resolved")
        self.assertEqual(ingest.resolve_endpoint(index, risks, "Twin Name")[1], "ambiguous")
        self.assertEqual(ingest.resolve_endpoint(index, risks, "Novel Hazard")[1], "resolved")
        self.assertEqual(ingest.resolve_endpoint(index, risks, "free text phrase")[1], "unmatched")
        self.assertEqual(len(entities), 4)

    def test_unresolved_relationship_is_retained_without_entity_creation(self):
        article = synthetic_article()
        entities, index = ingest.prepare_entities(article["entities"])
        risks = ingest._risk_index(article["detected_risks"])

        class CaptureTx:
            def __init__(self):
                self.queries = []

            def run(self, query, **params):
                self.queries.append(query)
                return _Result()

        tx = CaptureTx()
        warnings = ingest.ingest_relationships(tx, "article-key", index, risks,
                                               article["relationships"])
        self.assertEqual(len(warnings), 1)
        self.assertIn("ArticleRelationshipEvidence", tx.queries[0])
        self.assertIn("MERGE (s)-[r:CAUSES", tx.queries[2])
        self.assertIn("ExtractedRelationship", tx.queries[1])
        self.assertNotIn("MERGE (e", tx.queries[1])
        self.assertIn("NLP_RELATION", tx.queries[3])

    def test_discovery_filters_unrelated_files_and_reports_invalid_json(self):
        article = synthetic_article()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "new_articles.json").write_text(json.dumps(article), encoding="utf-8")
            (root / "bad.json").write_text("{bad json", encoding="utf-8")
            for name in ("testdata.json", "sample_article_old.json", "archive_backup.json"):
                (root / name).write_text("{}", encoding="utf-8")
            paths = ingest.discover_json_files(root)
            self.assertEqual({path.name for path in paths}, {"new_articles.json", "bad.json"})
            records, reports = ingest.load_and_validate_files(paths)
            self.assertEqual(len(records), 1)
            self.assertEqual(sum(report["status"] == "invalid" for report in reports), 1)

    def test_duplicate_and_update_statuses_are_idempotent(self):
        tx = _ArticleTx()
        article = synthetic_article()
        article["record_id"] = 41001
        self.assertEqual(ingest.ingest_article_node(tx, article)[1], "inserted")
        self.assertEqual(ingest.ingest_article_node(tx, article)[1], "already_existing")
        metadata_update = copy.deepcopy(article)
        metadata_update["metadata"]["region"] = "New Nation"
        self.assertEqual(ingest.ingest_article_node(tx, metadata_update)[1], "updated")
        duplicate_id = copy.deepcopy(article)
        duplicate_id["record_id"] = 41002
        self.assertEqual(ingest.ingest_article_node(tx, duplicate_id)[1], "rejected_duplicate")
        content_update = copy.deepcopy(article)
        content_update["article"] += " More detail."
        self.assertEqual(ingest.ingest_article_node(tx, content_update)[1], "updated")

    def test_article_transaction_propagates_write_failure(self):
        article = synthetic_article()
        with patch("database.article_ingest.ingest_article_node", return_value=("article-key", "inserted")), \
             patch("database.article_ingest.prepare_entities", return_value=([], {})), \
             patch("database.article_ingest.ingest_entities", side_effect=RuntimeError("simulated write failure")):
            with self.assertRaisesRegex(RuntimeError, "simulated write failure"):
                ingest.ingest_article_transaction(object(), article)


if __name__ == "__main__":
    unittest.main()
