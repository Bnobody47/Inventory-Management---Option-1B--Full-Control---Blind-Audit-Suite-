import React from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Boxes,
  ClipboardCheck,
  FileSpreadsheet,
  HardHat,
  LayoutDashboard,
  LogOut,
  PackageCheck,
  ShieldAlert,
  Warehouse as WarehouseIcon,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { UserRole } from '../types/inventory';

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
  roles: UserRole[];
}

const NAV_ITEMS: NavItem[] = [
  {
    to: '/',
    label: 'Dashboard',
    icon: <LayoutDashboard className="w-4 h-4" />,
    roles: ['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER'],
  },
  {
    to: '/storekeeper',
    label: 'Storekeeper',
    icon: <PackageCheck className="w-4 h-4" />,
    roles: ['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER', 'STOREKEEPER'],
  },
  {
    to: '/engineer',
    label: 'Site Confirm',
    icon: <HardHat className="w-4 h-4" />,
    roles: ['ADMIN', 'SITE_ENGINEER'],
  },
  {
    to: '/auditor',
    label: 'Blind Audit',
    icon: <ClipboardCheck className="w-4 h-4" />,
    roles: ['ADMIN', 'AUDITOR'],
  },
  {
    to: '/audit-review',
    label: 'Variances & Disputes',
    icon: <ShieldAlert className="w-4 h-4" />,
    roles: ['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER'],
  },
  {
    to: '/ledger',
    label: 'Stock Ledger',
    icon: <FileSpreadsheet className="w-4 h-4" />,
    roles: ['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER', 'STOREKEEPER', 'SITE_ENGINEER'],
  },
  {
    to: '/items',
    label: 'SKU Master',
    icon: <Boxes className="w-4 h-4" />,
    roles: ['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER', 'STOREKEEPER'],
  },
];

export const Layout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  if (!user) return null;

  const visibleNav = NAV_ITEMS.filter(
    (item) => user.role === 'ADMIN' || item.roles.includes(user.role)
  );

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-slate-50">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col md:fixed md:inset-y-0 bg-slate-900 text-slate-100">
        <div className="flex items-center gap-3 px-5 py-5 border-b border-slate-800">
          <div className="p-2 rounded-xl bg-amber-500 text-slate-950">
            <WarehouseIcon className="w-5 h-5" />
          </div>
          <div>
            <div className="font-bold text-sm tracking-wide">SiteStock Control</div>
            <div className="text-[11px] text-slate-400">Blind Audit &amp; Ledger v1</div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
          {visibleNav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition ${
                  isActive
                    ? 'bg-amber-500 text-slate-950 font-semibold shadow-sm'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              {item.icon}
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-4 border-t border-slate-800 bg-slate-950/40">
          <div className="flex items-center justify-between">
            <div className="min-w-0">
              <p className="text-sm font-semibold text-white truncate">{user.full_name}</p>
              <p className="text-xs text-amber-400 font-mono truncate">{user.role}</p>
            </div>
            <button
              onClick={handleLogout}
              className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              title="Sign out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile Top Header */}
      <header className="md:hidden sticky top-0 z-30 bg-slate-900 text-white px-4 py-3 flex items-center justify-between shadow-sm">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-amber-500 text-slate-950">
            <WarehouseIcon className="w-4 h-4" />
          </div>
          <div>
            <div className="font-bold text-sm leading-tight">SiteStock Control</div>
            <div className="text-[11px] text-amber-400 font-mono">
              {user.username} · {user.role}
            </div>
          </div>
        </div>
        <button
          onClick={handleLogout}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200"
        >
          <LogOut className="w-3.5 h-3.5" />
          Sign out
        </button>
      </header>

      {/* Main Content */}
      <main className="flex-1 md:pl-64 pb-20 md:pb-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <Outlet />
        </div>
      </main>

      {/* Mobile Bottom Nav */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-white border-t border-slate-200 flex justify-around py-1.5 px-1">
        {visibleNav.slice(0, 5).map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === '/'}
            className={({ isActive }) =>
              `flex flex-col items-center gap-0.5 px-2 py-1 rounded-lg text-[10px] font-medium ${
                isActive ? 'text-amber-600 font-semibold' : 'text-slate-500'
              }`
            }
          >
            {item.icon}
            <span className="truncate max-w-[64px]">{item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
};
