// Tài khoản ở chân menu trái (24/11/2026): tên, vai, đổi mật khẩu, đăng xuất. Trước đó các việc
// này nằm hai nơi — hộp ở góc phải thanh trên và hàng "Đăng xuất" ở chân menu.
import React, { useCallback, useRef, useState } from 'react';
import { ChevronsUpDown, KeyRound, LogOut } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { ROLE_META } from '../../constants';
import { HopNoi } from './HopNoi';

/** Chữ cái đầu của họ và của tên: "Nguyễn Văn An" → "NA". */
const chuDau = (ten: string) => {
  const t = ten.trim().split(/\s+/).filter(Boolean);
  if (!t.length) return '?';
  return ((t.length > 1 ? t[0][0] : '') + t[t.length - 1][0]).toUpperCase();
};

export const TaiKhoan: React.FC<{ onDoiMatKhau: () => void }> = ({ onDoiMatKhau }) => {
  const { currentUser, logout } = useApp();
  const [mo, setMo] = useState(false);
  const nut = useRef<HTMLButtonElement>(null);
  const dong = useCallback(() => setMo(false), []);

  const ten = currentUser?.full_name || 'Người dùng';
  const vai = ROLE_META[currentUser?.role as keyof typeof ROLE_META]?.label || currentUser?.role || '';
  // Tài khoản khách: hiện TÊN HỒ SƠ KHÁCH thay cho tên vai — người dùng (và người ngồi
  // cạnh) thấy ngay đang mở cổng của khách nào.
  const phu = currentUser?.client_name || vai;

  return (
    <div className="hsb-tk">
      <button
        ref={nut}
        type="button"
        id="nav-tai-khoan"
        className="hsb-tk-btn"
        aria-haspopup="menu"
        aria-expanded={mo}
        onClick={() => setMo((v) => !v)}
      >
        <span className="hsb-tk-chu" aria-hidden="true">
          {chuDau(ten)}
        </span>
        <span className="hsb-ws-t">
          <b>{ten}</b>
          <small>{phu}</small>
        </span>
        <ChevronsUpDown className="hsb-ws-chev" strokeWidth={1.75} aria-hidden="true" />
      </button>
      {mo && nut.current && (
        <HopNoi nut={nut.current} nhan="Tài khoản" rongTheoNut onClose={dong}>
          <div className="hsb-tk-dau">
            <b>{ten}</b>
            <small>{currentUser?.email || `Mã tài khoản: ${currentUser?.id ?? '—'}`}</small>
            <small>
              {vai}
              {currentUser?.can_review ? ' · có quyền duyệt' : ''}
            </small>
          </div>
          <button
            type="button"
            role="menuitem"
            className="hsb-pop-i"
            onClick={() => {
              setMo(false);
              onDoiMatKhau();
            }}
          >
            <KeyRound className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
            <span className="hsb-label">Đổi mật khẩu</span>
          </button>
          <button type="button" role="menuitem" className="hsb-pop-i is-nguy" onClick={logout}>
            <LogOut className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
            <span className="hsb-label">Đăng xuất</span>
          </button>
        </HopNoi>
      )}
    </div>
  );
};
