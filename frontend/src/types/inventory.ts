export type UserRole =
  | 'ADMIN'
  | 'DIRECTOR'
  | 'INVENTORY_MANAGER'
  | 'STOREKEEPER'
  | 'SITE_ENGINEER'
  | 'AUDITOR';

export interface UserProfile {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
  role: UserRole;
  phone_number: string;
  telegram_chat_id: string | null;
  is_active: boolean;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Warehouse {
  id: number;
  code: string;
  name: string;
  location: string;
  is_active: boolean;
  created_at: string;
}

export interface ItemUOMConversion {
  id: number;
  item: number;
  item_sku: string;
  item_base_uom: string;
  from_uom: string;
  multiplier_to_base: string;
}

export interface Item {
  id: number;
  sku: string;
  name: string;
  category: string;
  base_uom: string;
  reorder_level: string;
  lead_time_days: number;
  is_high_value: boolean;
  is_active: boolean;
  uom_conversions: ItemUOMConversion[];
  created_at: string;
}

export interface StockBalance {
  id: number;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  item: number;
  sku: string;
  item_name: string;
  category: string;
  base_uom: string;
  reorder_level: string;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  moving_avg_cost: string;
  total_value: string;
  is_low_stock: boolean;
  updated_at: string;
}

export interface GoodsReceiptItem {
  id: number;
  item: number;
  sku: string;
  item_name: string;
  base_uom: string;
  entered_qty: string;
  entered_uom: string;
  base_qty: string;
  unit_cost_excl_vat: string;
  vat_rate: string;
}

export interface GoodsReceipt {
  id: string;
  grn_number: string;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  supplier_name: string;
  delivery_note_ref: string;
  received_by: number;
  received_by_username: string;
  received_at: string;
  notes: string;
  items: GoodsReceiptItem[];
}

export type HandoffStatus = 'PENDING_HANDOFF' | 'CONFIRMED' | 'DISPUTED' | 'CANCELLED';

export interface StockHandoff {
  id: string;
  gin_number: string;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  item: number;
  sku: string;
  item_name: string;
  base_uom: string;
  entered_qty: string;
  entered_uom: string;
  issued_base_qty: string;
  confirmed_base_qty: string | null;
  project_code: string | null;
  boq_line_code: string | null;
  storekeeper: number;
  storekeeper_username: string;
  receiver: number;
  receiver_username: string;
  receiver_full_name: string;
  status: HandoffStatus;
  dispute_notes: string;
  resolution_notes: string;
  resolved_by: number | null;
  created_at: string;
  resolved_at: string | null;
  qr_payload: string | null;
}

export type CycleCountStatus = 'OPEN' | 'SUBMITTED' | 'REVIEWED';

export interface CycleCountLine {
  id: string;
  item: number;
  sku: string;
  item_name: string;
  base_uom: string;
  counted_base_qty: string | null;
  adjustment_applied: boolean;
  auditor_notes: string;
  // Manager-only fields present strictly after submission & not exposed to Auditor while active
  expected_base_qty?: string | null;
  variance_qty?: string | null;
  variance_pct?: string | null;
  exceeds_tolerance?: boolean;
  unit_cost?: string | null;
}

export interface CycleCountSession {
  id: string;
  session_code: string;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  assigned_auditor: number;
  assigned_auditor_username: string;
  status: CycleCountStatus;
  tolerance_pct: string;
  created_at: string;
  submitted_at: string | null;
  reviewed_by: number | null;
  reviewed_by_username?: string | null;
  reviewed_at: string | null;
  review_notes: string;
  lines: CycleCountLine[];
}

export interface StockLedgerEntry {
  id: string;
  document_number: string;
  warehouse: number;
  warehouse_code: string;
  warehouse_name: string;
  item: number;
  sku: string;
  item_name: string;
  base_uom: string;
  movement_type: 'IN' | 'OUT' | 'RETURN' | 'ADJUSTMENT_IN' | 'ADJUSTMENT_OUT';
  entered_qty: string;
  entered_uom: string;
  base_qty: string;
  unit_cost: string;
  total_cost: string;
  balance_after: string;
  project_code: string | null;
  boq_line_code: string | null;
  reference_type: 'GRN' | 'HANDOFF' | 'CYCLE_COUNT' | 'REVERSAL';
  reference_id: string;
  reason_code: string;
  notes: string;
  created_by: number;
  created_by_username: string;
  confirmed_by: number | null;
  confirmed_by_username: string | null;
  created_at: string;
}

export interface DashboardSummary {
  total_stock_value: string;
  low_stock_count: number;
  pending_handoffs_count: number;
  stale_handoffs_count: number;
  disputed_handoffs_count: number;
  pending_blind_audit_variances_count: number;
  submitted_cycle_counts_count: number;
  open_cycle_counts_count: number;
  active_items_count: number;
  warehouses_summary: Array<{
    warehouse_id: number;
    warehouse_code: string;
    warehouse_name: string;
    stock_value: string;
    sku_count: number;
    low_stock_count: number;
  }>;
  recent_movements: StockLedgerEntry[];
}
