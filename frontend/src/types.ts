/** Shared wire contracts for stock and signed-in staff. */
export interface User { id: number; email: string; name: string; role: string }
export interface StockItem {
  id: number; sku: string; name: string; category: string; warehouse: string; location: string;
  on_hand: number; reserved: number; reorder_threshold: number; unit_cost: string;
  status: 'Healthy' | 'Low Stock' | 'Out of Stock';
}
export interface StockPage { items: StockItem[]; total: number; limit: number; offset: number }
export interface SupplierPrice { sku: string; unit_price: string }
export interface Supplier {
  id: number; code: string; company: string; contact_name: string; email: string;
  region: string; lead_days: number; active: boolean; prices: SupplierPrice[];
}
export interface SupplierPage { items: Supplier[]; total: number; limit: number; offset: number }
export interface OrderLine { id: number; sku: string; quantity: number; received: number; unit_price: string }
export interface Order { id: number; po_number: string; supplier_id: number; supplier: string; warehouse: string; expected_date: string; status: string; lines: OrderLine[]; total: string }
export interface OrderPage { items: Order[]; total: number; limit: number; offset: number }
export interface Shipment { id: number; tracking_reference: string; carrier: string; order_id: number | null; origin: string; warehouse: string; promised_date: string; eta: string; status: string; exception_reason: string | null; escalated: boolean }
export interface ShipmentPage { items: Shipment[]; total: number; limit: number; offset: number }
export interface AuditEntry { entity_type: string; actor_name: string; entity_reference: string; action: string; previous_value: string; new_value: string; reason: string | null; created_at: string }
export interface AuditPage { items: AuditEntry[]; total: number; limit: number; offset: number }
