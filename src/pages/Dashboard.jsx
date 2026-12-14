import React, { useState, useEffect, useCallback, useRef } from 'react';
import Header from '../components/Header';
import SummaryCard from '../components/SummaryCard';
import NetworkGraph, { applyEchelonLayout } from '../components/NetworkGraph';
import SuppliersView from '../components/SuppliersView';
import RiskOverview from '../components/RiskOverview';
import Neo4jRoutesView from '../components/Neo4jRoutesView';
import SettingsView from '../components/SettingsView';
import NlpNewsModal from '../components/NlpNewsModal';
import {
  initialNodes,
  initialEdges,
  summaryMetrics as defaultMetrics,
} from '../data/supplyChainData';
import {
  fetchGraphMetrics,
  fetchGraphTopology,
  fetchLatestPrediction,
  fetchNlpAlerts,
  runRipplePrediction,
  simulateDisruption,
  createRippleSocket,
} from '../services/api';

function buildMetricCards(data) {
  if (!data) return defaultMetrics;
  return [
    {
      id: 'suppliers',
      title: 'Total Suppliers',
      value: String(data.total_suppliers),
      subtext: 'Tier 1 & Tier 2 verified partners',
      iconName: 'Building2',
      tone: 'emerald',
    },
    {
      id: 'manufacturing',
      title: 'Manufacturing & Ports',
      value: String(data.manufacturing_units + data.distribution_centers),
      subtext: `${data.manufacturing_units} factories · ${data.distribution_centers} ports/DCs`,
      iconName: 'Factory',
      tone: 'indigo',
    },
    {
      id: 'disruptions',
      title: 'Active Disruptions',
      value: String(data.active_disruptions),
      subtext: `${data.high_risk_node_count} high/critical nodes`,
      iconName: 'AlertTriangle',
      tone: data.active_disruptions > 0 ? 'rose' : 'amber',
    },
    {
      id: 'health',
      title: 'Network Health Score',
      value: `${data.network_health_score_pct}%`,
      subtext: `${data.retail_locations} downstream retail hubs`,
      iconName: 'HeartPulse',
      tone: data.network_health_score_pct >= 80 ? 'emerald' : 'amber',
    },
  ];
}

