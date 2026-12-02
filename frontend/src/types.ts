/** Shared wire contracts for stock and signed-in staff. */
export interface User { id: number; email: string; name: string; role: string }
export interface StockItem {
  id: number; sku: string; name: string; category: string; warehouse: string; location: string;
  on_hand: number; reserved: number; reorder_threshold: number; unit_cost: string;
  status: 'Healthy' | 'Low Stock' | 'Out of Stock';
}
export interface StockPage { items: StockItem[]; total: number; limit: number; offset: number }
