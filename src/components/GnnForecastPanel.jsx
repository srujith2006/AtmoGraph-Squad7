import React, { useState, useMemo } from 'react';
import {
  GitBranch,
  Clock,
  AlertTriangle,
  TrendingDown,
  Lightbulb,
  ArrowRight,
  Cpu,
  Route,
  BarChart3,
  CheckCircle2,
} from 'lucide-react';

const HORIZONS = [
  { key: '30_day', label: '30-Day Impact' },
  { key: '60_day', label: '60-Day Impact' },
  { key: '90_day', label: '90-Day Impact' },
];

const HOP_DEPTH_OPTIONS = [3, 6, 8];

/**
 * Compute an alternate non-disrupted supply chain reroute path bypassing
 * the disrupted epicenter node, or recommend expedited air-freight bypass.
 */
function computeAutomatedReroute(prediction, nodes = [], edges = []) {
  if (!prediction || !prediction.critical_delay_path?.length) return null;

  const critPath = prediction.critical_delay_path;
  const rootId = prediction.root_node_id;
  const targetId = critPath[critPath.length - 1];

  // Collect inbound parents feeding the disrupted root node, and downstream destination
  const upstreamSources = edges
    .filter((e) => e.target === rootId)
    .map((e) => e.source);
  const startCandidates = upstreamSources.length > 0 ? upstreamSources : [critPath[0]];

  // Build adjacency of non-disrupted edges that avoid rootId
  const adj = new Map();
  edges.forEach((e) => {
    const isBlocked =
      e.source === rootId ||
      e.target === rootId ||
      String(e.style?.stroke || '').toLowerCase() === '#e11d48';
    if (isBlocked) return;
    if (!adj.has(e.source)) adj.set(e.source, []);
    adj.get(e.source).push(e.target);
  });

  for (const startId of startCandidates) {
    const queue = [[startId]];
    const visited = new Set([startId]);
    while (queue.length > 0) {
      const path = queue.shift();
      const curr = path[path.length - 1];
      if (curr === targetId && path.length >= 2) {
        return {
          mode: 'Graph Bypass Route',
          path,
          bypassedNodeId: rootId,
          estimatedDaysSaved: Math.max(
            6,
            Math.round(
              (prediction.predictions_by_horizon?.['90_day']?.max_single_node_delay_days || 18) * 0.6
            )
          ),
          summary: `Bypasses congested node (${rootId}) via healthy alternate corridor.`,
        };
      }
      for (const next of adj.get(curr) || []) {
        if (!visited.has(next)) {
          visited.add(next);
          queue.push([...path, next]);
        }
      }
    }
  }

  // Fallback expedited air-freight bypass between immediate upstream & downstream neighbors
  const directDownstream = edges.find((e) => e.source === rootId)?.target || targetId;
  const directUpstream = upstreamSources[0] || rootId;
  const airPath =
    directUpstream !== directDownstream
      ? [directUpstream, directDownstream]
      : [rootId, directDownstream];

  return {
    mode: 'Expedited Air-Freight Bypass',
    path: airPath,
    bypassedNodeId: rootId,
    estimatedDaysSaved: Math.max(
      8,
      Math.round(
        (prediction.predictions_by_horizon?.['90_day']?.mean_network_delay_days || 14) * 0.55
      )
    ),
    summary: `Direct air-cargo bridge from ${directUpstream} to ${directDownstream} avoiding ${rootId}.`,
  };
}

