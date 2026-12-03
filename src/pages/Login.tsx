import { useEffect, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth';

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [hint, setHint] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const message = window.sessionStorage.getItem('semaura.blockedMessage');
    if (message) {
      setError(message);
      window.sessionStorage.removeItem('semaura.blockedMessage');
    }
  }, []);

  if (user) return <Navigate to={user.role === 'admin' ? '/admin' : '/dashboard'} replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setHint('');
    setLoading(true);
    try {
      const u = await login(identifier, password);
      navigate(u.role === 'admin' ? '/admin' : '/dashboard', { replace: true });
    } catch (err: any) {
      const code = err?.code;
      if (code === 'invalid_password') {
        setHint(err?.details?.passwordHint || '');
        setError('Incorrect password.');
      } else {
        setError(err?.message || 'Login failed');
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <h1 className="display">SEMAURA</h1>
        <p className="muted">Sign in to your workspace</p>
        <form onSubmit={submit} className="auth-form">
          <input placeholder="Email or admin identifier" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required />
          <div className="password-row">
            <input type={showPassword ? 'text' : 'password'} placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            <button type="button" onClick={() => setShowPassword((v) => !v)}>{showPassword ? 'Hide' : 'Show'}</button>
          </div>
          <button type="submit" disabled={loading}>{loading ? 'Signing in...' : 'Login'}</button>
          {hint && <p className="hint">Hint: {hint}</p>}
          {error && <p className="error">{error}</p>}
        </form>
        <Link to="/signup">Sign Up</Link>
      </div>
    </div>
  );
}