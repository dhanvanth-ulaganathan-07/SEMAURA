import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth';

const SEMESTERS = ['1','2','3','4','5','6','7','8'];

export default function SignUp() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: '', semester: '1', college: '', department: '', email: '',
    password: '', confirmPassword: '', passwordHint: ''
  });
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  if (user) return <Navigate to="/dashboard" replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const u = await register({
        name: form.name, semester: form.semester, college: form.college,
        department: form.department, email: form.email, password: form.password,
        confirmPassword: form.confirmPassword, passwordHint: form.passwordHint
      });
      navigate('/dashboard', { replace: true });
    } catch (err: any) {
      setError(err?.message || 'Registration failed');
    } finally {
      setLoading(false);
    }
  }

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <h1 className="display">Sign Up</h1>
        <form onSubmit={submit} className="auth-form">
          <input placeholder="Full name" value={form.name} onChange={(e) => set('name', e.target.value)} required />
          <select value={form.semester} onChange={(e) => set('semester', e.target.value)}>
            {SEMESTERS.map((s) => <option key={s} value={s}>Semester {s}</option>)}
          </select>
          <input placeholder="College" value={form.college} onChange={(e) => set('college', e.target.value)} required />
          <input placeholder="Department" value={form.department} onChange={(e) => set('department', e.target.value)} required />
          <input placeholder="Email" value={form.email} onChange={(e) => set('email', e.target.value)} required />
          <div className="password-row">
            <input type={showPassword ? 'text' : 'password'} placeholder="Password" value={form.password} onChange={(e) => set('password', e.target.value)} required />
            <button type="button" onClick={() => setShowPassword((v) => !v)}>{showPassword ? 'Hide' : 'Show'}</button>
          </div>
          <input type="password" placeholder="Confirm password" value={form.confirmPassword} onChange={(e) => set('confirmPassword', e.target.value)} required />
          <input placeholder="Password hint" value={form.passwordHint} onChange={(e) => set('passwordHint', e.target.value)} required />
          <button type="submit" disabled={loading}>{loading ? 'Creating...' : 'Create Account'}</button>
          {error && <p className="error">{error}</p>}
        </form>
        <Link to="/login">Back to Login</Link>
      </div>
    </div>
  );
}