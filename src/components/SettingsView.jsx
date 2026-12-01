import React, { useState, useEffect, useCallback } from 'react';
import {
  Database,
  Gauge,
  Radio,
  ShieldCheck,
  RefreshCw,
  Trash2,
  KeyRound,
  CheckCircle2,
} from 'lucide-react';
import {
  fetchNeo4jHealth,
  fetchProfilerTelemetry,
  resetProfilerTelemetry,
  fetchWsStatus,
  loginWithCredentials,
  fetchCurrentUserProfile,
} from '../services/api';

export default function SettingsView({ wsStatus = 'connecting' }) {
  const [neo4jHealth, setNeo4jHealth] = useState(null);
  const [profiler, setProfiler] = useState(null);
  const [wsTelemetry, setWsTelemetry] = useState(null);
  const [loading, setLoading] = useState(false);

  // JWT Auth session tester
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('AtmographAdmin2026!');
  const [authProfile, setAuthProfile] = useState(null);
  const [authError, setAuthError] = useState(null);
  const [authLoading, setAuthLoading] = useState(false);

  const loadDiagnostics = useCallback(async () => {
    setLoading(true);
    const [n4j, prof, ws] = await Promise.all([
      fetchNeo4jHealth(),
      fetchProfilerTelemetry(),
      fetchWsStatus(),
    ]);
    setNeo4jHealth(n4j);
    setProfiler(prof);
    setWsTelemetry(ws);
    setLoading(false);
  }, []);

  useEffect(() => {
    loadDiagnostics();
  }, [loadDiagnostics]);

  const handleResetProfiler = async () => {
    await resetProfilerTelemetry();
    await loadDiagnostics();
  };

  const handleLoginTest = async (e) => {
    e.preventDefault();
    setAuthLoading(true);
    setAuthError(null);
    try {
      const tokenResp = await loginWithCredentials(username, password);
      const profile = await fetchCurrentUserProfile(tokenResp.access_token);
      setAuthProfile({ ...profile, tokenPreview: tokenResp.access_token.slice(0, 28) + '...' });
    } catch (err) {
      setAuthError(err.message || 'Authentication failed');
      setAuthProfile(null);
    } finally {
      setAuthLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-white p-5 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-3 shadow-sm">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            System Diagnostics, Security &amp; Telemetry
          </h3>
          <p className="text-xs text-slate-500">
            Live Neo4j pool status, p50/p95/p99 latency profiler, WebSocket connections, and JWT RBAC probe
          </p>
        </div>
        <button
          onClick={loadDiagnostics}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-700 bg-slate-50 hover:bg-slate-100 border border-slate-200"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-indigo-600' : ''}`} />
          <span>Refresh Diagnostics</span>
        </button>
      </div>

      {/* Top 3 Telemetry Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Neo4j Health */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-slate-800">
              <Database className="w-4 h-4 text-indigo-600" />
              <h4 className="text-sm font-bold">Neo4j Connection Pool</h4>
            </div>
            <span
              className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full border ${
                neo4jHealth?.status === 'healthy'
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : 'bg-amber-50 text-amber-700 border-amber-200'
              }`}
            >
              {neo4jHealth?.mode || neo4jHealth?.status || 'Unknown'}
            </span>
          </div>
          <div className="space-y-1.5 text-xs text-slate-600">
            <div className="flex justify-between">
              <span className="text-slate-400">Query Latency</span>
              <span className="font-semibold text-slate-800 tabular-nums">
                {neo4jHealth?.latency_ms ?? '—'} ms
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Nodes / Edges Tracked</span>
              <span className="font-semibold text-slate-800 tabular-nums">
                {neo4jHealth?.node_count ?? '—'} / {neo4jHealth?.relationship_count ?? '—'}
              </span>
            </div>
          </div>
        </div>

        {/* WebSocket Stream Status */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-slate-800">
              <Radio className="w-4 h-4 text-indigo-600" />
              <h4 className="text-sm font-bold">WebSocket Stream</h4>
            </div>
            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
              {wsStatus}
            </span>
          </div>
          <div className="space-y-1.5 text-xs text-slate-600">
            <div className="flex justify-between">
              <span className="text-slate-400">Active Clients</span>
              <span className="font-semibold text-slate-800 tabular-nums">
                {wsTelemetry?.active_connections ?? 0} connected
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Channel</span>
              <span className="font-mono text-[11px] text-slate-700">/ws/ripple-stream</span>
            </div>
          </div>
        </div>

        {/* JWT Auth Session Verification */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
          <div className="flex items-center gap-2 text-slate-800">
            <ShieldCheck className="w-4 h-4 text-indigo-600" />
            <h4 className="text-sm font-bold">JWT Auth &amp; Rate Limiter</h4>
          </div>
          <form onSubmit={handleLoginTest} className="space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Username"
                className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
              />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
              />
            </div>
            <button
              type="submit"
              disabled={authLoading}
              className="w-full inline-flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 transition"
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>{authLoading ? 'Verifying...' : 'Verify JWT Token Login'}</span>
            </button>
          </form>
          {authError && <p className="text-[11px] text-rose-600">{authError}</p>}
          {authProfile && (
            <div className="p-2 rounded-lg bg-emerald-50 border border-emerald-200 text-[11px] text-emerald-800 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
              <span className="truncate">
                Authenticated <strong>{authProfile.username}</strong> [{authProfile.role}]
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Live API Profiler Latency Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
        <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Gauge className="w-4 h-4 text-indigo-600" />
            <h4 className="text-sm font-bold text-slate-900">
              Runtime API Latency Profiler ({profiler?.total_requests_profiled ?? 0} sampled requests)
            </h4>
          </div>
          <button
            onClick={handleResetProfiler}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-rose-600 hover:bg-rose-50 border border-rose-200"
          >
            <Trash2 className="w-3 h-3" />
            <span>Reset Stats</span>
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider border-b border-slate-100">
              <tr>
                <th className="px-4 py-2.5">Endpoint</th>
                <th className="px-4 py-2.5">Calls</th>
                <th className="px-4 py-2.5">Errors</th>
                <th className="px-4 py-2.5">p50 (ms)</th>
                <th className="px-4 py-2.5">p95 (ms)</th>
                <th className="px-4 py-2.5">p99 (ms)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {!profiler?.endpoints?.length ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-slate-400">
                    No profiled endpoint samples recorded yet.
                  </td>
                </tr>
              ) : (
                profiler.endpoints.map((ep) => (
                  <tr key={`${ep.method}-${ep.path}`} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-800">
                      <span className="font-bold text-indigo-600 mr-1.5">{ep.method}</span>
                      {ep.path}
                    </td>
                    <td className="px-4 py-2.5 tabular-nums">{ep.total_calls}</td>
                    <td className="px-4 py-2.5 tabular-nums">{ep.error_calls}</td>
                    <td className="px-4 py-2.5 tabular-nums font-medium">{ep.latencies.p50_ms}</td>
                    <td className="px-4 py-2.5 tabular-nums font-medium">{ep.latencies.p95_ms}</td>
                    <td className="px-4 py-2.5 tabular-nums font-semibold text-slate-900">
                      {ep.latencies.p99_ms}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
