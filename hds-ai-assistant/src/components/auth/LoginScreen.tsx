import React, { useState } from 'react';
import { useApp } from '../../context/AppContext';
import {
  Lock,
  Mail,
  AlertCircle,
  ArrowRight,
  Loader2,
  Info,
  Eye,
  EyeOff,
} from 'lucide-react';

/**
 * Màn hình đăng nhập chính thức (22/09/2026). Trước đó có dãy nút "Điền nhanh
 * email tài khoản mẫu" liệt kê 5 tài khoản demo — tiện lúc thử nghiệm nhưng
 * đưa vào vận hành thì nó bày sẵn danh sách email cho người ngoài dò mật
 * khẩu. Đã bỏ hẳn; tài khoản thật do quản trị tạo ở Quản trị → Người dùng.
 */
export const LoginScreen: React.FC = () => {
  const { login, showToast, isMockMode } = useApp();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) {
      setErrorMessage('Vui lòng nhập đầy đủ email và mật khẩu.');
      return;
    }

    setIsLoading(true);
    setErrorMessage(null);

    try {
      await login(email.trim(), password);
      showToast('Đăng nhập thành công. Chào mừng bạn đến với HDS AI.', 'success');
    } catch (err: any) {
      setErrorMessage(err?.message || 'Không đăng nhập được. Vui lòng thử lại.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-hds-navy-dark dark:bg-slate-950 text-slate-900 dark:text-slate-100 flex items-center justify-center p-4 font-sans">
      <div className="w-full max-w-md space-y-6 py-8">
        {/* Thương hiệu */}
        <div className="flex items-center justify-center gap-3">
          <span className="grid place-items-center w-12 h-12 rounded-xl bg-white text-hds-navy text-base font-black tracking-tight">
            HDS
          </span>
          <div>
            <h1 className="text-lg font-bold text-white">Công ty Luật HDS</h1>
            <p className="text-sm text-blue-200">Trợ lý AI và tra cứu tri thức pháp lý</p>
          </div>
        </div>

        {/* Khung đăng nhập */}
        <div className="bg-white dark:bg-slate-900 dark:border dark:border-slate-800 rounded-2xl p-6 sm:p-8 shadow-2xl space-y-5">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-lg font-bold">Đăng nhập</h2>
            {isMockMode && (
              <span className="text-xs bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200 px-2 py-0.5 rounded font-semibold shrink-0">
                Dữ liệu giả lập
              </span>
            )}
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="p-3 bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-900 rounded-xl text-red-800 dark:text-red-200 text-xs flex items-start gap-2.5 animate-shake"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-px" />
              <span className="font-semibold">{errorMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4 text-xs">
            <div className="space-y-1">
              <label htmlFor="login-email" className="block font-semibold text-slate-700 dark:text-slate-300">
                Email tài khoản
              </label>
              <div className="relative flex items-center">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 pointer-events-none" />
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="ten.ban@hdslaw.vn"
                  className="w-full pl-9 pr-3 py-2.5 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-hds-blue focus:ring-2 focus:ring-hds-blue/25 transition-colors"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label htmlFor="login-password" className="block font-semibold text-slate-700 dark:text-slate-300">
                Mật khẩu
              </label>
              <div className="relative flex items-center">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 pointer-events-none" />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-9 pr-10 py-2.5 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-hds-blue focus:ring-2 focus:ring-hds-blue/25 transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-2 p-1.5 text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200 transition-colors"
                  aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="nut nut-chinh w-full !min-h-11 !text-sm"
            >
              {isLoading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Đang xác thực…</span>
                </>
              ) : (
                <>
                  <span>Đăng nhập</span>
                  <ArrowRight />
                </>
              )}
            </button>
          </form>

          <div className="pt-4 border-t border-slate-200 dark:border-slate-800">
            <div className="flex items-start gap-2 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
              <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>
                Tài khoản do quản trị viên của HDS cấp. Quên mật khẩu hoặc chưa có tài khoản:
                liên hệ quản trị viên để được cấp lại — hệ thống không có tự phục vụ.
              </span>
            </div>
          </div>
        </div>

        <p className="text-xs text-blue-200/80 text-center">
          © {new Date().getFullYear()} HDS Law Firm
        </p>
      </div>
    </div>
  );
};
