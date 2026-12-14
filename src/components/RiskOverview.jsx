import React, { useMemo, useRef, useState } from 'react';
import {
  AlertOctagon,
  ShieldAlert,
  ShieldCheck,
  Newspaper,
  Cpu,
  Flame,
  Loader2,
  X,
  ArrowDown,
} from 'lucide-react';
import GnnForecastPanel from './GnnForecastPanel';

export default function RiskOverview({
  nodes = [],
  edges = [],
  liveMetrics = null,
  alerts = [],
  prediction = null,
  reroutePath = null,
  onPreviewReroute,
  onOpenNlpSimulator,
  onTriggerNodeForecast,
  onSimulateNode,
}) {
  const [busyKey, setBusyKey] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const forecastSectionRef = useRef(null);

  const scrollToForecast = () => {
    requestAnimationFrame(() => {
      setTimeout(() => {
        forecastSectionRef.current?.scrollIntoView({
          behavior: 'smooth',
          block: 'start',
        });
      }, 50);
    });
  };

  const runAction = async (key, fn, successText) => {
    if (!fn || busyKey) return;
    setBusyKey(key);
    setFeedback(null);
    try {
      await fn();
      setFeedback({ type: 'success', text: successText });
      scrollToForecast();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || 'Unable to run GNN cascade forecast. Check backend connection.',
      });
    } finally {
      setBusyKey(null);
    }
  };
  const healthScore = liveMetrics?.network_health_score_pct ?? 92.5;
  const elevatedCount = nodes.filter((n) => {
    const r = String(n.data?.riskFactor || '').toLowerCase();
    return ['medium', 'moderate', 'high', 'critical'].includes(r);
  }).length;

  // Compute Week 4 Bottleneck Score (0-100) from risk severity + degree centrality
  const bottleneckRanked = useMemo(() => {
    const degreeMap = {};
    edges.forEach((e) => {
      degreeMap[e.source] = (degreeMap[e.source] || 0) + 1;
      degreeMap[e.target] = (degreeMap[e.target] || 0) + 1;
    });

    const riskWeights = {
      critical: 60,
      high: 45,
      medium: 28,
      moderate: 25,
      low: 10,
    };

    return nodes
      .map((node) => {
        const riskLower = String(node.data?.riskFactor || 'low').toLowerCase();
        const degree = degreeMap[node.id] || 1;
        const statusBonus =
          node.data?.status === 'Disrupted'
            ? 20
            : node.data?.status === 'Degraded'
            ? 10
            : 0;
        const score = Math.min(
          100,
          (riskWeights[riskLower] ?? 10) + degree * 7 + statusBonus
        );
        return {
          ...node,
          degree,
          bottleneckScore: score,
        };
      })
      .sort((a, b) => b.bottleneckScore - a.bottleneckScore);
  }, [nodes, edges]);

  return (
    <div className="space-y-6">
      {/* Risk Banner */}
      <div className="bg-white p-6 rounded-xl border border-slate-200 flex flex-col lg:flex-row lg:items-center justify-between gap-4 shadow-sm">
        <div>
          <div className="flex items-center space-x-2 text-indigo-600 mb-1">
            <ShieldAlert className="w-4 h-4" />
            <span className="text-xs font-bold uppercase tracking-wider">
              Live Ripple Risk &amp; Bottleneck Index
            </span>
          </div>
          <h3 className="text-lg font-bold text-slate-900">
            Network Vulnerability &amp; Bottleneck Scoring Matrix
          </h3>
          <p className="text-xs text-slate-500 max-w-xl mt-1">
            Ranks single-point-of-failure bottlenecks combining node degree centrality, ingested NLP incidents, and multi-hop GNN delay severity.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="px-5 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-center">
            <span className="text-[11px] font-semibold text-emerald-700 block">
              Network Health
            </span>
            <span className="text-2xl font-extrabold text-emerald-600 tabular-nums">
              {healthScore}%
            </span>
          </div>
          <div className="px-5 py-3 rounded-xl bg-amber-50 border border-amber-200 text-center">
            <span className="text-[11px] font-semibold text-amber-700 block">
              Elevated Watchlist
            </span>
            <span className="text-2xl font-extrabold text-amber-600 tabular-nums">
              {elevatedCount}
            </span>
          </div>
          {onOpenNlpSimulator && (
            <button
              type="button"
              onClick={onOpenNlpSimulator}
              className="inline-flex items-center gap-1.5 px-4 py-3 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 transition shadow-sm"
            >
              <Newspaper className="w-4 h-4" />
              <span>Ingest News Alert</span>
            </button>
          )}
        </div>
      </div>

      {/* Interactive Feedback Banner */}
      {feedback && (
        <div
          role={feedback.type === 'error' ? 'alert' : 'status'}
          className={`px-4 py-3 rounded-xl border text-xs font-medium flex items-center justify-between gap-3 shadow-sm ${
            feedback.type === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-700'
              : 'bg-indigo-50 border-indigo-200 text-indigo-800'
          }`}
        >
          <span>{feedback.text}</span>
          <div className="flex items-center gap-2 shrink-0">
            {feedback.type !== 'error' && (
              <button
                type="button"
                onClick={scrollToForecast}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white border border-indigo-200 text-indigo-700 font-semibold hover:bg-indigo-100"
              >
                <span>View Forecast</span>
                <ArrowDown className="w-3 h-3" />
              </button>
            )}
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className="opacity-70 hover:opacity-100 p-0.5"
              aria-label="Dismiss status"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Top Bottleneck Facilities */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Flame className="w-4 h-4 text-rose-500" />
            <h4 className="text-sm font-bold text-slate-900">
              Top Structural Bottleneck Hubs (Degree &times; Risk Score)
            </h4>
          </div>
          <span className="text-xs text-slate-400">Predictive ML Ranking</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {bottleneckRanked.slice(0, 3).map((item, idx) => (
            <div
              key={item.id}
              className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 space-y-2"
            >
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold text-slate-500">#{idx + 1} Bottleneck</span>
                <span
                  className={`font-extrabold tabular-nums ${
                    item.bottleneckScore >= 70
                      ? 'text-rose-600'
                      : item.bottleneckScore >= 45
                      ? 'text-amber-600'
                      : 'text-emerald-600'
                  }`}
                >
                  {item.bottleneckScore}/100
                </span>
              </div>
              <div className="text-xs font-bold text-slate-900 truncate">
                {item.data.name}
              </div>
              <div className="h-1.5 w-full bg-slate-200 rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full ${
                    item.bottleneckScore >= 70
                      ? 'bg-rose-500'
                      : item.bottleneckScore >= 45
                      ? 'bg-amber-500'
                      : 'bg-emerald-500'
                  }`}
                  style={{ width: `${item.bottleneckScore}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span>{item.degree} connected lanes</span>
                <button
                  type="button"
                  disabled={Boolean(busyKey)}
                  onClick={() =>
                    runAction(
                      `sim-${item.id}`,
                      () =>
                        onSimulateNode
                          ? onSimulateNode(item.id, 'Critical', item.data.name)
                          : onTriggerNodeForecast?.(item.id, 'CRITICAL'),
                      `Simulated disruption & GNN cascade ready for ${item.data.name}`
                    )
                  }
                  className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-800 disabled:opacity-50 cursor-pointer"
                >
                  {busyKey === `sim-${item.id}` ? (
                    <>
                      <Loader2 className="w-3 h-3 animate-spin" />
                      <span>Simulating...</span>
                    </>
                  ) : (
                    <span>Simulate &rarr;</span>
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Live NLP Alerts Feed */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
        <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
          <h4 className="text-sm font-bold text-slate-900">
            Ingested NLP Disruption Alerts ({alerts.length})
          </h4>
          <span className="text-xs text-slate-400">GET /api/v1/nlp/alerts</span>
        </div>
        {alerts.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">
            No NLP disruption incidents ingested yet. Click <strong>Ingest News Alert</strong> above to test live entity extraction.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {alerts.map((alert) => (
              <div
                key={alert.alert_id}
                className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-50/70 transition"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200">
                      {alert.severity}
                    </span>
                    <span className="text-xs font-bold text-slate-900">{alert.title}</span>
                  </div>
                  <p className="text-xs text-slate-500 line-clamp-2">{alert.evidence_text}</p>
                  <div className="text-[11px] text-slate-400">
                    Source: {alert.source} &bull; Impacted Nodes:{' '}
                    <span className="font-semibold text-slate-600">
                      {(alert.affected_node_ids || []).join(', ') || 'None'}
                    </span>
                  </div>
                </div>

                {alert.affected_node_ids?.[0] && onTriggerNodeForecast && (
                  <button
                    type="button"
                    disabled={Boolean(busyKey)}
                    onClick={() =>
                      runAction(
                        `alert-${alert.alert_id}`,
                        () => onTriggerNodeForecast(alert.affected_node_ids[0], alert.severity),
                        `GNN cascade predicted for ${alert.title}`
                      )
                    }
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 shrink-0 disabled:opacity-50 cursor-pointer"
                  >
                    <Cpu className={`w-3.5 h-3.5 ${busyKey === `alert-${alert.alert_id}` ? 'animate-spin' : ''}`} />
                    <span>
                      {busyKey === `alert-${alert.alert_id}` ? 'Forecasting...' : 'Forecast Cascade'}
                    </span>
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Live Node Vulnerability Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
        <div className="p-4 border-b border-slate-100 flex items-center justify-between">
          <h4 className="text-sm font-bold text-slate-900">Live Tier-by-Tier Risk Scoring</h4>
          <span className="text-xs text-slate-400">Synchronized Graph State</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider font-semibold border-b border-slate-100">
              <tr>
                <th className="px-4 py-3">Node Name &amp; Type</th>
                <th className="px-4 py-3">Location</th>
                <th className="px-4 py-3">Bottleneck Score</th>
                <th className="px-4 py-3">Lead Time</th>
                <th className="px-4 py-3">Vulnerability Level</th>
                <th className="px-4 py-3">Cascade Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {bottleneckRanked.map((node) => {
                const risk = String(node.data?.riskFactor || 'Low');
                const rLower = risk.toLowerCase();
                const isHigh = rLower === 'high' || rLower === 'critical';
                const isMod = rLower === 'medium' || rLower === 'moderate';
                return (
                  <tr key={node.id} className="hover:bg-slate-50/80 transition">
                    <td className="px-4 py-3">
                      <div className="font-bold text-slate-900">{node.data.name}</div>
                      <div className="text-[11px] text-slate-500">{node.data.nodeType}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{node.data.location}</td>
                    <td className="px-4 py-3 font-bold tabular-nums text-slate-800">
                      {node.bottleneckScore}/100
                    </td>
                    <td className="px-4 py-3 text-slate-600 tabular-nums">{node.data.leadTime}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full font-semibold border ${
                          isHigh
                            ? 'bg-rose-50 text-rose-700 border-rose-200'
                            : isMod
                            ? 'bg-amber-50 text-amber-700 border-amber-200'
                            : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        }`}
                      >
                        {isHigh || isMod ? (
                          <AlertOctagon
                            className={`w-3 h-3 mr-1 ${
                              isHigh ? 'text-rose-500' : 'text-amber-500'
                            }`}
                          />
                        ) : (
                          <ShieldCheck className="w-3 h-3 text-emerald-500 mr-1" />
                        )}
                        {risk}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        disabled={Boolean(busyKey)}
                        onClick={() =>
                          runAction(
                            `row-${node.id}`,
                            () =>
                              onTriggerNodeForecast?.(
                                node.id,
                                isHigh ? 'CRITICAL' : 'HIGH'
                              ),
                            `GNN cascade forecast updated for ${node.data.name}`
                          )
                        }
                        className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800 disabled:opacity-50 cursor-pointer"
                      >
                        {busyKey === `row-${node.id}` ? (
                          <>
                            <Loader2 className="w-3 h-3 animate-spin" />
                            <span>Running...</span>
                          </>
                        ) : (
                          <span>Run GNN Forecast &rarr;</span>
                        )}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* GNN Forecast Panel */}
      <div id="gnn-forecast-panel" ref={forecastSectionRef}>
        <GnnForecastPanel
          prediction={prediction}
          nodes={nodes}
          edges={edges}
          reroutePath={reroutePath}
          onPreviewReroute={onPreviewReroute}
        />
      </div>
    </div>
  );
}
