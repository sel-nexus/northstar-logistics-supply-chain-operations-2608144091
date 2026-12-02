// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from './App';

const user = { id: 1, name: 'Maya Chen', email: 'coordinator@example.com', role: 'coordinator' };
const response = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState({}, '', '/'); });

describe('application session', () => {
  it('restores a session and opens the protected inventory page', async () => {
    window.history.replaceState({}, '', '/inventory');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input);
      if (path.includes('/auth/me')) return response(user);
      if (path.includes('/warehouses')) return response([]);
      return response({ items: [], total: 0, offset: 0, limit: 50 });
    });
    render(<App />);
    expect(screen.getByText('Checking your session…')).toBeTruthy();
    expect(await screen.findByText('Maya Chen')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Inventory' })).toBeTruthy();
    expect(window.location.pathname).toBe('/inventory');
  });

  it('redirects to sign in if the restored session has expired', async () => {
    window.history.replaceState({}, '', '/suppliers');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response({ detail: 'Not authenticated' }, 401));
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Sign in to Northstar' })).toBeTruthy();
    expect(window.location.pathname).toBe('/login');
  });

  it('returns to sign in when a protected API request reports session expiry', async () => {
    window.history.replaceState({}, '', '/suppliers');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      if (String(input).includes('/auth/me')) return response(user);
      return response({ detail: 'Session expired' }, 401);
    });
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Sign in to Northstar' })).toBeTruthy();
    expect(window.location.pathname).toBe('/login');
    expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull();
  });

  it('does not restore a session after an expiry event while restoration is pending', async () => {
    window.history.replaceState({}, '', '/inventory');
    let resolveSession!: (value: Response) => void;
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise(resolve => { resolveSession = resolve; }));
    render(<App />);
    act(() => window.dispatchEvent(new Event('northstar:session-expired')));
    await act(async () => { resolveSession(response(user)); });
    expect(await screen.findByRole('heading', { name: 'Sign in to Northstar' })).toBeTruthy();
    expect(window.location.pathname).toBe('/login');
  });

  it('signs out successfully and returns to sign in', async () => {
    window.history.replaceState({}, '', '/suppliers');
    const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      if (String(input).includes('/auth/me')) return response(user);
      if (String(input).includes('/auth/logout')) return new Response(null, { status: 204 });
      return response({ items: [], total: 0, offset: 0, limit: 50 });
    });
    render(<App />);
    const person = userEvent.setup();
    await person.click(await screen.findByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { name: 'Sign in to Northstar' })).toBeTruthy();
    expect(window.location.pathname).toBe('/login');
    expect(fetcher.mock.calls.some(([input, init]) => String(input).includes('/auth/logout') && init?.method === 'POST')).toBe(true);
  });

  it('shows a sign-out error and keeps the current session on failure', async () => {
    window.history.replaceState({}, '', '/suppliers');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      if (String(input).includes('/auth/me')) return response(user);
      if (String(input).includes('/auth/logout')) return response({ detail: 'Unavailable' }, 503);
      return response({ items: [], total: 0, offset: 0, limit: 50 });
    });
    render(<App />);
    const person = userEvent.setup();
    await person.click(await screen.findByRole('button', { name: 'Sign out' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Could not sign out');
    expect(screen.getByText('Maya Chen')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Suppliers' })).toBeTruthy();
    expect(window.location.pathname).toBe('/suppliers');
  });
});
