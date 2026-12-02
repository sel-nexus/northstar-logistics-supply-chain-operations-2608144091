// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import Inventory from './pages/Inventory';
import Login from './pages/Login';

const user = { id: 1, name: 'Maya Chen', email: 'coordinator@example.com', role: 'coordinator' };
const item = { id: 1, sku: 'RM-1042', name: 'Aluminum coil', warehouse: 'Reno DC', location: 'A-04', category: 'Raw Materials', on_hand: 10, reserved: 1, reorder_threshold: 5, unit_cost: '42.50', status: 'Healthy' };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe('inventory', () => {
  it('shows stock and submits an adjustment', async () => {
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => new Response(JSON.stringify(init?.method === 'POST' ? { ...item, on_hand: 12 } : String(input).includes('/warehouses') ? [{ name: 'Reno DC', active: true }] : { items: [item], total: 1, limit: 50, offset: 0 }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    render(<MemoryRouter><Inventory user={user} /></MemoryRouter>);
    expect(await screen.findByText('Aluminum coil')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Adjust' }));
    fireEvent.change(screen.getByLabelText('Quantity change (+ / −)'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Adjustment reason'), { target: { value: 'Count' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save adjustment' }));
    await screen.findByText('Adjustment saved for RM-1042.');
    expect(fetcher.mock.calls.some(([, init]) => init?.method === 'POST' && init.body === JSON.stringify({ delta: 2, reason: 'Count' }))).toBe(true);
  });
  it('shows a failed inventory request', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => String(input).includes('/warehouses')
      ? new Response(JSON.stringify([{ name: 'Reno DC', active: true }]))
      : new Response(JSON.stringify({ detail: 'Unavailable' }), { status: 503 }));
    render(<MemoryRouter><Inventory user={user} /></MemoryRouter>);
    expect((await screen.findByRole('alert')).textContent).toBe('Unavailable');
  });
  it('filters inventory using additional and inactive warehouses from the registry', async () => {
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const path = String(input);
      if (path.includes('/warehouses')) return new Response(JSON.stringify([
        { name: 'Reno DC', active: true },
        { name: 'Portland DC', active: true },
        { name: 'Old Depot', active: false },
      ]));
      const warehouse = new URL(path, 'http://localhost').searchParams.get('warehouse');
      const stock = warehouse ? { ...item, warehouse, name: `${warehouse} stock` } : item;
      return new Response(JSON.stringify({ items: [stock], total: 1, limit: 50, offset: 0 }));
    });
    render(<MemoryRouter initialEntries={['/?offset=50']}><Inventory user={user} /></MemoryRouter>);
    const select = screen.getByLabelText('Warehouse') as HTMLSelectElement;
    expect(await screen.findByRole('option', { name: 'Portland DC' })).toBeTruthy();
    expect(screen.getByRole('option', { name: /Old Depot/ })).toBeTruthy();
    fireEvent.change(select, { target: { value: 'Portland DC' } });
    expect(await screen.findByText('Portland DC stock')).toBeTruthy();
    expect(fetcher.mock.calls.some(([input]) => {
      const url = new URL(String(input), 'http://localhost');
      return url.pathname === '/api/v1/inventory' && url.searchParams.get('warehouse') === 'Portland DC' && !url.searchParams.has('offset');
    })).toBe(true);
    fireEvent.change(select, { target: { value: 'Old Depot' } });
    expect(await screen.findByText('Old Depot stock')).toBeTruthy();
  });
  it('shows warehouse loading and a registry failure without hiding inventory', async () => {
    let rejectWarehouses: (reason: Error) => void = () => {};
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).includes('/warehouses')) return new Promise<Response>((_, reject) => { rejectWarehouses = reject; });
      return new Response(JSON.stringify({ items: [item], total: 1, limit: 50, offset: 0 }));
    });
    render(<MemoryRouter><Inventory user={user} /></MemoryRouter>);
    expect(screen.getByText('Loading warehouses…')).toBeTruthy();
    const warehouseSelect = screen.getByRole('combobox', { name: /^Warehouse$/ }) as HTMLSelectElement;
    expect(warehouseSelect.id).toBe('inventory-warehouse');
    expect(warehouseSelect.labels?.[0].htmlFor).toBe(warehouseSelect.id);
    expect(warehouseSelect.disabled).toBe(true);
    rejectWarehouses(new Error('Warehouse registry unavailable'));
    expect((await screen.findByRole('alert')).textContent).toContain('Warehouse registry unavailable');
    expect(await screen.findByText('Aluminum coil')).toBeTruthy();
    expect((screen.getByLabelText('Warehouse') as HTMLSelectElement).disabled).toBe(true);
  });
  it('shows invalid login without leaving the page', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ detail: 'Invalid email or password' }), { status: 401 }));
    const onLogin = vi.fn();
    render(<Login onLogin={onLogin} />);
    fireEvent.change(screen.getByLabelText('Demo account'), { target: { value: 'coordinator@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('Invalid email or password'));
    expect(onLogin).not.toHaveBeenCalled();
  });
});
