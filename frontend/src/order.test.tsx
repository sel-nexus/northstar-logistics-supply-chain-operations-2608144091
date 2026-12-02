// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Orders from './pages/Orders';

const user = { id: 1, name: 'Maya Chen', email: 'coordinator@example.com', role: 'coordinator' };
const order = {
  id: 5, po_number: 'PO-5', supplier_id: 1, supplier: 'Sierra Metals', warehouse: 'Reno DC',
  expected_date: '2027-01-01', status: 'Approved', total: '25.00',
  lines: [{ id: 11, sku: 'RM-1042', quantity: 10, received: 0, unit_price: '2.50' }],
};
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('renders a receipt and sends the entered quantity', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = String(input);
    const data = init?.method === 'POST' ? { ...order, status: 'Partially Received' }
      : path.includes('warehouses') ? ['Reno DC']
      : path.includes('suppliers') ? { items: [], total: 0, limit: 100, offset: 0 }
      : { items: [order], total: 1, limit: 50, offset: 0 };
    return new Response(JSON.stringify(data), { status: 200 });
  });
  render(<Orders user={user} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Receive' }));
  fireEvent.change(screen.getByLabelText('RM-1042 — remaining 10'), { target: { value: '4' } });
  fireEvent.click(screen.getByRole('button', { name: 'Record receipt' }));
  expect(await screen.findByText('PO-5: Partially Received.')).toBeTruthy();
  expect(JSON.parse(String(fetcher.mock.calls.find(([, init]) => init?.method === 'POST')?.[1]?.body))).toEqual({ lines: [{ line_id: 11, quantity: 4 }] });
  expect(screen.queryByRole('button', { name: 'New order' })).toBeNull();
});

it('keeps the latest selected page when older pagination results arrive later', async () => {
  let resolveOlder!: (response: Response) => void;
  let resolveLatest!: (response: Response) => void;
  let firstPageRequests = 0;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = String(input);
    if (path.includes('suppliers')) return new Response(JSON.stringify({ items: [], total: 0, limit: 100, offset: 0 }));
    if (path.includes('warehouses')) return new Response(JSON.stringify(['Reno DC']));
    const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset'));
    if (offset === 50) return new Promise<Response>(resolve => { resolveOlder = resolve; });
    firstPageRequests += 1;
    if (firstPageRequests > 1) return new Promise<Response>(resolve => { resolveLatest = resolve; });
    return new Response(JSON.stringify({ items: [order], total: 100, limit: 50, offset: 0 }));
  });
  const actor = userEvent.setup();
  render(<Orders user={user} />);
  await screen.findByText('PO-5');
  await actor.click(screen.getByRole('button', { name: 'Next' }));
  await waitFor(() => expect(fetcher.mock.calls.some(([input]) => String(input).includes('/orders?limit=50&offset=50'))).toBe(true));
  await actor.click(screen.getByRole('button', { name: 'Previous' }));
  await waitFor(() => expect(firstPageRequests).toBe(2));
  await act(async () => {
    resolveLatest(new Response(JSON.stringify({ items: [{ ...order, po_number: 'LATEST' }], total: 100, limit: 50, offset: 0 })));
  });
  expect(await screen.findByText('LATEST')).toBeTruthy();
  await act(async () => {
    resolveOlder(new Response(JSON.stringify({ items: [{ ...order, po_number: 'STALE' }], total: 100, limit: 50, offset: 50 })));
  });
  expect(screen.getByText('LATEST')).toBeTruthy();
  expect(screen.queryByText('STALE')).toBeNull();
  expect(screen.getByText('Showing 1–1 of 100')).toBeTruthy();
});

