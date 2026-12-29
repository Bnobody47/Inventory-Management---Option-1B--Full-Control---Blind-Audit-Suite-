import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Boxes, Plus, Trash2, Warehouse as WarehouseIcon } from 'lucide-react';
import { extractApiError } from '../api/client';
import { inventoryApi } from '../api/endpoints';
import { useAuth } from '../context/AuthContext';

const CATEGORIES = [
  'CEMENT',
  'STEEL',
  'AGGREGATE',
  'FINISHING',
  'ELECTRICAL',
  'PLUMBING',
  'TIMBER',
  'HARDWARE',
  'OTHER',
];

export const ItemsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const qc = useQueryClient();
  const canEdit = hasRole('ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER');

  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // New Item form
  const [sku, setSku] = useState('');
  const [name, setName] = useState('');
  const [category, setCategory] = useState('CEMENT');
  const [baseUom, setBaseUom] = useState('bag');
  const [reorderLevel, setReorderLevel] = useState('50');
  const [leadDays, setLeadDays] = useState('7');
  const [isHighValue, setIsHighValue] = useState(false);

  // New Conversion form
  const [convItemId, setConvItemId] = useState('');
  const [fromUom, setFromUom] = useState('');
  const [multiplier, setMultiplier] = useState('');

  // New Warehouse form
  const [whCode, setWhCode] = useState('');
  const [whName, setWhName] = useState('');
  const [whLocation, setWhLocation] = useState('');

  const itemsQuery = useQuery({ queryKey: ['items'], queryFn: () => inventoryApi.listItems() });
  const warehousesQuery = useQuery({
    queryKey: ['warehouses'],
    queryFn: inventoryApi.listWarehouses,
  });

  const createItemMutation = useMutation({
    mutationFn: inventoryApi.createItem,
    onSuccess: (created) => {
      setError(null);
      setBanner(`Created locked SKU ${created.sku}.`);
      setSku('');
      setName('');
      qc.invalidateQueries({ queryKey: ['items'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const createConversionMutation = useMutation({
    mutationFn: inventoryApi.createUomConversion,
    onSuccess: (created) => {
      setError(null);
      setBanner(
        `Added UOM conversion: 1 ${created.from_uom} = ${created.multiplier_to_base} ${created.item_base_uom} (${created.item_sku}).`
      );
      setFromUom('');
      setMultiplier('');
      qc.invalidateQueries({ queryKey: ['items'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const deleteConversionMutation = useMutation({
    mutationFn: inventoryApi.deleteUomConversion,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['items'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  const createWarehouseMutation = useMutation({
    mutationFn: inventoryApi.createWarehouse,
    onSuccess: (created) => {
      setError(null);
      setBanner(`Created warehouse ${created.code}.`);
      setWhCode('');
      setWhName('');
      setWhLocation('');
      qc.invalidateQueries({ queryKey: ['warehouses'] });
    },
    onError: (err) => setError(extractApiError(err)),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Locked SKU Master &amp; UOM Rules</h1>
        <p className="text-sm text-slate-500">
          Standardized construction SKUs, deterministic UOM conversion multipliers, and warehouse locations.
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

      {canEdit && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Create SKU */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createItemMutation.mutate({
                sku,
                name,
                category,
                base_uom: baseUom,
                reorder_level: reorderLevel,
                lead_time_days: Number(leadDays),
                is_high_value: isHighValue,
              });
            }}
            className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3"
          >
            <div className="flex items-center gap-2 font-bold text-sm text-slate-900">
              <Boxes className="w-4 h-4 text-amber-600" />
              Register New Locked SKU
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                placeholder="SKU (e.g. CEM-PPC-50)"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono uppercase"
              />
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Material Description"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <input
                type="text"
                required
                value={baseUom}
                onChange={(e) => setBaseUom(e.target.value)}
                placeholder="Base UOM (e.g. bag, kg, bar)"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm lowercase"
              />
              <input
                type="number"
                min="0"
                step="0.01"
                required
                value={reorderLevel}
                onChange={(e) => setReorderLevel(e.target.value)}
                placeholder="Reorder Level"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
              />
              <input
                type="number"
                min="1"
                required
                value={leadDays}
                onChange={(e) => setLeadDays(e.target.value)}
                placeholder="Lead Time Days"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={isHighValue}
                onChange={(e) => setIsHighValue(e.target.checked)}
              />
              High-Value SKU (prioritized in weekly blind cycle counts)
            </label>
            <div>
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 text-white font-semibold px-4 py-2 text-sm"
              >
                <Plus className="w-4 h-4" />
                Create SKU
              </button>
            </div>
          </form>

          {/* Add UOM Conversion & Warehouse */}
          <div className="space-y-4">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createConversionMutation.mutate({
                  item: Number(convItemId),
                  from_uom: fromUom,
                  multiplier_to_base: multiplier,
                });
              }}
              className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3"
            >
              <div className="font-bold text-sm text-slate-900">Add UOM Conversion Rule</div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <select
                  required
                  value={convItemId}
                  onChange={(e) => setConvItemId(e.target.value)}
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select SKU...</option>
                  {itemsQuery.data?.map((i) => (
                    <option key={i.id} value={i.id}>
                      {i.sku} ({i.base_uom})
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  required
                  value={fromUom}
                  onChange={(e) => setFromUom(e.target.value)}
                  placeholder="From UOM (e.g. quintal)"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm lowercase"
                />
                <input
                  type="number"
                  step="0.000001"
                  min="0.000001"
                  required
                  value={multiplier}
                  onChange={(e) => setMultiplier(e.target.value)}
                  placeholder="Multiplier to base"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>
              <button
                type="submit"
                className="rounded-xl bg-amber-500 hover:bg-amber-600 text-slate-950 font-bold px-4 py-2 text-sm"
              >
                Add UOM Conversion
              </button>
            </form>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                createWarehouseMutation.mutate({
                  code: whCode,
                  name: whName,
                  location: whLocation,
                });
              }}
              className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3"
            >
              <div className="flex items-center gap-2 font-bold text-sm text-slate-900">
                <WarehouseIcon className="w-4 h-4 text-sky-600" />
                Add Warehouse
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <input
                  type="text"
                  required
                  value={whCode}
                  onChange={(e) => setWhCode(e.target.value)}
                  placeholder="Code (e.g. WH-SITE-C)"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono uppercase"
                />
                <input
                  type="text"
                  required
                  value={whName}
                  onChange={(e) => setWhName(e.target.value)}
                  placeholder="Warehouse Name"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
                <input
                  type="text"
                  value={whLocation}
                  onChange={(e) => setWhLocation(e.target.value)}
                  placeholder="Location"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                className="rounded-xl border border-slate-300 hover:bg-slate-50 font-semibold px-4 py-2 text-sm"
              >
                Create Warehouse
              </button>
            </form>
          </div>
        </div>
      )}

      {/* SKU List Table */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
          Registered SKUs ({itemsQuery.data?.length ?? 0})
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Description</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Base UOM</th>
                <th className="px-4 py-3">UOM Conversions</th>
                <th className="px-4 py-3 text-right">Reorder Level</th>
                <th className="px-4 py-3">Priority</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {itemsQuery.data?.map((item) => (
                <tr key={item.id}>
                  <td className="px-4 py-3 font-mono font-bold text-slate-900">{item.sku}</td>
                  <td className="px-4 py-3">{item.name}</td>
                  <td className="px-4 py-3 text-xs font-mono text-slate-600">{item.category}</td>
                  <td className="px-4 py-3 font-mono font-semibold">{item.base_uom}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1.5">
                      {item.uom_conversions.map((c) => (
                        <span
                          key={c.id}
                          className="inline-flex items-center gap-1 rounded-lg bg-slate-100 border border-slate-200 px-2 py-0.5 text-xs font-mono"
                        >
                          1 {c.from_uom} = {Number(c.multiplier_to_base)} {item.base_uom}
                          {canEdit && (
                            <button
                              type="button"
                              onClick={() => deleteConversionMutation.mutate(c.id)}
                              className="text-red-500 hover:text-red-700"
                              title="Remove conversion"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          )}
                        </span>
                      ))}
                      {item.uom_conversions.length === 0 && (
                        <span className="text-xs text-slate-400">Base only</span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right font-mono">{item.reorder_level}</td>
                  <td className="px-4 py-3">
                    {item.is_high_value ? (
                      <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-300">
                        High Value
                      </span>
                    ) : (
                      <span className="text-xs text-slate-400">Standard</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Warehouses List */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 font-bold text-sm text-slate-900">
          Warehouses ({warehousesQuery.data?.length ?? 0})
        </div>
        <div className="divide-y divide-slate-100">
          {warehousesQuery.data?.map((w) => (
            <div key={w.id} className="p-4 flex items-center justify-between">
              <div>
                <span className="font-mono font-bold text-sm text-slate-900">{w.code}</span> —{' '}
                <span className="text-sm font-medium">{w.name}</span>
                <div className="text-xs text-slate-500">{w.location}</div>
              </div>
              <span className="text-xs font-semibold text-emerald-700">
                {w.is_active ? 'Active' : 'Inactive'}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
