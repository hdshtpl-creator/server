import React, { useState, useEffect, useMemo } from 'react';
import { useApp } from '../context/AppContext';
import { ROLE_META } from '../constants';
import { dungMenu, maTrang, timTrang } from './nav/navData';
import { BUILD_ID } from '../banMoi';
import * as api from '../api';
import { Server, Info, Sliders, CheckCircle2, StickyNote, Sun, Moon, Menu, X } from 'lucide-react';

const MOCK_MODE_ALLOWED = import.meta.env.DEV || import.meta.env.VITE_ENABLE_MOCK_MODE === 'true';

export const Header: React.FC<{ menuMo: boolean; onMoMenu: () => void }> = ({ menuMo, onMoMenu }) => {
  const {
    currentUser,
    activeView,
    adminTab,
    apiBaseUrl,
    apiBaseUrlEditable,
    setApiBaseUrl,
    isMockMode,
    setIsMockMode,
    isDarkMode,
    toggleDarkMode,
    showToast,
    activeConversation,
    notes,
    ghiChuMo,
    setGhiChuMo,
  } = useApp();

  const [showConfigModal, setShowConfigModal] = useState(false);
  const [tempUrl, setTempUrl] = useState(apiBaseUrl);

  useEffect(() => {
    setTempUrl(apiBaseUrl);
  }, [apiBaseUrl]);

  // Chỉ bản phát triển mới tới được đây (apiBaseUrlEditable). Nhận cả đường
  // dẫn tương đối như /api — đó chính là giá trị production dùng, bản trước
  // bắt buộc http(s):// nên không lưu lại được /api.
  const handleSaveConfig = () => {
    if (!apiBaseUrlEditable) return;
    const url = tempUrl.trim();
    if (!/^(https?:\/\/|\/)/i.test(url)) {
      showToast('Địa chỉ backend phải bắt đầu bằng http://, https:// hoặc / (đường dẫn tương đối).', 'error');
      return;
    }
    setApiBaseUrl(url);
    setShowConfigModal(false);
    showToast(`Đã lưu địa chỉ backend: ${url}`, 'success');
  };

  const handleResetConfig = () => {
    setApiBaseUrl('');
    setTempUrl(api.getDefaultApiBaseUrl());
    showToast(`Đã về địa chỉ mặc định: ${api.getDefaultApiBaseUrl()}`, 'success');
  };

  const role = ROLE_META[currentUser?.role as keyof typeof ROLE_META];
  // Hộp này chỉ có ở bản phát triển / bản demo bật giả lập (A11, 11/11/2026):
  // ở production nó từng lưu một địa chỉ đè VITE_API_BASE_URL vĩnh viễn. Bên
  // trong, ô địa chỉ chỉ hiện ở bản phát triển; bản demo chỉ còn công tắc giả lập.
  const canConfig =
    (apiBaseUrlEditable || MOCK_MODE_ALLOWED) && (currentUser?.role === 'admin' || isMockMode);

  // Điều hướng đã chuyển sang menu trái (24/11/2026); thanh trên chỉ còn tên trang
  // đang xem — lấy từ cùng danh sách mục của menu (navData) để không lệch tên.
  const trang = useMemo(
    () => timTrang(dungMenu(currentUser, null), maTrang(activeView, adminTab)),
    [currentUser, activeView, adminTab]
  );
  // Hội thoại AI: tên trang chính là tên cuộc trò chuyện đang mở (trước 24/11/2026 khung chat
  // có riêng một thanh thứ hai chỉ để ghi tên này).
  const muc = trang?.muc.label || (activeView === 'admin' ? 'Quản trị' : 'Hội thoại AI');
  const laChat = activeView === 'chat';
  const tenTrang = laChat ? activeConversation?.title || 'Cuộc trò chuyện mới' : muc;
  // Trong khu Trợ lý không ghi "Trợ lý /": menu trái đã cho biết đang ở khu nào.
  const duongTrang = laChat ? muc : (trang?.path || []).filter((x) => x !== 'Trợ lý').join(' / ');

  return (
    <>
      <header className="shrink-0 h-14 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100 px-3 sm:px-4 lg:px-6 flex items-center gap-3">
        {/* Mở menu trái — chỉ màn hẹp; máy tính thì menu luôn hiện */}
        <button
          id="nav-mo-menu"
          onClick={onMoMenu}
          className="xl:hidden w-10 h-10 -ml-1.5 grid place-items-center rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          aria-label="Mở menu"
          aria-expanded={menuMo}
          aria-controls="hds-menu-trai"
        >
          <Menu className="w-5 h-5" />
        </button>

        {/* Tên trang đang xem, một dòng. Các trang KHÔNG lặp lại tên này trong nội dung. */}
        <div className="min-w-0 flex-1 flex items-baseline gap-1">
          {duongTrang && (
            <p className="hidden md:block shrink-0 text-sm text-slate-500 dark:text-slate-400">
              {duongTrang} <span aria-hidden="true">/</span>
            </p>
          )}
          <h1 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-white truncate">
            {tenTrang}
          </h1>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {/* Hộp cấu hình kết nối — chỉ bản phát triển / bản demo */}
          {canConfig && (
            <button
              id="api-config-btn"
              onClick={() => setShowConfigModal(true)}
              className={`nut nut-nhat ${isMockMode ? 'text-amber-700 dark:text-amber-300' : ''}`}
              title="Cấu hình kết nối máy chủ"
            >
              <Server />
              <span className="hidden md:inline">{isMockMode ? 'Dữ liệu giả lập' : 'Kết nối'}</span>
            </button>
          )}

          {activeView === 'chat' && (
            <button
              id="ghi-chu-btn"
              type="button"
              onClick={() => setGhiChuMo(!ghiChuMo)}
              aria-pressed={ghiChuMo}
              className="nut nut-nhat"
              title={ghiChuMo ? 'Đóng ghi chú của tôi' : 'Mở ghi chú của tôi'}
              aria-label={`Ghi chú của tôi (${notes.length})`}
            >
              <StickyNote />
              <span className="hidden sm:inline">Ghi chú</span>
              {notes.length > 0 && <span className="tabular-nums opacity-70">{notes.length}</span>}
            </button>
          )}

          <button
            id="theme-toggle-btn"
            onClick={toggleDarkMode}
            className="nut nut-nhat"
            title={isDarkMode ? 'Chuyển sang chế độ sáng' : 'Chuyển sang chế độ tối'}
            aria-label={isDarkMode ? 'Chuyển sang chế độ sáng' : 'Chuyển sang chế độ tối'}
          >
            {isDarkMode ? <Sun /> : <Moon />}
          </button>
        </div>
      </header>

      {/* Cấu hình kết nối backend */}
      {showConfigModal && (
        <div
          className="fixed inset-0 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center z-50 p-4 animate-fade-in"
          onClick={() => setShowConfigModal(false)}
          role="presentation"
        >
          <div
            className="bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-700 w-full max-w-lg p-6 text-slate-800 dark:text-slate-100 animate-pop-in max-h-[90vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-labelledby="config-modal-title"
          >
            <div className="flex items-start justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="p-2 bg-hds-soft dark:bg-slate-800 text-hds-navy dark:text-blue-200 rounded-lg">
                  <Sliders className="w-5 h-5" />
                </div>
                <div>
                  <h3 id="config-modal-title" className="font-bold text-lg">
                    Cấu hình kết nối
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Backend FastAPI hoặc dữ liệu giả lập
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowConfigModal(false)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1"
                aria-label="Đóng"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              {apiBaseUrlEditable && (
              <div>
                <label
                  htmlFor="api-base-url"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1"
                >
                  Địa chỉ backend FastAPI
                </label>
                <div className="flex gap-2">
                  <input
                    id="api-base-url"
                    type="text"
                    value={tempUrl}
                    onChange={(e) => setTempUrl(e.target.value)}
                    placeholder={api.getDefaultApiBaseUrl()}
                    className="flex-1 min-w-0 px-3 py-2 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 rounded-lg focus:ring-2 focus:ring-hds-blue focus:outline-none font-mono text-xs"
                  />
                  <button
                    type="button"
                    onClick={handleResetConfig}
                    className="shrink-0 px-3 py-2 border border-slate-300 dark:border-slate-700 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                  >
                    Về mặc định
                  </button>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                  Mặc định{' '}
                  <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">
                    {api.getDefaultApiBaseUrl()}
                  </code>{' '}
                  (VITE_API_BASE_URL). Chỉ có ở bản phát triển. Mọi request đều tự đính kèm{' '}
                  <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">
                    Authorization: Bearer
                  </code>
                  .
                </p>
              </div>
              )}

              {(import.meta.env.DEV || import.meta.env.VITE_ENABLE_MOCK_MODE === 'true') && (
              <div className="p-3.5 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 flex items-center justify-between gap-3">
                <div>
                  <div className="font-semibold text-xs flex items-center gap-1.5">
                    <span>Chế độ dữ liệu giả lập</span>
                    {isMockMode && (
                      <span className="text-xs bg-hds-gold/20 text-amber-800 dark:text-amber-300 border border-hds-gold/40 px-1.5 py-0.5 rounded font-bold">
                        Đang bật
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Thử toàn bộ tính năng bằng dữ liệu mẫu khi backend chưa chạy.
                  </p>
                </div>
                <label className="relative inline-flex items-center cursor-pointer shrink-0">
                  <input
                    type="checkbox"
                    checked={isMockMode}
                    onChange={(e) => setIsMockMode(e.target.checked)}
                    className="sr-only peer"
                    aria-label="Bật chế độ dữ liệu giả lập"
                  />
                  <div className="w-11 h-6 bg-slate-300 dark:bg-slate-700 rounded-full peer peer-checked:bg-hds-navy peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-transform" />
                </label>
              </div>
              )}

              <div className="p-3 bg-hds-soft dark:bg-slate-800/60 border border-blue-200 dark:border-slate-700 rounded-lg text-xs text-hds-navy dark:text-blue-200 flex items-start gap-2">
                <Info className="w-4 h-4 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-semibold">Phiên đăng nhập hiện tại</p>
                  <p>
                    {currentUser?.full_name || 'Chưa xác định'} —{' '}
                    {role?.label || currentUser?.role || '—'} (mã{' '}
                    <span className="font-mono font-bold">{currentUser?.id ?? '—'}</span>).
                  </p>
                  <p className="text-xs opacity-80">
                    Backend xác thực bằng JWT, quyền hạn lấy từ token nên không thể đổi vai bằng
                    cách sửa header.
                  </p>
                  <p className="text-xs opacity-80">
                    Bản giao diện đang chạy:{' '}
                    <span className="font-mono font-bold">{BUILD_ID}</span> — khác với bản vừa
                    deploy thì bấm Ctrl+Shift+R để tải lại bỏ cache.
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-6 flex justify-end gap-2 pt-3 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={() => setShowConfigModal(false)}
                className="px-4 py-2 border border-slate-300 dark:border-slate-700 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
              >
                Đóng
              </button>
              {apiBaseUrlEditable && (
              <button
                onClick={handleSaveConfig}
                className="px-4 py-2 bg-hds-navy hover:bg-hds-navy-light text-white rounded-lg text-xs font-semibold shadow-sm flex items-center gap-1.5 transition-colors"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>Lưu thay đổi</span>
              </button>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
};
