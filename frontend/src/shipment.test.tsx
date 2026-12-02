// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import Shipments from './pages/Shipments';
import Audit from './pages/Audit';

const coordinator = { id: 1, name: 'Maya Chen', email: 'coordinator@example.com', role: 'coordinator' };
const shipment = { id: 9, tracking_reference: 'SHP-9', carrier: 'North Line', order_id: null, origin: 'Portland', warehouse: 'Reno DC', promised_date: '2027-01-01', eta: '2027-01-02', status: 'Delayed', exception_reason: 'Snow', escalated: true };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('restores filters from the URL and hides manager-only actions', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => new Response(JSON.stringify(String(input).includes('warehouses') ? ['Reno DC'] : { items: [shipment], total: 1, limit: 50, offset: 0 }), { status: 200 }));
  render(<MemoryRouter initialEntries={['/shipments?status=Delayed&carrier=North']}><Shipments user={coordinator} /></MemoryRouter>);
  expect(await screen.findByText('SHP-9')).toBeTruthy();
  expect((screen.getByLabelText('Transit state') as HTMLSelectElement).value).toBe('Delayed');
  expect((screen.getByLabelText('Carrier filter') as HTMLInputElement).value).toBe('North');
  expect(fetcher.mock.calls.some(([input]) => String(input).includes('status=Delayed&carrier=North'))).toBe(true);
  await userEvent.click(screen.getByRole('button', { name: 'Manage' }));
  expect(screen.queryByLabelText('Carrier')).toBeNull();
  expect(screen.queryByRole('option', { name: 'Resolve escalation' })).toBeNull();
});

it('submits a reasoned exception and displays save errors', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (init?.method === 'PATCH') return new Response(JSON.stringify({ detail: 'Conflict saving shipment' }), { status: 409 });
    return new Response(JSON.stringify(String(input).includes('warehouses') ? ['Reno DC'] : { items: [{ ...shipment, status: 'In Transit', escalated: false }], total: 1, limit: 50, offset: 0 }), { status: 200 });
  });
  render(<MemoryRouter><Shipments user={coordinator} /></MemoryRouter>);
  await userEvent.click(await screen.findByRole('button', { name: 'Manage' }));
  await userEvent.selectOptions(screen.getByLabelText('Transit status'), 'Delayed');
  await userEvent.type(screen.getByLabelText(/Reason/), 'Road closed');
  await userEvent.click(screen.getByRole('button', { name: 'Save changes' }));
  expect((await screen.findByRole('alert')).textContent).toBe('Conflict saving shipment');
});

it('renders attributable ledger entries and handles a failed request', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ items: [{ entity_type: 'shipment', actor_name: 'Maya Chen', entity_reference: 'SHP-9', action: 'eta', previous_value: '2027-01-02', new_value: '2027-01-04', reason: 'Snow', created_at: '2027-01-01T12:00:00Z' }], total: 1, limit: 50, offset: 0 }), { status: 200 }));
  const view = render(<Audit />);
  expect(await screen.findByText('Maya Chen')).toBeTruthy();
  expect(screen.getByText('2027-01-04')).toBeTruthy();
  view.unmount();
  vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Ledger unavailable' }), { status: 503 }));
  render(<Audit />);
  expect((await screen.findByRole('alert')).textContent).toBe('Ledger unavailable');
});
