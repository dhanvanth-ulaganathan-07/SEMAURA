import React, { createContext, useContext, useEffect, useState } from 'react';
import { api } from './api';
import { useStore } from './store';

export interface AuthUser {
  id: string;
  name: string;
  email: string;
  role: string;
  semester?: string;
  mustChangePassword: boolean;
}

interface AuthValue {
  user: AuthUser | null;
  loading: boolean;
  login: (identifier: string, password: string) => Promise<AuthUser>;
  register: (data: any) => Promise<AuthUser>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

function profileSeedFromUser(user: any) {
  const sem = String(user?.semester ?? '').trim();
  return {
    name: String(user?.name ?? '').trim(),
    programme: '',
    semester: sem
      ? sem.toLowerCase().startsWith('semester')
        ? sem
        : `Semester ${sem}`
      : '',
  };
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const { reset } = useStore();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  async function refresh() {
    try {
      const res: any = await api.getMe();
      setUser(res.user);
      void reset(profileSeedFromUser(res.user));
    } catch (err: any) {
      setUser(null);
      void reset();
      if (err?.code === 'account_blocked') {
        window.sessionStorage.setItem(
          'semaura.blockedMessage',
          err?.message ||
            'Your account has been blocked by the administrator due to suspected illegal activity or a violation of platform policies. You cannot access SEMAURA at this time. Please contact the administrator for further clarification.'
        );
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { refresh(); }, []);

  useEffect(() => {
    function handleInvalidated(event: Event) {
      const code = (event as CustomEvent)?.detail?.code;
      setUser(null);
      void reset();
      if (code === 'account_blocked') {
        window.sessionStorage.setItem(
          'semaura.blockedMessage',
          'Your account has been blocked by the administrator due to suspected illegal activity or a violation of platform policies. You cannot access SEMAURA at this time. Please contact the administrator for further clarification.'
        );
      }
    }
    window.addEventListener('semaura:auth-invalidated', handleInvalidated);
    return () => window.removeEventListener('semaura:auth-invalidated', handleInvalidated);
  }, [reset]);

  async function login(identifier: string, password: string) {
    const res: any = await api.login(identifier, password);
    setUser(res.user);
    void reset(profileSeedFromUser(res.user));
    return res.user;
  }

  async function register(data: any) {
    const res: any = await api.register(data);
    setUser(res.user);
    void reset(profileSeedFromUser(res.user));
    return res.user;
  }

  async function logout() {
    try { await api.logout(); } catch {}
    setUser(null);
    void reset();
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}