// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Warehouses from './pages/Warehouses';

const manager = { id: 1, name: 'Amara Patel', email: 'manager@example.com', role: 'manager' };
const coordinator = { ...manager, role: 'coordinator' };
const warehouses = [{ name: 'Reno DC', active: true }, { name: 'Port & East', active: false }];

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('loads all warehouses and sends manager status changes using the real API client', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => {
    if (init?.method === 'PATCH') return new Response(JSON.stringify(JSON.parse(String(init.body))), { status: 200 });
    return new Response(JSON.stringify(warehouses), { status: 200 });
  });
  render(<Warehouses user={manager} />);
  expect(screen.getByText('Loading warehouses…')).toBeTruthy();
  const reno = (await screen.findByRole('row', { name: /Reno DC/ }));
  expect(within(reno).getByText('Active')).toBeTruthy();
  expect(fetcher.mock.calls[0][0]).toBe('/api/v1/warehouses');
  await userEvent.click(within(reno).getByRole('button', { name: 'Deactivate Reno DC' }));
  expect(within(reno).getByText('Inactive')).toBeTruthy();
  expect(fetcher).toHaveBeenCalledWith('/api/v1/warehouses/Reno%20DC/status', expect.objectContaining({ method: 'PATCH', body: '{"active":false}', credentials: 'same-origin' }));
  await userEvent.click(within(reno).getByRole('button', { name: 'Reactivate Reno DC' }));
  expect(within(reno).getByText('Active')).toBeTruthy();
  expect(fetcher).toHaveBeenCalledWith('/api/v1/warehouses/Reno%20DC/status', expect.objectContaining({ method: 'PATCH', body: '{"active":true}' }));
  await userEvent.click(screen.getByRole('button', { name: 'Reactivate Port & East' }));
  expect(fetcher).toHaveBeenCalledWith('/api/v1/warehouses/Port%20%26%20East/status', expect.objectContaining({ method: 'PATCH', body: '{"active":true}' }));
});

it('shows statuses to nonmanagers without exposing status controls', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(warehouses), { status: 200 }));
  render(<Warehouses user={coordinator} />);
  expect(await screen.findByText('Inactive')).toBeTruthy();
  expect(screen.getByText('Only managers can change warehouse status.')).toBeTruthy();
  expect(screen.queryByRole('button', { name: /deactivate|reactivate/i })).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('reports failed status updates without changing the displayed status', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => init?.method === 'PATCH'
    ? new Response(JSON.stringify({ detail: 'Only managers can change warehouse status' }), { status: 403 })
    : new Response(JSON.stringify(warehouses), { status: 200 }));
  render(<Warehouses user={manager} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Deactivate Reno DC' }));
  expect((await screen.findByRole('alert')).textContent).toBe('Only managers can change warehouse status');
  expect(within(screen.getByRole('row', { name: /Reno DC/ })).getByText('Active')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Deactivate Reno DC' })).toBeTruthy();
});

it('reports a loading failure and does not present an empty register as success', async () => {
  vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Network unavailable'));
  render(<Warehouses user={manager} />);
  expect((await screen.findByRole('alert')).textContent).toBe('Network unavailable');
  expect(screen.queryByText('No warehouses found.')).toBeNull();
});

it('shows a genuine empty register', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('[]', { status: 200 }));
  render(<Warehouses user={manager} />);
  expect(await screen.findByText('No warehouses found.')).toBeTruthy();
});
