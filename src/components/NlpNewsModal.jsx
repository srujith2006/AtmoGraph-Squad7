import React, { useState } from 'react';
import { X, Newspaper, Sparkles, CheckCircle2, AlertTriangle, Loader2 } from 'lucide-react';
import { ingestNlpNews, runRipplePrediction } from '../services/api';

const PRESET_SCENARIOS = [
  {
    id: 'chennai-cyclone',
    label: 'Chennai Port Cyclone',
    severity: 'CRITICAL',
    title: 'Severe Cyclone Halts Operations at Chennai Transshipment Terminal',
    source: 'Indian Maritime Bulletin',
    location: 'Chennai',
    entityName: 'Chennai Transshipment Terminal',
    riskName: 'Cyclone Port Closure',
    article:
      'Tropical cyclone warning has suspended container vessel berthing across Chennai Transshipment Terminal in southern India, delaying electronics and semiconductor consignments bound for Rotterdam and Southeast Asia.',
  },
  {
    id: 'rotterdam-strike',
    label: 'Rotterdam Port Strike',
    severity: 'CRITICAL',
    title: 'Dockworkers Strike Paralyzes Rotterdam Gateway Logistics',
    source: 'European Freight Wire',
    location: 'Rotterdam',
    entityName: 'Rotterdam Gateway Logistics',
    riskName: 'Labor Port Strike',
    article:
      'Labor union action at Rotterdam Gateway Logistics has halted inbound European maritime freight and delayed semiconductor deliveries bound for Munich Automotive Electronics.',
  },
  {
    id: 'singapore-congestion',
    label: 'Singapore Congestion',
    severity: 'HIGH',
    title: 'Severe Vessel Backlog Hits Port of Singapore Terminal',
    source: 'AIS Maritime Feed',
    location: 'Singapore',
    entityName: 'Port of Singapore Terminal',
    riskName: 'Port Congestion',
    article:
      'Heavy monsoon weather and vessel bunching caused 11-day berthing delays at Port of Singapore Terminal, creating downstream shortages across regional manufacturing hubs.',
  },
  {
    id: 'gmrid-3390-chennai',
    label: 'Week 3 GMRID #3390',
    severity: 'HIGH',
    title: 'COVID-19 lockdown causes congestion at Port of Chennai',
    source: 'GMRID_v3-test.csv',
    location: 'Chennai',
    entityName: 'Port of Chennai',
    riskName: 'Port Congestion & Lockdown Backlog',
    article:
      'COVID-19 lockdown causes congestion at Port of Chennai On June 23, shipping sources indicate that following the announcement of the authorities in Tamil Nadu to put certain cities under a complete lockdown from June 19 to June 30, labor shortages and lower productivity have already caused backlogs of export and import shipments going through the Port of Chennai. Congestion levels are reportedly building up.',
  },
];

