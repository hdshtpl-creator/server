import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as api from '../../api';
import { useApp } from '../../context/AppContext';
import type { MethodTemplate } from '../../types';
import { SkillEditorModal, noiDungSkill } from '../common/SkillEditorModal';
import { Check, ChevronDown, ChevronUp, Loader2, Pencil, Plus, Search, Sparkles, X } from 'lucide-react';

/**
 * Nút "Skill" dưới khung Kiểm tra pháp lý (24/11/2026): chọn một quy trình HDS tự
 * soạn để AI đọc và làm theo trong các lượt gửi sau đó. Khác ô tích "Mẫu phương
 * pháp" ở tab Hội thoại AI — ở đó hệ thống tự đoán mẫu, ở đây áp ĐÚNG skill đã chọn.
 *
 * Ai cũng chọn được; thêm/sửa chỉ người có quyền duyệt (khớp require_reviewer).
 */
interface Props {
  selected: MethodTemplate | null;
  onSelect: (skill: MethodTemplate | null) => void;
  disabled?: boolean;
  /** Lớp CSS của nút, để khớp hàng công cụ nơi đặt nó. */
  nutClass: string;
}

export const SkillPicker: React.FC<Props> = ({ selected, onSelect, disabled, nutClass }) => {
  const { currentUser, showToast } = useApp();
  const duocSua = currentUser?.role === 'admin' || Boolean(currentUser?.can_review);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<MethodTemplate[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  /** undefined = đóng; null = thêm mới. */
  const [dangSoan, setDangSoan] = useState<MethodTemplate | null | undefined>(undefined);
  const khung = useRef<HTMLDivElement>(null);

  // Nạp lại MỖI lần mở: skill vừa được thêm/gỡ ở Quản trị hay bởi người khác.
  const load = async () => {
    setError(null);
    try {
      const ds = ((await api.getMethods()) || []).filter((m) => m.approved);
      setItems(ds);
      setLoaded(true);
      if (selected) {
        const moi = ds.find((m) => m.id === selected.id);
        if (!moi) {
          onSelect(null);
          showToast(`Skill «${selected.case_type}» đã bị gỡ nên được bỏ chọn.`, 'info');
        } else if (moi.case_type !== selected.case_type) {
          onSelect(moi);
        }
      }
    } catch (err: any) {
      setError(err?.message || 'Không tải được danh sách skill.');
    }
  };

  useEffect(() => {
    if (open) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const ngoai = (e: MouseEvent) => {
      // Hộp soạn và hộp xác nhận nằm ngoài khung (portal) — bấm trong đó không
      // phải là bấm ra ngoài.
      if (dangSoan === undefined && khung.current && !khung.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', ngoai);
    return () => document.removeEventListener('mousedown', ngoai);
  }, [open, dangSoan]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (m) => m.case_type.toLowerCase().includes(q) || noiDungSkill(m).toLowerCase().includes(q)
    );
  }, [items, search]);

  return (
    // Màn hẹp: hàng công cụ là lưới hai cột, một cột không đủ chỗ cho tên skill
    // cùng nút bỏ chọn (nút ✕ đè sang "Chọn file mẫu") → chiếm cả hàng.
    <div className="relative min-w-0 col-span-2 sm:col-span-1" ref={khung}>
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          disabled={disabled}
          aria-expanded={open}
          title="Chọn skill — quy trình HDS tự soạn để AI đọc và làm theo"
          className={`${nutClass} min-w-0 flex-1 sm:flex-none ${
            selected ? '!bg-amber-50 dark:!bg-amber-950/50 !text-amber-900 dark:!text-amber-200 !border-amber-300 dark:!border-amber-800' : ''
          }`}
        >
          <Sparkles className="w-3.5 h-3.5 text-hds-gold shrink-0" />
          {selected ? (
            <span className="min-w-0 sm:max-w-[240px] truncate">Skill: {selected.case_type}</span>
          ) : (
            'Chọn skill'
          )}
          {open ? <ChevronUp className="w-3.5 h-3.5 shrink-0" /> : <ChevronDown className="w-3.5 h-3.5 shrink-0" />}
        </button>
        {selected && (
          <button
            type="button"
            onClick={() => {
              onSelect(null);
              setOpen(false);
            }}
            disabled={disabled}
            aria-label={`Bỏ chọn skill ${selected.case_type}`}
            title="Bỏ chọn skill"
            className="p-1 rounded-lg text-slate-500 dark:text-slate-400 hover:text-red-600 hover:bg-slate-200 dark:hover:bg-slate-800 disabled:opacity-50"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {open && (
        <div
          onKeyDown={(e) => {
            if (e.key === 'Escape') setOpen(false);
          }}
          className="absolute bottom-full mb-2 left-0 w-[92vw] sm:w-[480px] max-h-[60vh] flex flex-col bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl shadow-lg z-30 animate-fade-in"
        >
          <div className="p-2 flex items-center gap-2">
            <div className="flex-1 flex items-center gap-2 px-2 py-1.5 bg-hds-soft dark:bg-slate-800 rounded-lg">
              <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => {
                  // Enter ở ô tìm KHÔNG được gửi form chat bên ngoài.
                  if (e.key === 'Enter') e.preventDefault();
                }}
                placeholder="Tìm skill…"
                aria-label="Tìm skill"
                className="flex-1 min-w-0 bg-transparent text-xs focus:outline-none dark:text-slate-100"
              />
            </div>
            {duocSua && (
              <button
                type="button"
                onClick={() => setDangSoan(null)}
                className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-hds-navy text-white text-xs font-bold hover:bg-hds-navy-light"
              >
                <Plus className="w-3.5 h-3.5 text-hds-gold" />
                Thêm skill
              </button>
            )}
          </div>

          <div className="px-2 pb-2 overflow-y-auto">
            {error ? (
              <p className="p-3 text-xs text-red-600 dark:text-red-400">{error}</p>
            ) : !loaded ? (
              <div className="flex items-center gap-2 p-3 text-xs text-slate-500 dark:text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin" /> Đang nạp skill…
              </div>
            ) : filtered.length === 0 ? (
              <p className="p-3 text-xs text-slate-600 dark:text-slate-400">
                {items.length > 0
                  ? 'Không có skill nào khớp.'
                  : duocSua
                    ? 'Chưa có skill nào. Bấm "Thêm skill" để viết quy trình hoặc đọc từ tệp .md, .txt, .docx.'
                    : 'Chưa có skill nào. Nhờ quản trị hoặc người có quyền duyệt thêm giúp.'}
              </p>
            ) : (
              <ul className="space-y-0.5">
                {filtered.map((m) => {
                  const dangChon = selected?.id === m.id;
                  return (
                    <li key={m.id} className="flex items-stretch gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          onSelect(dangChon ? null : m);
                          setOpen(false);
                        }}
                        aria-pressed={dangChon}
                        className={`flex-1 min-w-0 text-left px-2.5 py-2 rounded-lg text-xs transition-colors ${
                          dangChon
                            ? 'bg-hds-navy text-white'
                            : 'hover:bg-hds-soft dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200'
                        }`}
                      >
                        <span className="font-semibold flex items-center gap-1.5">
                          {dangChon && <Check className="w-3.5 h-3.5 text-hds-gold shrink-0" />}
                          <span className="truncate">{m.case_type}</span>
                        </span>
                        <span className={`block truncate ${dangChon ? 'text-slate-200' : 'text-slate-600 dark:text-slate-400'}`}>
                          {noiDungSkill(m).replace(/\s+/g, ' ').slice(0, 140)}
                        </span>
                      </button>
                      {duocSua && (
                        <button
                          type="button"
                          onClick={() => setDangSoan(m)}
                          aria-label={`Sửa skill ${m.case_type}`}
                          title="Sửa skill"
                          className="shrink-0 self-center p-2 rounded-lg text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 hover:bg-hds-soft dark:hover:bg-slate-800"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      )}

      {dangSoan !== undefined && (
        <SkillEditorModal
          skill={dangSoan}
          onClose={() => setDangSoan(undefined)}
          onSaved={(s) => {
            const themMoi = dangSoan === null;
            setDangSoan(undefined);
            // Thêm xong là dùng luôn; sửa skill đang chọn thì cập nhật tên trên nút.
            if (themMoi || selected?.id === s.id) onSelect(s);
            if (themMoi) setOpen(false);
            else void load();
          }}
        />
      )}
    </div>
  );
};
