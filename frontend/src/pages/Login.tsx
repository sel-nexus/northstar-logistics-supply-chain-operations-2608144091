import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { User } from '../types';

const accounts = [
  { email: 'coordinator@example.com', label: 'Maya Chen · Warehouse Coordinator · coordinator@example.com' },
  { email: 'procurement@example.com', label: 'Jordan Ellis · Procurement Specialist · procurement@example.com' },
  { email: 'manager@example.com', label: 'Amara Patel · Operations Manager · manager@example.com' },
];

/** Authenticate a staff member using the server-issued session. */
export default function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setBusy(true);
    try {
      const result = await api<{ user: User }>('/api/v1/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
      onLogin(result.user);
    } catch (err) { setError(err instanceof Error ? err.message : 'Sign in failed'); }
    finally { setBusy(false); }
  }
  return (
    <div className="login-page">
      <div className="login-intro">
        <div className="brand">
          <span className="brand-mark">✦</span>
          <span>northstar<small>LOGISTICS</small></span>
        </div>
        <div className="intro-copy">
          <span className="eyebrow">NORTHSTAR OPERATIONS</span>
          <h1>Clarity across<br />your supply chain.</h1>
          <p>A shared workspace for the people keeping goods moving.</p>
        </div>
        <span className="intro-foot">WAREHOUSE OPERATIONS / INTERNAL ACCESS</span>
      </div>
      <div className="login-content">
        <form className="login-form" onSubmit={submit}>
          <span className="eyebrow">WELCOME BACK</span>
          <h2>Sign in to Northstar</h2>
          <p>Use your staff credentials to access your workspace.</p>
          <label htmlFor="demo">Demo account</label>
          <select
            id="demo"
            defaultValue=""
            onChange={event => {
              setEmail(event.target.value);
              setPassword(event.target.value ? 'Northstar123!' : '');
            }}
          >
            <option value="">Choose an account</option>
            {accounts.map(account => (
              <option key={account.email} value={account.email}>{account.label}</option>
            ))}
          </select>
          <label htmlFor="email">Email address</label>
          <input
            id="email" type="email" autoComplete="username" required value={email}
            onChange={event => setEmail(event.target.value)}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password" type="password" autoComplete="current-password" required value={password}
            onChange={event => setPassword(event.target.value)}
          />
          {error && <p className="error" role="alert">{error}</p>}
          <button className="primary login-button" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
          <p className="login-note">Internal use only · Demo accounts are for local development.</p>
        </form>
      </div>
    </div>
  );
}
