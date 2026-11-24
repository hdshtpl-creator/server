// Ghi chú của tôi: bảng bên phải khung chat, mở bằng nút "Ghi chú" trên thanh tiêu đề
// (24/11/2026, trước đó nằm dưới đáy cột hội thoại và chỉ cao 38% cột). Từ 1280px là một cột
// cạnh khung chat; hẹp hơn thì phủ lên trên.
import React, { useState } from 'react';
import { CornerDownLeft, Loader2, Plus, Trash2, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { denTinNhan } from '../../utils/chung';

export const GhiChuPanel: React.FC = () => {
  const { notes, saveNote, removeNote, showToast, setGhiChuMo } = useApp();
  const [noiDung, setNoiDung] = useState('');
  const [dangLuu, setDangLuu] = useState(false);

  const luu = async () => {
    const t = noiDung.trim();
    if (!t || dangLuu) return;
    setDangLuu(true);
    try {
      await saveNote(t);
      setNoiDung('');
    } catch (err: any) {
      showToast(err?.message || 'Không lưu được ghi chú.', 'error');
    } finally {
      setDangLuu(false);
    }
  };

  const denGoc = (id: number) => {
    if (!denTinNhan(id)) {
      showToast('Đoạn này nằm ngoài phần đang hiển thị.', 'info');
      return;
    }
    // Màn hẹp: bảng đang phủ lên khung chat, đóng lại mới thấy đoạn vừa nhảy tới.
    if (!window.matchMedia('(min-width: 1280px)').matches) setGhiChuMo(false);
  };

  return (
    <>
      <div
        className="xl:hidden absolute inset-0 z-20 bg-slate-950/40 animate-fade-in"
        onClick={() => setGhiChuMo(false)}
        role="presentation"
      />
      <aside
        aria-label="Ghi chú của tôi"
        className="absolute inset-y-0 right-0 z-30 w-[min(20rem,88vw)] xl:static xl:z-auto xl:w-80 shrink-0 flex flex-col bg-slate-50 dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800"
      >
        <div className="flex items-center justify-between gap-2 pl-4 pr-2 h-12 shrink-0">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Ghi chú của tôi</h2>
          <button
            type="button"
            onClick={() => setGhiChuMo(false)}
            className="nut nut-nhat"
            aria-label="Đóng ghi chú"
            title="Đóng ghi chú"
          >
            <X />
          </button>
        </div>

        <div className="px-4 pb-3 shrink-0">
          <div className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 focus-within:border-hds-blue focus-within:ring-2 focus-within:ring-hds-blue/20">
            <textarea
              rows={2}
              value={noiDung}
              onChange={(e) => setNoiDung(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  void luu();
                }
              }}
              placeholder="Ghi nhanh điều cần nhớ…"
              aria-label="Nội dung ghi chú mới"
              className="block w-full px-3 pt-2.5 pb-1 bg-transparent text-sm text-slate-900 dark:text-slate-100 focus:outline-none resize-none"
            />
            <div className="flex items-center justify-between gap-2 pl-3 pr-1.5 pb-1.5">
              <span className="text-xs text-slate-500 dark:text-slate-400">Ctrl+Enter để lưu</span>
              <button
                type="button"
                onClick={() => void luu()}
                disabled={!noiDung.trim() || dangLuu}
                className="nut nut-chinh"
              >
                {dangLuu ? <Loader2 className="animate-spin" /> : <Plus />}
                Lưu
              </button>
            </div>
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto px-4 pb-4 space-y-2">
          {notes.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              Chưa có ghi chú. Ghi ở trên, hoặc bấm "Lưu note" dưới một câu trả lời.
            </p>
          ) : (
            notes.map((n) => (
              <div
                key={n.id}
                className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="flex-1 min-w-0 text-sm text-slate-800 dark:text-slate-200 leading-relaxed break-words whitespace-pre-wrap">
                    {/* Ghi chú lưu từ câu trả lời còn dấu ** của markdown */}
                    {n.content.replace(/\*\*/g, '')}
                  </p>
                  <button
                    onClick={() => removeNote(n.id).catch(() => showToast('Không xoá được.', 'error'))}
                    className="shrink-0 -mr-1.5 -mt-1 p-1.5 rounded-lg text-slate-500 dark:text-slate-400 hover:text-hds-red hover:bg-red-50 dark:hover:bg-red-950/40 transition-colors"
                    title="Xoá ghi chú"
                    aria-label="Xoá ghi chú"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
                <div className="flex items-center justify-between gap-2 mt-1.5 text-xs text-slate-500 dark:text-slate-400">
                  <span className="tabular-nums">{(n.created_at || '').replace('T', ' ').slice(0, 16)}</span>
                  {n.source_message_id && (
                    <button
                      onClick={() => denGoc(n.source_message_id as number)}
                      className="inline-flex items-center gap-1 font-medium text-hds-blue dark:text-blue-300 hover:underline"
                      title="Tới câu trả lời gốc"
                    >
                      <CornerDownLeft className="w-3 h-3" />
                      Từ câu trả lời
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </aside>
    </>
  );
};
