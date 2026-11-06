import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CircleHelp } from 'lucide-react';

export interface XacNhanOptions {
  /** Chữ trên nút đồng ý. Nên là động từ của việc sắp làm ("Xoá", "Thu hồi"), không phải "OK". */
  nutXacNhan?: string;
  /** Việc khó hoặc không hoàn tác được: nút đỏ, con trỏ đứng sẵn ở nút Huỷ. */
  nguyHiem?: boolean;
}

interface YeuCau extends XacNhanOptions {
  tieuDe: string;
  noiDung: string;
  traLoi: (dongY: boolean) => void;
}

let moHop: ((yeuCau: YeuCau) => void) | null = null;

/**
 * Thay window.confirm bằng hộp của HDS, gọi từ hàm async:
 *   if (!(await xacNhan('Xoá bộ này?\n\nKhông hoàn tác được.', { nutXacNhan: 'Xoá', nguyHiem: true }))) return;
 * Dòng đầu của câu hỏi là tiêu đề, phần sau là diễn giải.
 */
export function xacNhan(cauHoi: string, options: XacNhanOptions = {}): Promise<boolean> {
  const [tieuDe, ...phanCon] = cauHoi.split('\n');
  return new Promise((resolve) => {
    // Chưa gắn XacNhanHost thì vẫn phải hỏi: việc nguy hiểm không được tự chạy.
    if (!moHop) {
      resolve(window.confirm(cauHoi));
      return;
    }
    moHop({ ...options, tieuDe, noiDung: phanCon.join('\n').trim(), traLoi: resolve });
  });
}

/** Gắn một lần ở gốc ứng dụng. */
export const XacNhanHost: React.FC = () => {
  const [yeuCau, setYeuCau] = useState<YeuCau | null>(null);
  const dangMo = useRef<YeuCau | null>(null);
  const nutHuy = useRef<HTMLButtonElement>(null);
  const nutDongY = useRef<HTMLButtonElement>(null);
  const truocDo = useRef<HTMLElement | null>(null);

  const dong = useCallback((dongY: boolean) => {
    dangMo.current?.traLoi(dongY);
    dangMo.current = null;
    setYeuCau(null);
    truocDo.current?.focus?.();
  }, []);

  useEffect(() => {
    moHop = (moi) => {
      // Hai câu hỏi chồng nhau: câu cũ coi như không đồng ý.
      dangMo.current?.traLoi(false);
      truocDo.current = document.activeElement as HTMLElement | null;
      dangMo.current = moi;
      setYeuCau(moi);
    };
    return () => {
      moHop = null;
    };
  }, []);

  useEffect(() => {
    if (!yeuCau) return;
    (yeuCau.nguyHiem ? nutHuy : nutDongY).current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        dong(false);
      } else if (e.key === 'Tab') {
        // Chỉ có hai nút: Tab đổi qua lại, không lọt ra trang phía sau.
        e.preventDefault();
        const dangOHuy = document.activeElement === nutHuy.current;
        (dangOHuy ? nutDongY : nutHuy).current?.focus();
      }
    };
    document.addEventListener('keydown', onKey, true);
    return () => document.removeEventListener('keydown', onKey, true);
  }, [yeuCau, dong]);

  if (!yeuCau) return null;
  const Icon = yeuCau.nguyHiem ? AlertTriangle : CircleHelp;

  return (
    <div
      className="fixed inset-0 z-[70] bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4 animate-fade-in"
      onClick={() => dong(false)}
      role="presentation"
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="xac-nhan-tieu-de"
        aria-describedby={yeuCau.noiDung ? 'xac-nhan-noi-dung' : undefined}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md max-h-[90vh] overflow-y-auto bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4 animate-pop-in"
      >
        <div className="flex items-start gap-3">
          <span
            className={`p-2 rounded-xl shrink-0 ${
              yeuCau.nguyHiem
                ? 'bg-red-50 dark:bg-red-950 text-hds-red dark:text-red-400'
                : 'bg-hds-soft dark:bg-slate-800 text-hds-navy dark:text-blue-300'
            }`}
          >
            <Icon className="w-5 h-5" />
          </span>
          <div className="min-w-0 space-y-1.5">
            <h4 id="xac-nhan-tieu-de" className="font-bold text-sm text-slate-900 dark:text-slate-100 break-words">
              {yeuCau.tieuDe}
            </h4>
            {yeuCau.noiDung && (
              <p id="xac-nhan-noi-dung" className="text-xs leading-relaxed text-slate-600 dark:text-slate-300 break-words whitespace-pre-line">
                {yeuCau.noiDung}
              </p>
            )}
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <button
            ref={nutHuy}
            type="button"
            onClick={() => dong(false)}
            className="px-4 py-2 rounded-xl text-xs font-semibold border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            Huỷ
          </button>
          <button
            ref={nutDongY}
            type="button"
            onClick={() => dong(true)}
            className={`px-4 py-2 rounded-xl text-xs font-bold text-white transition-colors ${
              yeuCau.nguyHiem ? 'bg-hds-red hover:bg-red-700' : 'bg-hds-navy hover:bg-hds-navy-light'
            }`}
          >
            {yeuCau.nutXacNhan || 'Đồng ý'}
          </button>
        </div>
      </div>
    </div>
  );
};