export default function NlpNewsModal({ isOpen, onClose, onIngestSuccess }) {
  const [selectedPreset, setSelectedPreset] = useState(PRESET_SCENARIOS[0]);
  const [title, setTitle] = useState(PRESET_SCENARIOS[0].title);
  const [location, setLocation] = useState(PRESET_SCENARIOS[0].location);
  const [severity, setSeverity] = useState(PRESET_SCENARIOS[0].severity);
  const [article, setArticle] = useState(PRESET_SCENARIOS[0].article);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  if (!isOpen) return null;

  const applyPreset = (preset) => {
    setSelectedPreset(preset);
    setTitle(preset.title);
    setLocation(preset.location);
    setSeverity(preset.severity);
    setArticle(preset.article);
    setResult(null);
    setError(null);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const trimmedLocation = location.trim();
      const payload = {
        title,
        article,
        source: selectedPreset?.source || 'AtmoGraph News Simulator',
        confidence_score: 0.94,
        // When Target Location is omitted, backend auto-extracts entities, severity & risks from unstructured text
        entities: trimmedLocation
          ? [
              { id: 'E1', name: trimmedLocation, type: 'GPE', confidence: 0.96 },
              {
                id: 'E2',
                name: selectedPreset?.entityName || trimmedLocation,
                type: 'FACILITY',
                confidence: 0.92,
              },
            ]
          : [],
        relationships: [],
        detected_risks: trimmedLocation
          ? [
              {
                risk: selectedPreset?.riskName || 'Supply Chain Disruption',
                location: trimmedLocation,
                severity,
                affected_entities: [trimmedLocation],
              },
            ]
          : [],
      };

      const ingestRes = await ingestNlpNews(payload);
      let prediction = null;
      if (ingestRes?.matched_nodes?.length > 0) {
        const primaryNodeId = ingestRes.matched_nodes[0].node_id;
        prediction = await runRipplePrediction(
          primaryNodeId,
          severity,
          ingestRes.alert_id
        );
      }

      setResult({ ingestRes, prediction });
      onIngestSuccess?.(ingestRes, prediction);
    } catch (err) {
      setError(err.message || 'Failed to ingest NLP disruption alert');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm">
      <div className="w-full max-w-2xl bg-white rounded-2xl border border-slate-200 shadow-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center">
              <Newspaper className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                NLP News Disruption Simulator
              </h3>
              <p className="text-[11px] text-slate-500">
                Tests POST /api/v1/nlp/ingest &rarr; Entity Linking &rarr; GNN Cascade Forecast
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {/* Scenario Presets */}
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 block mb-2">
              Quick Disruption Presets
            </span>
            <div className="flex flex-wrap gap-2">
              {PRESET_SCENARIOS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => applyPreset(preset)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                    selectedPreset?.id === preset.id
                      ? 'bg-indigo-600 text-white border-indigo-600'
                      : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                Headline
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                className="w-full px-3 py-2 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                Severity
              </label>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
                className="w-full px-3 py-2 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="block text-[11px] font-semibold text-slate-600">
                Target Location / Hub Keyword (Optional — leave blank to auto-extract from unstructured text)
              </label>
              {location && (
                <button
                  type="button"
                  onClick={() => {
                    setLocation('');
                    setSelectedPreset(null);
                  }}
                  className="text-[11px] font-semibold text-indigo-600 hover:underline"
                >
                  Auto-detect from text
                </button>
              )}
            </div>
            <input
              type="text"
              value={location}
              placeholder="Leave blank for automatic NLP entity extraction from article text..."
              onChange={(e) => setLocation(e.target.value)}
              className="w-full px-3 py-2 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              News Article Excerpt
            </label>
            <textarea
              rows={3}
              value={article}
              onChange={(e) => setArticle(e.target.value)}
              required
              className="w-full px-3 py-2 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
            />
          </div>

          {error && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {result && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 space-y-1.5">
              <div className="flex items-center justify-between gap-2 font-bold text-emerald-800">
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  <span>
                    Inserted ({result.ingestRes.alert_id}) — Linked{' '}
                    {result.ingestRes.matched_nodes_count} graph node(s)
                  </span>
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-white text-emerald-700 border border-emerald-200">
                  Neo4j: {result.ingestRes.neo4j_mode || 'persisted'}
                </span>
              </div>
              {result.ingestRes.matched_nodes?.map((m) => (
                <div key={m.node_id} className="text-[11px] text-emerald-800 pl-6">
                  &bull; <strong>{m.node_name}</strong> ({m.node_id}):{' '}
                  {m.previous_risk_level} &rarr; <strong>{m.new_risk_level}</strong>
                </div>
              ))}
              {result.prediction && (
                <div className="text-[11px] text-indigo-800 pl-6 pt-1 font-medium">
                  GNN 90-day ripple calculated across{' '}
                  {result.prediction.predictions_by_horizon?.['90_day']?.impacted_nodes?.length || 0}{' '}
                  downstream nodes.
                </div>
              )}
            </div>
          )}

          <div className="pt-2 flex items-center justify-end gap-2 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100 transition"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 transition"
            >
              {submitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Ingesting &amp; Predicting...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Ingest News &amp; Run GNN Ripple</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
