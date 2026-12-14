import React, { useState, useMemo } from 'react';
import {
  MapPin,
  Clock,
  ShieldCheck,
  AlertTriangle,
  Search,
  Filter,
  ArrowUpRight,
} from 'lucide-react';

const CATEGORY_FILTERS = [
  { id: 'all', label: 'All Facilities' },
  { id: 'supplier', label: 'Suppliers' },
  { id: 'port', label: 'Maritime Ports' },
  { id: 'manufacturer', label: 'Manufacturers' },
  { id: 'warehouse', label: 'Warehouses' },
  { id: 'retailer', label: 'Retailers' },
];

export default function SuppliersView({
  nodes = [],
  searchQuery = '',
  onInspectInNetwork,
}) {
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [riskFilter, setRiskFilter] = useState('all');
  const [localSearch, setLocalSearch] = useState('');

  const combinedQuery = (localSearch || searchQuery).trim().toLowerCase();

  const filteredNodes = useMemo(() => {
    return nodes.filter((node) => {
      const cat = String(node.data?.category || '').toLowerCase();
      const risk = String(node.data?.riskFactor || 'low').toLowerCase();
      const name = String(node.data?.name || '').toLowerCase();
      const loc = String(node.data?.location || '').toLowerCase();
      const output = String(node.data?.keyOutput || '').toLowerCase();

      if (categoryFilter !== 'all' && cat !== categoryFilter) {
        return false;
      }
      if (riskFilter === 'elevated' && !['high', 'critical', 'medium', 'moderate'].includes(risk)) {
        return false;
      }
      if (riskFilter === 'healthy' && ['high', 'critical'].includes(risk)) {
        return false;
      }
      if (combinedQuery) {
        return (
          name.includes(combinedQuery) ||
          loc.includes(combinedQuery) ||
          output.includes(combinedQuery) ||
          node.id.toLowerCase().includes(combinedQuery)
        );
      }
      return true;
    });
  }, [nodes, categoryFilter, riskFilter, combinedQuery]);

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-slate-900">
              Global Supply Chain Node Directory
            </h3>
            <p className="text-xs text-slate-500">
              Live facilities synchronized with FastAPI graph state across all supply echelons
            </p>
          </div>
          <div className="flex items-center space-x-2">
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
              Showing {filteredNodes.length} of {nodes.length} Facilities
            </span>
          </div>
        </div>

        {/* Filter Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-100">
          <div className="flex flex-wrap gap-1.5">
            {CATEGORY_FILTERS.map((f) => (
              <button
                key={f.id}
                onClick={() => setCategoryFilter(f.id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${
                  categoryFilter === f.id
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-50 text-slate-600 hover:bg-slate-100 border border-slate-200'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={localSearch}
                onChange={(e) => setLocalSearch(e.target.value)}
                placeholder="Search directory..."
                className="pl-8 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div className="flex items-center gap-1 text-xs">
              <Filter className="w-3.5 h-3.5 text-slate-400" />
              <select
                value={riskFilter}
                onChange={(e) => setRiskFilter(e.target.value)}
                className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
              >
                <option value="all">All Risk Levels</option>
                <option value="elevated">Elevated Risk Only</option>
                <option value="healthy">Low / Healthy Only</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Node Cards Grid */}
      {filteredNodes.length === 0 ? (
        <div className="bg-white rounded-xl p-10 border border-slate-200 text-center text-xs text-slate-500">
          No supply chain nodes match your current filter criteria.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredNodes.map((node) => {
            const risk = String(node.data?.riskFactor || 'Low');
            const riskLower = risk.toLowerCase();
            const isCriticalOrHigh = riskLower === 'critical' || riskLower === 'high';
            const isMedium = riskLower === 'medium' || riskLower === 'moderate';

            const riskBadgeClass = isCriticalOrHigh
              ? 'bg-rose-50 text-rose-700 border-rose-200'
              : isMedium
              ? 'bg-amber-50 text-amber-700 border-amber-200'
              : 'bg-emerald-50 text-emerald-700 border-emerald-200';

            const statusColor =
              node.data?.status === 'Disrupted'
                ? 'text-rose-600'
                : node.data?.status === 'Degraded'
                ? 'text-amber-600'
                : 'text-emerald-600';

            return (
              <div
                key={node.id}
                className="bg-white rounded-xl p-5 border border-slate-200 hover:border-indigo-300 hover:shadow-md transition duration-150 flex flex-col justify-between"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[11px] font-bold text-indigo-600 bg-indigo-50 px-2.5 py-0.5 rounded-full border border-indigo-100">
                      {node.data.nodeType}
                    </span>
                    <span
                      className={`inline-flex items-center space-x-1 text-[11px] font-semibold px-2 py-0.5 rounded border ${riskBadgeClass}`}
                    >
                      {!isCriticalOrHigh && !isMedium ? (
                        <ShieldCheck className="w-3 h-3 text-emerald-600" />
                      ) : (
                        <AlertTriangle
                          className={`w-3 h-3 ${
                            isCriticalOrHigh ? 'text-rose-600' : 'text-amber-600'
                          }`}
                        />
                      )}
                      <span>{risk}</span>
                    </span>
                  </div>

                  <div>
                    <h4 className="text-sm font-bold text-slate-900">{node.data.name}</h4>
                    <p className="text-xs text-slate-500 font-medium">{node.data.tier}</p>
                  </div>

                  <div className="space-y-1.5 text-xs text-slate-600 pt-2 border-t border-slate-100">
                    <div className="flex items-center space-x-2">
                      <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      <span>{node.data.location}</span>
                    </div>
                    <div className="flex items-center space-x-2">
                      <Clock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      <span>
                        Lead Time: <strong className="text-slate-800">{node.data.leadTime}</strong>{' '}
                        &bull; Cap: <strong className="text-slate-800">{node.data.capacity}</strong>
                      </span>
                    </div>
                  </div>

                  <div className="bg-slate-50 p-2.5 rounded-lg border border-slate-100 text-xs">
                    <span className="text-[10px] uppercase font-bold text-slate-400 block mb-0.5">
                      Primary Output
                    </span>
                    <span className="text-slate-700 font-medium">{node.data.keyOutput}</span>
                  </div>
                </div>

                <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
                  <span className="text-slate-400">
                    Status: <strong className={statusColor}>{node.data.status}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => onInspectInNetwork?.(node)}
                    className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-800 transition-colors cursor-pointer"
                  >
                    <span>Simulate</span>
                    <ArrowUpRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
