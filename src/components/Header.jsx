import React, { useState, useEffect, useRef } from 'react';
import {
  Menu,
  Search,
  Bell,
  Activity,
  Wifi,
  WifiOff,
  X,
  AlertTriangle,
  Newspaper,
} from 'lucide-react';
import { fetchHealth } from '../services/api';

export default function Header({
  setIsOpen,
  searchQuery = '',
  setSearchQuery,
  wsStatus = 'connecting',
  wsReconnectCount = 0,
  onReconnectWs,
  alerts = [],
  onOpenNlpSimulator,
  onSelectTab,
}) {
  const [backendStatus, setBackendStatus] = useState('Checking...');
  const [isLive, setIsLive] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const dropdownRef = useRef(null);

  useEffect(() => {
    async function checkStatus() {
      const health = await fetchHealth();
      if (health && health.status === 'healthy') {
        setBackendStatus(`FastAPI v${health.version}`);
        setIsLive(true);
      } else {
        setBackendStatus('Offline (Mock Mode)');
        setIsLive(false);
      }
    }
    checkStatus();
    const interval = setInterval(checkStatus, 30000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    function handleOutsideClick(e) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setShowNotifications(false);
      }
    }
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const wsBadge =
    wsStatus === 'connected'
      ? {
          label: 'WS Live',
          cls: 'text-indigo-700 bg-indigo-50 border-indigo-200',
          Icon: Wifi,
        }
      : {
          label:
            wsStatus === 'reconnecting'
              ? `WS Retry #${Math.max(1, wsReconnectCount)}`
              : 'WS Offline',
          cls: 'text-amber-700 bg-amber-50 border-amber-200 hover:bg-amber-100',
          Icon: WifiOff,
        };

  return (
    <header className="h-16 px-4 sm:px-6 bg-white/95 backdrop-blur-sm border-b border-slate-200 flex items-center justify-between gap-3 sticky top-0 z-30">
      {/* Left: Mobile Toggle & Page Title */}
      <div className="flex items-center space-x-3 min-w-0">
        <button
          onClick={() => setIsOpen(true)}
          className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-100 lg:hidden"
          aria-label="Open sidebar"
        >
          <Menu className="w-5 h-5" />
        </button>

        <div className="min-w-0">
          <h1 className="text-sm sm:text-base font-semibold text-slate-900 truncate">
            AtmoGraph — Supply Chain Ripple Predictor
          </h1>
          <p className="text-xs text-slate-400 hidden sm:block truncate">
            Real-time multi-hop graph disruption prediction &amp; NLP telemetry
          </p>
        </div>
      </div>

      {/* Right: Search, Quick News Sim, Status Pills, Notifications */}
      <div className="flex items-center space-x-2.5 sm:space-x-3">
        {/* Interactive Node Search */}
        <div className="relative hidden md:block w-56 lg:w-64">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery?.(e.target.value)}
            placeholder="Filter nodes, ports, regions..."
            className="w-full pl-9 pr-8 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500 text-slate-800 placeholder-slate-400 transition"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery?.('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              aria-label="Clear search"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* NLP News Simulator Shortcut */}
        {onOpenNlpSimulator && (
          <button
            onClick={onOpenNlpSimulator}
            className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 rounded-lg transition-colors"
            title="Ingest breaking news via NLP webhook"
          >
            <Newspaper className="w-3.5 h-3.5" />
            <span>News Feed</span>
          </button>
        )}

        {/* WebSocket Status Pill with Manual Reconnect */}
        <button
          type="button"
          onClick={() => onReconnectWs?.()}
          title={
            wsStatus === 'connected'
              ? 'Real-time WebSocket stream connected (click to refresh)'
              : 'Click to reconnect WebSocket immediately'
          }
          className={`hidden xl:flex items-center space-x-1.5 text-[11px] px-2.5 py-1 rounded-full border font-medium transition ${wsBadge.cls}`}
        >
          <wsBadge.Icon className="w-3 h-3" />
          <span>{wsBadge.label}</span>
        </button>

        {/* Dynamic Backend Health Pill */}
        <div
          className={`flex items-center space-x-1.5 text-[11px] px-2.5 py-1 rounded-full border font-medium ${
            isLive
              ? 'text-emerald-700 bg-emerald-50 border-emerald-200'
              : 'text-amber-700 bg-amber-50 border-amber-200'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              isLive ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'
            }`}
          />
          <span className="flex items-center gap-1">
            <Activity className="w-3 h-3" />
            <span className="hidden sm:inline">{backendStatus}</span>
          </span>
        </div>

        {/* Live Alerts Notification Bell */}
        <div className="relative" ref={dropdownRef}>
          <button
            onClick={() => setShowNotifications((prev) => !prev)}
            className="relative p-2 text-slate-500 hover:text-slate-800 rounded-lg hover:bg-slate-100 transition-colors"
            aria-label="Notifications"
          >
            <Bell className="w-4 h-4" />
            {alerts.length > 0 && (
              <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-rose-500 ring-2 ring-white" />
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-80 bg-white rounded-xl border border-slate-200 shadow-xl z-50 overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between bg-slate-50/70">
                <span className="text-xs font-bold text-slate-900">
                  Live Disruption Feed ({alerts.length})
                </span>
                <button
                  onClick={() => {
                    setShowNotifications(false);
                    onSelectTab?.('risk');
                  }}
                  className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  Open Risk View
                </button>
              </div>
              <div className="max-h-72 overflow-y-auto divide-y divide-slate-100">
                {alerts.length === 0 ? (
                  <div className="p-4 text-center text-xs text-slate-400">
                    No active NLP or WebSocket incidents yet. Trigger a disruption or ingest news to view live alerts.
                  </div>
                ) : (
                  alerts.slice(0, 6).map((alert) => (
                    <div key={alert.alert_id || alert.id} className="p-3 hover:bg-slate-50 transition">
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="w-3.5 h-3.5 text-rose-500 shrink-0 mt-0.5" />
                        <div className="min-w-0 flex-1">
                          <p className="text-xs font-semibold text-slate-800 leading-snug line-clamp-2">
                            {alert.title}
                          </p>
                          <div className="flex items-center justify-between mt-1 text-[10px] text-slate-400">
                            <span className="uppercase font-semibold text-rose-600">
                              {alert.severity}
                            </span>
                            <span>{alert.location || alert.source || 'Live Stream'}</span>
                          </div>
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
