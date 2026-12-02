import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { Order, OrderPage, Supplier, SupplierPage, User } from '../types';

type DraftLine = { sku: string; quantity: string; unit_price: string };
const emptyLine = (): DraftLine => ({ sku: '', quantity: '', unit_price: '' });

/** Load the supplier registry in bounded pages, rejecting incomplete results. */
async function loadSuppliers(): Promise<Supplier[]> {
  const items: Supplier[] = [];
  const limit = 100;
  const maxPages = 100;
  for (let page = 0; page < maxPages; page += 1) {
    const offset = page * limit;
    const result = await api<SupplierPage>(`/api/v1/suppliers?limit=${limit}&offset=${offset}`);
    if (result.offset !== offset || (result.items.length === 0 && offset < result.total)) {
      throw new Error('Could not load the complete supplier list.');
    }
    items.push(...result.items);
    if (offset + result.items.length >= result.total) return items;
    if (result.items.length !== limit) throw new Error('Could not load the complete supplier list.');
  }
  throw new Error('Supplier list exceeds the supported limit of 10,000 records.');
}

/** Create orders and manage their controlled receiving lifecycle. */
export default function Orders({ user }: { user: User }) {
  const [page, setPage] = useState<OrderPage | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[] | null>(null);
  const [warehouses, setWarehouses] = useState<string[]>([]);
  const [offset, setOffset] = useState(0);
  const currentOffset = useRef(offset);
  const loadGeneration = useRef(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [creating, setCreating] = useState(false);
  const [number, setNumber] = useState('');
  const [supplier, setSupplier] = useState('');
  const [warehouse, setWarehouse] = useState('');
  const [date, setDate] = useState('');
  const [lines, setLines] = useState<DraftLine[]>([emptyLine()]);
  const [receiving, setReceiving] = useState<Order | null>(null);
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const canCreate = user.role === 'procurement' || user.role === 'manager';
  const canReceive = user.role === 'coordinator' || user.role === 'manager';
  const load = useCallback(async () => {
    const generation = ++loadGeneration.current;
    setLoading(true);
    setSuppliers(null);
    setError('');
    try {
      const [orders, partners, destinations] = await Promise.all([
        api<OrderPage>(`/api/v1/orders?limit=50&offset=${currentOffset.current}`),
        loadSuppliers(),
        api<string[]>('/api/v1/orders/warehouses'),
      ]);
      if (generation === loadGeneration.current) {
        setPage(orders); setSuppliers(partners); setWarehouses(destinations);
      }
    } catch (err) {
      if (generation === loadGeneration.current) setError(err instanceof Error ? err.message : 'Could not load orders');
    } finally {
      if (generation === loadGeneration.current) setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
    return () => { loadGeneration.current += 1; };
  }, [load, offset]);
  function selectOffset(nextOffset: number) {
    currentOffset.current = nextOffset;
    loadGeneration.current += 1;
    setOffset(nextOffset);
  }
  async function perform(path: string, body?: unknown) {
    setSaving(true); setError(''); setNotice('');
    try {
      const order = await api<Order>(path, { method: 'POST', ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
      setNotice(`${order.po_number}: ${order.status}.`); setCreating(false); setReceiving(null); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save order'); }
    finally { setSaving(false); }
  }
  function create(event: FormEvent) {
    event.preventDefault();
    void perform('/api/v1/orders', {
      po_number: number,
      supplier_id: Number(supplier),
      warehouse,
      expected_date: date,
      lines: lines.map(line => ({ ...line, quantity: Number(line.quantity) })),
    });
  }
  function receive(event: FormEvent) {
    event.preventDefault();
    if (!receiving) return;
    const selected = receiving.lines
      .filter(line => quantities[line.id] !== undefined && quantities[line.id] !== '')
      .map(line => ({ line_id: line.id, quantity: Number(quantities[line.id]) }));
    if (!selected.length) { setError('Enter at least one receipt quantity.'); return; }
    void perform(`/api/v1/orders/${receiving.id}/receipts`, { lines: selected });
  }
  function updateLine(index: number, field: keyof DraftLine, value: string) {
    setLines(current => current.map((line, i) => i === index ? { ...line, [field]: value } : line));
  }
  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">PROCUREMENT OPERATIONS</span>
          <h1>Purchase orders</h1>
          <p>Review purchasing decisions and receive deliveries.</p>
        </div>
        {canCreate && (
          <button
            className="primary"
            onClick={() => {
              setCreating(true);
              if (suppliers) setError('');
            }}
          >
            New order
          </button>
        )}
      </div>
      <section className="panel" aria-labelledby="orders-title">
        <div className="panel-heading">
          <div>
            <h2 id="orders-title">Order register</h2>
            <p>Purchasing terms and delivered quantities</p>
          </div>
          <span className="count">{page?.total ?? '—'} orders</span>
        </div>
        {error && (
          <p className="error message" role="alert" id="order-error">
            {error}
          </p>
        )}
        <p className="notice" aria-live="polite">
          {notice}
        </p>
        {loading ? (
          <p className="message">Loading orders…</p>
        ) : page?.items.length === 0 ? (
          <p className="message">No orders found.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ORDER</th>
                  <th>SUPPLIER</th>
                  <th>DESTINATION / EXPECTED</th>
                  <th>LINES / RECEIVED</th>
                  <th>TOTAL</th>
                  <th>STATUS</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {page?.items.map((order) => (
                  <tr key={order.id}>
                    <td>
                      <strong>{order.po_number}</strong>
                    </td>
                    <td>{order.supplier}</td>
                    <td>
                      {order.warehouse}
                      <small>{order.expected_date}</small>
                    </td>
                    <td>
                      {order.lines.map((line) => (
                        <div key={line.id}>
                          {line.sku}: {line.received} / {line.quantity} @ $
                          {Number(line.unit_price).toFixed(2)}
                        </div>
                      ))}
                    </td>
                    <td>${Number(order.total).toFixed(2)}</td>
                    <td>
                      <span className="badge">{order.status}</span>
                    </td>
                    <td>
                      {canCreate && order.status === 'Draft' && (
                        <button
                          className="row-action"
                          disabled={saving}
                          onClick={() => void perform(`/api/v1/orders/${order.id}/actions/submit`)}
                        >
                          Submit
                        </button>
                      )}
                      {user.role === 'manager' && order.status === 'Pending Approval' && (
                        <>
                          <button
                            className="row-action"
                            disabled={saving}
                            onClick={() =>
                              void perform(`/api/v1/orders/${order.id}/actions/approve`)
                            }
                          >
                            Approve
                          </button>
                          <button
                            className="row-action"
                            disabled={saving}
                            onClick={() =>
                              void perform(`/api/v1/orders/${order.id}/actions/reject`)
                            }
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {user.role === 'manager' &&
                        ['Draft', 'Pending Approval', 'Approved', 'Partially Received'].includes(
                          order.status,
                        ) && (
                          <button
                            className="row-action"
                            disabled={saving}
                            onClick={() => {
                              if (window.confirm(`Cancel ${order.po_number}?`))
                                void perform(`/api/v1/orders/${order.id}/actions/cancel`);
                            }}
                          >
                            Cancel order
                          </button>
                        )}
                      {canReceive && ['Approved', 'Partially Received'].includes(order.status) && (
                        <button
                          className="row-action"
                          onClick={() => {
                            setReceiving(order);
                            setQuantities({});
                            setError('');
                          }}
                        >
                          Receive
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
              <button disabled={offset === 0} onClick={() => selectOffset(Math.max(0, offset - 50))}>
                Previous
              </button>
              <button
                disabled={offset + page.limit >= page.total}
                onClick={() => selectOffset(offset + page.limit)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
      {creating && (
        <section className="adjust-panel" aria-labelledby="new-order-title">
          <div>
            <span className="eyebrow">PURCHASING TERMS</span>
            <h2 id="new-order-title">New purchase order</h2>
            <p>Each SKU must already have a stock position at the destination.</p>
          </div>
          <form onSubmit={create} aria-describedby={error ? 'order-error' : undefined}>
            <label htmlFor="po-number">PO number</label>
            <input
              id="po-number"
              required
              maxLength={80}
              pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"
              value={number}
              onChange={(e) => setNumber(e.target.value)}
            />
            <label htmlFor="po-supplier">Supplier</label>
            <select
              id="po-supplier"
              required
              disabled={!suppliers}
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
            >
              <option value="">Select supplier</option>
              {suppliers
                ?.filter((item) => item.active)
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.company}
                  </option>
                ))}
            </select>
            <label htmlFor="po-warehouse">Destination warehouse</label>
            <select
              id="po-warehouse"
              required
              value={warehouse}
              onChange={(e) => setWarehouse(e.target.value)}
            >
              <option value="">Select warehouse</option>
              {warehouses.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
            <label htmlFor="po-date">Expected delivery date</label>
            <input
              id="po-date"
              type="date"
              required
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
            {lines.map((line, i) => (
              <div key={i}>
                <label htmlFor={`order-sku-${i}`}>SKU {i + 1}</label>
                <input
                  id={`order-sku-${i}`}
                  required
                  maxLength={80}
                  value={line.sku}
                  onChange={(e) => updateLine(i, 'sku', e.target.value)}
                />
                <label htmlFor={`order-quantity-${i}`}>Ordered quantity {i + 1}</label>
                <input
                  id={`order-quantity-${i}`}
                  type="number"
                  required
                  min="1"
                  max="2147483647"
                  step="1"
                  value={line.quantity}
                  onChange={(e) => updateLine(i, 'quantity', e.target.value)}
                />
                <label htmlFor={`order-price-${i}`}>Unit price {i + 1}</label>
                <input
                  id={`order-price-${i}`}
                  type="number"
                  required
                  min="0"
                  max="9999999999.99"
                  step="0.01"
                  value={line.unit_price}
                  onChange={(e) => updateLine(i, 'unit_price', e.target.value)}
                />
                {lines.length > 1 && (
                  <button
                    type="button"
                    className="row-action"
                    onClick={() => setLines(lines.filter((_, index) => index !== i))}
                  >
                    Remove line {i + 1}
                  </button>
                )}
              </div>
            ))}
            <button
              type="button"
              className="row-action"
              disabled={lines.length >= 100}
              onClick={() => setLines([...lines, emptyLine()])}
            >
              Add line
            </button>
            <div className="form-actions">
              <button type="button" onClick={() => setCreating(false)}>
                Close
              </button>
              <button className="primary" disabled={saving || !suppliers}>
                Create draft
              </button>
            </div>
          </form>
        </section>
      )}
      {receiving && (
        <section className="adjust-panel" aria-labelledby="receive-title">
          <div>
            <span className="eyebrow">INBOUND DELIVERY</span>
            <h2 id="receive-title">Receive {receiving.po_number}</h2>
            <p>Enter positive quantities for delivered lines; leave others blank.</p>
          </div>
          <form onSubmit={receive} aria-describedby={error ? 'order-error' : undefined}>
            {receiving.lines
              .filter((line) => line.received < line.quantity)
              .map((line) => (
                <div key={line.id}>
                  <label htmlFor={`receive-${line.id}`}>
                    {line.sku} — remaining {line.quantity - line.received}
                  </label>
                  <input
                    id={`receive-${line.id}`}
                    type="number"
                    min="1"
                    max={line.quantity - line.received}
                    step="1"
                    value={quantities[line.id] || ''}
                    onChange={(e) => setQuantities({ ...quantities, [line.id]: e.target.value })}
                  />
                </div>
              ))}
            <div className="form-actions">
              <button type="button" onClick={() => setReceiving(null)}>
                Close
              </button>
              <button className="primary" disabled={saving}>
                Record receipt
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
