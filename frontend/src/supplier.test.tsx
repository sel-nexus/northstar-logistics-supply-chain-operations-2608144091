// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import Suppliers from './pages/Suppliers';

const supplier = { id: 1, code: 'SUP-1', company: 'Sierra Metals', contact_name: 'Elena Ruiz', email: 'elena@example.com', region: 'West', lead_days: 12, active: true, prices: [{ sku: 'RM-1042', unit_price: '41.75' }] };
const procurement = { id: 2, name: 'Jordan Ellis', email: 'procurement@example.com', role: 'procurement' };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe('supplier registry', () => {
  it('renders prices and sends edited lead time and pricing', async () => {
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => new Response(JSON.stringify(init?.method === 'PUT' ? { ...supplier, lead_days: 15 } : { items: [supplier], total: 1, offset: 0, limit: 50 }), { status: 200 }));
    render(<Suppliers user={procurement} />);
    expect(await screen.findByText('Sierra Metals')).toBeTruthy();
    expect(screen.getByText('RM-1042: $41.75')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Deactivate' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    fireEvent.change(screen.getByLabelText('Average lead time (days)'), { target: { value: '15' } });
    fireEvent.change(screen.getByLabelText('Unit price 1'), { target: { value: '42.50' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save supplier' }));
    expect(await screen.findByText('Saved Sierra Metals.')).toBeTruthy();
    const request = fetcher.mock.calls.find(([, init]) => init?.method === 'PUT');
    expect(JSON.parse(String(request?.[1]?.body))).toMatchObject({ lead_days: 15, prices: [{ sku: 'RM-1042', unit_price: '42.50' }] });
  });
  it('shows backend failures and hides edits from coordinators', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ detail: 'Unavailable' }), { status: 503 }));
    render(<Suppliers user={{ ...procurement, role: 'coordinator' }} />);
    expect((await screen.findByRole('alert')).textContent).toBe('Unavailable');
    expect(screen.queryByRole('button', { name: 'Add supplier' })).toBeNull();
  });
  it('lets a manager deactivate with confirmation', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => new Response(JSON.stringify(init?.method === 'PATCH' ? { ...supplier, active: false } : { items: [supplier], total: 1, offset: 0, limit: 50 }), { status: 200 }));
    render(<Suppliers user={{ ...procurement, role: 'manager' }} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Deactivate' }));
    expect(await screen.findByText('Sierra Metals is inactive.')).toBeTruthy();
    expect(fetcher.mock.calls.some(([, init]) => init?.method === 'PATCH' && init.body === '{"active":false}')).toBe(true);
  });
});
