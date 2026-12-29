import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDownToLine, ArrowUpFromLine, FileDown, Plus, QrCode, Trash2, XCircle } from 'lucide-react';
import { downloadProtectedFile, extractApiError } from '../api/client';
import { authApi, inventoryApi } from '../api/endpoints';
import { QrCodeModal } from '../components/QrCodeModal';
import { StatusBadge } from '../components/StatusBadge';
import { GoodsReceipt, Item, StockHandoff } from '../types/inventory';

interface GrnLineDraft {
  item_id: string;
  entered_qty: string;
  entered_uom: string;
  unit_cost_excl_vat: string;
}

function getAvailableUoms(item?: Item): Array<{ uom: string; multiplier: number }> {
  if (!item) return [];
  return [
    { uom: item.base_uom, multiplier: 1 },
    ...item.uom_conversions.map((c) => ({
      uom: c.from_uom,
      multiplier: Number(c.multiplier_to_base),
    })),
  ];
}

export const StorekeeperPage: React.FC = () => {
  const qc = useQueryClient();
  const [tab, setTab] = useState<'grn' | 'issue'>('grn');
  const [error, setError] = useState<string | null>(null);
  const [createdGrn, setCreatedGrn] = useState<GoodsReceipt | null>(null);
  const [activeQrHandoff, setActiveQrHandoff] = useState<StockHandoff | null>(null);

  // GRN State
  const [grnWarehouseId, setGrnWarehouseId] = useState<string>('');
  const [supplierName, setSupplierName] = useState('');
  const [deliveryNoteRef, setDeliveryNoteRef] = useState('');
  const [grnNotes, setGrnNotes] = useState('');
  const [grnLines, setGrnLines] = useState<GrnLineDraft[]>([
    { item_id: '', entered_qty: '', entered_uom: '', unit_cost_excl_vat: '' },
  ]);

  // Issue (Handoff) State
  const [issueWarehouseId, setIssueWarehouseId] = useState<string>('');
  const [issueItemId, setIssueItemId] = useState<string>('');
  const [issueUom, setIssueUom] = useState<string>('');
  const [issueQty, setIssueQty] = useState<string>('');
  const [receiverId, setReceiverId] = useState<string>('');
  const [projectCode, setProjectCode] = useState<string>('');
  const [boqLineCode, setBoqLineCode] = useState<string>('');

  const warehousesQuery = useQuery({ queryKey: ['warehouses'], queryFn: inventoryApi.listWarehouses });
  const itemsQuery = useQuery({ queryKey: ['items'], queryFn: () => inventoryApi.listItems() });
  const engineersQuery = useQuery({
    queryKey: ['users', 'SITE_ENGINEER'],
    queryFn: () => authApi.listUsers('SITE_ENGINEER'),
  });
  const balancesQuery = useQuery({
    queryKey: ['stock-balances'],
    queryFn: () => inventoryApi.listStockBalances(),
  });
  const grnsQuery = useQuery({ queryKey: ['grns'], queryFn: inventoryApi.listGrns });
  const handoffsQuery = useQuery({
    queryKey: ['handoffs'],
    queryFn: () => inventoryApi.listHandoffs(),
  });

  const itemMap = useMemo(() => {
    const map = new Map<number, Item>();
    itemsQuery.data?.forEach((i) => map.set(i.id, i));
    return map;
  }, [itemsQuery.data]);

  const selectedIssueItem = issueItemId ? itemMap.get(Number(issueItemId)) : undefined;
  const issueBalance = useMemo(() => {
    if (!issueWarehouseId || !issueItemId) return undefined;
    return balancesQuery.data?.find(
      (b) => b.warehouse === Number(issueWarehouseId) && b.item === Number(issueItemId)
    );
  }, [balancesQuery.data, issueWarehouseId, issueItemId]);

  const issuePreviewBase = useMemo(() => {
    if (!selectedIssueItem || !issueQty || !issueUom) return null;
    const uomDef = getAvailableUoms(selectedIssueItem).find((u) => u.uom === issueUom);
    if (!uomDef) return null;
    const n = Number(issueQty);
    if (Number.isNaN(n) || n <= 0) return null;
    return (n * uomDef.multiplier).toFixed(4);
  }, [selectedIssueItem, issueQty, issueUom]);

  const createGrnMutation = useMutation({
    mutationFn: inventoryApi.createGrn,
    onSuccess: (data) => {
      setCreatedGrn(data);
      setError(null);
      setSupplierName('');
      setDeliveryNoteRef('');
      setGrnNotes('');
      setGrnLines([{ item_id: '', entered_qty: '', entered_uom: '', unit_cost_excl_vat: '' }]);
      qc.invalidateQueries({ queryKey: ['grns'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const createHandoffMutation = useMutation({
    mutationFn: inventoryApi.createHandoff,
    onSuccess: (data) => {
      setError(null);
      setIssueQty('');
      setActiveQrHandoff(data);
      qc.invalidateQueries({ queryKey: ['handoffs'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const cancelHandoffMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      inventoryApi.cancelHandoff(id, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['handoffs'] });
      qc.invalidateQueries({ queryKey: ['stock-balances'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const handleGrnSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    createGrnMutation.mutate({
      warehouse_id: Number(grnWarehouseId),
      supplier_name: supplierName,
      delivery_note_ref: deliveryNoteRef,
      notes: grnNotes,
      items: grnLines.map((l) => ({
        item_id: Number(l.item_id),
        entered_qty: l.entered_qty,
        entered_uom: l.entered_uom,
        unit_cost_excl_vat: l.unit_cost_excl_vat,
      })),
    });
  };

  const handleIssueSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    createHandoffMutation.mutate({
      warehouse_id: Number(issueWarehouseId),
      item_id: Number(issueItemId),
      receiver_id: Number(receiverId),
      qty: issueQty,
      uom: issueUom,
      project_code: projectCode,
      boq_line_code: boqLineCode,
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Storekeeper Workbench</h1>
        <p className="text-sm text-slate-500">
          Receive supplier deliveries (GRN) and issue materials with two-party QR Gate Passes (GIN).
        </p>
      </div>

      {/* Mode Switch Tabs */}
      <div className="grid grid-cols-2 gap-2 bg-slate-200/70 p-1 rounded-2xl max-w-md">
        <button
          type="button"
          onClick={() => {
            setTab('grn');
            setError(null);
          }}
          className={`flex items-center justify-center gap-2 rounded-xl py-2.5 text-sm font-semibold transition ${
            tab === 'grn' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
          }`}
        >
          <ArrowDownToLine className="w-4 h-4 text-emerald-600" />
          Receive Stock (GRN)
        </button>
        <button
          type="button"
          onClick={() => {
            setTab('issue');
            setError(null);
          }}
          className={`flex items-center justify-center gap-2 rounded-xl py-2.5 text-sm font-semibold transition ${
            tab === 'issue' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
          }`}
        >
          <ArrowUpFromLine className="w-4 h-4 text-amber-600" />
          Issue Stock (GIN)
        </button>
      </div>

      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {tab === 'grn' ? (
        <div className="space-y-6">
          {createdGrn && (
            <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <div className="text-sm font-bold text-emerald-900">
                  GRN Recorded: {createdGrn.grn_number}
                </div>
                <div className="text-xs text-emerald-700">
                  {createdGrn.supplier_name} · {createdGrn.items.length} line(s) posted to immutable ledger
                </div>
              </div>
              <button
                type="button"
                onClick={() =>
                  downloadProtectedFile(
                    `/inventory/grns/${createdGrn.id}/pdf/`,
                    `${createdGrn.grn_number}.pdf`
                  )
                }
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white px-4 py-2 text-sm font-semibold"
              >
                <FileDown className="w-4 h-4" />
                Download / Print PDF GRN
              </button>
            </div>
          )}

          <form
            onSubmit={handleGrnSubmit}
            className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-5"
          >
            <h2 className="text-base font-bold text-slate-900">New Goods Receiving Note</h2>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Warehouse</label>
                <select
                  required
                  value={grnWarehouseId}
                  onChange={(e) => setGrnWarehouseId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select warehouse...</option>
                  {warehousesQuery.data
                    ?.filter((w) => w.is_active)
                    .map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.code} — {w.name}
                      </option>
                    ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Supplier Name
                </label>
                <input
                  type="text"
                  required
                  value={supplierName}
                  onChange={(e) => setSupplierName(e.target.value)}
                  placeholder="e.g. Mugher Cement PLC"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Delivery Note Ref
                </label>
                <input
                  type="text"
                  required
                  value={deliveryNoteRef}
                  onChange={(e) => setDeliveryNoteRef(e.target.value)}
                  placeholder="e.g. DN-2026-991"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-600">
                  Received Line Items
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setGrnLines((prev) => [
                      ...prev,
                      { item_id: '', entered_qty: '', entered_uom: '', unit_cost_excl_vat: '' },
                    ])
                  }
                  className="inline-flex items-center gap-1 text-xs font-semibold text-amber-700 hover:text-amber-800"
                >
                  <Plus className="w-4 h-4" />
                  Add Line
                </button>
              </div>

              {grnLines.map((line, idx) => {
                const itm = line.item_id ? itemMap.get(Number(line.item_id)) : undefined;
                const uoms = getAvailableUoms(itm);
                const selectedUomDef = uoms.find((u) => u.uom === line.entered_uom);
                const previewBase =
                  itm && selectedUomDef && Number(line.entered_qty) > 0
                    ? (Number(line.entered_qty) * selectedUomDef.multiplier).toFixed(4)
                    : null;

                return (
                  <div
                    key={idx}
                    className="grid grid-cols-1 md:grid-cols-12 gap-3 p-3 rounded-xl bg-slate-50 border border-slate-200 items-end"
                  >
                    <div className="md:col-span-4">
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                        Locked SKU
                      </label>
                      <select
                        required
                        value={line.item_id}
                        onChange={(e) => {
                          const newItemId = e.target.value;
                          const picked = newItemId ? itemMap.get(Number(newItemId)) : undefined;
                          setGrnLines((prev) =>
                            prev.map((row, i) =>
                              i === idx
                                ? {
                                    ...row,
                                    item_id: newItemId,
                                    entered_uom: picked ? picked.base_uom : '',
                                  }
                                : row
                            )
                          );
                        }}
                        className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm bg-white"
                      >
                        <option value="">Choose SKU...</option>
                        {itemsQuery.data
                          ?.filter((i) => i.is_active)
                          .map((i) => (
                            <option key={i.id} value={i.id}>
                              {i.sku} — {i.name}
                            </option>
                          ))}
                      </select>
                    </div>

                    <div className="md:col-span-2">
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                        Qty
                      </label>
                      <input
                        type="number"
                        step="0.0001"
                        min="0.0001"
                        required
                        value={line.entered_qty}
                        onChange={(e) =>
                          setGrnLines((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, entered_qty: e.target.value } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm font-mono"
                      />
                    </div>

                    <div className="md:col-span-2">
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                        UOM
                      </label>
                      <select
                        required
                        value={line.entered_uom}
                        onChange={(e) =>
                          setGrnLines((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, entered_uom: e.target.value } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm bg-white"
                      >
                        <option value="">UOM...</option>
                        {uoms.map((u) => (
                          <option key={u.uom} value={u.uom}>
                            {u.uom} {u.multiplier !== 1 ? `(x${u.multiplier})` : ''}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="md:col-span-3">
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                        Unit Cost Excl. VAT {itm ? `(per ${itm.base_uom})` : ''}
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        required
                        value={line.unit_cost_excl_vat}
                        onChange={(e) =>
                          setGrnLines((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, unit_cost_excl_vat: e.target.value } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm font-mono"
                      />
                    </div>

                    <div className="md:col-span-1 flex justify-end">
                      {grnLines.length > 1 && (
                        <button
                          type="button"
                          onClick={() =>
                            setGrnLines((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="p-2 text-red-500 hover:bg-red-50 rounded-lg"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>

                    {previewBase && itm && (
                      <div className="md:col-span-12 text-xs text-sky-800 bg-sky-50 border border-sky-200 rounded-lg px-3 py-1.5 font-mono">
                        Conversion Preview: {line.entered_qty} {line.entered_uom} ={' '}
                        <strong>
                          {previewBase} {itm.base_uom}
                        </strong>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">Notes</label>
              <input
                type="text"
                value={grnNotes}
                onChange={(e) => setGrnNotes(e.target.value)}
                placeholder="Optional condition or delivery remarks"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={createGrnMutation.isPending}
              className="w-full sm:w-auto rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold px-6 py-2.5 text-sm"
            >
              {createGrnMutation.isPending ? 'Posting GRN...' : 'Record Goods Receipt (GRN)'}
            </button>
          </form>

          {/* Recent GRNs */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
              Recent Goods Receipts
            </div>
            <div className="divide-y divide-slate-100">
              {grnsQuery.data?.map((grn) => (
                <div
                  key={grn.id}
                  className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                >
                  <div>
                    <div className="font-mono font-bold text-sm text-slate-900">
                      {grn.grn_number} · {grn.warehouse_code}
                    </div>
                    <div className="text-xs text-slate-500">
                      {grn.supplier_name} (Ref: {grn.delivery_note_ref}) · {grn.items.length} item(s)
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      downloadProtectedFile(`/inventory/grns/${grn.id}/pdf/`, `${grn.grn_number}.pdf`)
                    }
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 self-start"
                  >
                    <FileDown className="w-3.5 h-3.5" />
                    PDF GRN
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-6">
          <form
            onSubmit={handleIssueSubmit}
            className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4"
          >
            <h2 className="text-base font-bold text-slate-900">
              Issue Stock &amp; Generate Two-Party QR Gate Pass
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Source Warehouse
                </label>
                <select
                  required
                  value={issueWarehouseId}
                  onChange={(e) => setIssueWarehouseId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select warehouse...</option>
                  {warehousesQuery.data
                    ?.filter((w) => w.is_active)
                    .map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.code} — {w.name}
                      </option>
                    ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Receiving Site Engineer
                </label>
                <select
                  required
                  value={receiverId}
                  onChange={(e) => setReceiverId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select Site Engineer...</option>
                  {engineersQuery.data?.map((eng) => (
                    <option key={eng.id} value={eng.id}>
                      {eng.full_name} ({eng.username})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Locked SKU
                </label>
                <select
                  required
                  value={issueItemId}
                  onChange={(e) => {
                    const id = e.target.value;
                    setIssueItemId(id);
                    const picked = id ? itemMap.get(Number(id)) : undefined;
                    setIssueUom(picked ? picked.base_uom : '');
                  }}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select SKU...</option>
                  {itemsQuery.data
                    ?.filter((i) => i.is_active)
                    .map((i) => (
                      <option key={i.id} value={i.id}>
                        {i.sku} — {i.name}
                      </option>
                    ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Quantity</label>
                <input
                  type="number"
                  step="0.0001"
                  min="0.0001"
                  required
                  value={issueQty}
                  onChange={(e) => setIssueQty(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">UOM</label>
                <select
                  required
                  value={issueUom}
                  onChange={(e) => setIssueUom(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select UOM...</option>
                  {getAvailableUoms(selectedIssueItem).map((u) => (
                    <option key={u.uom} value={u.uom}>
                      {u.uom} {u.multiplier !== 1 ? `(x${u.multiplier})` : ''}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {selectedIssueItem && issueWarehouseId && (
              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                <div>
                  Live Warehouse Availability:{' '}
                  <strong className="font-mono text-slate-900">
                    {issueBalance ? issueBalance.available_qty : '0.0000'} {selectedIssueItem.base_uom}
                  </strong>{' '}
                  <span className="text-slate-500">
                    (On-hand: {issueBalance?.on_hand_qty ?? '0'} · Reserved:{' '}
                    {issueBalance?.reserved_qty ?? '0'})
                  </span>
                </div>
                {issuePreviewBase && (
                  <div className="font-mono font-semibold text-amber-800">
                    Will reserve: {issuePreviewBase} {selectedIssueItem.base_uom}
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Target Project Code (BOQ Hook)
                </label>
                <input
                  type="text"
                  value={projectCode}
                  onChange={(e) => setProjectCode(e.target.value)}
                  placeholder="e.g. PRJ-BOLE-TWR"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  BOQ Line Code (Optional)
                </label>
                <input
                  type="text"
                  value={boqLineCode}
                  onChange={(e) => setBoqLineCode(e.target.value)}
                  placeholder="e.g. BOQ-STR-014"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={createHandoffMutation.isPending}
              className="w-full sm:w-auto rounded-xl bg-amber-500 hover:bg-amber-600 disabled:opacity-50 text-slate-950 font-bold px-6 py-2.5 text-sm"
            >
              {createHandoffMutation.isPending
                ? 'Reserving Stock...'
                : 'Reserve Stock & Generate QR Gate Pass'}
            </button>
          </form>

          {/* Active Handoffs List */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
              Issued Handoffs / Gate Passes
            </div>
            <div className="divide-y divide-slate-100">
              {handoffsQuery.data?.map((h) => (
                <div
                  key={h.id}
                  className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono font-bold text-sm text-slate-900">
                        {h.gin_number}
                      </span>
                      <StatusBadge status={h.status} />
                      <span className="text-xs font-mono text-slate-500">{h.warehouse_code}</span>
                    </div>
                    <div className="text-sm text-slate-700">
                      <strong>{h.sku}</strong> — {h.issued_base_qty} {h.base_uom} →{' '}
                      <span className="font-medium">{h.receiver_full_name}</span>
                    </div>
                    {h.project_code && (
                      <div className="text-xs font-mono text-slate-500">
                        Project: {h.project_code} {h.boq_line_code ? `| ${h.boq_line_code}` : ''}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setActiveQrHandoff(h)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 text-white px-3 py-1.5 text-xs font-semibold"
                    >
                      <QrCode className="w-3.5 h-3.5" />
                      Show QR
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        downloadProtectedFile(
                          `/inventory/handoffs/${h.id}/pdf/`,
                          `${h.gin_number}.pdf`
                        )
                      }
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700"
                    >
                      <FileDown className="w-3.5 h-3.5" />
                      PDF Gate Pass
                    </button>
                    {h.status === 'PENDING_HANDOFF' && (
                      <button
                        type="button"
                        onClick={() => {
                          const reason = window.prompt(
                            `Enter cancellation reason for ${h.gin_number}:`
                          );
                          if (reason && reason.trim()) {
                            cancelHandoffMutation.mutate({ id: h.id, reason: reason.trim() });
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded-xl border border-red-200 text-red-700 hover:bg-red-50 px-3 py-1.5 text-xs font-semibold"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        Cancel
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      <QrCodeModal handoff={activeQrHandoff} onClose={() => setActiveQrHandoff(null)} />
    </div>
  );
};
