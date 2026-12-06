import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Database,
  GitCommitHorizontal,
  Download,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Newspaper,
  ArrowRight,
  Layers,
} from 'lucide-react';
import {
  fetchGraphEdges,
  fetchNeo4jHealth,
  getExportDownloadUrl,
  triggerBrowserDownload,
} from '../services/api';

export default function Neo4jRoutesView({
  nodes = [],
  rawNodes = [],
  onOpenNlpSimulator,
  onSyncAll,
}) {
  const [routeEdges, setRouteEdges] = useState([]);
  const [neo4jHealth, setNeo4jHealth] = useState(null);
  const [loading, setLoading] = useState(false);
  const [onlyDisrupted, setOnlyDisrupted] = useState(false);
  const [relFilter, setRelFilter] = useState('ALL');

  const loadGraphData = useCallback(async () => {
    setLoading(true);
    const [edgesData, healthData] = await Promise.all([
      fetchGraphEdges(),
      fetchNeo4jHealth(),
    ]);
    setRouteEdges(Array.isArray(edgesData) ? edgesData : []);
    setNeo4jHealth(healthData);
    setLoading(false);
  }, []);

  useEffect(() => {
    loadGraphData();
  }, [loadGraphData, nodes]);

  const nodeNameById = useMemo(
    () =>
      Object.fromEntries(
        nodes.map((n) => [n.id, n.data?.name || n.name || n.id])
      ),
    [nodes]
  );

  const normalizedEdges = useMemo(
    () =>
      routeEdges.map((e) => ({
        ...e,
        relationship_type: e.relationship_type || e.type || 'SHIPS_TO',
        transit_method: e.transit_method || e.transport_mode || 'Ocean Freight',
      })),
    [routeEdges]
  );

  const relTypes = useMemo(() => {
    const unique = new Set(normalizedEdges.map((e) => e.relationship_type));
    return ['ALL', ...Array.from(unique)];
  }, [normalizedEdges]);

  const filteredEdges = useMemo(() => {
    return normalizedEdges.filter((edge) => {
      if (onlyDisrupted && !edge.active_disruption) return false;
      if (relFilter !== 'ALL' && edge.relationship_type !== relFilter) return false;
      return true;
    });
  }, [normalizedEdges, onlyDisrupted, relFilter]);

  const handleExportCsv = () => {
    const headers = [
      'EdgeID',
      'RelationshipType',
      'FromNodeID',
      'FromFacility',
      'ToNodeID',
      'ToFacility',
      'TransitMethod',
      'LeadTimeDays',
      'RiskMultiplier',
      'ActiveDisruption',
    ];
    const rows = normalizedEdges.map((e) => [
      e.id,
      e.relationship_type,
      e.from_id,
      `"${(nodeNameById[e.from_id] || e.from_id).replace(/"/g, '""')}"`,
      e.to_id,
      `"${(nodeNameById[e.to_id] || e.to_id).replace(/"/g, '""')}"`,
      e.transit_method,
      e.lead_time_days,
      e.risk_multiplier,
      e.active_disruption,
    ]);
    const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
    triggerBrowserDownload('atmograph_shipping_routes.csv', csv, 'text/csv;charset=utf-8;');
  };

  const handleExportExcel = () => {
    const url = getExportDownloadUrl('excel');
    const a = document.createElement('a');
    a.href = url;
    a.download = 'atmograph_supply_chain_report.xlsx';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const handleExportGeoJson = () => {
    const sourceNodes = rawNodes.length > 0 ? rawNodes : nodes;
    const features = sourceNodes
      .filter((n) => n.longitude != null && n.latitude != null)
      .map((n) => ({
        type: 'Feature',
        geometry: {
          type: 'Point',
          coordinates: [n.longitude, n.latitude],
        },
        properties: {
          id: n.id,
          name: n.name || n.data?.name,
          node_type: n.node_type || n.data?.category,
          country: n.country,
          risk_level: n.risk_level || n.data?.riskFactor,
          status: n.status || n.data?.status,
        },
      }));
    const geojson = {
      type: 'FeatureCollection',
      features,
    };
    triggerBrowserDownload(
      'atmograph_supply_chain.geojson',
      JSON.stringify(geojson, null, 2),
      'application/geo+json'
    );
  };

  return (
    <div className="space-y-6">
      {/* Banner */}
      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center shrink-0">
            <Database className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-base font-bold text-slate-900">
                Neo4j Graph Sync &amp; Multi-Tier Relationships
              </h3>
              <span
                className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full border ${
                  neo4jHealth?.mode === 'live'
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-amber-50 text-amber-700 border-amber-200'
                }`}
              >
                {neo4jHealth?.mode || 'Checking'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Inspect multi-echelon Cypher shipping relationships, risk multipliers, and export graph datasets.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onOpenNlpSimulator && (
            <button
              onClick={onOpenNlpSimulator}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 transition"
            >
              <Newspaper className="w-3.5 h-3.5" />
              <span>Cypher NLP Ingest</span>
            </button>
          )}
          <button
            onClick={handleExportGeoJson}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-slate-700 bg-slate-50 hover:bg-slate-100 border border-slate-200 transition"
          >
            <Download className="w-3.5 h-3.5" />
            <span>GeoJSON</span>
          </button>
          <button
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-slate-700 bg-slate-50 hover:bg-slate-100 border border-slate-200 transition"
          >
            <Download className="w-3.5 h-3.5" />
            <span>CSV Routes</span>
          </button>
          <button
            onClick={handleExportExcel}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 transition"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Excel (.xlsx)</span>
          </button>
          <button
            onClick={() => {
              loadGraphData();
              onSyncAll?.();
            }}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-slate-700 bg-slate-50 hover:bg-slate-100 border border-slate-200 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-indigo-600' : ''}`} />
            <span>Sync</span>
          </button>
        </div>
      </div>

      {/* Neo4j DB Telemetry Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <span className="text-[11px] font-semibold uppercase text-slate-400">
            Database URI
          </span>
          <p className="text-xs font-mono font-bold text-slate-800 mt-1 truncate">
            {neo4jHealth?.uri || 'bolt://localhost:7687'}
          </p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <span className="text-[11px] font-semibold uppercase text-slate-400">
            Graph Nodes Tracked
          </span>
          <p className="text-xl font-bold text-slate-900 mt-0.5 tabular-nums">
            {neo4jHealth?.node_count ?? nodes.length}
          </p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <span className="text-[11px] font-semibold uppercase text-slate-400">
            Active Shipping Edges
          </span>
          <p className="text-xl font-bold text-slate-900 mt-0.5 tabular-nums">
            {routeEdges.length}
          </p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <span className="text-[11px] font-semibold uppercase text-slate-400">
            Disrupted Lanes
          </span>
          <p className="text-xl font-bold text-rose-600 mt-0.5 tabular-nums">
            {routeEdges.filter((e) => e.active_disruption).length}
          </p>
        </div>
      </div>

      {/* Relationships Explorer Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <GitCommitHorizontal className="w-4 h-4 text-indigo-600" />
            <h4 className="text-sm font-bold text-slate-900">
              Multi-Tier Relationship Edge Registry ({filteredEdges.length})
            </h4>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex items-center gap-1">
              <Layers className="w-3.5 h-3.5 text-slate-400" />
              <select
                value={relFilter}
                onChange={(e) => setRelFilter(e.target.value)}
                className="px-2.5 py-1 bg-slate-50 border border-slate-200 rounded-lg text-xs"
              >
                {relTypes.map((t) => (
                  <option key={t} value={t}>
                    {t === 'ALL' ? 'All Relationship Types' : t}
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={() => setOnlyDisrupted((prev) => !prev)}
              className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition ${
                onlyDisrupted
                  ? 'bg-rose-50 text-rose-700 border-rose-200'
                  : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
              }`}
            >
              Disrupted Lanes Only
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider border-b border-slate-100">
              <tr>
                <th className="px-4 py-3">Edge / Relation</th>
                <th className="px-4 py-3">Origin &rarr; Destination</th>
                <th className="px-4 py-3">Transit Mode</th>
                <th className="px-4 py-3">Lead Time</th>
                <th className="px-4 py-3">Risk Multiplier</th>
                <th className="px-4 py-3">Lane Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredEdges.map((edge) => (
                <tr key={edge.id} className="hover:bg-slate-50/80 transition">
                  <td className="px-4 py-3">
                    <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-semibold border border-indigo-100">
                      :{edge.relationship_type}
                    </span>
                    <div className="text-[10px] text-slate-400 mt-0.5">{edge.id}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 flex-wrap font-semibold text-slate-800">
                      <span>{nodeNameById[edge.from_id] || edge.from_id}</span>
                      <ArrowRight className="w-3 h-3 text-slate-400 shrink-0" />
                      <span>{nodeNameById[edge.to_id] || edge.to_id}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{edge.transit_method}</td>
                  <td className="px-4 py-3 font-semibold text-slate-800 tabular-nums">
                    {edge.lead_time_days} days
                  </td>
                  <td className="px-4 py-3 tabular-nums">
                    <span
                      className={`font-bold ${
                        edge.risk_multiplier >= 2.0 ? 'text-rose-600' : 'text-slate-700'
                      }`}
                    >
                      {edge.risk_multiplier}x
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    {edge.active_disruption ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                        <AlertTriangle className="w-3 h-3" />
                        Disrupted
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                        <CheckCircle2 className="w-3 h-3" />
                        Clear
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
