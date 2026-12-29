import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, QrCode, ShieldCheck } from 'lucide-react';
import { extractApiError } from '../api/client';
import { inventoryApi } from '../api/endpoints';
import { QrScannerModal, ScannedHandoffQr } from '../components/QrScannerModal';
import { StatusBadge } from '../components/StatusBadge';
import { StockHandoff } from '../types/inventory';

export const EngineerPage: React.FC = () => {
  const qc = useQueryClient();
  const [scannerOpen, setScannerOpen] = useState(false);
  const [scannedMatch, setScannedMatch] = useState<ScannedHandoffQr | null>(null);
  const [disputingHandoff, setDisputingHandoff] = useState<StockHandoff | null>(null);
  const [actualQty, setActualQty] = useState('');
  const [disputeNotes, setDisputeNotes] = useState('');
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handoffsQuery = useQuery({
    queryKey: ['handoffs', 'engineer'],
    queryFn: () => inventoryApi.listHandoffs(),
  });

  const confirmMutation = useMutation({
    mutationFn: ({ id, token }: { id: string; token?: string }) =>
      inventoryApi.confirmHandoff(id, token),
    onSuccess: (updated) => {
      setError(null);
      setScannedMatch(null);
      setBannerMsg(`Confirmed receipt of ${updated.gin_number} (${updated.confirmed_base_qty} ${updated.base_uom}).`);
      qc.invalidateQueries({ queryKey: ['handoffs'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const disputeMutation = useMutation({
    mutationFn: ({
      id,
      actual_received_qty,
      notes,
    }: {
      id: string;
      actual_received_qty: string;
      notes: string;
    }) => inventoryApi.disputeHandoff(id, { actual_received_qty, notes }),
    onSuccess: (updated) => {
      setError(null);
      setDisputingHandoff(null);
      setActualQty('');
      setDisputeNotes('');
      setBannerMsg(`Dispute flagged for ${updated.gin_number}. Inventory Manager alerted.`);
      qc.invalidateQueries({ queryKey: ['handoffs'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const pending = handoffsQuery.data?.filter((h) => h.status === 'PENDING_HANDOFF') ?? [];
  const history = handoffsQuery.data?.filter((h) => h.status !== 'PENDING_HANDOFF') ?? [];

  const matchedHandoff = scannedMatch
    ? pending.find((h) => h.id === scannedMatch.handoff_id)
    : undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Site Engineer Handoffs</h1>
          <p className="text-sm text-slate-500">
            Scan the storekeeper&apos;s QR code or tap a card to confirm physical delivery or report a shortage.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setError(null);
            setScannerOpen(true);
          }}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-slate-950 font-bold px-4 py-3 text-sm shadow-sm"
        >
          <QrCode className="w-5 h-5" />
          Scan Gate Pass QR
        </button>
      </div>

      {bannerMsg && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
          {bannerMsg}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {scannedMatch && (
        <div className="rounded-2xl bg-sky-50 border-2 border-sky-400 p-4 space-y-3">
          <div className="flex items-center gap-2 text-sky-900 font-bold">
            <ShieldCheck className="w-5 h-5 text-sky-700" />
            QR Token Scanned: {matchedHandoff ? matchedHandoff.gin_number : scannedMatch.handoff_id}
          </div>
          {matchedHandoff ? (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="text-sm text-sky-900">
                <strong>{matchedHandoff.sku}</strong> — {matchedHandoff.issued_base_qty}{' '}
                {matchedHandoff.base_uom} from {matchedHandoff.warehouse_code}
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    confirmMutation.mutate({
                      id: matchedHandoff.id,
                      token: scannedMatch.token,
                    })
                  }
                  disabled={confirmMutation.isPending}
                  className="rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold px-4 py-2 text-sm"
                >
                  Confirm Exact Receipt (QR Verified)
                </button>
                <button
                  type="button"
                  onClick={() => setScannedMatch(null)}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  Dismiss
                </button>
              </div>
            </div>
          ) : (
            <div className="text-sm text-amber-800">
              No pending handoff assigned to you matched ID {scannedMatch.handoff_id}. You can still
              attempt token confirmation directly or verify the GIN number.
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    confirmMutation.mutate({
                      id: scannedMatch.handoff_id,
                      token: scannedMatch.token,
                    })
                  }
                  className="rounded-lg bg-slate-900 text-white px-3 py-1.5 text-xs font-semibold"
                >
                  Submit Token to Server
                </button>
                <button
                  type="button"
                  onClick={() => setScannedMatch(null)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Pending Handoffs */}
      <div className="space-y-3">
        <h2 className="text-sm font-bold uppercase tracking-wider text-slate-500">
          Pending Confirmation ({pending.length})
        </h2>

        {pending.length === 0 && (
          <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-400 text-sm">
            No pending handoffs awaiting your confirmation.
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {pending.map((h) => (
            <div
              key={h.id}
              className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-mono font-bold text-base text-slate-900">
                    {h.gin_number}
                  </div>
                  <div className="text-xs text-slate-500">
                    From {h.warehouse_code} · Issued by {h.storekeeper_username}
                  </div>
                </div>
                <StatusBadge status={h.status} />
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5">
                <div className="text-xs font-mono font-bold text-amber-700">{h.sku}</div>
                <div className="text-sm font-semibold text-slate-900">{h.item_name}</div>
                <div className="mt-2 flex items-baseline justify-between">
                  <span className="text-xs text-slate-500">Issued Quantity</span>
                  <span className="text-lg font-extrabold font-mono text-slate-900">
                    {h.issued_base_qty} {h.base_uom}
                  </span>
                </div>
                {h.entered_uom !== h.base_uom && (
                  <div className="text-right text-xs text-slate-500 font-mono">
                    ({h.entered_qty} {h.entered_uom})
                  </div>
                )}
                {h.project_code && (
                  <div className="mt-2 text-xs font-mono text-slate-600">
                    Project: {h.project_code} {h.boq_line_code ? `(${h.boq_line_code})` : ''}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => confirmMutation.mutate({ id: h.id })}
                  disabled={confirmMutation.isPending}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold py-2.5 px-3 text-sm"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  Confirm Exact
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setDisputingHandoff(h);
                    setActualQty(h.issued_base_qty);
                    setDisputeNotes('');
                  }}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-red-300 bg-red-50 hover:bg-red-100 text-red-800 font-semibold py-2.5 px-3 text-sm"
                >
                  <AlertTriangle className="w-4 h-4" />
                  Flag Dispute
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* History */}
      {history.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
            Recent Handoff History
          </div>
          <div className="divide-y divide-slate-100">
            {history.map((h) => (
              <div key={h.id} className="p-4 flex items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-sm">{h.gin_number}</span>
                    <StatusBadge status={h.status} />
                  </div>
                  <div className="text-xs text-slate-600 mt-0.5">
                    {h.sku}: Issued {h.issued_base_qty} {h.base_uom}
                    {h.confirmed_base_qty ? ` · Confirmed/Actual: ${h.confirmed_base_qty}` : ''}
                  </div>
                  {h.dispute_notes && (
                    <div className="text-xs text-red-700 mt-0.5">Dispute: {h.dispute_notes}</div>
                  )}
                </div>
                <span className="text-xs text-slate-400 font-mono">
                  {new Date(h.created_at).toLocaleDateString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Dispute Modal */}
      {disputingHandoff && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              disputeMutation.mutate({
                id: disputingHandoff.id,
                actual_received_qty: actualQty,
                notes: disputeNotes,
              });
            }}
            className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 space-y-4"
          >
            <h3 className="text-lg font-bold text-slate-900">
              Flag Handoff Dispute — {disputingHandoff.gin_number}
            </h3>
            <p className="text-xs text-slate-600">
              Expected {disputingHandoff.issued_base_qty} {disputingHandoff.base_uom} of{' '}
              <strong>{disputingHandoff.sku}</strong>. Reservation stays frozen until the
              Inventory Manager resolves this dispute.
            </p>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Actual Received Quantity ({disputingHandoff.base_uom})
              </label>
              <input
                type="number"
                step="0.0001"
                min="0"
                required
                value={actualQty}
                onChange={(e) => setActualQty(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Discrepancy Reason / Notes
              </label>
              <textarea
                required
                rows={3}
                value={disputeNotes}
                onChange={(e) => setDisputeNotes(e.target.value)}
                placeholder="Describe missing quantity or damaged goods..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex gap-2 justify-end">
              <button
                type="button"
                onClick={() => setDisputingHandoff(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={disputeMutation.isPending}
                className="rounded-xl bg-red-600 hover:bg-red-700 text-white px-4 py-2 text-sm font-semibold"
              >
                {disputeMutation.isPending ? 'Submitting...' : 'Submit Dispute'}
              </button>
            </div>
          </form>
        </div>
      )}

      <QrScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onScanned={(payload) => {
          setScannerOpen(false);
          setScannedMatch(payload);
        }}
      />
    </div>
  );
};
