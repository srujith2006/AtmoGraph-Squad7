import React, { useState, useCallback, useMemo, useEffect } from 'react';
import {
  ReactFlow,
  Controls,
  Background,
  MiniMap,
  BackgroundVariant,
  applyNodeChanges,
  applyEdgeChanges,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import CustomNode from './CustomNode';
import GnnForecastPanel from './GnnForecastPanel';
import {
  simulateDisruption,
  runRipplePrediction,
  fetchSyntheticTopology,
} from '../services/api';
import {
  X,
  MapPin,
  Clock,
  Gauge,
  Shield,
  Zap,
  RefreshCw,
  Activity,
  Cpu,
  Layers,
  Newspaper,
  Sparkles,
} from 'lucide-react';

const nodeTypes = {
  supplyChainNode: CustomNode,
};

const ECHELON_ORDER = {
  supplier: 0,
  raw_material: 0,
  component: 1,
  port: 1,
  manufacturer: 2,
  assembly: 2,
  warehouse: 3,
  distribution: 3,
  retailer: 4,
  retail: 4,
  customer: 5,
};

export function applyEchelonLayout(rawNodes) {
  const columns = new Map();
  rawNodes.forEach((node) => {
    const cat = String(node.data?.category || 'supplier').toLowerCase();
    const col = ECHELON_ORDER[cat] ?? 2;
    if (!columns.has(col)) columns.set(col, []);
    columns.get(col).push(node);
  });

  const sortedCols = Array.from(columns.keys()).sort((a, b) => a - b);
  const positioned = [];
  sortedCols.forEach((colKey, colIndex) => {
    const bucket = columns.get(colKey);
    const totalHeight = (bucket.length - 1) * 165;
    const startY = Math.max(40, 230 - totalHeight / 2);
    bucket.forEach((node, rowIdx) => {
      positioned.push({
        ...node,
        position: {
          x: 50 + colIndex * 310,
          y: startY + rowIdx * 165,
        },
      });
    });
  });

  return positioned;
}

export default function NetworkGraph({
  nodes,
  edges,
  setNodes,
  setEdges,
  isLiveApi,
  isLoading,
  onSyncTopology,
  onAfterMutation,
  prediction,
  onPredictionUpdate,
  reroutePath = null,
  onPreviewReroute,
  searchQuery = '',
  onOpenNlpSimulator,
  wsSocket,
  externalSelectedNodeId = null,
  onExternalNodeHandled,
}) {
  const [selectedNode, setSelectedNode] = useState(null);
  const [simSeverity, setSimSeverity] = useState('High');
  const [simDelayDays, setSimDelayDays] = useState(14);
  const [simulating, setSimulating] = useState(false);
  const [predicting, setPredicting] = useState(false);
  const [layoutMode, setLayoutMode] = useState('echelon'); // 'echelon' | 'synthetic'
  const [syntheticLoading, setSyntheticLoading] = useState(false);
  const [stressStats, setStressStats] = useState(null);
  const [statusBanner, setStatusBanner] = useState(null);

  useEffect(() => {
    if (!externalSelectedNodeId || !nodes.length) return;
    const match = nodes.find((n) => n.id === externalSelectedNodeId);
    if (match) {
      setSelectedNode(match);
      setStatusBanner({
        type: 'info',
        text: `Selected ${match.data?.name || match.id} — choose severity and click Trigger Disruption Ripple or Predict 30/60/90d Cascade.`,
      });
    }
    onExternalNodeHandled?.();
  }, [externalSelectedNodeId, nodes, onExternalNodeHandled]);

  useEffect(() => {
    if (reroutePath && reroutePath.length >= 2) {
      const nameById = Object.fromEntries(
        nodes.map((n) => [n.id, n.data?.name || n.id])
      );
      const labels = reroutePath.map((id) => nameById[id] || id).join(' → ');
      setStatusBanner({
        type: 'success',
        text: `Alternate bypass route highlighted on topology: ${labels}`,
      });
    }
  }, [reroutePath, nodes]);

  const onNodesChange = useCallback(
    (changes) => setNodes((nds) => applyNodeChanges(changes, nds)),
    [setNodes]
  );

  const onEdgesChange = useCallback(
    (changes) => setEdges((eds) => applyEdgeChanges(changes, eds)),
    [setEdges]
  );

  const onNodeClick = useCallback((event, node) => {
    setSelectedNode(node);
    setStatusBanner(null);
  }, []);

  const onPaneClick = useCallback(() => {
    setSelectedNode(null);
  }, []);

  const criticalPathSet = useMemo(
    () => new Set(prediction?.critical_delay_path || []),
    [prediction]
  );

  const criticalEdgePairs = useMemo(() => {
    const path = prediction?.critical_delay_path || [];
    const pairs = new Set();
    for (let i = 0; i < path.length - 1; i++) {
      pairs.add(`${path[i]}->${path[i + 1]}`);
    }
    return pairs;
  }, [prediction]);

  const decoratedNodes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return nodes.map((node) => {
      const name = String(node.data?.name || '').toLowerCase();
      const loc = String(node.data?.location || '').toLowerCase();
      const out = String(node.data?.keyOutput || '').toLowerCase();
      const matches = !q || name.includes(q) || loc.includes(q) || out.includes(q);
      return {
        ...node,
        data: {
          ...node.data,
          isCriticalPath: criticalPathSet.has(node.id),
          isSearchMatch: Boolean(q && matches),
          isDimmed: Boolean(q && !matches),
        },
      };
    });
  }, [nodes, searchQuery, criticalPathSet]);

  const decoratedEdges = useMemo(() => {
    const baseEdges = edges.map((edge) => {
      const isCrit = criticalEdgePairs.has(`${edge.source}->${edge.target}`);
      if (!isCrit) return edge;
      return {
        ...edge,
        animated: true,
        style: {
          ...(edge.style || {}),
          stroke: '#e11d48',
          strokeWidth: 3,
        },
      };
    });

    if (reroutePath && reroutePath.length >= 2) {
      for (let i = 0; i < reroutePath.length - 1; i++) {
        const src = reroutePath[i];
        const dst = reroutePath[i + 1];
        baseEdges.push({
          id: `reroute-${src}-${dst}-${i}`,
          source: src,
          target: dst,
          animated: true,
          label: 'AI Reroute Bypass',
          style: {
            stroke: '#10b981',
            strokeWidth: 3,
            strokeDasharray: '6 4',
          },
          labelStyle: { fill: '#047857', fontWeight: 700, fontSize: 10 },
        });
      }
    }

    return baseEdges;
  }, [edges, criticalEdgePairs, reroutePath]);

  const handleSimulateDisruption = async () => {
    if (!selectedNode) return;
    setSimulating(true);
    setStatusBanner(null);
    try {
      const updated = await simulateDisruption(
        selectedNode.id,
        simSeverity,
        `Simulated ${simSeverity.toLowerCase()} disruption at ${selectedNode.data.name}`,
        Number(simDelayDays)
      );
      if (updated && updated.react_flow_nodes) {
        const laidOut = applyEchelonLayout(updated.react_flow_nodes);
        setNodes(laidOut);
        setEdges(updated.react_flow_edges || []);
        const updatedSelected = laidOut.find((n) => n.id === selectedNode.id);
        if (updatedSelected) setSelectedNode(updatedSelected);
      }
      const gnnPred = await runRipplePrediction(
        selectedNode.id,
        simSeverity.toUpperCase()
      );
      if (gnnPred) onPredictionUpdate?.(gnnPred);
      wsSocket?.sendRippleTrigger?.(selectedNode.id, simSeverity.toUpperCase());
      await onAfterMutation?.();
      setStatusBanner({
        type: 'success',
        text: `Injected ${simSeverity} disruption (+${simDelayDays}d) at ${selectedNode.data.name}`,
      });
    } catch (err) {
      setStatusBanner({
        type: 'error',
        text: err.message || 'Disruption simulation failed',
      });
    } finally {
      setSimulating(false);
    }
  };

  const handleRunGnnOnly = async () => {
    if (!selectedNode) return;
    setPredicting(true);
    setStatusBanner(null);
    try {
      const gnnPred = await runRipplePrediction(
        selectedNode.id,
        simSeverity.toUpperCase()
      );
      if (gnnPred) {
        onPredictionUpdate?.(gnnPred);
        setStatusBanner({
          type: 'info',
          text: `GNN cascade predicted for ${selectedNode.data.name} (${simSeverity.toUpperCase()})`,
        });
      }
    } catch (err) {
      setStatusBanner({
        type: 'error',
        text: err.message || 'GNN inference failed',
      });
    } finally {
      setPredicting(false);
    }
  };

  const handleLoadSyntheticScale = async (targetCount = 1000) => {
    setSyntheticLoading(true);
    setStatusBanner(null);
    const t0 = performance.now();
    try {
      const synth = await fetchSyntheticTopology(targetCount, 1.8);
      if (synth?.react_flow_nodes) {
        const staticEdges = (synth.react_flow_edges || []).map((e) => ({
          ...e,
          animated: false,
        }));
        setNodes(synth.react_flow_nodes);
        setEdges(staticEdges);
        setSelectedNode(null);
        setLayoutMode('synthetic');
        const elapsedMs = Math.round(performance.now() - t0);
        setStressStats({
          nodeCount: synth.react_flow_nodes.length,
          edgeCount: staticEdges.length,
          elapsedMs,
        });
        setStatusBanner({
          type: 'info',
          text: `Stress Visualization Ready: ${synth.react_flow_nodes.length.toLocaleString()} nodes & ${staticEdges.length.toLocaleString()} edges rendered in ${elapsedMs}ms (Viewport Culling Active)`,
        });
      }
    } catch (err) {
      setStatusBanner({
        type: 'error',
        text: err.message || 'Failed to load synthetic DAG',
      });
    } finally {
      setSyntheticLoading(false);
    }
  };

  const handleReturnToLiveGraph = async () => {
    setLayoutMode('echelon');
    setStressStats(null);
    setSelectedNode(null);
    setStatusBanner(null);
    await onSyncTopology?.();
  };

  const legend = useMemo(
    () => [
      { label: 'Supplier', color: 'bg-emerald-500' },
      { label: 'Port Hub', color: 'bg-amber-500' },
      { label: 'Manufacturer', color: 'bg-indigo-500' },
      { label: 'Warehouse', color: 'bg-cyan-500' },
      { label: 'Retailer', color: 'bg-rose-500' },
    ],
    []
  );

  return (
    <div className="space-y-6">
      <div
        id="topology-canvas-section"
        className="relative w-full h-[600px] bg-white rounded-xl border border-slate-200 overflow-hidden flex flex-col shadow-sm"
      >
        {/* Canvas Header */}
        <div className="px-5 py-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3 bg-white z-10">
          <div className="flex items-center space-x-3">
            <div>
              <div className="flex items-center flex-wrap gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Supply Chain Topology
                </h2>
                {layoutMode === 'synthetic' ? (
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-purple-700 bg-purple-50 border border-purple-200 px-2 py-0.5 rounded-full">
                    <Sparkles className="w-3 h-3" />
                    {stressStats
                      ? `${stressStats.nodeCount.toLocaleString()} Nodes · ${stressStats.edgeCount.toLocaleString()} Edges (${stressStats.elapsedMs}ms)`
                      : 'Synthetic Stress DAG'}
                  </span>
                ) : isLiveApi ? (
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
                    <Activity className="w-3 h-3 text-emerald-600 animate-pulse" />
                    FastAPI Live ({nodes.length} nodes)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 bg-slate-100 border border-slate-200 px-2 py-0.5 rounded-full">
                    Local Mock
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400">
                Click any facility to inject disruptions or simulate 30/60/90-day GNN propagation
              </p>
            </div>
          </div>

          {/* Legend & Action Controls */}
          <div className="flex items-center flex-wrap gap-2.5 text-xs text-slate-600">
            <div className="hidden xl:flex items-center gap-3 mr-1">
              {legend.map((item) => (
                <div key={item.label} className="flex items-center space-x-1.5">
                  <span className={`w-2 h-2 rounded-full ${item.color}`} />
                  <span className="text-[11px] text-slate-500">{item.label}</span>
                </div>
              ))}
            </div>

            {onOpenNlpSimulator && (
              <button
                onClick={onOpenNlpSimulator}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 rounded-lg transition-colors"
              >
                <Newspaper className="w-3.5 h-3.5" />
                <span>Simulate News</span>
              </button>
            )}

            {layoutMode === 'synthetic' && (
              <button
                onClick={handleReturnToLiveGraph}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 rounded-lg transition-colors"
              >
                <Activity className="w-3.5 h-3.5" />
                <span>Live Graph</span>
              </button>
            )}

            <button
              onClick={() => handleLoadSyntheticScale(1000)}
              disabled={syntheticLoading}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium border rounded-lg transition-colors ${
                stressStats?.nodeCount === 1000
                  ? 'text-purple-700 bg-purple-50 border-purple-200'
                  : 'text-slate-600 bg-slate-50 hover:bg-slate-100 border-slate-200'
              }`}
              title="Benchmark rendering 1,000 interconnected nodes without browser freeze"
            >
              <Layers className="w-3.5 h-3.5" />
              <span>1,000 Nodes</span>
            </button>

            <button
              onClick={() => handleLoadSyntheticScale(2000)}
              disabled={syntheticLoading}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium border rounded-lg transition-colors ${
                stressStats?.nodeCount === 2000
                  ? 'text-purple-700 bg-purple-50 border-purple-200'
                  : 'text-slate-600 bg-slate-50 hover:bg-slate-100 border-slate-200'
              }`}
              title="Benchmark rendering 2,000 interconnected nodes without browser freeze"
            >
              <Layers className="w-3.5 h-3.5" />
              <span>2,000 Nodes</span>
            </button>

            <button
              onClick={handleReturnToLiveGraph}
              disabled={isLoading}
              className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-slate-600 bg-slate-50 hover:bg-slate-100 border border-slate-200 rounded-lg transition-colors"
              title="Refresh from FastAPI backend"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-indigo-600' : ''}`}
              />
              <span>Sync</span>
            </button>
          </div>
        </div>

        {/* Status Toast inside Canvas */}
        {statusBanner && (
          <div
            className={`mx-4 mt-3 px-3.5 py-2 rounded-lg border text-xs font-medium flex items-center justify-between z-20 ${
              statusBanner.type === 'error'
                ? 'bg-rose-50 border-rose-200 text-rose-700'
                : statusBanner.type === 'info'
                ? 'bg-indigo-50 border-indigo-200 text-indigo-700'
                : 'bg-emerald-50 border-emerald-200 text-emerald-700'
            }`}
          >
            <span>{statusBanner.text}</span>
            <button
              onClick={() => setStatusBanner(null)}
              className="ml-2 opacity-70 hover:opacity-100"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Main Flow Canvas */}
        <div className="relative flex-1 w-full h-full bg-slate-50/50">
          <ReactFlow
            nodes={decoratedNodes}
            edges={decoratedEdges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={onNodeClick}
            onPaneClick={onPaneClick}
            nodeTypes={nodeTypes}
            onlyRenderVisibleElements={true}
            nodesDraggable={nodes.length <= 200}
            fitView
            fitViewOptions={{ padding: 0.18 }}
            minZoom={0.05}
            maxZoom={1.5}
          >
            <Background color="#cbd5e1" gap={20} size={1} variant={BackgroundVariant.Dots} />
            <Controls position="bottom-left" showInteractive={false} className="shadow-sm rounded-lg" />
            <MiniMap
              position="bottom-right"
              nodeColor={(node) => {
                const risk = String(node.data?.riskFactor || '').toLowerCase();
                if (risk === 'critical' || node.data?.status === 'Disrupted') return '#e11d48';
                if (risk === 'high') return '#ea580c';
                const cat = String(node.data?.category || '').toLowerCase();
                switch (cat) {
                  case 'raw_material':
                  case 'supplier':
                    return '#10b981';
                  case 'component':
                    return '#0284c7';
                  case 'assembly':
                  case 'manufacturer':
                    return '#6366f1';
                  case 'distribution':
                  case 'port':
                    return '#f59e0b';
                  case 'warehouse':
                    return '#06b6d4';
                  case 'retail':
                  case 'retailer':
                    return '#f43f5e';
                  default:
                    return '#64748b';
                }
              }}
              maskColor="rgba(248, 250, 252, 0.7)"
              className="border border-slate-200 rounded-lg overflow-hidden shadow-sm"
            />
          </ReactFlow>

          {/* Selected Node Details & Simulation Controls */}
          {selectedNode && (
            <div className="absolute top-4 right-4 z-20 w-80 bg-white rounded-xl border border-slate-200 shadow-xl p-4 max-h-[calc(100%-2rem)] overflow-y-auto">
              <div className="flex items-start justify-between pb-2 border-b border-slate-100">
                <div className="min-w-0 pr-2">
                  <span className="text-[10px] font-semibold uppercase text-indigo-600 tracking-wider">
                    {selectedNode.data.nodeType || 'Node Details'} &bull; {selectedNode.id}
                  </span>
                  <h4 className="text-sm font-bold text-slate-900 leading-tight truncate">
                    {selectedNode.data.name}
                  </h4>
                </div>
                <button
                  onClick={() => setSelectedNode(null)}
                  className="text-slate-400 hover:text-slate-600 p-1 rounded-md hover:bg-slate-50 transition-colors"
                  aria-label="Close"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="mt-3 space-y-2 text-xs">
                <div className="flex items-center justify-between text-slate-600">
                  <span className="text-slate-400 flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5" /> Location
                  </span>
                  <span className="font-medium text-slate-800">{selectedNode.data.location}</span>
                </div>

                <div className="flex items-center justify-between text-slate-600">
                  <span className="text-slate-400 flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5" /> Lead Time
                  </span>
                  <span className="font-medium text-slate-800">{selectedNode.data.leadTime}</span>
                </div>

                <div className="flex items-center justify-between text-slate-600">
                  <span className="text-slate-400 flex items-center gap-1.5">
                    <Gauge className="w-3.5 h-3.5" /> Capacity
                  </span>
                  <span className="font-medium text-slate-800">{selectedNode.data.capacity}</span>
                </div>

                <div className="flex items-center justify-between text-slate-600">
                  <span className="text-slate-400 flex items-center gap-1.5">
                    <Shield className="w-3.5 h-3.5" /> Current Risk
                  </span>
                  <span
                    className={`font-semibold px-2 py-0.5 rounded text-[11px] border ${
                      selectedNode.data.riskFactor === 'High' ||
                      selectedNode.data.riskFactor === 'Critical'
                        ? 'bg-rose-50 text-rose-600 border-rose-200'
                        : selectedNode.data.riskFactor === 'Medium' ||
                          selectedNode.data.riskFactor === 'Moderate'
                        ? 'bg-amber-50 text-amber-600 border-amber-200'
                        : 'bg-emerald-50 text-emerald-600 border-emerald-200'
                    }`}
                  >
                    {selectedNode.data.riskFactor}
                  </span>
                </div>

                <div className="pt-2 border-t border-slate-100">
                  <span className="text-[10px] text-slate-400 uppercase font-semibold">
                    Primary Output
                  </span>
                  <p className="text-xs text-slate-700 mt-0.5">
                    {selectedNode.data.keyOutput || 'General Cargo'}
                  </p>
                </div>

                {/* Configurable Disruption & GNN Triggers */}
                {layoutMode !== 'synthetic' && (
                  <div className="pt-3 border-t border-slate-100 space-y-2.5">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">
                          Severity
                        </label>
                        <select
                          value={simSeverity}
                          onChange={(e) => setSimSeverity(e.target.value)}
                          className="w-full px-2 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
                        >
                          <option value="Low">Low</option>
                          <option value="Medium">Medium</option>
                          <option value="High">High</option>
                          <option value="Critical">Critical</option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">
                          Delay (+Days)
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={60}
                          value={simDelayDays}
                          onChange={(e) => setSimDelayDays(e.target.value)}
                          className="w-full px-2 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
                        />
                      </div>
                    </div>

                    <button
                      onClick={handleSimulateDisruption}
                      disabled={simulating}
                      className="w-full flex items-center justify-center gap-1.5 py-2 px-3 text-xs font-semibold text-white bg-rose-600 hover:bg-rose-700 active:bg-rose-800 rounded-lg shadow-sm transition-all disabled:opacity-50"
                    >
                      <Zap className={`w-3.5 h-3.5 ${simulating ? 'animate-bounce' : ''}`} />
                      <span>
                        {simulating ? 'Injecting Disruption...' : 'Trigger Disruption Ripple'}
                      </span>
                    </button>

                    <button
                      onClick={handleRunGnnOnly}
                      disabled={predicting}
                      className="w-full flex items-center justify-center gap-1.5 py-2 px-3 text-xs font-semibold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 rounded-lg transition-all disabled:opacity-50"
                    >
                      <Cpu className={`w-3.5 h-3.5 ${predicting ? 'animate-spin' : ''}`} />
                      <span>
                        {predicting ? 'Running GNN Model...' : 'Predict 30/60/90d Cascade'}
                      </span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Live 30/60/90-Day GNN Forecast & Rerouting Panel */}
      <GnnForecastPanel
        prediction={prediction}
        nodes={nodes}
        edges={edges}
        reroutePath={reroutePath}
        onPreviewReroute={onPreviewReroute}
      />
    </div>
  );
}
