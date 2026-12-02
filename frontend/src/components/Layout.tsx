import type { ReactNode } from 'react';
import type { User } from '../types';

/** Frame the working screen with identity and sign-out controls. */
export function Layout({ user, onSignOut, children }: { user: User; onSignOut: () => void; children: ReactNode }) {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">✦</span><span>northstar<small>LOGISTICS</small></span></div>
        <div className="nav-label">WORKSPACE</div>
        <div className="nav-active"><span aria-hidden="true">▦</span> Inventory</div>
        <div className="sidebar-foot">OPERATIONS PLATFORM<br /><strong>Warehouse workspace</strong></div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span>Operations <span className="crumb">/</span> <strong>Inventory</strong></span>
          <div className="user-controls"><span className="avatar">{user.name.split(' ').map(part => part[0]).join('')}</span><span className="user-name">{user.name}<small>{user.role}</small></span><button className="text-button" onClick={onSignOut}>Sign out</button></div>
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
