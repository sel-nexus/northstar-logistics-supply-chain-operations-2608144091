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
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => new Response(JSON.stringify(init?.method === 'POST' ? { ...item, on_hand: 12 } : { items: [item], total: 1, limit: 50, offset: 0 }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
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
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ detail: 'Unavailable' }), { status: 503 }));
    render(<MemoryRouter><Inventory user={user} /></MemoryRouter>);
    expect((await screen.findByRole('alert')).textContent).toBe('Unavailable');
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