export default function GnnForecastPanel({
  prediction,
  nodes = [],
  edges = [],
  reroutePath = null,
  onPreviewReroute,
}) {
  const [activeHorizon, setActiveHorizon] = useState('90_day');
  const [maxHopsFilter, setMaxHopsFilter] = useState(8);

  const nodeNameById = useMemo(
    () =>
      Object.fromEntries(
        nodes.map((n) => [n.id, n.data?.name || n.name || n.id])
      ),
    [nodes]
  );

  const rerouteSuggestion = useMemo(
    () => computeAutomatedReroute(prediction, nodes, edges),
    [prediction, nodes, edges]
  );

  if (!prediction) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-xs text-slate-500 shadow-sm">
        Select any node on the topology canvas and click{' '}
        <strong>Predict 30/60/90d Cascade</strong> to view GNN multi-hop impact timelines &amp; automated rerouting.
      </div>
    );
  }

  const horizonData =
    prediction.predictions_by_horizon?.[activeHorizon] ||
    prediction.predictions_by_horizon?.['90_day'];

  const timelineComparison = HORIZONS.map((h) => {
    const item = prediction.predictions_by_horizon?.[h.key] || {};
    return {
      key: h.key,
      label: h.label.replace(' Impact', ''),
      meanDelay: item.mean_network_delay_days || 0,
      maxDelay: item.max_single_node_delay_days || 0,
      lossPct: item.cumulative_production_loss_pct || 0,
    };
  });

  const maxDelayPeak = Math.max(
    1,
    ...timelineComparison.map((t) => t.maxDelay)
  );

  const isPreviewing =
    Boolean(reroutePath?.length) &&
    JSON.stringify(reroutePath) === JSON.stringify(rerouteSuggestion?.path);

  const allImpactedNodes = horizonData?.impacted_nodes || [];
  const maxAvailableHop = allImpactedNodes.reduce(
    (maxHop, imp) => Math.max(maxHop, imp.hop_distance || 0),
    0
  );
  const filteredImpactedNodes = allImpactedNodes.filter((imp) =>
    maxHopsFilter === 'all' ? true : (imp.hop_distance || 1) <= maxHopsFilter
  );

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      {/* Top Header */}
      <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3 bg-slate-50/60">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-indigo-50 border border-indigo-200 text-indigo-600 flex items-center justify-center">
            <Cpu className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold text-slate-900">
                GNN Multi-Hop Ripple Forecast &amp; Rerouting
              </h3>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                {prediction.model_version}
              </span>
            </div>
            <p className="text-xs text-slate-500">
              Epicenter: <strong className="text-slate-800">{prediction.root_node_name}</strong> ({prediction.root_node_id})
            </p>
          </div>
        </div>

        {/* 30 / 60 / 90-Day Horizon Switcher */}
        <div className="inline-flex rounded-lg bg-slate-100 p-1 border border-slate-200">
          {HORIZONS.map((h) => (
            <button
              key={h.key}
              onClick={() => setActiveHorizon(h.key)}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                activeHorizon === h.key
                  ? 'bg-white text-indigo-700 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {h.label}
            </button>
          ))}
        </div>
      </div>

      {horizonData && (
        <div className="p-5 space-y-5">
          {/* KPI Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                <span>Mean Network Delay</span>
                <Clock className="w-3.5 h-3.5 text-indigo-500" />
              </div>
              <div className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {horizonData.mean_network_delay_days} days
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                <span>Max Single-Node Delay</span>
                <AlertTriangle className="w-3.5 h-3.5 text-rose-500" />
              </div>
              <div className="mt-1 text-xl font-bold text-rose-600 tabular-nums">
                {horizonData.max_single_node_delay_days} days
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                <span>Severely Impacted (&gt;14d)</span>
                <GitBranch className="w-3.5 h-3.5 text-amber-500" />
              </div>
              <div className="mt-1 text-xl font-bold text-amber-600 tabular-nums">
                {horizonData.severely_impacted_node_count} nodes
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                <span>Throughput Loss Est.</span>
                <TrendingDown className="w-3.5 h-3.5 text-rose-500" />
              </div>
              <div className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {horizonData.cumulative_production_loss_pct}%
              </div>
            </div>
          </div>

          {/* 30 / 60 / 90-Day Ripple Progression Chart + Automated Rerouting */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Horizon Progression Chart */}
            <div className="p-4 rounded-xl bg-slate-50/70 border border-slate-200/80 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                  <BarChart3 className="w-4 h-4 text-indigo-600" />
                  <span>30 / 60 / 90-Day Ripple Escalation</span>
                </div>
                <span className="text-[10px] text-slate-400">Mean vs Peak Delay &amp; Loss</span>
              </div>
              <div className="space-y-2.5">
                {timelineComparison.map((t) => {
                  const meanWidth = Math.round((t.meanDelay / maxDelayPeak) * 100);
                  const maxWidth = Math.round((t.maxDelay / maxDelayPeak) * 100);
                  const isActive = t.key === activeHorizon;
                  return (
                    <div
                      key={t.key}
                      onClick={() => setActiveHorizon(t.key)}
                      className={`p-2 rounded-lg border cursor-pointer transition ${
                        isActive
                          ? 'bg-white border-indigo-200 shadow-sm'
                          : 'bg-white/60 border-slate-100 hover:bg-white'
                      }`}
                    >
                      <div className="flex items-center justify-between text-[11px] mb-1">
                        <span className="font-bold text-slate-800">{t.label}</span>
                        <span className="text-slate-500 tabular-nums">
                          Avg <strong>{t.meanDelay}d</strong> &bull; Max{' '}
                          <strong className="text-rose-600">{t.maxDelay}d</strong> &bull; Loss{' '}
                          <strong className="text-amber-700">{t.lossPct}%</strong>
                        </span>
                      </div>
                      <div className="h-2 w-full bg-slate-100 rounded-full overflow-hidden relative">
                        <div
                          className="h-full bg-rose-300/80 rounded-full absolute left-0 top-0"
                          style={{ width: `${maxWidth}%` }}
                        />
                        <div
                          className="h-full bg-indigo-600 rounded-full relative"
                          style={{ width: `${meanWidth}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Automated Rerouting Advisor */}
            {rerouteSuggestion && (
              <div className="p-4 rounded-xl bg-emerald-50/70 border border-emerald-200 flex flex-col justify-between space-y-3">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
                      <Route className="w-4 h-4 text-emerald-600" />
                      <span>Automated Rerouting Advisor</span>
                    </div>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white text-emerald-700 border border-emerald-200">
                      Saves ~{rerouteSuggestion.estimatedDaysSaved} Days
                    </span>
                  </div>
                  <p className="text-xs text-emerald-800">
                    <strong>{rerouteSuggestion.mode}:</strong> {rerouteSuggestion.summary}
                  </p>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] pt-1">
                    {rerouteSuggestion.path.map((nodeId, idx) => (
                      <React.Fragment key={`${nodeId}-${idx}`}>
                        <span className="px-2 py-1 rounded-md bg-white border border-emerald-200 font-semibold text-slate-800">
                          {nodeNameById[nodeId] || nodeId}
                        </span>
                        {idx < rerouteSuggestion.path.length - 1 && (
                          <ArrowRight className="w-3 h-3 text-emerald-600 shrink-0" />
                        )}
                      </React.Fragment>
                    ))}
                  </div>
                </div>

                {onPreviewReroute && (
                  <button
                    type="button"
                    onClick={() =>
                      onPreviewReroute(isPreviewing ? null : rerouteSuggestion.path)
                    }
                    className={`w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-xs font-semibold transition cursor-pointer ${
                      isPreviewing
                        ? 'bg-emerald-700 text-white hover:bg-emerald-800'
                        : 'bg-white text-emerald-800 border border-emerald-300 hover:bg-emerald-100'
                    }`}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>
                      {isPreviewing
                        ? 'Bypass Highlighted on Topology (Click to Clear)'
                        : 'Highlight Alternate Reroute on Topology'}
                    </span>
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Critical Delay Path */}
          {prediction.critical_delay_path?.length > 0 && (
            <div className="p-3.5 rounded-xl bg-rose-50/70 border border-rose-200/80">
              <span className="text-[10px] font-bold uppercase tracking-wider text-rose-700 block mb-2">
                Critical Propagation Path
              </span>
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {prediction.critical_delay_path.map((nodeId, idx) => (
                  <React.Fragment key={nodeId}>
                    <span className="px-2.5 py-1 rounded-md bg-white border border-rose-200 font-semibold text-slate-800 shadow-sm">
                      {nodeNameById[nodeId] || nodeId}
                    </span>
                    {idx < prediction.critical_delay_path.length - 1 && (
                      <ArrowRight className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                    )}
                  </React.Fragment>
                ))}
              </div>
            </div>
          )}

          {/* Impacted Nodes Table + Mitigation Recommendations */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 overflow-x-auto border border-slate-200 rounded-xl">
              <div className="px-3.5 py-2.5 bg-slate-50/80 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-bold text-slate-800">
                  Multi-Hop Cascade Delays{' '}
                  <span className="font-normal text-slate-500">
                    ({filteredImpactedNodes.length} of {allImpactedNodes.length} nodes &bull; max {maxAvailableHop} hops)
                  </span>
                </div>
                <div
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 border border-slate-200"
                  role="group"
                  aria-label="Hop depth filter"
                >
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 px-1.5">
                    Hops:
                  </span>
                  {HOP_DEPTH_OPTIONS.map((hopLimit) => (
                    <button
                      key={hopLimit}
                      type="button"
                      onClick={() => setMaxHopsFilter(hopLimit)}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition cursor-pointer ${
                        maxHopsFilter === hopLimit
                          ? 'bg-white text-indigo-700 shadow-sm'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {hopLimit} Hops
                    </button>
                  ))}
                  {maxAvailableHop > 8 && (
                    <button
                      type="button"
                      onClick={() => setMaxHopsFilter('all')}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition cursor-pointer ${
                        maxHopsFilter === 'all'
                          ? 'bg-white text-indigo-700 shadow-sm'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      All ({maxAvailableHop})
                    </button>
                  )}
                </div>
              </div>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider border-b border-slate-200">
                  <tr>
                    <th className="px-3.5 py-2.5">Hop</th>
                    <th className="px-3.5 py-2.5">Facility</th>
                    <th className="px-3.5 py-2.5">Predicted Delay</th>
                    <th className="px-3.5 py-2.5">95% CI Range</th>
                    <th className="px-3.5 py-2.5">Probability</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredImpactedNodes.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                        No downstream hops affected within this node&apos;s sub-chain.
                      </td>
                    </tr>
                  ) : (
                    filteredImpactedNodes.map((imp) => (
                      <tr key={imp.node_id} className="hover:bg-slate-50/80">
                        <td className="px-3.5 py-2.5 font-semibold text-indigo-600">
                          Hop {imp.hop_distance}
                        </td>
                        <td className="px-3.5 py-2.5">
                          <div className="font-semibold text-slate-800">{imp.node_name}</div>
                          <div className="text-[10px] text-slate-400 capitalize">{imp.node_type}</div>
                        </td>
                        <td className="px-3.5 py-2.5 font-bold text-slate-900 tabular-nums">
                          +{imp.predicted_delay_days}d
                        </td>
                        <td className="px-3.5 py-2.5 text-slate-500 tabular-nums">
                          {imp.delay_confidence_lower}d – {imp.delay_confidence_upper}d
                        </td>
                        <td className="px-3.5 py-2.5">
                          <div className="flex items-center gap-2">
                            <div className="w-16 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                              <div
                                className="h-full bg-indigo-600 rounded-full"
                                style={{ width: `${Math.round(imp.propagation_probability * 100)}%` }}
                              />
                            </div>
                            <span className="font-medium text-slate-700 tabular-nums">
                              {Math.round(imp.propagation_probability * 100)}%
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {/* Recommendations */}
            <div className="p-4 rounded-xl bg-amber-50/60 border border-amber-200/80 space-y-2.5">
              <div className="flex items-center gap-2 text-amber-800 font-bold text-xs">
                <Lightbulb className="w-4 h-4 text-amber-600" />
                <span>Mitigation Playbook</span>
              </div>
              <ul className="space-y-2">
                {(prediction.recommendations || []).map((rec, idx) => (
                  <li
                    key={idx}
                    className="text-xs text-slate-700 bg-white/80 p-2.5 rounded-lg border border-amber-100 leading-relaxed"
                  >
                    {rec}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
