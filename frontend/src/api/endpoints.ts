import { apiClient } from './client';
import {
  CycleCountSession,
  DashboardSummary,
  GoodsReceipt,
  Item,
  ItemUOMConversion,
  PaginatedResponse,
  StockBalance,
  StockHandoff,
  StockLedgerEntry,
  UserProfile,
  Warehouse,
} from '../types/inventory';

export const authApi = {
  login: async (username: string, password: string) => {
    const res = await apiClient.post<{
      access: string;
      refresh: string;
      user: UserProfile;
    }>('/auth/login/', { username, password });
    return res.data;
  },
  me: async () => {
    const res = await apiClient.get<UserProfile>('/auth/me/');
    return res.data;
  },
  listUsers: async (role?: string) => {
    const res = await apiClient.get<PaginatedResponse<UserProfile>>('/core/users/', {
      params: { role, page_size: 200 },
    });
    return res.data.results;
  },
};

export const inventoryApi = {
  getDashboard: async () => {
    const res = await apiClient.get<DashboardSummary>('/inventory/dashboard/');
    return res.data;
  },

  listWarehouses: async () => {
    const res = await apiClient.get<PaginatedResponse<Warehouse>>('/inventory/warehouses/', {
      params: { page_size: 200 },
    });
    return res.data.results;
  },
  createWarehouse: async (payload: { code: string; name: string; location: string }) => {
    const res = await apiClient.post<Warehouse>('/inventory/warehouses/', payload);
    return res.data;
  },

  listItems: async (search?: string) => {
    const res = await apiClient.get<PaginatedResponse<Item>>('/inventory/items/', {
      params: { search, page_size: 300 },
    });
    return res.data.results;
  },
  createItem: async (payload: {
    sku: string;
    name: string;
    category: string;
    base_uom: string;
    reorder_level: string;
    lead_time_days: number;
    is_high_value: boolean;
  }) => {
    const res = await apiClient.post<Item>('/inventory/items/', payload);
    return res.data;
  },
  updateItem: async (id: number, payload: Partial<Item>) => {
    const res = await apiClient.patch<Item>(`/inventory/items/${id}/`, payload);
    return res.data;
  },
  createUomConversion: async (payload: {
    item: number;
    from_uom: string;
    multiplier_to_base: string;
  }) => {
    const res = await apiClient.post<ItemUOMConversion>('/inventory/uom-conversions/', payload);
    return res.data;
  },
  deleteUomConversion: async (id: number) => {
    await apiClient.delete(`/inventory/uom-conversions/${id}/`);
  },

  listStockBalances: async (params?: {
    warehouse?: string | number;
    search?: string;
    low_stock?: boolean;
  }) => {
    const res = await apiClient.get<PaginatedResponse<StockBalance>>('/inventory/stock-balances/', {
      params: {
        warehouse: params?.warehouse || undefined,
        search: params?.search || undefined,
        low_stock: params?.low_stock ? 'true' : undefined,
        page_size: 300,
      },
    });
    return res.data.results;
  },

  listGrns: async () => {
    const res = await apiClient.get<PaginatedResponse<GoodsReceipt>>('/inventory/grns/', {
      params: { page_size: 50 },
    });
    return res.data.results;
  },
  createGrn: async (payload: {
    warehouse_id: number;
    supplier_name: string;
    delivery_note_ref: string;
    notes?: string;
    items: Array<{
      item_id: number;
      entered_qty: string;
      entered_uom: string;
      unit_cost_excl_vat: string;
      vat_rate?: string;
    }>;
  }) => {
    const res = await apiClient.post<GoodsReceipt>('/inventory/grns/', payload);
    return res.data;
  },

  listHandoffs: async (params?: { status?: string; warehouse?: string | number }) => {
    const res = await apiClient.get<PaginatedResponse<StockHandoff>>('/inventory/handoffs/', {
      params: {
        status: params?.status || undefined,
        warehouse: params?.warehouse || undefined,
        page_size: 100,
      },
    });
    return res.data.results;
  },
  createHandoff: async (payload: {
    warehouse_id: number;
    item_id: number;
    receiver_id: number;
    qty: string;
    uom: string;
    project_code?: string;
    boq_line_code?: string;
  }) => {
    const res = await apiClient.post<StockHandoff>('/inventory/handoffs/', payload);
    return res.data;
  },
  confirmHandoff: async (id: string, verification_token?: string) => {
    const res = await apiClient.post<StockHandoff>(`/inventory/handoffs/${id}/confirm/`, {
      verification_token: verification_token || '',
    });
    return res.data;
  },
  disputeHandoff: async (id: string, payload: { actual_received_qty: string; notes: string }) => {
    const res = await apiClient.post<StockHandoff>(`/inventory/handoffs/${id}/dispute/`, payload);
    return res.data;
  },
  cancelHandoff: async (id: string, reason: string) => {
    const res = await apiClient.post<StockHandoff>(`/inventory/handoffs/${id}/cancel/`, { reason });
    return res.data;
  },
  resolveHandoff: async (
    id: string,
    payload: {
      resolution_action: 'CANCEL' | 'COMMIT_CONFIRMED' | 'COMMIT_ISSUED' | 'COMMIT_CUSTOM';
      notes: string;
      verified_base_qty?: string;
    }
  ) => {
    const res = await apiClient.post<StockHandoff>(`/inventory/handoffs/${id}/resolve/`, payload);
    return res.data;
  },

  listCycleCounts: async (params?: { status?: string }) => {
    const res = await apiClient.get<PaginatedResponse<CycleCountSession>>('/inventory/cycle-counts/', {
      params: { status: params?.status || undefined, page_size: 100 },
    });
    return res.data.results;
  },
  createCycleCount: async (payload: {
    warehouse_id: number;
    auditor_id: number;
    max_items?: number;
    tolerance_pct?: string;
  }) => {
    const res = await apiClient.post<CycleCountSession>('/inventory/cycle-counts/', payload);
    return res.data;
  },
  submitCycleCount: async (
    id: string,
    counts: Array<{ line_id: string; item_id: number; counted_base_qty: string; auditor_notes?: string }>
  ) => {
    const res = await apiClient.post<CycleCountSession>(`/inventory/cycle-counts/${id}/submit/`, {
      counts,
    });
    return res.data;
  },
  approveCycleCountAdjustments: async (id: string, notes: string) => {
    const res = await apiClient.post<CycleCountSession>(
      `/inventory/cycle-counts/${id}/approve-adjustments/`,
      { notes }
    );
    return res.data;
  },

  listLedger: async (params?: {
    warehouse?: string;
    movement_type?: string;
    project_code?: string;
    search?: string;
    date_from?: string;
    date_to?: string;
    page?: number;
  }) => {
    const res = await apiClient.get<PaginatedResponse<StockLedgerEntry>>('/inventory/ledger/', {
      params: {
        warehouse: params?.warehouse || undefined,
        movement_type: params?.movement_type || undefined,
        project_code: params?.project_code || undefined,
        search: params?.search || undefined,
        date_from: params?.date_from || undefined,
        date_to: params?.date_to || undefined,
        page: params?.page || 1,
        page_size: 50,
      },
    });
    return res.data;
  },
  reverseLedgerEntry: async (id: string, payload: { reason_code: string; notes: string }) => {
    const res = await apiClient.post<StockLedgerEntry>(`/inventory/ledger/${id}/reverse/`, payload);
    return res.data;
  },
};
