// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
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

it('creates a shipment and shows the saved record after refresh', async () => {
  const created = { ...shipment, id: 10, tracking_reference: 'SHP-10', carrier: 'West Freight', origin: 'Seattle', status: 'Scheduled', escalated: false, exception_reason: null };
  let saved = false;
  let resolveSave!: (response: Response) => void;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    if (init?.method === 'POST') return new Promise(resolve => { resolveSave = resolve; });
    if (String(input).includes('warehouses')) return Promise.resolve(new Response(JSON.stringify(['Reno DC'])));
    return Promise.resolve(new Response(JSON.stringify({ items: saved ? [created] : [], total: saved ? 1 : 0, limit: 50, offset: 0 })));
  });
  render(<MemoryRouter><Shipments user={coordinator} /></MemoryRouter>);
  expect(await screen.findByText('No shipments match these filters.')).toBeTruthy();
  const person = userEvent.setup();
  await person.click(screen.getByRole('button', { name: 'New shipment' }));
  const reference = screen.getByLabelText('Tracking reference') as HTMLInputElement;
  const referencePattern = new RegExp(`^(?:${reference.pattern})$`, 'v');
  expect(referencePattern.test('sHp-10-A')).toBe(true);
  expect(referencePattern.test('SHP--10')).toBe(false);
  expect(referencePattern.test('SHP-10_')).toBe(false);
  await person.type(reference, 'SHP-10');
  await person.type(screen.getByLabelText('Origin'), 'Seattle');
  await person.selectOptions(screen.getByLabelText('Destination warehouse'), 'Reno DC');
  await person.type(screen.getByLabelText('Carrier'), 'West Freight');
  fireEvent.change(screen.getByLabelText('Promised delivery date'), { target: { value: '2027-01-01' } });
  fireEvent.change(screen.getByLabelText('Updated ETA'), { target: { value: '2027-01-02' } });
  await person.click(screen.getByRole('button', { name: 'Create shipment' }));
  expect((screen.getByRole('button', { name: 'Saving…' }) as HTMLButtonElement).disabled).toBe(true);
  const request = fetcher.mock.calls.find(([, init]) => init?.method === 'POST');
  expect(String(request?.[0])).toContain('/api/v1/shipments');
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({ tracking_reference: 'SHP-10', carrier: 'West Freight', order_id: null, origin: 'Seattle', warehouse: 'Reno DC', promised_date: '2027-01-01', eta: '2027-01-02' });
  saved = true;
  await act(async () => { resolveSave(new Response(JSON.stringify(created))); });
  expect(await screen.findByText('SHP-10: Scheduled.')).toBeTruthy();
  expect(await screen.findByText('SHP-10')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Create shipment' })).toBeNull();
});

it('updates a shipment with a reason and displays the refreshed exception', async () => {
  const initial = { ...shipment, status: 'In Transit', escalated: false, exception_reason: null };
  const updated = { ...initial, status: 'Delayed', eta: '2027-01-04', exception_reason: 'Road closed' };
  let saved = false;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (init?.method === 'PATCH') { saved = true; return new Response(JSON.stringify(updated)); }
    if (String(input).includes('warehouses')) return new Response(JSON.stringify(['Reno DC']));
    return new Response(JSON.stringify({ items: [saved ? updated : initial], total: 1, limit: 50, offset: 0 }));
  });
  render(<MemoryRouter><Shipments user={coordinator} /></MemoryRouter>);
  const person = userEvent.setup();
  await person.click(await screen.findByRole('button', { name: 'Manage' }));
  await person.selectOptions(screen.getByLabelText('Transit status'), 'Delayed');
  fireEvent.change(screen.getByLabelText('Updated ETA'), { target: { value: '2027-01-04' } });
  await person.type(screen.getByLabelText(/Reason/), 'Road closed');
  await person.click(screen.getByRole('button', { name: 'Save changes' }));
  expect(await screen.findByText('SHP-9: Delayed.')).toBeTruthy();
  expect(await screen.findByText('Road closed')).toBeTruthy();
  expect(screen.getByText('ETA 2027-01-04')).toBeTruthy();
  const request = fetcher.mock.calls.find(([, init]) => init?.method === 'PATCH');
  expect(String(request?.[0])).toContain('/api/v1/shipments/9');
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({ status: 'Delayed', eta: '2027-01-04', reason: 'Road closed' });
  expect(screen.queryByRole('button', { name: 'Save changes' })).toBeNull();
});

