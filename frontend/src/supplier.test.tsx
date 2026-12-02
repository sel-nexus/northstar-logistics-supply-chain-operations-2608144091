// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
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
    for (const label of ['Supplier code', 'SKU 1']) {
      const pattern = new RegExp(`^(?:${(screen.getByLabelText(label) as HTMLInputElement).pattern})$`, 'v');
      expect(pattern.test('A-1._')).toBe(true);
      expect(pattern.test('-A')).toBe(false);
      expect(pattern.test('A/1')).toBe(false);
    }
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
  it.each(['success', 'error'])('ignores an older pagination %s after a newer page loads', async outcome => {
    let resolveOlder!: (response: Response) => void;
    let resolveNewer!: (response: Response) => void;
    const firstPage = { items: [supplier], total: 100, offset: 0, limit: 50 };
    let calls = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(new Response(JSON.stringify(firstPage)));
      if (calls === 2) return new Promise(resolve => { resolveOlder = resolve; });
      return new Promise(resolve => { resolveNewer = resolve; });
    });
    render(<Suppliers user={procurement} />);
    const person = userEvent.setup();
    expect(await screen.findByText('Sierra Metals')).toBeTruthy();
    await person.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(calls).toBe(2));
    await person.click(screen.getByRole('button', { name: 'Previous' }));
    await waitFor(() => expect(calls).toBe(3));
    await act(async () => { resolveNewer(new Response(JSON.stringify({ ...firstPage, items: [{ ...supplier, company: 'Newest Supplier' }] }))); });
    expect(await screen.findByText('Newest Supplier')).toBeTruthy();
    await act(async () => {
      resolveOlder(outcome === 'success'
        ? new Response(JSON.stringify({ ...firstPage, offset: 50, items: [{ ...supplier, company: 'Stale Supplier' }] }))
        : new Response(JSON.stringify({ detail: 'Stale error' }), { status: 503 }));
    });
    expect(screen.getByText('Newest Supplier')).toBeTruthy();
    expect(screen.queryByText('Stale Supplier')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText(/Showing 1–/).textContent).toContain('of 100');
  });
  it('keeps the newer request loading when an older request finishes', async () => {
    let resolveOlder!: (response: Response) => void;
    let resolveNewer!: (response: Response) => void;
    const firstPage = { items: [supplier], total: 100, offset: 0, limit: 50 };
    let calls = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(new Response(JSON.stringify(firstPage)));
      if (calls === 2) return new Promise(resolve => { resolveOlder = resolve; });
      return new Promise(resolve => { resolveNewer = resolve; });
    });
    render(<Suppliers user={procurement} />);
    const person = userEvent.setup();
    await screen.findByText('Sierra Metals');
    await person.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(calls).toBe(2));
    await person.click(screen.getByRole('button', { name: 'Previous' }));
    await waitFor(() => expect(calls).toBe(3));
    await act(async () => { resolveOlder(new Response(JSON.stringify({ ...firstPage, offset: 50 }))); });
    expect(screen.getByText('Loading suppliers…')).toBeTruthy();
    await act(async () => { resolveNewer(new Response(JSON.stringify(firstPage))); });
    expect(await screen.findByText('Sierra Metals')).toBeTruthy();
  });
  it.each(['success', 'error'])('invalidates a previous page immediately on navigation before effects run (%s)', async outcome => {
    let resolveOlder!: (response: Response) => void;
    let resolveNewer!: (response: Response) => void;
    const firstPage = { items: [supplier], total: 100, offset: 0, limit: 50 };
    let calls = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(new Response(JSON.stringify(firstPage)));
      if (calls === 2) return new Promise(resolve => { resolveOlder = resolve; });
      return new Promise(resolve => { resolveNewer = resolve; });
    });
    render(<Suppliers user={procurement} />);
    await screen.findByText('Sierra Metals');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(calls).toBe(2));

    await act(async () => {
      screen.getByRole('button', { name: 'Previous' }).dispatchEvent(new MouseEvent('click', { bubbles: true }));
      resolveOlder(outcome === 'success'
        ? new Response(JSON.stringify({ ...firstPage, total: 999, offset: 50, items: [{ ...supplier, company: 'Stale Supplier' }] }))
        : new Response(JSON.stringify({ detail: 'Stale error' }), { status: 503 }));
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    expect(screen.getByText('Loading suppliers…')).toBeTruthy();
    expect(screen.getByText('100 suppliers')).toBeTruthy();
    expect(screen.queryByText('Stale Supplier')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    await waitFor(() => expect(calls).toBe(3));
    await act(async () => { resolveNewer(new Response(JSON.stringify({ ...firstPage, items: [{ ...supplier, company: 'Newest Supplier' }] }))); });
    expect(await screen.findByText('Newest Supplier')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText(/Showing 1–/).textContent).toContain('of 100');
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
