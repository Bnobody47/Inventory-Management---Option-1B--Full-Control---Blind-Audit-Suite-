import React from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { FileDown, X } from 'lucide-react';
import { StockHandoff } from '../types/inventory';
import { downloadProtectedFile } from '../api/client';
import { StatusBadge } from './StatusBadge';

interface Props {
  handoff: StockHandoff | null;
  onClose: () => void;
}

export const QrCodeModal: React.FC<Props> = ({ handoff, onClose }) => {
  if (!handoff) return null;

  const qrValue =
    handoff.qr_payload ||
    JSON.stringify({
      type: 'STOCK_HANDOFF',
      handoff_id: handoff.id,
      gin_number: handoff.gin_number,
    });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-md w-full p-6 border border-slate-200">
        <div className="flex items-start justify-between mb-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-amber-600">
              Gate Pass / Two-Party Handoff
            </p>
            <h3 className="text-xl font-bold text-slate-900">{handoff.gin_number}</h3>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            aria-label="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex flex-col items-center justify-center bg-slate-50 border border-slate-200 rounded-xl p-6 mb-4">
          <QRCodeSVG value={qrValue} size={220} level="M" includeMargin />
          <p className="mt-3 text-xs text-slate-600 text-center">
            Site Engineer <strong>{handoff.receiver_full_name}</strong> scans this code to confirm physical receipt.
          </p>
        </div>

        <div className="bg-slate-50 rounded-xl p-3.5 text-sm space-y-1.5 mb-5 border border-slate-200">
          <div className="flex justify-between">
            <span className="text-slate-500">Status</span>
            <StatusBadge status={handoff.status} />
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Material</span>
            <span className="font-semibold text-slate-900">
              {handoff.sku} — {handoff.issued_base_qty} {handoff.base_uom}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Warehouse</span>
            <span className="font-medium text-slate-800">{handoff.warehouse_code}</span>
          </div>
          {handoff.project_code && (
            <div className="flex justify-between">
              <span className="text-slate-500">Project / BOQ</span>
              <span className="font-mono text-xs text-slate-800">
                {handoff.project_code} {handoff.boq_line_code ? `(${handoff.boq_line_code})` : ''}
              </span>
            </div>
          )}
        </div>

        <div className="flex gap-3">
          <button
            type="button"
            onClick={() =>
              downloadProtectedFile(
                `/inventory/handoffs/${handoff.id}/pdf/`,
                `${handoff.gin_number}.pdf`
              )
            }
            className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold py-2.5 px-4 text-sm transition"
          >
            <FileDown className="w-4 h-4" />
            Download / Print PDF Gate Pass
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 font-semibold py-2.5 px-4 text-sm"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