it('escalates a delayed shipment and shows the refreshed escalation', async () => {
  const initial = { ...shipment, escalated: false };
  const escalated = { ...shipment, exception_reason: 'Carrier unresponsive' };
  let saved = false;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (init?.method === 'POST') { saved = true; return new Response(JSON.stringify(escalated)); }
    if (String(input).includes('warehouses')) return new Response(JSON.stringify(['Reno DC']));
    return new Response(JSON.stringify({ items: [saved ? escalated : initial], total: 1, limit: 50, offset: 0 }));
  });
  render(<MemoryRouter><Shipments user={coordinator} /></MemoryRouter>);
  const person = userEvent.setup();
  await person.click(await screen.findByRole('button', { name: 'Manage' }));
  await person.selectOptions(screen.getByLabelText('Action'), 'escalate');
  await person.type(screen.getByLabelText(/Reason/), 'Carrier unresponsive');
  await person.click(screen.getByRole('button', { name: 'Save changes' }));
  expect(await screen.findByText('SHP-9: Delayed — escalated.')).toBeTruthy();
  const row = (await screen.findByText('SHP-9')).closest('tr')!;
  expect(within(row).getByText(/Escalated/)).toBeTruthy();
  expect(within(row).getByText('Carrier unresponsive')).toBeTruthy();
  const request = fetcher.mock.calls.find(([, init]) => init?.method === 'POST');
  expect(String(request?.[0])).toContain('/api/v1/shipments/9/actions/escalate');
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({ reason: 'Carrier unresponsive' });
});

it('lets a manager resolve an escalation and shows the refreshed record', async () => {
  const resolved = { ...shipment, escalated: false, exception_reason: 'Carrier confirmed' };
  let saved = false;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (init?.method === 'POST') { saved = true; return new Response(JSON.stringify(resolved)); }
    if (String(input).includes('warehouses')) return new Response(JSON.stringify(['Reno DC']));
    return new Response(JSON.stringify({ items: [saved ? resolved : shipment], total: 1, limit: 50, offset: 0 }));
  });
  render(<MemoryRouter><Shipments user={{ ...coordinator, role: 'manager' }} /></MemoryRouter>);
  const person = userEvent.setup();
  await person.click(await screen.findByRole('button', { name: 'Manage' }));
  await person.selectOptions(screen.getByLabelText('Action'), 'resolve');
  await person.type(screen.getByLabelText(/Reason/), 'Carrier confirmed');
  await person.click(screen.getByRole('button', { name: 'Save changes' }));
  expect(await screen.findByText('SHP-9: Delayed.')).toBeTruthy();
  const row = (await screen.findByText('SHP-9')).closest('tr')!;
  expect(within(row).queryByText(/Escalated/)).toBeNull();
  expect(within(row).getByText('Carrier confirmed')).toBeTruthy();
  const request = fetcher.mock.calls.find(([, init]) => init?.method === 'POST');
  expect(String(request?.[0])).toContain('/api/v1/shipments/9/actions/resolve');
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({ reason: 'Carrier confirmed' });
});

it('shows loading and a load error when the shipment request fails', async () => {
  let resolveList!: (response: Response) => void;
  vi.spyOn(globalThis, 'fetch').mockImplementation(input => String(input).includes('warehouses')
    ? Promise.resolve(new Response(JSON.stringify(['Reno DC'])))
    : new Promise(resolve => { resolveList = resolve; }));
  render(<MemoryRouter><Shipments user={coordinator} /></MemoryRouter>);
  expect(screen.getByText('Loading shipments…')).toBeTruthy();
  await act(async () => { resolveList(new Response(JSON.stringify({ detail: 'Shipment service unavailable' }), { status: 503 })); });
  expect((await screen.findByRole('alert')).textContent).toBe('Shipment service unavailable');
  expect(screen.queryByText('Loading shipments…')).toBeNull();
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
