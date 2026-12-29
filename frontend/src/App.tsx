import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Layout } from './components/Layout';
import { AuthProvider, getDefaultRouteForRole, useAuth } from './context/AuthContext';
import { AuditReviewPage } from './pages/AuditReviewPage';
import { AuditorPage } from './pages/AuditorPage';
import { DashboardPage } from './pages/DashboardPage';
import { EngineerPage } from './pages/EngineerPage';
import { ItemsPage } from './pages/ItemsPage';
import { LedgerPage } from './pages/LedgerPage';
import { LoginPage } from './pages/LoginPage';
import { StorekeeperPage } from './pages/StorekeeperPage';
import { UserRole } from './types/inventory';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      retry: 1,
    },
  },
});

const ProtectedRoute: React.FC<{
  allowedRoles?: UserRole[];
  children: React.ReactNode;
}> = ({ allowedRoles, children }) => {
  const { user, isLoading, hasRole } = useAuth();
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
        Loading workspace...
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (allowedRoles && !hasRole(...allowedRoles)) {
    return <Navigate to={getDefaultRouteForRole(user.role)} replace />;
  }
  return <>{children}</>;
};

const RootRedirectOrDashboard: React.FC = () => {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER'].includes(user.role)) {
    return <DashboardPage />;
  }
  return <Navigate to={getDefaultRouteForRole(user.role)} replace />;
};

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Layout />
                </ProtectedRoute>
              }
            >
              <Route index element={<RootRedirectOrDashboard />} />
              <Route
                path="storekeeper"
                element={
                  <ProtectedRoute
                    allowedRoles={['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER', 'STOREKEEPER']}
                  >
                    <StorekeeperPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="engineer"
                element={
                  <ProtectedRoute allowedRoles={['ADMIN', 'SITE_ENGINEER']}>
                    <EngineerPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="auditor"
                element={
                  <ProtectedRoute allowedRoles={['ADMIN', 'AUDITOR']}>
                    <AuditorPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="audit-review"
                element={
                  <ProtectedRoute allowedRoles={['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER']}>
                    <AuditReviewPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="ledger"
                element={
                  <ProtectedRoute
                    allowedRoles={[
                      'ADMIN',
                      'DIRECTOR',
                      'INVENTORY_MANAGER',
                      'STOREKEEPER',
                      'SITE_ENGINEER',
                    ]}
                  >
                    <LedgerPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="items"
                element={
                  <ProtectedRoute
                    allowedRoles={['ADMIN', 'DIRECTOR', 'INVENTORY_MANAGER', 'STOREKEEPER']}
                  >
                    <ItemsPage />
                  </ProtectedRoute>
                }
              />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
};

export default App;
