import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { Supplier, SupplierPage, SupplierPrice, User } from '../types';

type Form = { code: string; company: string; contact_name: string; email: string; region: string; lead_days: string; prices: SupplierPrice[] };
const blank = (): Form => ({ code: '', company: '', contact_name: '', email: '', region: '', lead_days: '', prices: [] });

/** Maintain supplier contacts, lead times, status and SKU prices. */
export default function Suppliers({ user }: { user: User }) {
  const [page, setPage] = useState<SupplierPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [editing, setEditing] = useState<Supplier | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const canEdit = user.role === 'manager' || user.role === 'procurement';
  const requestId = useRef(0);
  const currentOffset = useRef(offset);
  currentOffset.current = offset;

  const load = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true); setError('');
    try {
      const result = await api<SupplierPage>(`/api/v1/suppliers?limit=50&offset=${currentOffset.current}`);
      if (id === requestId.current) setPage(result);
    } catch (err) {
      if (id === requestId.current) setError(err instanceof Error ? err.message : 'Could not load suppliers');
    } finally { if (id === requestId.current) setLoading(false); }
  }, []);
  useEffect(() => {
    void load();
    return () => { requestId.current += 1; };
  }, [load, offset]);

  /** Invalidate in-flight results as soon as the user changes pages. */
  function navigate(nextOffset: number) {
    if (nextOffset === offset) return;
    requestId.current += 1;
    currentOffset.current = nextOffset;
    setLoading(true);
    setOffset(nextOffset);
  }

  function open(item?: Supplier) {
    setError(''); setNotice(''); setEditing(item || null);
    setForm(item ? { code: item.code, company: item.company, contact_name: item.contact_name, email: item.email, region: item.region, lead_days: String(item.lead_days), prices: item.prices.map(price => ({ ...price })) } : blank());
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setSaving(true); setError(''); setNotice('');
    try {
      const saved = await api<Supplier>(editing ? `/api/v1/suppliers/${editing.id}` : '/api/v1/suppliers', { method: editing ? 'PUT' : 'POST', body: JSON.stringify({ ...form, lead_days: Number(form.lead_days) }) });
      setForm(null); setEditing(null); setNotice(`Saved ${saved.company}.`); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save supplier'); }
    finally { setSaving(false); }
  }
  async function status(item: Supplier) {
    if (item.active && !window.confirm(`Deactivate ${item.company}?`)) return;
    setSaving(true); setError(''); setNotice('');
    try {
      const saved = await api<Supplier>(`/api/v1/suppliers/${item.id}/status`, { method: 'PATCH', body: JSON.stringify({ active: !item.active }) });
      setNotice(`${saved.company} is ${saved.active ? 'active' : 'inactive'}.`); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not update status'); }
    finally { setSaving(false); }
  }
  function priceChange(index: number, key: keyof SupplierPrice, value: string) {
    setForm(current => current && ({ ...current, prices: current.prices.map((price, i) => i === index ? { ...price, [key]: value } : price) }));
  }
  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">PROCUREMENT OPERATIONS</span>
          <h1>Suppliers</h1>
          <p>Maintain contacts, lead times and SKU pricing across your network.</p>
        </div>
        {canEdit && (
          <button className="primary" onClick={() => open()}>
            Add supplier
          </button>
        )}
      </div>
      <section className="panel" aria-labelledby="supplier-title">
        <div className="panel-heading">
          <div>
            <h2 id="supplier-title">Supplier registry</h2>
            <p>Approved partners and current purchasing terms</p>
          </div>
          <span className="count">{page ? `${page.total} suppliers` : '—'}</span>
        </div>
        {error && (
          <p className="error message" role="alert">
            {error}
          </p>
        )}
        <p className="notice" aria-live="polite">
          {notice}
        </p>
        {loading ? (
          <p className="message">Loading suppliers…</p>
        ) : page?.items.length === 0 ? (
          <p className="message">No suppliers found.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SUPPLIER / CODE</th>
                  <th>CONTACT</th>
                  <th>REGION</th>
                  <th>LEAD TIME</th>
                  <th>SKU PRICES</th>
                  <th>STATUS</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {page?.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.company}</strong>
                      <small>{item.code}</small>
                    </td>
                    <td>
                      {item.contact_name}
                      <small>{item.email}</small>
                    </td>
                    <td>{item.region}</td>
                    <td>{item.lead_days} days</td>
                    <td>
                      {item.prices.length
                        ? item.prices.map((price) => (
                            <div key={price.sku}>
                              {price.sku}: ${Number(price.unit_price).toFixed(2)}
                            </div>
                          ))
                        : 'No prices'}
                    </td>
                    <td>
                      <span className="badge">{item.active ? 'Active' : 'Inactive'}</span>
                    </td>
                    <td>
                      {canEdit && (
                        <button className="row-action" onClick={() => open(item)}>
                          Edit
                        </button>
                      )}
                      {canEdit && (!item.active || user.role === 'manager') && (
                        <button
                          className="row-action"
                          disabled={saving}
                          onClick={() => void status(item)}
                        >
                          {item.active ? 'Deactivate' : 'Reactivate'}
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
              <button disabled={offset === 0} onClick={() => navigate(Math.max(0, offset - 50))}>
                Previous
              </button>
              <button
                disabled={offset + page.limit >= page.total}
                onClick={() => navigate(offset + page.limit)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
      {form && (
        <section className="adjust-panel" aria-labelledby="supplier-form-title">
          <div>
            <span className="eyebrow">SUPPLIER DETAILS</span>
            <h2 id="supplier-form-title">{editing ? `Edit ${editing.company}` : 'New supplier'}</h2>
            <p>Prices are per unit for an existing inventory SKU.</p>
          </div>
          <form onSubmit={submit}>
            <label htmlFor="supplier-code">Supplier code</label>
            <input
              id="supplier-code"
              required
              maxLength={40}
              pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
            />
            <label htmlFor="supplier-company">Company name</label>
            <input
              id="supplier-company"
              required
              maxLength={200}
              value={form.company}
              onChange={(e) => setForm({ ...form, company: e.target.value })}
            />
            <label htmlFor="supplier-contact">Primary contact</label>
            <input
              id="supplier-contact"
              required
              maxLength={120}
              value={form.contact_name}
              onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
            />
            <label htmlFor="supplier-email">Contact email</label>
            <input
              id="supplier-email"
              type="email"
              required
              maxLength={255}
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
            <label htmlFor="supplier-region">Region</label>
            <input
              id="supplier-region"
              required
              maxLength={120}
              value={form.region}
              onChange={(e) => setForm({ ...form, region: e.target.value })}
            />
            <label htmlFor="supplier-lead">Average lead time (days)</label>
            <input
              id="supplier-lead"
              type="number"
              required
              min="0"
              max="3650"
              step="1"
              value={form.lead_days}
              onChange={(e) => setForm({ ...form, lead_days: e.target.value })}
            />
            {form.prices.map((price, index) => (
              <div key={index}>
                <label htmlFor={`sku-${index}`}>SKU {index + 1}</label>
                <input
                  id={`sku-${index}`}
                  required
                  maxLength={80}
                  pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"
                  value={price.sku}
                  onChange={(e) => priceChange(index, 'sku', e.target.value)}
                />
                <label htmlFor={`price-${index}`}>Unit price {index + 1}</label>
                <input
                  id={`price-${index}`}
                  type="number"
                  required
                  min="0"
                  max="9999999999.99"
                  step="0.01"
                  value={price.unit_price}
                  onChange={(e) => priceChange(index, 'unit_price', e.target.value)}
                />
                <button
                  type="button"
                  className="row-action"
                  onClick={() =>
                    setForm({ ...form, prices: form.prices.filter((_, i) => i !== index) })
                  }
                >
                  Remove price {index + 1}
                </button>
              </div>
            ))}
            <button
              type="button"
              className="row-action"
              disabled={form.prices.length >= 100}
              onClick={() =>
                setForm({ ...form, prices: [...form.prices, { sku: '', unit_price: '' }] })
              }
            >
              Add SKU price
            </button>
            <div className="form-actions">
              <button type="button" onClick={() => setForm(null)}>
                Cancel
              </button>
              <button className="primary" disabled={saving}>
                {saving ? 'Saving…' : 'Save supplier'}
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