export default function Dashboard({ activeTab, setActiveTab, setIsSidebarOpen }) {
  const [nodes, setNodes] = useState(() => applyEchelonLayout(initialNodes));
  const [rawNodes, setRawNodes] = useState([]);
  const [edges, setEdges] = useState(initialEdges);
  const [metricsData, setMetricsData] = useState(null);
  const [metricCards, setMetricCards] = useState(defaultMetrics);
  const [alerts, setAlerts] = useState([]);
  const [prediction, setPrediction] = useState(null);
  const [reroutePath, setReroutePath] = useState(null);
  const [isLiveApi, setIsLiveApi] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [wsStatus, setWsStatus] = useState('connecting');
  const [wsReconnectCount, setWsReconnectCount] = useState(0);
  const [isNlpModalOpen, setIsNlpModalOpen] = useState(false);
  const [selectedNodeIdForGraph, setSelectedNodeIdForGraph] = useState(null);
  const wsRef = useRef(null);

  const syncAllData = useCallback(async () => {
    setIsLoading(true);
    const [topo, metrics, nlpAlerts, latestPred] = await Promise.all([
      fetchGraphTopology(),
      fetchGraphMetrics(),
      fetchNlpAlerts(),
      fetchLatestPrediction(),
    ]);

    if (topo && topo.react_flow_nodes && topo.react_flow_nodes.length > 0) {
      setRawNodes(topo.nodes || []);
      setNodes(applyEchelonLayout(topo.react_flow_nodes));
      setEdges(topo.react_flow_edges || []);
      setIsLiveApi(true);
    } else {
      setIsLiveApi(false);
    }

    if (metrics) {
      setMetricsData(metrics);
      setMetricCards(buildMetricCards(metrics));
    }

    if (Array.isArray(nlpAlerts)) {
      setAlerts(nlpAlerts);
    }

    if (latestPred) {
      setPrediction(latestPred);
    }
    setIsLoading(false);
  }, []);

  const refreshMetricsAndAlerts = useCallback(async () => {
    const [metrics, nlpAlerts] = await Promise.all([
      fetchGraphMetrics(),
      fetchNlpAlerts(),
    ]);
    if (metrics) {
      setMetricsData(metrics);
      setMetricCards(buildMetricCards(metrics));
    }
    if (Array.isArray(nlpAlerts)) {
      setAlerts(nlpAlerts);
    }
  }, []);

  useEffect(() => {
    syncAllData();
  }, [syncAllData]);

  useEffect(() => {
    const socket = createRippleSocket({
      onStatusChange: (status) => setWsStatus(status),
      onReconnectAttempt: (attempt) => setWsReconnectCount(attempt),
      onMessage: (msg) => {
        if (
          msg?.type === 'gnn_ripple_broadcast' ||
          msg?.type === 'ripple_prediction_broadcast' ||
          msg?.type === 'node_risk_updated' ||
          msg?.type === 'ws_reconnected'
        ) {
          syncAllData();
        }
      },
    });
    wsRef.current = socket;
    return () => socket.close();
  }, [syncAllData]);

  const handleNlpIngestSuccess = async (ingestRes, gnnPred) => {
    if (gnnPred) {
      setPrediction(gnnPred);
      setReroutePath(null);
    }
    await syncAllData();
  };

  const handleTriggerNodeForecast = async (nodeId, severity = 'HIGH') => {
    const gnnPred = await runRipplePrediction(nodeId, severity);
    if (gnnPred) {
      setPrediction(gnnPred);
      setReroutePath(null);
    }
    return gnnPred;
  };

  const handleSimulateNode = async (nodeId, severity = 'Critical', nodeName = nodeId) => {
    await simulateDisruption(
      nodeId,
      severity,
      `Simulated ${String(severity).toLowerCase()} disruption at ${nodeName}`,
      14.0
    );
    const gnnPred = await runRipplePrediction(nodeId, String(severity).toUpperCase());
    if (gnnPred) {
      setPrediction(gnnPred);
      setReroutePath(null);
    }
    await syncAllData();
    return gnnPred;
  };

  const handlePreviewReroute = useCallback(
    (path) => {
      setReroutePath(path);
      if (path && activeTab === 'risk') {
        setActiveTab('network');
      }
      if (path) {
        requestAnimationFrame(() => {
          setTimeout(() => {
            document
              .getElementById('topology-canvas-section')
              ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }, 60);
        });
      }
    },
    [activeTab, setActiveTab]
  );

  return (
    <div className="flex-1 flex flex-col min-h-screen bg-slate-50 overflow-x-hidden">
      {/* Header */}
      <Header
        setIsOpen={setIsSidebarOpen}
        searchQuery={searchQuery}
        setSearchQuery={setSearchQuery}
        wsStatus={wsStatus}
        wsReconnectCount={wsReconnectCount}
        onReconnectWs={() => wsRef.current?.reconnectNow?.()}
        alerts={alerts}
        onOpenNlpSimulator={() => setIsNlpModalOpen(true)}
        onSelectTab={setActiveTab}
      />

      {/* Main Content */}
      <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto space-y-6">
        {activeTab === 'suppliers' && (
          <SuppliersView
            nodes={nodes}
            searchQuery={searchQuery}
            onInspectInNetwork={(node) => {
              setSelectedNodeIdForGraph(node?.id || null);
              setActiveTab('network');
              requestAnimationFrame(() => {
                setTimeout(() => {
                  document
                    .getElementById('topology-canvas-section')
                    ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }, 60);
              });
            }}
          />
        )}

        {activeTab === 'risk' && (
          <RiskOverview
            nodes={nodes}
            edges={edges}
            liveMetrics={metricsData}
            alerts={alerts}
            prediction={prediction}
            reroutePath={reroutePath}
            onPreviewReroute={handlePreviewReroute}
            onOpenNlpSimulator={() => setIsNlpModalOpen(true)}
            onTriggerNodeForecast={handleTriggerNodeForecast}
            onSimulateNode={handleSimulateNode}
          />
        )}

        {activeTab === 'neo4j' && (
          <Neo4jRoutesView
            nodes={nodes}
            rawNodes={rawNodes}
            onOpenNlpSimulator={() => setIsNlpModalOpen(true)}
            onSyncAll={syncAllData}
          />
        )}

        {activeTab === 'settings' && <SettingsView wsStatus={wsStatus} />}

        {(activeTab === 'dashboard' || activeTab === 'network') && (
          <>
            {/* 4 Live KPI Summary Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {metricCards.map((metric) => (
                <SummaryCard
                  key={metric.id}
                  title={metric.title}
                  value={metric.value}
                  subtext={metric.subtext}
                  iconName={metric.iconName}
                  tone={metric.tone}
                />
              ))}
            </div>

            {/* Interactive Network Canvas + GNN 30/60/90-Day Forecast */}
            <NetworkGraph
              nodes={nodes}
              edges={edges}
              setNodes={setNodes}
              setEdges={setEdges}
              isLiveApi={isLiveApi}
              isLoading={isLoading}
              onSyncTopology={syncAllData}
              onAfterMutation={refreshMetricsAndAlerts}
              prediction={prediction}
              onPredictionUpdate={(pred) => {
                setPrediction(pred);
                setReroutePath(null);
              }}
              reroutePath={reroutePath}
              onPreviewReroute={handlePreviewReroute}
              searchQuery={searchQuery}
              onOpenNlpSimulator={() => setIsNlpModalOpen(true)}
              wsSocket={wsRef.current}
              externalSelectedNodeId={selectedNodeIdForGraph}
              onExternalNodeHandled={() => setSelectedNodeIdForGraph(null)}
            />
          </>
        )}
      </main>

      {/* NLP Breaking News Disruption Modal */}
      <NlpNewsModal
        isOpen={isNlpModalOpen}
        onClose={() => setIsNlpModalOpen(false)}
        onIngestSuccess={handleNlpIngestSuccess}
      />
    </div>
  );
}
