import { useEffect, useState } from 'react';
import { api } from '../api';
import type { User } from '../types';

interface Warehouse { name: string; active: boolean }

/** Show warehouse availability and let managers change it without deleting history. */
export default function Warehouses({ user }: { user: User }) {
  const [warehouses, setWarehouses] = useState<Warehouse[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let current = true;
    api<Warehouse[]>('/api/v1/warehouses')
      .then(result => { if (current) setWarehouses(result); })
      .catch(err => { if (current) setError(err instanceof Error ? err.message : 'Could not load warehouses'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, []);

  async function changeStatus(warehouse: Warehouse) {
    setSaving(warehouse.name);
    setError('');
    setNotice('');
    try {
      const result = await api<{ active: boolean }>(`/api/v1/warehouses/${encodeURIComponent(warehouse.name)}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ active: !warehouse.active }),
      });
      setWarehouses(items => items?.map(item => item.name === warehouse.name ? { ...item, active: result.active } : item) ?? null);
      setNotice(`${warehouse.name} is ${result.active ? 'active' : 'inactive'}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not change warehouse status');
    } finally {
      setSaving(null);
    }
  }

  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">NETWORK OPERATIONS</span>
          <h1>Warehouses</h1>
          <p>Manage destination availability without removing historic records.</p>
        </div>
      </div>
      <section className="panel" aria-labelledby="warehouse-title">
        <div className="panel-heading">
          <div>
            <h2 id="warehouse-title">Warehouse register</h2>
            <p>Inactive warehouses cannot be selected for new orders or shipments. Existing records remain available.</p>
            {user.role !== 'manager' && <p>Only managers can change warehouse status.</p>}
          </div>
        </div>
        {error && <p className="error message" role="alert">{error}</p>}
        <p className="notice" role="status">{notice}</p>
        {loading ? (
          <p className="message" role="status">Loading warehouses…</p>
        ) : warehouses?.length === 0 ? (
          <p className="message">No warehouses found.</p>
        ) : warehouses && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">WAREHOUSE</th>
                  <th scope="col">STATUS</th>
                  {user.role === 'manager' && <th scope="col">ACTION</th>}
                </tr>
              </thead>
              <tbody>
                {warehouses.map(warehouse => (
                  <tr key={warehouse.name}>
                    <th scope="row">{warehouse.name}</th>
                    <td>
                      <span className="badge">{warehouse.active ? 'Active' : 'Inactive'}</span>
                    </td>
                    {user.role === 'manager' && (
                      <td>
                        <button
                          type="button"
                          className="row-action"
                          disabled={saving !== null}
                          aria-label={`${warehouse.active ? 'Deactivate' : 'Reactivate'} ${warehouse.name}`}
                          onClick={() => void changeStatus(warehouse)}
                        >
                          {warehouse.active ? 'Deactivate' : 'Reactivate'}
                          {saving === warehouse.name ? '…' : ''}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
