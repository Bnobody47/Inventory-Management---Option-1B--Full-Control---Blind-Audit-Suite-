import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode } from 'html5-qrcode';
import { Camera, QrCode, X } from 'lucide-react';

export interface ScannedHandoffQr {
  handoff_id: string;
  gin_number?: string;
  token: string;
}

interface Props {
  open: boolean;
  onClose: () => void;
  onScanned: (payload: ScannedHandoffQr) => void;
}

export const QrScannerModal: React.FC<Props> = ({ open, onClose, onScanned }) => {
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [manualText, setManualText] = useState('');
  const scannerRef = useRef<Html5Qrcode | null>(null);

  const parseDecodedText = (raw: string): ScannedHandoffQr | null => {
    try {
      const parsed = JSON.parse(raw.trim());
      if (parsed && parsed.handoff_id && parsed.token) {
        return {
          handoff_id: String(parsed.handoff_id),
          gin_number: parsed.gin_number ? String(parsed.gin_number) : undefined,
          token: String(parsed.token),
        };
      }
    } catch {
      // Ignore non-JSON payloads
    }
    return null;
  };

  useEffect(() => {
    if (!open) return;

    let cancelled = false;
    const regionId = 'handoff-qr-reader';
    const scanner = new Html5Qrcode(regionId);
    scannerRef.current = scanner;

    scanner
      .start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => {
          const parsed = parseDecodedText(decodedText);
          if (parsed && !cancelled) {
            cancelled = true;
            scanner
              .stop()
              .catch(() => {})
              .finally(() => onScanned(parsed));
          }
        },
        () => {}
      )
      .catch((err) => {
        if (!cancelled) {
          setCameraError(
            `Camera scanner unavailable (${err instanceof Error ? err.message : String(err)}). You can paste the QR JSON payload below.`
          );
        }
      });

    return () => {
      cancelled = true;
      if (scannerRef.current?.isScanning) {
        scannerRef.current.stop().catch(() => {});
      }
    };
  }, [open, onScanned]);

  if (!open) return null;

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = parseDecodedText(manualText);
    if (!parsed) {
      setCameraError('Invalid QR payload JSON. Expected handoff_id and token fields.');
      return;
    }
    onScanned(parsed);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/75 p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-md w-full p-5 border border-slate-200">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <Camera className="w-5 h-5 text-amber-600" />
            <h3 className="text-lg font-bold text-slate-900">Scan Gate Pass QR</h3>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div
          id="handoff-qr-reader"
          className="w-full min-h-[240px] rounded-xl overflow-hidden bg-slate-900 mb-3"
        />

        {cameraError && (
          <div className="mb-3 rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
            {cameraError}
          </div>
        )}

        <form onSubmit={handleManualSubmit} className="space-y-2 border-t border-slate-200 pt-3">
          <label className="block text-xs font-semibold text-slate-600">
            Manual QR Payload Fallback (if camera unavailable)
          </label>
          <div className="flex gap-2">
            <input
              type="text"
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
              placeholder='{"type":"STOCK_HANDOFF","handoff_id":"...","token":"..."}'
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 text-white px-3 py-2 text-xs font-semibold"
            >
              <QrCode className="w-4 h-4" />
              Verify
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
