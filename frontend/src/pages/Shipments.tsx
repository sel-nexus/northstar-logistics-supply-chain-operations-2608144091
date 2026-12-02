import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import type { Shipment, ShipmentPage, User } from '../types';

const states = ['Scheduled', 'In Transit', 'Customs Hold', 'Delayed', 'Delivered'];

/** Manage the shipment queue and reasoned exceptions. */
export default function Shipments({ user }: { user: User }) {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState<ShipmentPage | null>(null);
  const [warehouses, setWarehouses] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<Shipment | null>(null);
  const [reference, setReference] = useState('');
  const [carrier, setCarrier] = useState('');
  const [orderId, setOrderId] = useState('');
  const [origin, setOrigin] = useState('');
  const [warehouse, setWarehouse] = useState('');
  const [promised, setPromised] = useState('');
  const [eta, setEta] = useState('');
  const [status, setStatus] = useState('Scheduled');
  const [reason, setReason] = useState('');
  const [operation, setOperation] = useState('update');
  const request = useRef(0);
  const query = params.toString();
  const canWrite = user.role === 'manager' || user.role === 'coordinator';
  const load = useCallback(async () => {
    const id = ++request.current;
    setLoading(true);
    try {
      const [result, destinations] = await Promise.all([api<ShipmentPage>(`/api/v1/shipments?${query}`), api<string[]>('/api/v1/orders/warehouses')]);
      if (id === request.current) { setPage(result); setWarehouses(destinations); }
    } catch (err) { if (id === request.current) setError(err instanceof Error ? err.message : 'Could not load shipments'); }
    finally { if (id === request.current) setLoading(false); }
  }, [query]);
  useEffect(() => { void load(); return () => { request.current++; }; }, [load]);
  function filter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    if (key !== 'offset') next.delete('offset');
    setParams(next);
  }
  function edit(item: Shipment) {
    setSelected(item); setCreating(false); setStatus(item.status); setEta(item.eta); setCarrier(item.carrier); setReason(''); setOperation('update'); setError('');
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true); setError(''); setNotice('');
    try {
      let path = '/api/v1/shipments';
      let method = 'POST';
      let body: object;
      if (creating) {
        body = { tracking_reference: reference, carrier, order_id: orderId ? Number(orderId) : null, origin, warehouse, promised_date: promised, eta };
      } else if (selected && operation !== 'update') {
        path += `/${selected.id}/actions/${operation}`;
        body = { reason };
      } else if (selected) {
        path += `/${selected.id}`; method = 'PATCH';
        body = { status, eta, ...(user.role === 'manager' ? { carrier } : {}), ...(reason.trim() ? { reason } : {}) };
      } else { return; }
      const result = await api<Shipment>(path, { method, body: JSON.stringify(body) });
      setNotice(`${result.tracking_reference}: ${result.status}${result.escalated ? ' — escalated' : ''}.`);
      setCreating(false); setSelected(null); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save shipment'); }
    finally { setSaving(false); }
  }
  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">TRANSPORT OPERATIONS</span>
          <h1>Shipments</h1>
          <p>Track arrivals and manage exceptions across the network.</p>
        </div>
        {canWrite && (
          <button
            className="primary"
            onClick={() => {
              setCreating(true);
              setSelected(null);
              setReference('');
              setCarrier('');
              setOrderId('');
              setOrigin('');
              setWarehouse('');
              setPromised('');
              setEta('');
              setError('');
            }}
          >
            New shipment
          </button>
        )}
      </div>
      <section className="panel" aria-labelledby="shipment-title">
        <div className="panel-heading">
          <div>
            <h2 id="shipment-title">Shipment register</h2>
            <p>Transit status and updated delivery estimates</p>
          </div>
          <span className="count">{page?.total ?? '—'} shipments</span>
        </div>
        <div className="filters">
          <label className="search-field">
            Search tracking or origin
            <input
              value={params.get('search') || ''}
              onChange={(e) => filter('search', e.target.value)}
            />
          </label>
          <label>
            Transit state
            <select
              value={params.get('status') || ''}
              onChange={(e) => filter('status', e.target.value)}
            >
              <option value="">All states</option>
              {states.map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </label>
          <label>
            Carrier filter
            <input
              value={params.get('carrier') || ''}
              onChange={(e) => filter('carrier', e.target.value)}
            />
          </label>
          <label>
            Warehouse filter
            <input
              value={params.get('warehouse') || ''}
              onChange={(e) => filter('warehouse', e.target.value)}
            />
          </label>
        </div>
        {error && (
          <p className="error message" role="alert" id="shipment-error">
            {error}
          </p>
        )}
        <p className="notice" aria-live="polite">
          {notice}
        </p>
        {loading ? (
          <p className="message">Loading shipments…</p>
        ) : page?.items.length === 0 ? (
          <p className="message">No shipments match these filters.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>TRACKING / ORDER</th>
                  <th>CARRIER / ORIGIN</th>
                  <th>DESTINATION</th>
                  <th>PROMISED / ETA</th>
                  <th>STATE / EXCEPTION</th>
                  <th>ACTION</th>
                </tr>
              </thead>
              <tbody>
                {page?.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.tracking_reference}</strong>
                      <small>{item.order_id ? `Order #${item.order_id}` : 'No linked order'}</small>
                    </td>
                    <td>
                      {item.carrier}
                      <small>{item.origin}</small>
                    </td>
                    <td>{item.warehouse}</td>
                    <td>
                      {item.promised_date}
                      <small>ETA {item.eta}</small>
                    </td>
                    <td>
                      <span
                        className={`badge ${['Delayed', 'Customs Hold'].includes(item.status) ? 'low-stock' : ''}`}
                      >
                        {item.status}
                      </span>
                      {item.escalated && <strong> · Escalated</strong>}
                      {item.exception_reason && <small>{item.exception_reason}</small>}
                    </td>
                    <td>
                      {canWrite && item.status !== 'Delivered' && (
                        <button className="row-action" onClick={() => edit(item)}>
                          Manage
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
      {(creating || selected) && (
        <section className="adjust-panel" aria-labelledby="shipment-form-title">
          <div>
            <span className="eyebrow">SHIPMENT DETAILS</span>
            <h2 id="shipment-form-title">
              {creating ? 'New shipment' : `Manage ${selected?.tracking_reference}`}
            </h2>
            <p>Exceptions and escalations require a reason. Delivered shipments are final.</p>
          </div>
          <form onSubmit={submit} aria-describedby={error ? 'shipment-error' : undefined}>
            {creating ? (
              <>
                <label htmlFor="reference">Tracking reference</label>
                <input
                  id="reference"
                  required
                  pattern="[Ss][Hh][Pp]-[A-Za-z0-9][A-Za-z0-9\-]*"
                  maxLength={80}
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                />
                <label htmlFor="origin">Origin</label>
                <input
                  id="origin"
                  required
                  maxLength={200}
                  value={origin}
                  onChange={(e) => setOrigin(e.target.value)}
                />
                <label htmlFor="destination">Destination warehouse</label>
                <select
                  id="destination"
                  required
                  value={warehouse}
                  onChange={(e) => setWarehouse(e.target.value)}
                >
                  <option value="">Select warehouse</option>
                  {warehouses.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
                <label htmlFor="order-id">Order ID (optional)</label>
                <input
                  id="order-id"
                  type="number"
                  min="1"
                  step="1"
                  value={orderId}
                  onChange={(e) => setOrderId(e.target.value)}
                />
                <label htmlFor="promised">Promised delivery date</label>
                <input
                  id="promised"
                  type="date"
                  required
                  value={promised}
                  onChange={(e) => setPromised(e.target.value)}
                />
              </>
            ) : (
              <>
                <label htmlFor="operation">Action</label>
                <select
                  id="operation"
                  value={operation}
                  onChange={(e) => setOperation(e.target.value)}
                >
                  <option value="update">Update shipment</option>
                  {selected &&
                    ['Delayed', 'Customs Hold'].includes(selected.status) &&
                    !selected.escalated && <option value="escalate">Escalate exception</option>}
                  {selected?.escalated && user.role === 'manager' && (
                    <option value="resolve">Resolve escalation</option>
                  )}
                </select>
                {operation === 'update' && (
                  <>
                    <label htmlFor="shipment-status">Transit status</label>
                    <select
                      id="shipment-status"
                      value={status}
                      onChange={(e) => setStatus(e.target.value)}
                    >
                      {states.map((value) => (
                        <option key={value}>{value}</option>
                      ))}
                    </select>
                  </>
                )}
              </>
            )}
            {(creating || operation === 'update') && (
              <>
                {(creating || user.role === 'manager') && (
                  <>
                    <label htmlFor="carrier">Carrier</label>
                    <input
                      id="carrier"
                      required
                      maxLength={120}
                      value={carrier}
                      onChange={(e) => setCarrier(e.target.value)}
                    />
                  </>
                )}
                <label htmlFor="eta">Updated ETA</label>
                <input
                  id="eta"
                  type="date"
                  required
                  value={eta}
                  onChange={(e) => setEta(e.target.value)}
                />
              </>
            )}
            {!creating && (
              <>
                <label htmlFor="shipment-reason">
                  Reason {operation === 'update' ? '(required for a new exception)' : '(required)'}
                </label>
                <textarea
                  id="shipment-reason"
                  required={
                    operation !== 'update' ||
                    (!!selected &&
                      status !== selected.status &&
                      ['Delayed', 'Customs Hold'].includes(status))
                  }
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </>
            )}
            <div className="form-actions">
              <button
                type="button"
                onClick={() => {
                  setCreating(false);
                  setSelected(null);
                }}
              >
                Close
              </button>
              <button className="primary" disabled={saving}>
                {saving ? 'Saving…' : creating ? 'Create shipment' : 'Save changes'}
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
