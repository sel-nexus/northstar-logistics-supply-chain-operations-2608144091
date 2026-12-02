import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { api } from './api';
import type { User } from './types';
import Login from './pages/Login';
import Inventory from './pages/Inventory';
import Suppliers from './pages/Suppliers';
import Orders from './pages/Orders';
import Shipments from './pages/Shipments';
import Warehouses from './pages/Warehouses';
import Audit from './pages/Audit';
import { Layout } from './components/Layout';

/** Restore the server session and guard the working inventory route. */
export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [signOutError, setSignOutError] = useState('');
  useEffect(() => {
    let active = true;
    let sessionExpired = false;
    const expired = () => { sessionExpired = true; setUser(null); setSignOutError(''); };
    window.addEventListener('northstar:session-expired', expired);
    api<User>('/api/v1/auth/me')
      .then(restored => { if (active && !sessionExpired) setUser(restored); })
      .catch(() => { if (active) setUser(null); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; window.removeEventListener('northstar:session-expired', expired); };
  }, []);
  if (loading) return <p className="loading">Checking your session…</p>;
  const signOut = async () => {
    setSignOutError('');
    try { await api<void>('/api/v1/auth/logout', { method: 'POST' }); setUser(null); }
    catch { setSignOutError('Could not sign out. Please try again.'); }
  };
  return (
    <BrowserRouter>
      {user && signOutError && <p className="error message" role="alert">{signOutError}</p>}
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/inventory" replace /> : <Login onLogin={setUser} />} />
        <Route path="/inventory" element={user ? <Layout user={user} onSignOut={signOut}><Inventory user={user} /></Layout> : <Navigate to="/login" replace />} />
        <Route path="/suppliers" element={user ? <Layout user={user} onSignOut={signOut}><Suppliers user={user} /></Layout> : <Navigate to="/login" replace />} />
        <Route path="/orders" element={user ? <Layout user={user} onSignOut={signOut}><Orders user={user} /></Layout> : <Navigate to="/login" replace />} />
        <Route path="/shipments" element={user ? <Layout user={user} onSignOut={signOut}><Shipments user={user} /></Layout> : <Navigate to="/login" replace />} />
        <Route path="/warehouses" element={user ? <Layout user={user} onSignOut={signOut}><Warehouses user={user} /></Layout> : <Navigate to="/login" replace />} />
        <Route path="/audit" element={user ? <Layout user={user} onSignOut={signOut}><Audit /></Layout> : <Navigate to="/login" replace />} />
        <Route path="*" element={<Navigate to={user ? '/inventory' : '/login'} replace />} />
      </Routes>
    </BrowserRouter>
  );
}
