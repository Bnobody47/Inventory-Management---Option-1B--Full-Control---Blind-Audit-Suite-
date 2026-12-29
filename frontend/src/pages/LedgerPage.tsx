import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Lock, RotateCcw } from 'lucide-react';
import { downloadProtectedFile, extractApiError } from '../api/client';
import { inventoryApi } from '../api/endpoints';
import { StatusBadge } from '../components/StatusBadge';
import { useAuth } from '../context/AuthContext';
import { StockLedgerEntry } from '../types/inventory';

export const LedgerPage: React.FC = () => {
  const { hasRole } = useAuth();
  const qc = useQueryClient();

  const [warehouse, setWarehouse] = useState('');
  const [movementType, setMovementType] = useState('');
  const [projectCode, setProjectCode] = useState('');
  const [search, setSearch] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);

  const [reversing, setReversing] = useState<StockLedgerEntry | null>(null);
  const [reasonCode, setReasonCode] = useState('DATA_ENTRY_CORRECTION');
  const [revNotes, setRevNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const warehousesQuery = useQuery({
    queryKey: ['warehouses'],
    queryFn: inventoryApi.listWarehouses,
  });

  const ledgerQuery = useQuery({
    queryKey: ['ledger', warehouse, movementType, projectCode, search, dateFrom, dateTo, page],
    queryFn: () =>
      inventoryApi.listLedger({
        warehouse,
        movement_type: movementType,
        project_code: projectCode,
        search,
        date_from: dateFrom,
        date_to: dateTo,
        page,
      }),
  });

  const reverseMutation = useMutation({
    mutationFn: ({ id, reason_code, notes }: { id: string; reason_code: string; notes: string }) =>
      inventoryApi.reverseLedgerEntry(id, { reason_code, notes }),
    onSuccess: (rev) => {
      setError(null);
      setReversing(null);
      setRevNotes('');
      setBanner(`Posted reversing entry ${rev.document_number}. Original entry remains immutable.`);
      qc.invalidateQueries({ queryKey: ['ledger'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const canReverse = hasRole('ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER');

  const buildExportUrl = () => {
    const params = new URLSearchParams();
    if (warehouse) params.set('warehouse', warehouse);
    if (movementType) params.set('movement_type', movementType);
    if (projectCode) params.set('project_code', projectCode);
    if (search) params.set('search', search);
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    const qs = params.toString();
    return `/inventory/ledger/export/${qs ? `?${qs}` : ''}`;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Immutable Stock Ledger</h1>
          <p className="text-sm text-slate-500 flex items-center gap-1.5">
            <Lock className="w-3.5 h-3.5 text-amber-600" />
            Append-only permanent record. Corrections require reversing entries with reason codes.
          </p>
        </div>
        <button
          type="button"
          onClick={() => downloadProtectedFile(buildExportUrl(), 'stock_ledger.csv')}
          className="inline-flex items-center gap-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold px-4 py-2 text-sm self-start"
        >
          <Download className="w-4 h-4" />
          Export CSV
        </button>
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

      {/* Filters */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
        <input
          type="text"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder="Search doc # or SKU..."
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
        />
        <select
          value={warehouse}
          onChange={(e) => {
            setWarehouse(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
        >
          <option value="">All Warehouses</option>
          {warehousesQuery.data?.map((w) => (
            <option key={w.id} value={w.id}>
              {w.code}
            </option>
          ))}
        </select>
        <select
          value={movementType}
          onChange={(e) => {
            setMovementType(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
        >
          <option value="">All Movements</option>
          <option value="IN">IN (GRN)</option>
          <option value="OUT">OUT (Handoff)</option>
          <option value="ADJUSTMENT_IN">ADJUSTMENT IN</option>
          <option value="ADJUSTMENT_OUT">ADJUSTMENT OUT</option>
          <option value="RETURN">RETURN</option>
        </select>
        <input
          type="text"
          value={projectCode}
          onChange={(e) => {
            setProjectCode(e.target.value);
            setPage(1);
          }}
          placeholder="Project code..."
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
        />
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
        />
      </div>

      {/* Table */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs sm:text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500 uppercase">
              <tr>
                <th className="px-3 py-3">Date (UTC)</th>
                <th className="px-3 py-3">Document #</th>
                <th className="px-3 py-3">WH</th>
                <th className="px-3 py-3">SKU</th>
                <th className="px-3 py-3">Type</th>
                <th className="px-3 py-3 text-right">Base Qty</th>
                <th className="px-3 py-3 text-right">Unit Cost</th>
                <th className="px-3 py-3 text-right">Bal After</th>
                <th className="px-3 py-3">Project / BOQ</th>
                <th className="px-3 py-3">Actors</th>
                {canReverse && <th className="px-3 py-3">Action</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {ledgerQuery.data?.results.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/70">
                  <td className="px-3 py-2.5 font-mono text-xs text-slate-500 whitespace-nowrap">
                    {new Date(row.created_at).toISOString().slice(0, 16).replace('T', ' ')}
                  </td>
                  <td className="px-3 py-2.5 font-mono font-bold text-slate-900">
                    {row.document_number}
                    <div className="text-[11px] font-normal text-slate-400">
                      {row.reference_type}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-xs">{row.warehouse_code}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-mono font-semibold text-slate-900">{row.sku}</div>
                    <div className="text-[11px] text-slate-500 truncate max-w-[160px]">
                      {row.item_name}
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={row.movement_type} />
                  </td>
                  <td
                    className={`px-3 py-2.5 text-right font-mono font-bold ${
                      Number(row.base_qty) < 0 ? 'text-red-700' : 'text-emerald-700'
                    }`}
                  >
                    {Number(row.base_qty) > 0 ? `+${row.base_qty}` : row.base_qty}{' '}
                    <span className="text-[11px] font-normal text-slate-400">{row.base_uom}</span>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono">{row.unit_cost}</td>
                  <td className="px-3 py-2.5 text-right font-mono font-semibold">
                    {row.balance_after}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-xs text-slate-600">
                    {row.project_code || '—'}
                    {row.boq_line_code ? ` / ${row.boq_line_code}` : ''}
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-600">
                    <div>By: {row.created_by_username}</div>
                    {row.confirmed_by_username && <div>Conf: {row.confirmed_by_username}</div>}
                  </td>
                  {canReverse && (
                    <td className="px-3 py-2.5">
                      {row.reference_type !== 'REVERSAL' && (
                        <button
                          type="button"
                          onClick={() => {
                            setReversing(row);
                            setReasonCode('DATA_ENTRY_CORRECTION');
                            setRevNotes('');
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 hover:bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700"
                        >
                          <RotateCcw className="w-3 h-3" />
                          Reverse
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
              {ledgerQuery.data?.results.length === 0 && (
                <tr>
                  <td colSpan={canReverse ? 11 : 10} className="px-4 py-8 text-center text-slate-400">
                    No ledger entries match the selected filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Pagination */}
      {ledgerQuery.data && (ledgerQuery.data.previous || ledgerQuery.data.next) && (
        <div className="flex items-center justify-between">
          <button
            type="button"
            disabled={!ledgerQuery.data.previous}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-xs text-slate-500 font-mono">
            Page {page} · {ledgerQuery.data.count} total records
          </span>
          <button
            type="button"
            disabled={!ledgerQuery.data.next}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}

      {/* Reversal Modal */}
      {reversing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              reverseMutation.mutate({
                id: reversing.id,
                reason_code: reasonCode,
                notes: revNotes,
              });
            }}
            className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 space-y-4"
          >
            <h3 className="text-lg font-bold text-slate-900">
              Post Reversing Ledger Entry — {reversing.document_number}
            </h3>
            <p className="text-xs text-slate-600">
              Reverses <strong>{reversing.base_qty} {reversing.base_uom}</strong> of{' '}
              <strong>{reversing.sku}</strong> by appending a new counter-entry. Original row is
              permanently preserved.
            </p>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Mandatory Reason Code
              </label>
              <input
                type="text"
                required
                value={reasonCode}
                onChange={(e) => setReasonCode(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Audit Justification Notes
              </label>
              <textarea
                required
                rows={3}
                value={revNotes}
                onChange={(e) => setRevNotes(e.target.value)}
                placeholder="Explain why this movement is being reversed..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setReversing(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={reverseMutation.isPending}
                className="rounded-xl bg-slate-900 text-white px-4 py-2 text-sm font-semibold"
              >
                Post Reversal
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
