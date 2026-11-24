// Hộp nổi nhỏ của menu trái (việc với hội thoại, tài khoản). Dựng qua portal ở <body> và đặt
// toạ độ cố định theo nút mở: danh sách hội thoại, chân menu đều cuộn (overflow) và ngăn kéo màn
// hẹp có transform, hộp đặt ngay bên trong sẽ bị cắt hoặc trượt theo.
import React, { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { createPortal } from 'react-dom';

export function HopNoi({
  nut,
  nhan,
  rongTheoNut = false,
  onClose,
  children,
}: {
  /** Nút đã mở hộp — để đặt toạ độ và trả lại con trỏ khi đóng bằng Esc. */
  nut: HTMLElement;
  nhan: string;
  rongTheoNut?: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const hop = useRef<HTMLDivElement>(null);
  const [viTri, setViTri] = useState<CSSProperties>({ visibility: 'hidden', top: 0, left: 0 });

  useLayoutEffect(() => {
    const r = nut.getBoundingClientRect();
    const h = hop.current?.offsetHeight ?? 0;
    const w = rongTheoNut ? r.width : hop.current?.offsetWidth ?? 180;
    // Thiếu chỗ phía dưới thì mở lên trên; không để tràn mép phải.
    const duoi = r.bottom + 4 + h <= window.innerHeight - 8;
    setViTri({
      top: duoi ? r.bottom + 4 : Math.max(8, r.top - 4 - h),
      left: Math.max(8, Math.min(rongTheoNut ? r.left : r.right - w, window.innerWidth - w - 8)),
      ...(rongTheoNut ? { width: r.width } : {}),
    });
  }, [nut, rongTheoNut]);

  // Đưa con trỏ vào mục đầu SAU khi hộp hiện ra — focus lúc còn visibility:hidden là không ăn.
  const hien = viTri.visibility !== 'hidden';
  useEffect(() => {
    if (hien) hop.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus({ preventScroll: true });
  }, [hien]);

  useEffect(() => {
    const ngoai = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!hop.current?.contains(t) && !nut.contains(t)) onClose();
    };
    const phim = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
        nut.focus();
        return;
      }
      if (e.key === 'Tab') {
        onClose();
        return;
      }
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      const ds = [...(hop.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
      if (!ds.length) return;
      e.preventDefault();
      const i = ds.indexOf(document.activeElement as HTMLElement);
      ds[(i + (e.key === 'ArrowDown' ? 1 : -1) + ds.length) % ds.length]?.focus();
    };
    const cuon = (e: Event) => {
      if (!hop.current?.contains(e.target as Node)) onClose();
    };
    document.addEventListener('pointerdown', ngoai);
    document.addEventListener('keydown', phim, true);
    window.addEventListener('resize', onClose);
    document.addEventListener('scroll', cuon, true);
    return () => {
      document.removeEventListener('pointerdown', ngoai);
      document.removeEventListener('keydown', phim, true);
      window.removeEventListener('resize', onClose);
      document.removeEventListener('scroll', cuon, true);
    };
  }, [nut, onClose]);

  return createPortal(
    <div ref={hop} className="hsb-pop is-noi" role="menu" aria-label={nhan} style={viTri}>
      {children}
    </div>,
    document.body
  );
}
