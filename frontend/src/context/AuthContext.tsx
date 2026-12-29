import React, { createContext, useContext, useEffect, useState } from 'react';
import { tokenStorage } from '../api/client';
import { authApi } from '../api/endpoints';
import { UserProfile, UserRole } from '../types/inventory';

interface AuthContextValue {
  user: UserProfile | null;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<UserProfile>;
  logout: () => void;
  hasRole: (...roles: UserRole[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function getDefaultRouteForRole(role: UserRole): string {
  switch (role) {
    case 'STOREKEEPER':
      return '/storekeeper';
    case 'SITE_ENGINEER':
      return '/engineer';
    case 'AUDITOR':
      return '/auditor';
    case 'ADMIN':
    case 'DIRECTOR':
    case 'INVENTORY_MANAGER':
    default:
      return '/';
  }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    const init = async () => {
      const token = tokenStorage.getAccess();
      if (!token) {
        setIsLoading(false);
        return;
      }
      try {
        const profile = await authApi.me();
        setUser(profile);
      } catch {
        tokenStorage.clear();
        setUser(null);
      } finally {
        setIsLoading(false);
      }
    };
    init();
  }, []);

  const login = async (username: string, password: string): Promise<UserProfile> => {
    const data = await authApi.login(username, password);
    tokenStorage.setTokens(data.access, data.refresh);
    setUser(data.user);
    return data.user;
  };

  const logout = () => {
    tokenStorage.clear();
    setUser(null);
  };

  const hasRole = (...roles: UserRole[]) => {
    if (!user) return false;
    if (user.role === 'ADMIN') return true;
    return roles.includes(user.role);
  };

  return (
    <AuthContext.Provider value={{ user, isLoading, login, logout, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
