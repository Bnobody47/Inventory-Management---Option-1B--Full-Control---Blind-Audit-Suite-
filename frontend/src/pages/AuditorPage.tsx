import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ClipboardCheck, EyeOff, Send } from 'lucide-react';
import { extractApiError } from '../api/client';
import { inventoryApi } from '../api/endpoints';
import { StatusBadge } from '../components/StatusBadge';
import { CycleCountSession } from '../types/inventory';

export const AuditorPage: React.FC = () => {
  const qc = useQueryClient();
  const [countsByLine, setCountsByLine] = useState<Record<string, { qty: string; notes: string }>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const sessionsQuery = useQuery({
    queryKey: ['cycle-counts', 'auditor'],
    queryFn: () => inventoryApi.listCycleCounts(),
  });

  const submitMutation = useMutation({
    mutationFn: ({
      sessionId,
      counts,
    }: {
      sessionId: string;
      counts: Array<{ line_id: string; item_id: number; counted_base_qty: string; auditor_notes?: string }>;
    }) => inventoryApi.submitCycleCount(sessionId, counts),
    onSuccess: (updated) => {
      setError(null);
      setMessage(
        `Submitted blind physical count ${updated.session_code}. Management has been notified for reconciliation.`
      );
      qc.invalidateQueries({ queryKey: ['cycle-counts'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const openSessions = sessionsQuery.data?.filter((s) => s.status === 'OPEN') ?? [];
  const otherSessions = sessionsQuery.data?.filter((s) => s.status !== 'OPEN') ?? [];

  const handleSessionSubmit = (e: React.FormEvent, session: CycleCountSession) => {
    e.preventDefault();
    setError(null);
    const counts = session.lines.map((line) => ({
      line_id: line.id,
      item_id: line.item,
      counted_base_qty: countsByLine[line.id]?.qty ?? '',
      auditor_notes: countsByLine[line.id]?.notes ?? '',
    }));
    submitMutation.mutate({ sessionId: session.id, counts });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Blind Cycle Count Workbench</h1>
        <p className="text-sm text-slate-500">
          Count physical shelf quantities directly. System expected balances are strictly hidden.
        </p>
      </div>

      <div className="rounded-2xl bg-slate-900 text-slate-100 p-4 flex items-center gap-3">
        <div className="p-2 rounded-xl bg-amber-500 text-slate-950">
          <EyeOff className="w-5 h-5" />
        </div>
        <div>
          <div className="text-sm font-bold">BLIND AUDIT ISOLATION ACTIVE</div>
          <div className="text-xs text-slate-300">
            Zero expected quantities, variances, or unit costs are transmitted or displayed during active audits.
          </div>
        </div>
      </div>

      {message && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {openSessions.length === 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-400 text-sm">
          No open blind cycle count sessions are currently assigned to you.
        </div>
      )}

      {openSessions.map((session) => (
        <form
          key={session.id}
          onSubmit={(e) => handleSessionSubmit(e, session)}
          className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden"
        >
          <div className="p-4 border-b border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <ClipboardCheck className="w-5 h-5 text-sky-600" />
              <div>
                <div className="font-mono font-bold text-base text-slate-900">
                  {session.session_code}
                </div>
                <div className="text-xs text-slate-500">
                  Warehouse: <strong>{session.warehouse_code}</strong> — {session.warehouse_name}
                </div>
              </div>
            </div>
            <StatusBadge status={session.status} />
          </div>

          <div className="divide-y divide-slate-100">
            {session.lines.map((line) => {
              const entry = countsByLine[line.id] || { qty: '', notes: '' };
              return (
                <div
                  key={line.id}
                  className="p-4 grid grid-cols-1 md:grid-cols-12 gap-3 items-center"
                >
                  <div className="md:col-span-5">
                    <div className="font-mono font-bold text-sm text-slate-900">{line.sku}</div>
                    <div className="text-sm text-slate-700">{line.item_name}</div>
                    <div className="text-xs text-slate-500">
                      {session.warehouse_code} · Base UOM:{' '}
                      <strong className="uppercase">{line.base_uom}</strong>
                    </div>
                  </div>

                  <div className="md:col-span-3">
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Physical Count ({line.base_uom})
                    </label>
                    <input
                      type="number"
                      step="0.0001"
                      min="0"
                      required
                      value={entry.qty}
                      onChange={(e) =>
                        setCountsByLine((prev) => ({
                          ...prev,
                          [line.id]: { ...entry, qty: e.target.value },
                        }))
                      }
                      placeholder={`Enter ${line.base_uom}`}
                      className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-amber-500 focus:outline-none"
                    />
                  </div>

                  <div className="md:col-span-4">
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Auditor Notes (Optional)
                    </label>
                    <input
                      type="text"
                      value={entry.notes}
                      onChange={(e) =>
                        setCountsByLine((prev) => ({
                          ...prev,
                          [line.id]: { ...entry, notes: e.target.value },
                        }))
                      }
                      placeholder="Stack / bin observation"
                      className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                </div>
              );
            })}
          </div>

          <div className="p-4 bg-slate-50 border-t border-slate-200 flex justify-end">
            <button
              type="submit"
              disabled={submitMutation.isPending}
              className="inline-flex items-center gap-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold px-5 py-2.5 text-sm"
            >
              <Send className="w-4 h-4" />
              {submitMutation.isPending ? 'Submitting...' : 'Submit Blind Physical Count'}
            </button>
          </div>
        </form>
      ))}

      {otherSessions.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
            Submitted &amp; Closed Audit Sessions
          </div>
          <div className="divide-y divide-slate-100">
            {otherSessions.map((s) => (
              <div key={s.id} className="p-4 flex items-center justify-between">
                <div>
                  <div className="font-mono font-bold text-sm text-slate-900">
                    {s.session_code} · {s.warehouse_code}
                  </div>
                  <div className="text-xs text-slate-500">{s.lines.length} SKU(s) counted</div>
                </div>
                <StatusBadge status={s.status} />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
