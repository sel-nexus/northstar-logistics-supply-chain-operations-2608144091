import type { ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import type { User } from '../types';

/** Frame the working screen with identity and sign-out controls. */
export function Layout({ user, onSignOut, children }: { user: User; onSignOut: () => void; children: ReactNode }) {
  const path = useLocation().pathname;
  const section = path.startsWith('/orders') ? 'Orders'
    : path.startsWith('/suppliers') ? 'Suppliers'
    : path.startsWith('/shipments') ? 'Shipments'
    : path.startsWith('/warehouses') ? 'Warehouses'
    : path.startsWith('/audit') ? 'Audit' : 'Inventory';
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">✦</span>
          <span>
            northstar<small>LOGISTICS</small>
          </span>
        </div>
        <div className="nav-label">WORKSPACE</div>
        <style>{`
          .workspace-nav a { display: flex; align-items: center; gap: 10px; padding: 12px; color: white; border-radius: 7px; font-size: 14px; }
          .workspace-nav a[aria-current="page"] { background: #2b5759; font-weight: 700; }
          @media (max-width: 900px) {
            .workspace-nav a { justify-content: center; padding: 12px 0; }
            .workspace-nav .nav-text { display: none; }
          }
        `}</style>
        <nav aria-label="Workspace navigation" className="workspace-nav">
          <NavLink to="/inventory" aria-label="Inventory" title="Inventory">
            <span aria-hidden="true">▦</span>
            <span className="nav-text">Inventory</span>
          </NavLink>
          <NavLink to="/suppliers" aria-label="Suppliers" title="Suppliers">
            <span aria-hidden="true">◇</span>
            <span className="nav-text">Suppliers</span>
          </NavLink>
          <NavLink to="/orders" aria-label="Orders" title="Orders">
            <span aria-hidden="true">▤</span>
            <span className="nav-text">Orders</span>
          </NavLink>
          <NavLink to="/shipments" aria-label="Shipments" title="Shipments">
            <span aria-hidden="true">▣</span>
            <span className="nav-text">Shipments</span>
          </NavLink>
          <NavLink to="/warehouses" aria-label="Warehouses" title="Warehouses">
            <span aria-hidden="true">▥</span>
            <span className="nav-text">Warehouses</span>
          </NavLink>
          <NavLink to="/audit" aria-label="Audit" title="Audit">
            <span aria-hidden="true">≡</span>
            <span className="nav-text">Audit</span>
          </NavLink>
        </nav>
        <div className="sidebar-foot">
          OPERATIONS PLATFORM
          <br />
          <strong>Warehouse workspace</strong>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span>
            Operations <span className="crumb">/</span> <strong>{section}</strong>
          </span>
          <div className="user-controls">
            <span className="avatar">
              {user.name
                .split(' ')
                .map((part) => part[0])
                .join('')}
            </span>
            <span className="user-name">
              {user.name}
              <small>{user.role}</small>
            </span>
            <button className="text-button" onClick={onSignOut}>
              Sign out
            </button>
          </div>
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
