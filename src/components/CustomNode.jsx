import React, { memo } from 'react';
import { Handle, Position } from '@xyflow/react';
import {
  Boxes,
  Cpu,
  Factory,
  Truck,
  Store,
  Users,
  Anchor,
  Warehouse,
} from 'lucide-react';

const icons = {
  // Backend NodeType categories
  supplier: Boxes,
  port: Anchor,
  manufacturer: Factory,
  warehouse: Warehouse,
  retailer: Store,
  // Static/Mock fallback categories
  raw_material: Boxes,
  component: Cpu,
  assembly: Factory,
  distribution: Truck,
  retail: Store,
  customer: Users,
};

const categoryColors = {
  supplier: { bar: 'bg-emerald-500', pill: 'bg-emerald-50 text-emerald-700' },
  raw_material: { bar: 'bg-emerald-500', pill: 'bg-emerald-50 text-emerald-700' },
  component: { bar: 'bg-sky-500', pill: 'bg-sky-50 text-sky-700' },
  manufacturer: { bar: 'bg-indigo-500', pill: 'bg-indigo-50 text-indigo-700' },
  assembly: { bar: 'bg-indigo-500', pill: 'bg-indigo-50 text-indigo-700' },
  port: { bar: 'bg-amber-500', pill: 'bg-amber-50 text-amber-700' },
  warehouse: { bar: 'bg-cyan-500', pill: 'bg-cyan-50 text-cyan-700' },
  distribution: { bar: 'bg-amber-500', pill: 'bg-amber-50 text-amber-700' },
  retailer: { bar: 'bg-rose-500', pill: 'bg-rose-50 text-rose-700' },
  retail: { bar: 'bg-rose-500', pill: 'bg-rose-50 text-rose-700' },
  customer: { bar: 'bg-purple-500', pill: 'bg-purple-50 text-purple-700' },
};

function getStatusStyle(status = 'Active', riskFactor = 'Low') {
  const s = String(status).toLowerCase();
  const r = String(riskFactor).toLowerCase();

  if (s === 'disrupted' || r === 'critical') {
    return {
      dot: 'bg-rose-500 animate-ping',
      staticDot: 'bg-rose-600',
      text: 'text-rose-700',
      riskBg: 'bg-rose-50 text-rose-700 border-rose-200',
      cardBorder: 'border-rose-400 ring-2 ring-rose-100',
    };
  }
  if (r === 'high') {
    return {
      dot: 'bg-orange-500',
      staticDot: 'bg-orange-500',
      text: 'text-orange-700',
      riskBg: 'bg-orange-50 text-orange-700 border-orange-200',
      cardBorder: 'border-orange-300',
    };
  }
  if (s === 'degraded' || r === 'medium' || r === 'moderate') {
    return {
      dot: 'bg-amber-500',
      staticDot: 'bg-amber-500',
      text: 'text-amber-700',
      riskBg: 'bg-amber-50 text-amber-700 border-amber-200',
      cardBorder: 'border-amber-300',
    };
  }
  return {
    dot: 'bg-emerald-500',
    staticDot: 'bg-emerald-500',
    text: 'text-emerald-700',
    riskBg: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    cardBorder: 'border-slate-200 hover:border-slate-300',
  };
}

function CustomNode({ data, selected }) {
  const cat = String(data.category || 'supplier').toLowerCase();
  const Icon = icons[cat] || Boxes;
  const colors = categoryColors[cat] || categoryColors.supplier;
  const statusStyle = getStatusStyle(data.status, data.riskFactor);

  const isCriticalPath = Boolean(data.isCriticalPath);
  const isSearchMatch = Boolean(data.isSearchMatch);
  const isDimmed = Boolean(data.isDimmed);

  return (
    <div
      className={`relative w-64 rounded-xl bg-white border transition-all duration-200 shadow-sm overflow-hidden ${
        selected
          ? 'border-indigo-600 ring-2 ring-indigo-200 shadow-lg scale-[1.02]'
          : isCriticalPath
          ? 'border-rose-500 ring-2 ring-rose-200 shadow-md'
          : isSearchMatch
          ? 'border-indigo-500 ring-2 ring-indigo-100 shadow-md'
          : statusStyle.cardBorder
      } ${isDimmed ? 'opacity-35 grayscale-[40%]' : 'opacity-100'}`}
    >
      {/* Target Handle (Left) */}
      <Handle
        type="target"
        position={Position.Left}
        className="!w-2.5 !h-2.5 !bg-slate-400 !border-2 !border-white"
      />

      {/* Top Category Accent Line */}
      <div className={`h-1.5 w-full ${colors.bar}`} />

      {/* Content */}
      <div className="p-3.5 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center space-x-1.5 min-w-0">
            <Icon className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            <span className="text-[11px] font-medium text-slate-500 truncate">
              {data.tier}
            </span>
          </div>

          <span
            className={`inline-flex items-center space-x-1.5 text-[10px] font-semibold shrink-0 ${statusStyle.text}`}
          >
            <span className="relative flex h-2 w-2">
              {(data.status === 'Disrupted' || data.riskFactor === 'Critical') && (
                <span className={`absolute inline-flex h-full w-full rounded-full opacity-75 ${statusStyle.dot}`} />
              )}
              <span className={`relative inline-flex rounded-full h-2 w-2 ${statusStyle.staticDot}`} />
            </span>
            <span>{data.status || 'Active'}</span>
          </span>
        </div>

        <div>
          <div className="flex items-center justify-between gap-1.5">
            <h4 className="text-xs font-bold text-slate-900 leading-snug truncate">
              {data.name}
            </h4>
          </div>
          <p className="text-[11px] text-slate-500 truncate mt-0.5">
            {data.nodeType}
          </p>
        </div>

        <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2 text-[11px]">
          <span className="text-slate-400 truncate">
            {(data.location || 'Global').split(',')[0]}
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            <span
              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${statusStyle.riskBg}`}
            >
              {data.riskFactor || 'Low'}
            </span>
            <span className="font-semibold text-slate-600 tabular-nums">
              {data.leadTime}
            </span>
          </div>
        </div>
      </div>

      {/* Source Handle (Right) */}
      <Handle
        type="source"
        position={Position.Right}
        className="!w-2.5 !h-2.5 !bg-slate-400 !border-2 !border-white"
      />
    </div>
  );
}

export default memo(CustomNode);