it('ignores a stale failure while the latest page is loading', async () => {
  let resolveOlder!: (response: Response) => void;
  let resolveLatest!: (response: Response) => void;
  let firstPageRequests = 0;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = String(input);
    if (path.includes('suppliers')) return new Response(JSON.stringify({ items: [], total: 0, limit: 100, offset: 0 }));
    if (path.includes('warehouses')) return new Response(JSON.stringify(['Reno DC']));
    const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset'));
    if (offset === 50) return new Promise<Response>(resolve => { resolveOlder = resolve; });
    firstPageRequests += 1;
    if (firstPageRequests > 1) return new Promise<Response>(resolve => { resolveLatest = resolve; });
    return new Response(JSON.stringify({ items: [order], total: 100, limit: 50, offset: 0 }));
  });
  const actor = userEvent.setup();
  render(<Orders user={user} />);
  await screen.findByText('PO-5');
  await actor.click(screen.getByRole('button', { name: 'Next' }));
  await actor.click(screen.getByRole('button', { name: 'Previous' }));
  await waitFor(() => expect(firstPageRequests).toBe(2));
  await act(async () => {
    resolveOlder(new Response(JSON.stringify({ detail: 'Stale failure' }), { status: 503 }));
  });
  expect(screen.getByText('Loading orders…')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
  await act(async () => {
    resolveLatest(new Response(JSON.stringify({ items: [{ ...order, po_number: 'LATEST' }], total: 100, limit: 50, offset: 0 })));
  });
  expect(await screen.findByText('LATEST')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('shows backend errors accessibly', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ detail: 'Orders unavailable' }), { status: 503 }));
  render(<Orders user={user} />);
  expect((await screen.findByRole('alert')).textContent).toBe('Orders unavailable');
});

it('allows creating an order with a supplier from the second page', async () => {
  const suppliers = Array.from({ length: 101 }, (_, index) => ({
    id: index + 1,
    company: `Supplier ${index + 1}`,
    active: true,
  }));
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = String(input);
    let data: unknown;
    if (init?.method === 'POST') {
      data = { ...order, po_number: 'PO-101', status: 'Draft' };
    } else if (path.includes('suppliers')) {
      const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset') || 0);
      data = { items: suppliers.slice(offset, offset + 100), total: 101, limit: 100, offset };
    } else if (path.includes('warehouses')) {
      data = ['Reno DC'];
    } else {
      data = { items: [], total: 0, limit: 50, offset: 0 };
    }
    return new Response(JSON.stringify(data), { status: 200 });
  });
  const actor = userEvent.setup();
  render(<Orders user={{ ...user, role: 'procurement' }} />);
  await actor.click(screen.getByRole('button', { name: 'New order' }));
  await screen.findByRole('option', { name: 'Supplier 101' });
  const poNumber = screen.getByLabelText('PO number') as HTMLInputElement;
  const pattern = new RegExp(`^(?:${poNumber.pattern})$`, 'v');
  expect(pattern.test('PO-101._')).toBe(true);
  expect(pattern.test('-PO')).toBe(false);
  expect(pattern.test('PO/101')).toBe(false);
  await actor.type(poNumber, 'PO-101');
  await actor.selectOptions(screen.getByLabelText('Supplier'), '101');
  await actor.selectOptions(screen.getByLabelText('Destination warehouse'), 'Reno DC');
  await actor.type(screen.getByLabelText('Expected delivery date'), '2027-01-01');
  await actor.type(screen.getByLabelText('SKU 1'), 'RM-1042');
  await actor.type(screen.getByLabelText('Ordered quantity 1'), '1');
  await actor.type(screen.getByLabelText('Unit price 1'), '2.50');
  await actor.click(screen.getByRole('button', { name: 'Create draft' }));
  expect(await screen.findByText('PO-101: Draft.')).toBeTruthy();
  const request = fetcher.mock.calls.find(([, init]) => init?.method === 'POST');
  expect(JSON.parse(String(request?.[1]?.body)).supplier_id).toBe(101);
});

