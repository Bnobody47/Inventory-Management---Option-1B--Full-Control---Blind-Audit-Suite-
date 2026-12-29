import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertOctagon, CheckCheck, PlusCircle, ShieldAlert } from 'lucide-react';
import { extractApiError } from '../api/client';
import { authApi, inventoryApi } from '../api/endpoints';
import { StatusBadge } from '../components/StatusBadge';
import { StockHandoff } from '../types/inventory';

export const AuditReviewPage: React.FC = () => {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});

  // Create new blind cycle count state
  const [newWarehouseId, setNewWarehouseId] = useState('');
  const [newAuditorId, setNewAuditorId] = useState('');
  const [newMaxItems, setNewMaxItems] = useState('12');
  const [newTolerance, setNewTolerance] = useState('1.00');

  // Dispute resolution modal state
  const [resolving, setResolving] = useState<StockHandoff | null>(null);
  const [resAction, setResAction] = useState<
    'COMMIT_CONFIRMED' | 'COMMIT_ISSUED' | 'CANCEL' | 'COMMIT_CUSTOM'
  >('COMMIT_CONFIRMED');
  const [resNotes, setResNotes] = useState('');
  const [customQty, setCustomQty] = useState('');

  const sessionsQuery = useQuery({
    queryKey: ['cycle-counts', 'manager'],
    queryFn: () => inventoryApi.listCycleCounts(),
  });
  const disputedQuery = useQuery({
    queryKey: ['handoffs', 'DISPUTED'],
    queryFn: () => inventoryApi.listHandoffs({ status: 'DISPUTED' }),
  });
  const warehousesQuery = useQuery({
    queryKey: ['warehouses'],
    queryFn: inventoryApi.listWarehouses,
  });
  const auditorsQuery = useQuery({
    queryKey: ['users', 'AUDITOR'],
    queryFn: () => authApi.listUsers('AUDITOR'),
  });

  const createSessionMutation = useMutation({
    mutationFn: inventoryApi.createCycleCount,
    onSuccess: (created) => {
      setError(null);
      setBanner(`Created blind cycle count ${created.session_code} (${created.lines.length} items).`);
      qc.invalidateQueries({ queryKey: ['cycle-counts'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const approveMutation = useMutation({
    mutationFn: ({ id, notes }: { id: string; notes: string }) =>
      inventoryApi.approveCycleCountAdjustments(id, notes),
    onSuccess: (updated) => {
      setError(null);
      setBanner(`Approved ${updated.session_code} and posted ledger adjustments.`);
      qc.invalidateQueries({ queryKey: ['cycle-counts'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const resolveDisputeMutation = useMutation({
    mutationFn: ({
      id,
      resolution_action,
      notes,
      verified_base_qty,
    }: {
      id: string;
      resolution_action: 'CANCEL' | 'COMMIT_CONFIRMED' | 'COMMIT_ISSUED' | 'COMMIT_CUSTOM';
      notes: string;
      verified_base_qty?: string;
    }) =>
      inventoryApi.resolveHandoff(id, { resolution_action, notes, verified_base_qty }),
    onSuccess: (updated) => {
      setError(null);
      setResolving(null);
      setResNotes('');
      setCustomQty('');
      setBanner(`Resolved dispute for ${updated.gin_number} (${updated.status}).`);
      qc.invalidateQueries({ queryKey: ['handoffs'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const submittedSessions = sessionsQuery.data?.filter((s) => s.status === 'SUBMITTED') ?? [];
  const otherSessions = sessionsQuery.data?.filter((s) => s.status !== 'SUBMITTED') ?? [];
  const disputedHandoffs = disputedQuery.data ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Variance &amp; Dispute Resolution</h1>
        <p className="text-sm text-slate-500">
          Review submitted blind cycle counts, post ledger adjustments, and resolve frozen handoff disputes.
        </p>
      </div>

      {banner && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
          {banner}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Launch New Blind Cycle Count */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          createSessionMutation.mutate({
            warehouse_id: Number(newWarehouseId),
            auditor_id: Number(newAuditorId),
            max_items: Number(newMaxItems),
            tolerance_pct: newTolerance,
          });
        }}
        className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm"
      >
        <div className="flex items-center gap-2 font-bold text-sm text-slate-900 mb-3">
          <PlusCircle className="w-4 h-4 text-amber-600" />
          Assign New Blind Cycle Count Session
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Warehouse</label>
            <select
              required
              value={newWarehouseId}
              onChange={(e) => setNewWarehouseId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="">Warehouse...</option>
              {warehousesQuery.data?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Auditor</label>
            <select
              required
              value={newAuditorId}
              onChange={(e) => setNewAuditorId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="">Auditor...</option>
              {auditorsQuery.data?.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.full_name} ({a.username})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Max SKUs</label>
            <input
              type="number"
              min="1"
              max="100"
              value={newMaxItems}
              onChange={(e) => setNewMaxItems(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Tolerance %</label>
            <input
              type="number"
              step="0.1"
              min="0"
              value={newTolerance}
              onChange={(e) => setNewTolerance(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
            />
          </div>
          <button
            type="submit"
            disabled={createSessionMutation.isPending}
            className="rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold py-2 px-4 text-sm"
          >
            Create Blind Count
          </button>
        </div>
      </form>

      {/* Disputed Handoffs Queue */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-red-600" />
            <h2 className="font-bold text-base text-slate-900">
              Disputed Handoffs Queue ({disputedHandoffs.length})
            </h2>
          </div>
        </div>

        {disputedHandoffs.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-400">
            No disputed handoffs requiring resolution.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {disputedHandoffs.map((h) => (
              <div
                key={h.id}
                className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-4 bg-red-50/40"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-sm">{h.gin_number}</span>
                    <StatusBadge status={h.status} />
                    <span className="text-xs font-mono text-slate-500">{h.warehouse_code}</span>
                  </div>
                  <div className="text-sm">
                    <strong>{h.sku}</strong> — Storekeeper issued{' '}
                    <strong className="font-mono">
                      {h.issued_base_qty} {h.base_uom}
                    </strong>{' '}
                    · Engineer ({h.receiver_username}) reported{' '}
                    <strong className="font-mono text-red-700">
                      {h.confirmed_base_qty ?? '0'} {h.base_uom}
                    </strong>
                  </div>
                  <div className="text-xs text-red-800">Dispute notes: {h.dispute_notes}</div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setResolving(h);
                    setResAction('COMMIT_CONFIRMED');
                    setResNotes('');
                    setCustomQty(h.confirmed_base_qty || h.issued_base_qty);
                  }}
                  className="rounded-xl bg-red-600 hover:bg-red-700 text-white font-semibold px-4 py-2 text-sm self-start"
                >
                  Resolve Dispute
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Submitted Blind Counts */}
      <div className="space-y-4">
        <h2 className="text-base font-bold text-slate-900">
          Submitted Blind Cycle Counts ({submittedSessions.length})
        </h2>

        {submittedSessions.length === 0 && (
          <div className="bg-white rounded-2xl border border-slate-200 p-6 text-center text-sm text-slate-400">
            No submitted cycle counts awaiting manager approval.
          </div>
        )}

        {submittedSessions.map((session) => (
          <div
            key={session.id}
            className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden"
          >
            <div className="p-4 border-b border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="font-mono font-bold text-base text-slate-900">
                  {session.session_code} · {session.warehouse_code}
                </div>
                <div className="text-xs text-slate-500">
                  Auditor: {session.assigned_auditor_username} · Tolerance: ±
                  {session.tolerance_pct}%
                </div>
              </div>
              <StatusBadge status={session.status} />
            </div>

            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">SKU</th>
                    <th className="px-4 py-2.5">Item</th>
                    <th className="px-4 py-2.5 text-right">Expected</th>
                    <th className="px-4 py-2.5 text-right">Counted</th>
                    <th className="px-4 py-2.5 text-right">Variance Qty</th>
                    <th className="px-4 py-2.5 text-right">Variance %</th>
                    <th className="px-4 py-2.5 text-right">Unit Cost</th>
                    <th className="px-4 py-2.5">Auditor Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {session.lines.map((line) => (
                    <tr
                      key={line.id}
                      className={line.exceeds_tolerance ? 'bg-red-50/80' : undefined}
                    >
                      <td className="px-4 py-2.5 font-mono font-bold text-slate-900">
                        {line.sku}
                      </td>
                      <td className="px-4 py-2.5">{line.item_name}</td>
                      <td className="px-4 py-2.5 text-right font-mono">
                        {line.expected_base_qty} {line.base_uom}
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono font-semibold">
                        {line.counted_base_qty}
                      </td>
                      <td
                        className={`px-4 py-2.5 text-right font-mono font-bold ${
                          Number(line.variance_qty || 0) < 0
                            ? 'text-red-700'
                            : Number(line.variance_qty || 0) > 0
                            ? 'text-emerald-700'
                            : 'text-slate-600'
                        }`}
                      >
                        {line.variance_qty}
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-bold ${
                            line.exceeds_tolerance
                              ? 'bg-red-100 text-red-800 border border-red-300'
                              : 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {line.exceeds_tolerance && <AlertOctagon className="w-3 h-3" />}
                          {line.variance_pct}%
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono">{line.unit_cost}</td>
                      <td className="px-4 py-2.5 text-xs text-slate-600">
                        {line.auditor_notes || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="p-4 bg-slate-50 border-t border-slate-200 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
              <input
                type="text"
                value={reviewNotes[session.id] || ''}
                onChange={(e) =>
                  setReviewNotes((prev) => ({ ...prev, [session.id]: e.target.value }))
                }
                placeholder="Manager sign-off notes for immutable adjustment entry..."
                className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              />
              <button
                type="button"
                disabled={approveMutation.isPending}
                onClick={() =>
                  approveMutation.mutate({
                    id: session.id,
                    notes: reviewNotes[session.id] || 'Verified physical count variance',
                  })
                }
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold px-5 py-2.5 text-sm"
              >
                <CheckCheck className="w-4 h-4" />
                Approve &amp; Post Ledger Adjustment
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Other Sessions Overview */}
      {otherSessions.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
            Open &amp; Reviewed Sessions
          </div>
          <div className="divide-y divide-slate-100">
            {otherSessions.map((s) => (
              <div key={s.id} className="p-4 flex items-center justify-between">
                <div>
                  <div className="font-mono font-bold text-sm">
                    {s.session_code} · {s.warehouse_code}
                  </div>
                  <div className="text-xs text-slate-500">
                    Auditor: {s.assigned_auditor_username} · {s.lines.length} SKU(s)
                    {s.review_notes ? ` · ${s.review_notes}` : ''}
                  </div>
                </div>
                <StatusBadge status={s.status} />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Dispute Resolution Modal */}
      {resolving && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              resolveDisputeMutation.mutate({
                id: resolving.id,
                resolution_action: resAction,
                notes: resNotes,
                verified_base_qty: resAction === 'COMMIT_CUSTOM' ? customQty : undefined,
              });
            }}
            className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 space-y-4"
          >
            <h3 className="text-lg font-bold text-slate-900">
              Resolve Dispute — {resolving.gin_number}
            </h3>
            <div className="text-xs bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-1">
              <div>
                <strong>Material:</strong> {resolving.sku} ({resolving.item_name})
              </div>
              <div>
                <strong>Issued Qty:</strong> {resolving.issued_base_qty} {resolving.base_uom}
              </div>
              <div>
                <strong>Engineer Reported:</strong> {resolving.confirmed_base_qty ?? '0'}{' '}
                {resolving.base_uom}
              </div>
              <div className="text-red-700">
                <strong>Reason:</strong> {resolving.dispute_notes}
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Resolution Action
              </label>
              <select
                value={resAction}
                onChange={(e) => setResAction(e.target.value as typeof resAction)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="COMMIT_CONFIRMED">
                  Accept Engineer Count ({resolving.confirmed_base_qty} {resolving.base_uom})
                </option>
                <option value="COMMIT_ISSUED">
                  Enforce Storekeeper Issued Qty ({resolving.issued_base_qty} {resolving.base_uom})
                </option>
                <option value="COMMIT_CUSTOM">Commit Custom Verified Quantity</option>
                <option value="CANCEL">Cancel Handoff &amp; Release Reservation</option>
              </select>
            </div>

            {resAction === 'COMMIT_CUSTOM' && (
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Verified Quantity ({resolving.base_uom})
                </label>
                <input
                  type="number"
                  step="0.0001"
                  min="0.0001"
                  required
                  value={customQty}
                  onChange={(e) => setCustomQty(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Resolution Notes (Mandatory)
              </label>
              <textarea
                required
                rows={3}
                value={resNotes}
                onChange={(e) => setResNotes(e.target.value)}
                placeholder="Document physical recount / investigation finding..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setResolving(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold"
              >
                Close
              </button>
              <button
                type="submit"
                disabled={resolveDisputeMutation.isPending}
                className="rounded-xl bg-slate-900 text-white px-4 py-2 text-sm font-semibold"
              >
                {resolveDisputeMutation.isPending ? 'Saving...' : 'Commit Resolution'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
