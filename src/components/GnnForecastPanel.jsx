import React, { useState } from 'react';
import {
  GitBranch,
  Clock,
  AlertTriangle,
  TrendingDown,
  Lightbulb,
  ArrowRight,
  Cpu,
} from 'lucide-react';

const HORIZONS = [
  { key: '30_day', label: '30-Day Impact' },
  { key: '60_day', label: '60-Day Impact' },
  { key: '90_day', label: '90-Day Impact' },
];

export default function GnnForecastPanel({ prediction, nodes = [] }) {
  const [activeHorizon, setActiveHorizon] = useState('90_day');

  if (!prediction) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-xs text-slate-500">
        Select any node on the topology canvas and click{' '}
        <strong>Predict 30/60/90d Cascade</strong> to view GNN multi-hop impact timelines.
      </div>
    );
  }

  const horizonData =
    prediction.predictions_by_horizon?.[activeHorizon] ||
    prediction.predictions_by_horizon?.['90_day'];

  const nodeNameById = Object.fromEntries(
    nodes.map((n) => [n.id, n.data?.name || n.name || n.id])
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
                GNN Multi-Hop Ripple Forecast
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
                  {horizonData.impacted_nodes?.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                        No downstream hops affected within this node&apos;s sub-chain.
                      </td>
                    </tr>
                  ) : (
                    horizonData.impacted_nodes.map((imp) => (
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
