import { useEffect, useState } from 'react';
import { api } from '../api';
import type { AuditPage } from '../types';

/** Show inventory, order and shipment events in a single ledger. */
export default function Audit() {
  const [page, setPage] = useState<AuditPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setLoading(true); setError('');
    api<AuditPage>(`/api/v1/audit?limit=50&offset=${offset}`).then(result => { if (active) setPage(result); }).catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load audit ledger'); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [offset]);
  return (
    <div className="inventory-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">OPERATIONAL ACCOUNTABILITY</span>
          <h1>Audit ledger</h1>
          <p>Attributable stock, purchase order and shipment changes.</p>
        </div>
      </div>
      <section className="panel" aria-labelledby="audit-title">
        <div className="panel-heading">
          <div>
            <h2 id="audit-title">Activity history</h2>
            <p>Newest events first</p>
          </div>
          <span className="count">{page?.total ?? '—'} events</span>
        </div>
        {error && (
          <p className="error message" role="alert">
            {error}
          </p>
        )}
        {loading ? (
          <p className="message">Loading history…</p>
        ) : page?.items.length === 0 ? (
          <p className="message">No activity recorded.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>TIME</th>
                  <th>ACTOR</th>
                  <th>ENTITY</th>
                  <th>ACTION</th>
                  <th>PREVIOUS</th>
                  <th>NEW</th>
                  <th>REASON</th>
                </tr>
              </thead>
              <tbody>
                {page?.items.map((entry, index) => (
                  <tr
                    key={`${entry.entity_type}-${entry.entity_reference}-${entry.created_at}-${index}`}
                  >
                    <td>{new Date(entry.created_at).toLocaleString()}</td>
                    <td>{entry.actor_name}</td>
                    <td>
                      <strong>{entry.entity_reference}</strong>
                      <small>{entry.entity_type}</small>
                    </td>
                    <td>{entry.action}</td>
                    <td>{entry.previous_value || '—'}</td>
                    <td>{entry.new_value || '—'}</td>
                    <td>{entry.reason || '—'}</td>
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
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>
                Previous
              </button>
              <button
                disabled={offset + page.limit >= page.total}
                onClick={() => setOffset(offset + page.limit)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
