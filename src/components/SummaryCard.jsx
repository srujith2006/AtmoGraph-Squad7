import React from 'react';
import {
  Building2,
  Factory,
  Warehouse,
  Store,
  AlertTriangle,
  HeartPulse,
} from 'lucide-react';

const icons = {
  Building2,
  Factory,
  Warehouse,
  Store,
  AlertTriangle,
  HeartPulse,
};

const toneStyles = {
  indigo: {
    iconWrap: 'bg-indigo-50 text-indigo-600 border-indigo-100',
    value: 'text-slate-900',
  },
  emerald: {
    iconWrap: 'bg-emerald-50 text-emerald-600 border-emerald-100',
    value: 'text-emerald-700',
  },
  amber: {
    iconWrap: 'bg-amber-50 text-amber-600 border-amber-100',
    value: 'text-amber-700',
  },
  rose: {
    iconWrap: 'bg-rose-50 text-rose-600 border-rose-100',
    value: 'text-rose-700',
  },
  slate: {
    iconWrap: 'bg-slate-100 text-slate-600 border-slate-200',
    value: 'text-slate-900',
  },
};

export default function SummaryCard({
  title,
  value,
  subtext,
  iconName = 'Building2',
  tone = 'indigo',
}) {
  const Icon = icons[iconName] || Building2;
  const styles = toneStyles[tone] || toneStyles.indigo;

  return (
    <div className="bg-white rounded-xl p-5 border border-slate-200/90 hover:border-slate-300 transition-colors shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          {title}
        </span>
        <div
          className={`w-8 h-8 rounded-lg border flex items-center justify-center shrink-0 ${styles.iconWrap}`}
        >
          <Icon className="w-4 h-4" />
        </div>
      </div>

      <div className="mt-2.5">
        <span className={`text-2xl font-bold tracking-tight tabular-nums ${styles.value}`}>
          {value}
        </span>
      </div>

      <p className="mt-1 text-xs text-slate-500 truncate">{subtext}</p>
    </div>
  );
}