it('shows an error and sends no receipt when no quantity is selected', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = String(input);
    const data = path.includes('warehouses') ? ['Reno DC']
      : path.includes('suppliers') ? { items: [], total: 0, limit: 100, offset: 0 }
      : { items: [order], total: 1, limit: 50, offset: 0 };
    return new Response(JSON.stringify(data), { status: 200 });
  });
  const actor = userEvent.setup();
  render(<Orders user={user} />);
  await actor.click(await screen.findByRole('button', { name: 'Receive' }));
  await actor.click(screen.getByRole('button', { name: 'Record receipt' }));
  expect(screen.getByRole('alert').textContent).toBe('Enter at least one receipt quantity.');
  expect(fetcher.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
});

it.each([
  { scenario: 'an incorrect first-page offset', kind: 'first-offset' },
  { scenario: 'an incorrect later-page offset', kind: 'later-offset' },
  { scenario: 'a premature empty page', kind: 'empty' },
  { scenario: 'a premature short page', kind: 'short' },
  { scenario: 'more than 100 pages', kind: 'cap' },
])('rejects $scenario and disables order creation', async ({ kind }) => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = String(input);
    if (path.includes('suppliers')) {
      const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset') || 0);
      const items = Array.from({ length: 100 }, (_, index) => ({
        id: offset + index + 1, company: `Supplier ${offset + index + 1}`, active: true,
      }));
      const page = {
        items: offset > 0 && kind === 'empty' ? [] : offset > 0 && kind === 'short' ? items.slice(0, 10) : items,
        total: kind === 'cap' ? 10001 : 250,
        limit: 100,
        offset: kind === 'first-offset' && offset === 0 ? 1 : kind === 'later-offset' && offset > 0 ? 0 : offset,
      };
      return new Response(JSON.stringify(page));
    }
    return new Response(JSON.stringify(path.includes('warehouses') ? ['Reno DC'] : { items: [], total: 0, limit: 50, offset: 0 }));
  });
  const actor = userEvent.setup();
  render(<Orders user={{ ...user, role: 'procurement' }} />);
  const message = kind === 'cap' ? 'Supplier list exceeds the supported limit of 10,000 records.' : 'Could not load the complete supplier list.';
  expect((await screen.findByRole('alert')).textContent).toBe(message);
  await actor.click(screen.getByRole('button', { name: 'New order' }));
  expect((screen.getByLabelText('Supplier') as HTMLSelectElement).disabled).toBe(true);
  expect((screen.getByRole('button', { name: 'Create draft' }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole('option', { name: 'Supplier 1' })).toBeNull();
  expect(fetcher.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  if (kind === 'cap') {
    const supplierCalls = fetcher.mock.calls.filter(([input]) => String(input).includes('suppliers'));
    expect(supplierCalls).toHaveLength(100);
    expect(String(supplierCalls[99][0])).toContain('offset=9900');
  }
});

it('reports a later supplier page failure instead of offering a partial list', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = String(input);
    if (path.includes('suppliers')) {
      const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset') || 0);
      if (offset) {
        return new Response(JSON.stringify({ detail: 'Supplier page unavailable' }), { status: 503 });
      }
      const items = Array.from({ length: 100 }, (_, index) => ({
        id: index + 1, company: `Supplier ${index + 1}`, active: true,
      }));
      return new Response(JSON.stringify({ items, total: 101, limit: 100, offset: 0 }));
    }
    const data = path.includes('warehouses') ? ['Reno DC']
      : { items: [], total: 0, limit: 50, offset: 0 };
    return new Response(JSON.stringify(data));
  });
  const actor = userEvent.setup();
  render(<Orders user={{ ...user, role: 'procurement' }} />);
  expect((await screen.findByRole('alert')).textContent).toBe('Supplier page unavailable');
  await actor.click(screen.getByRole('button', { name: 'New order' }));
  expect((screen.getByLabelText('Supplier') as HTMLSelectElement).disabled).toBe(true);
  expect(screen.queryByRole('option', { name: 'Supplier 1' })).toBeNull();
  expect(screen.getByRole('alert').textContent).toBe('Supplier page unavailable');
});
