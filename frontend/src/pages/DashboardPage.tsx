import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  Clock,
  DollarSign,
  PackageSearch,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { inventoryApi } from '../api/endpoints';
import { StatusBadge } from '../components/StatusBadge';

export const DashboardPage: React.FC = () => {
  const [warehouseFilter, setWarehouseFilter] = useState<string>('');
  const [search, setSearch] = useState('');
  const [lowStockOnly, setLowStockOnly] = useState(false);

  const dashboardQuery = useQuery({
    queryKey: ['dashboard'],
    queryFn: inventoryApi.getDashboard,
    refetchInterval: 30000,
  });

  const warehousesQuery = useQuery({
    queryKey: ['warehouses'],
    queryFn: inventoryApi.listWarehouses,
  });

  const balancesQuery = useQuery({
    queryKey: ['stock-balances', warehouseFilter, search, lowStockOnly],
    queryFn: () =>
      inventoryApi.listStockBalances({
        warehouse: warehouseFilter,
        search,
        low_stock: lowStockOnly,
      }),
  });

  const dash = dashboardQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Executive Inventory Control</h1>
          <p className="text-sm text-slate-500">
            Real-time stock valuation, reservations, handoff risk, and blind audit variances.
          </p>
        </div>
        <button
          onClick={() => {
            dashboardQuery.refetch();
            balancesQuery.refetch();
          }}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 px-3.5 py-2 text-sm font-semibold text-slate-700 self-start"
        >
          <RefreshCw className="w-4 h-4" />
          Refresh
        </button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase">
            <span>Total Stock Value</span>
            <DollarSign className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-slate-900 font-mono">
            {dash ? Number(dash.total_stock_value).toLocaleString(undefined, { minimumFractionDigits: 2 }) : '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {dash?.active_items_count ?? 0} active locked SKUs
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase">
            <span>Low-Stock Items</span>
            <AlertTriangle className="w-4 h-4 text-amber-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-amber-700 font-mono">
            {dash?.low_stock_count ?? '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">At or below reorder level</div>
        </div>

        <div
          className={`rounded-2xl border p-4 shadow-sm ${
            (dash?.stale_handoffs_count ?? 0) > 0
              ? 'bg-amber-50 border-amber-300'
              : 'bg-white border-slate-200'
          }`}
        >
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase">
            <span>Pending Handoffs</span>
            <Clock className="w-4 h-4 text-amber-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-slate-900 font-mono">
            {dash?.pending_handoffs_count ?? '—'}
          </div>
          <div className="mt-1 text-xs font-semibold text-red-700">
            {dash?.stale_handoffs_count ?? 0} stale (&gt;24h)
          </div>
        </div>

        <div
          className={`rounded-2xl border p-4 shadow-sm ${
            (dash?.disputed_handoffs_count ?? 0) > 0
              ? 'bg-red-50 border-red-300'
              : 'bg-white border-slate-200'
          }`}
        >
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase">
            <span>Disputed Handoffs</span>
            <ShieldAlert className="w-4 h-4 text-red-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-red-700 font-mono">
            {dash?.disputed_handoffs_count ?? '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">Frozen reservations pending manager</div>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase">
            <span>Audit Variances</span>
            <PackageSearch className="w-4 h-4 text-sky-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-slate-900 font-mono">
            {dash?.pending_blind_audit_variances_count ?? '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {dash?.submitted_cycle_counts_count ?? 0} submitted · {dash?.open_cycle_counts_count ?? 0} open
          </div>
        </div>
      </div>

      {/* Warehouse Breakdown */}
      {dash && dash.warehouses_summary.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {dash.warehouses_summary.map((wh) => (
            <div
              key={wh.warehouse_id}
              className="bg-white rounded-2xl border border-slate-200 p-4 flex items-center justify-between"
            >
              <div>
                <div className="text-xs font-mono font-bold text-amber-700">{wh.warehouse_code}</div>
                <div className="text-base font-bold text-slate-900">{wh.warehouse_name}</div>
                <div className="text-xs text-slate-500 mt-0.5">
                  {wh.sku_count} stocked SKUs · {wh.low_stock_count} low stock
                </div>
              </div>
              <div className="text-right">
                <div className="text-xs text-slate-400 uppercase font-semibold">Valuation</div>
                <div className="text-lg font-extrabold font-mono text-slate-900">
                  {Number(wh.stock_value).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Live Stock Balance Table */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <h2 className="text-base font-bold text-slate-900">Live Stock Balances</h2>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search SKU or name..."
              className="rounded-xl border border-slate-300 px-3 py-1.5 text-sm"
            />
            <select
              value={warehouseFilter}
              onChange={(e) => setWarehouseFilter(e.target.value)}
              className="rounded-xl border border-slate-300 px-3 py-1.5 text-sm bg-white"
            >
              <option value="">All Warehouses</option>
              {warehousesQuery.data?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700 px-2.5 py-1.5 rounded-xl border border-slate-200 bg-slate-50 cursor-pointer">
              <input
                type="checkbox"
                checked={lowStockOnly}
                onChange={(e) => setLowStockOnly(e.target.checked)}
              />
              Low Stock Only
            </label>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3">Warehouse</th>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Item Name</th>
                <th className="px-4 py-3 text-right">On Hand</th>
                <th className="px-4 py-3 text-right">Reserved</th>
                <th className="px-4 py-3 text-right">Available</th>
                <th className="px-4 py-3 text-right">Moving Avg Cost</th>
                <th className="px-4 py-3 text-right">Total Value</th>
                <th className="px-4 py-3">Health</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {balancesQuery.data?.map((bal) => (
                <tr key={bal.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-700">
                    {bal.warehouse_code}
                  </td>
                  <td className="px-4 py-3 font-mono font-bold text-slate-900">{bal.sku}</td>
                  <td className="px-4 py-3 text-slate-700">{bal.item_name}</td>
                  <td className="px-4 py-3 text-right font-mono">
                    {bal.on_hand_qty} <span className="text-xs text-slate-400">{bal.base_uom}</span>
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-amber-700">
                    {bal.reserved_qty}
                  </td>
                  <td className="px-4 py-3 text-right font-mono font-bold text-slate-900">
                    {bal.available_qty}
                  </td>
                  <td className="px-4 py-3 text-right font-mono">{bal.moving_avg_cost}</td>
                  <td className="px-4 py-3 text-right font-mono font-semibold">
                    {Number(bal.total_value).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      status={bal.is_low_stock ? 'LOW_STOCK' : 'HEALTHY'}
                      label={bal.is_low_stock ? `Low (≤${bal.reorder_level})` : 'Healthy'}
                    />
                  </td>
                </tr>
              ))}
              {balancesQuery.data?.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    No matching stock balances found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
