import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Lock, ShieldCheck, Warehouse } from 'lucide-react';
import { extractApiError } from '../api/client';
import { getDefaultRouteForRole, useAuth } from '../context/AuthContext';

const DEMO_ACCOUNTS = [
  { username: 'storekeeper', role: 'Storekeeper', desc: 'GRN & QR Gate Pass Issue' },
  { username: 'engineer', role: 'Site Engineer', desc: 'QR Confirm & Dispute' },
  { username: 'auditor', role: 'Auditor', desc: 'Blind Cycle Counts' },
  { username: 'manager', role: 'Inv. Manager', desc: 'Variances & Disputes' },
  { username: 'director', role: 'Director', desc: 'Executive KPIs & Ledger' },
  { username: 'admin', role: 'Admin', desc: 'Full System Access' },
];

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const profile = await login(username.trim(), password);
      navigate(getDefaultRouteForRole(profile.role), { replace: true });
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (u: string) => {
    setUsername(u);
    setPassword('DemoPass123!');
    setError(null);
  };

  return (
    <div className="min-h-screen bg-slate-900 flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <div className="mx-auto w-14 h-14 rounded-2xl bg-amber-500 text-slate-950 flex items-center justify-center shadow-lg">
          <Warehouse className="w-8 h-8" />
        </div>
        <h1 className="mt-4 text-2xl font-extrabold text-white tracking-tight">
          SiteStock Control &amp; Blind Audit
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Deterministic Warehouse Ledger &amp; Two-Party Handoff Suite
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-white rounded-2xl shadow-xl p-6 sm:p-8 border border-slate-200">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                {error}
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                Username
              </label>
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. storekeeper"
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-amber-500"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-amber-500"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold py-2.5 px-4 text-sm transition"
            >
              <Lock className="w-4 h-4" />
              {submitting ? 'Signing in...' : 'Sign In'}
            </button>
          </form>

          <div className="mt-6 pt-5 border-t border-slate-200">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">
              <ShieldCheck className="w-4 h-4 text-amber-600" />
              Demo Role Quick-Fill (Password: DemoPass123!)
            </div>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => fillDemo(acc.username)}
                  className="text-left rounded-xl border border-slate-200 hover:border-amber-400 hover:bg-amber-50/60 px-3 py-2 transition"
                >
                  <div className="text-xs font-bold text-slate-900">{acc.role}</div>
                  <div className="text-[11px] text-slate-500 truncate">{acc.desc}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
