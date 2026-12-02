import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import type { StockItem, StockPage, User } from '../types';

/** Search warehouse stock and record reasoned physical corrections. */
export default function Inventory({ user }: { user: User }) {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState<StockPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [warehouses, setWarehouses] = useState<{ name: string; active: boolean }[]>([]);
  const [warehousesLoading, setWarehousesLoading] = useState(true);
  const [warehousesError, setWarehousesError] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [selected, setSelected] = useState<StockItem | null>(null);
  const [delta, setDelta] = useState('');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const requestId = useRef(0);
  const query = params.toString();
  const load = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true); setError('');
    try {
      const result = await api<StockPage>(`/api/v1/inventory?${query}`);
      if (id === requestId.current) setPage(result);
    } catch (err) {
      if (id === requestId.current) setError(err instanceof Error ? err.message : 'Could not load inventory');
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [query]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    let current = true;
    api<{ name: string; active: boolean }[]>('/api/v1/warehouses')
      .then(result => { if (current) setWarehouses(result); })
      .catch(err => { if (current) setWarehousesError(err instanceof Error ? err.message : 'Could not load warehouses'); })
      .finally(() => { if (current) setWarehousesLoading(false); });
    return () => { current = false; };
  }, []);
  function filter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    if (key !== 'offset') next.delete('offset');
    setParams(next);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setSaving(true); setError(''); setNotice('');
    try {
      await api<StockItem>(`/api/v1/inventory/${selected.id}/adjustments`, { method: 'POST', body: JSON.stringify({ delta: Number(delta), reason }) });
      setNotice(`Adjustment saved for ${selected.sku}.`); setSelected(null); setDelta(''); setReason(''); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save adjustment'); }
    finally { setSaving(false); }
  }
  const canAdjust = user.role === 'coordinator' || user.role === 'manager';
  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">WAREHOUSE OPERATIONS</span>
          <h1>Inventory</h1>
          <p>Monitor stock positions and keep counts accurate across your network.</p>
        </div>
        <span className="live-label">
          <i /> LIVE STOCK VIEW
        </span>
      </div>
      <section className="panel" aria-labelledby="stock-title">
        <div className="panel-heading">
          <div>
            <h2 id="stock-title">Stock positions</h2>
            <p>Warehouse-level availability and reorder status</p>
          </div>
          <span className="count">{page ? `${page.total} items` : '—'}</span>
        </div>
        <div className="filters">
          <label className="search-field">
            Search SKU or item
            <input
              value={params.get('search') || ''}
              onChange={(e) => filter('search', e.target.value)}
              placeholder="Search inventory…"
            />
          </label>
          <label htmlFor="inventory-warehouse">
            Warehouse
            <select
              id="inventory-warehouse"
              aria-label="Warehouse"
              value={params.get('warehouse') || ''}
              onChange={(e) => filter('warehouse', e.target.value)}
              disabled={warehousesLoading || Boolean(warehousesError)}
              aria-describedby={warehousesError ? 'warehouse-error' : undefined}
            >
              <option value="">All warehouses</option>
              {warehouses.map(warehouse => (
                <option key={warehouse.name} value={warehouse.name}>
                  {warehouse.name}{warehouse.active ? '' : ' (inactive)'}
                </option>
              ))}
            </select>
          </label>
          <label>
            Category
            <select
              value={params.get('category') || ''}
              onChange={(e) => filter('category', e.target.value)}
            >
              <option value="">All categories</option>
              <option>Raw Materials</option>
              <option>Packaging</option>
              <option>Finished Goods</option>
              <option>Spare Parts</option>
            </select>
          </label>
          <label htmlFor="inventory-status">
            Status
            <select
              id="inventory-status"
              aria-label="Status"
              value={params.get('status') || ''}
              onChange={(e) => filter('status', e.target.value)}
            >
              <option value="">All statuses</option>
              <option>Healthy</option>
              <option>Low Stock</option>
              <option>Out of Stock</option>
            </select>
          </label>
        </div>
        {warehousesLoading && <p className="message" role="status">Loading warehouses…</p>}
        {warehousesError && <p className="error message" role="alert" id="warehouse-error">{warehousesError}</p>}
        {error && (
          <p className="error message" role="alert">
            {error}
          </p>
        )}
        <p className="notice" aria-live="polite">
          {notice}
        </p>
        {loading ? (
          <p className="message">Loading inventory…</p>
        ) : page && page.items.length === 0 ? (
          <p className="message">No stock positions match these filters.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ITEM / SKU</th>
                  <th>CATEGORY</th>
                  <th>WAREHOUSE / LOCATION</th>
                  <th className="number">ON HAND</th>
                  <th className="number">RESERVED</th>
                  <th className="number">REORDER AT</th>
                  <th className="number">UNIT COST</th>
                  <th>STATUS</th>
                  <th>
                    <span className="sr-only">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {page?.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.name}</strong>
                      <small>{item.sku}</small>
                    </td>
                    <td>{item.category}</td>
                    <td>
                      {item.warehouse}
                      <small>{item.location}</small>
                    </td>
                    <td className="number">
                      <strong>{item.on_hand}</strong>
                    </td>
                    <td className="number">{item.reserved}</td>
                    <td className="number">{item.reorder_threshold}</td>
                    <td className="number">${Number(item.unit_cost).toFixed(2)}</td>
                    <td>
                      <span className={`badge ${item.status.toLowerCase().replaceAll(' ', '-')}`}>
                        {item.status}
                      </span>
                    </td>
                    <td>
                      {canAdjust && (
                        <button
                          className="row-action"
                          onClick={() => {
                            setSelected(item);
                            setDelta('');
                            setReason('');
                            setError('');
                          }}
                        >
                          Adjust
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {page && (
          <div className="pagination">
            <span>
              Showing {page.total ? page.offset + 1 : 0}–
              {Math.min(page.offset + page.items.length, page.total)} of {page.total}
            </span>
            <div>
              <button
                disabled={page.offset === 0}
                onClick={() => filter('offset', String(Math.max(0, page.offset - page.limit)))}
              >
                Previous
              </button>
              <button
                disabled={page.offset + page.limit >= page.total}
                onClick={() => filter('offset', String(page.offset + page.limit))}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
      {selected && (
        <section className="adjust-panel" aria-labelledby="adjust-title">
          <div>
            <span className="eyebrow">STOCK CORRECTION</span>
            <h2 id="adjust-title">Adjust {selected.sku}</h2>
            <p>
              {selected.name} · {selected.warehouse} · Current on hand: {selected.on_hand}
            </p>
          </div>
          <form onSubmit={submit}>
            <label htmlFor="delta">Quantity change (+ / −)</label>
            <input
              id="delta"
              type="number"
              step="1"
              required
              value={delta}
              onChange={(e) => setDelta(e.target.value)}
            />
            <label htmlFor="reason">Adjustment reason</label>
            <textarea
              id="reason"
              required
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <div className="form-actions">
              <button type="button" onClick={() => setSelected(null)}>
                Cancel
              </button>
              <button className="primary" disabled={saving}>
                {saving ? 'Saving…' : 'Save adjustment'}
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
