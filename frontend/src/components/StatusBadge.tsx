import React from 'react';

const STYLES: Record<string, string> = {
  PENDING_HANDOFF: 'bg-amber-100 text-amber-800 border-amber-300',
  CONFIRMED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  DISPUTED: 'bg-red-100 text-red-800 border-red-300',
  CANCELLED: 'bg-slate-100 text-slate-600 border-slate-300',
  OPEN: 'bg-sky-100 text-sky-800 border-sky-300',
  SUBMITTED: 'bg-amber-100 text-amber-800 border-amber-300',
  REVIEWED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  IN: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  OUT: 'bg-blue-100 text-blue-800 border-blue-300',
  RETURN: 'bg-teal-100 text-teal-800 border-teal-300',
  ADJUSTMENT_IN: 'bg-indigo-100 text-indigo-800 border-indigo-300',
  ADJUSTMENT_OUT: 'bg-rose-100 text-rose-800 border-rose-300',
  LOW_STOCK: 'bg-red-100 text-red-800 border-red-300',
  HEALTHY: 'bg-emerald-100 text-emerald-800 border-emerald-300',
};

export const StatusBadge: React.FC<{ status: string; label?: string }> = ({ status, label }) => {
  const cls = STYLES[status] || 'bg-slate-100 text-slate-700 border-slate-300';
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${cls}`}
    >
      {label || status.replace(/_/g, ' ')}
    </span>
  );
};
