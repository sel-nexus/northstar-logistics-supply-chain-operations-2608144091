// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import Orders from './pages/Orders';

const user = { id: 1, name: 'Maya Chen', email: 'coordinator@example.com', role: 'coordinator' };
const order = { id: 5, po_number: 'PO-5', supplier_id: 1, supplier: 'Sierra Metals', warehouse: 'Reno DC', expected_date: '2027-01-01', status: 'Approved', total: '25.00', lines: [{ id: 11, sku: 'RM-1042', quantity: 10, received: 0, unit_price: '2.50' }] };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('renders a receipt and sends the entered quantity', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = String(input);
    const data = init?.method === 'POST' ? { ...order, status: 'Partially Received' } : path.includes('warehouses') ? ['Reno DC'] : path.includes('suppliers') ? { items: [], total: 0, limit: 100, offset: 0 } : { items: [order], total: 1, limit: 50, offset: 0 };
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

it('shows backend errors accessibly', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ detail: 'Orders unavailable' }), { status: 503 }));
  render(<Orders user={user} />);
  expect((await screen.findByRole('alert')).textContent).toBe('Orders unavailable');
});
