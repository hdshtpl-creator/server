import React, { useEffect, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { PendingLearnMessage } from '../../types';
import {
  CheckCircle2,
  XCircle,
  Edit3,
  RefreshCw,
  Sparkles,
  Save,
  HelpCircle,
  Flag,
  Globe,
} from 'lucide-react';

/** Lý do chọn nhanh — bấm là điền vào ô lý do, người duyệt vẫn gõ thêm được.
 *  Kế hoạch nghiệm thu: mọi bản hiệu chỉnh phải có lý do (luật thay đổi, rủi
 *  ro, yêu cầu khách hàng…) để sau này truy được vì sao AI trả lời khác đi. */
const LY_DO_NHANH = [
  'Luật thay đổi',
  'Rủi ro',
  'Yêu cầu khách hàng',
  'Sửa nội dung sai',
  'Khác',
] as const;

const THIEU_LY_DO =
  'Cần ghi lý do hiệu chỉnh trước khi lưu (luật thay đổi / rủi ro / yêu cầu khách hàng / …).';

interface ItemState {
  edited_content: string;
  edit_reason: string;
  /** Phạm vi của bản ghi sẽ nạp vào kho. Mặc định 'internal' — chỉ khi người
   *  duyệt chủ động đổi sang 'public' thì câu này mới trả lời cả ở kênh dành
   *  cho người dân. */
  access_level: 'internal' | 'public';
  isSubmitting: boolean;
}

export const LearnReviewTab: React.FC = () => {
  const { showToast } = useApp();
  const [messages, setMessages] = useState<PendingLearnMessage[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [itemStates, setItemStates] = useState<Record<string, ItemState>>({});

  const fetchPendingLearns = async () => {
    setIsLoading(true);
    try {
      const data = await api.getPendingLearns();
      setMessages(data);
      setItemStates(
        Object.fromEntries(
          data.map((item) => [
            String(item.message_id),
            {
              edited_content: item.answer,
              edit_reason: '',
              access_level: 'internal' as const,
              isSubmitting: false,
            },
          ])
        )
      );
    } catch (err: any) {
      showToast(err?.message || 'Lỗi khi tải danh sách hội thoại chờ duyệt', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchPendingLearns();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Giá trị nền cho một dòng chưa có state — thiếu nó thì spread của một key
   *  vắng mặt sinh ra ItemState khuyết `access_level` và ô chọn phạm vi thành
   *  ô trống (uncontrolled). */
  const EMPTY: ItemState = {
    edited_content: '',
    edit_reason: '',
    access_level: 'internal',
    isSubmitting: false,
  };

  const patchState = (msgId: string, patch: Partial<ItemState>) => {
    setItemStates((prev) => ({ ...prev, [msgId]: { ...EMPTY, ...prev[msgId], ...patch } }));
  };

  const handleAction = async (
    msgId: number,
    requested: 'approve' | 'edit' | 'reject',
    originalAnswer: string
  ) => {
    const key = String(msgId);
    const state = itemStates[key];
    if (!state) return;

    // "Đạt — nạp học" sau khi đã sửa nội dung: gửi như một bản hiệu chỉnh.
    // Gửi 'approve' thì máy chủ nạp câu GỐC và bản sửa trên màn hình mất trắng.
    const isEdited = state.edited_content !== originalAnswer;
    const action = requested === 'approve' && isEdited ? 'edit' : requested;

    if (action === 'edit') {
      if (!state.edited_content.trim()) {
        showToast('Nội dung hiệu chỉnh không được để trống.', 'error');
        return;
      }
      if (!state.edit_reason.trim()) {
        showToast(THIEU_LY_DO, 'error');
        return;
      }
    }

    patchState(key, { isSubmitting: true });

    try {
      await api.reviewLearnMessage(msgId, {
        action,
        edited_content: action === 'edit' ? state.edited_content : undefined,
        edit_reason: action === 'edit' ? state.edit_reason.trim() : undefined,
        access_level: state.access_level,
      });

      const scope = state.access_level === 'public' ? ' (công khai)' : ' (nội bộ)';
      const labels = {
        approve: `Đã chấp thuận và nạp câu trả lời vào kho tri thức${scope}.`,
        edit: `Đã lưu bản hiệu chỉnh và nạp vào kho tri thức${scope}.`,
        reject: 'Đã loại bỏ câu trả lời khỏi hàng chờ học.',
      } as const;

      showToast(labels[action], 'success');
      setMessages((prev) => prev.filter((m) => m.message_id !== msgId));
    } catch (err: any) {
      patchState(key, { isSubmitting: false });
      // 422 của máy chủ ("Cần ghi lý do hiệu chỉnh …", "Nội dung hiệu chỉnh
      // không được để trống.") đi nguyên văn qua err.message.
      showToast(err?.message || 'Lỗi khi xử lý hội thoại', 'error');
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center p-12 text-slate-500 dark:text-slate-400 gap-2 text-sm">
        <RefreshCw className="w-5 h-5 animate-spin text-hds-navy dark:text-blue-400" />
        <span>Đang tải các cuộc hội thoại cần thẩm định…</span>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Tiêu đề khu vực */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">
            Duyệt câu trả lời bị báo cáo
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Chỉ những câu trả lời người dùng bấm báo cáo mới vào đây. Sửa cho đúng rồi lưu — lần
            sau gặp câu tương tự, AI trả lời theo bản bạn sửa.
          </p>
        </div>
        <button
          onClick={fetchPendingLearns}
          className="flex items-center gap-1.5 px-3.5 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl transition-colors shrink-0"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Tải lại danh sách</span>
        </button>
      </div>

      {messages.length === 0 ? (
        <div className="bg-white dark:bg-slate-900 rounded-2xl p-12 text-center border border-slate-200 dark:border-slate-800 space-y-3">
          <Sparkles className="w-12 h-12 text-indigo-500 mx-auto opacity-80" />
          <h3 className="font-bold text-slate-800 dark:text-slate-100 text-base">
            Không có báo cáo nào chờ xử lý
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-sm mx-auto">
            Khi người dùng bấm báo cáo một câu trả lời chưa ổn, nó sẽ hiện ở đây để bạn sửa và dạy
            lại cho AI.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {messages.map((msg) => {
            const key = String(msg.message_id);
            const state = itemStates[key] || {
              edited_content: msg.answer,
              edit_reason: '',
              access_level: 'internal' as const,
              isSubmitting: false,
            };
            const isEdited = state.edited_content !== msg.answer;
            const thieuLyDo = isEdited && !state.edit_reason.trim();

            return (
              <div
                key={msg.message_id}
                className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm p-5 space-y-4 hover:border-slate-300 dark:hover:border-slate-700 transition-colors"
              >
                {/* Thông tin tin nhắn */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400 pb-3 border-b border-slate-100 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <span className="font-mono bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 px-2 py-0.5 rounded text-xs">
                      ID: {msg.message_id}
                    </span>
                    <span>Tạo lúc {msg.created_at}</span>
                  </div>
                  <span className="bg-red-50 dark:bg-red-950 text-hds-red dark:text-red-300 border border-red-200 dark:border-red-900 px-2.5 py-0.5 rounded-full font-semibold text-xs flex items-center gap-1">
                    <Flag className="w-3 h-3" />
                    Bị báo cáo{(msg.report_count ?? 0) > 1 ? ` ×${msg.report_count}` : ''}
                  </span>
                </div>

                {/* Lý do người dùng báo cáo */}
                {msg.note && (
                  <div className="bg-red-50 dark:bg-red-950/40 rounded-xl p-3.5 border border-red-200 dark:border-red-900 space-y-1">
                    <div className="flex items-center gap-2 text-xs font-bold text-hds-red dark:text-red-300">
                      <Flag className="w-4 h-4" />
                      <span>Người dùng báo cáo{msg.reporter ? ` — ${msg.reporter}` : ''}</span>
                    </div>
                    <p className="text-xs text-slate-800 dark:text-slate-200 pl-6 leading-relaxed break-words">
                      {msg.note}
                    </p>
                  </div>
                )}

                {/* Câu hỏi */}
                <div className="bg-slate-50 dark:bg-slate-800/60 rounded-xl p-3.5 border border-slate-200 dark:border-slate-700 space-y-1">
                  <div className="flex items-center gap-2 text-xs font-bold text-hds-navy dark:text-blue-300">
                    <HelpCircle className="w-4 h-4 text-hds-gold" />
                    <span>Câu hỏi của người dùng</span>
                  </div>
                  <p className="text-xs text-slate-800 dark:text-slate-200 font-medium pl-6 leading-relaxed break-words">
                    {msg.question || '(không lấy được câu hỏi gốc)'}
                  </p>
                </div>

                {/* Câu trả lời có thể sửa */}
                <div className="space-y-2">
                  <label
                    htmlFor={`answer-${msg.message_id}`}
                    className="text-xs font-bold text-slate-800 dark:text-slate-200 flex flex-wrap items-center justify-between gap-2"
                  >
                    <span className="flex items-center gap-1.5">
                      <Edit3 className="w-3.5 h-3.5 text-hds-blue" />
                      <span>Nội dung câu trả lời</span>
                      {isEdited && (
                        <span className="text-xs font-semibold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded">
                          đã sửa
                        </span>
                      )}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-normal">
                      Sửa trực tiếp nếu cần bổ sung căn cứ pháp lý
                    </span>
                  </label>

                  <textarea
                    id={`answer-${msg.message_id}`}
                    rows={5}
                    value={state.edited_content}
                    onChange={(e) => patchState(key, { edited_content: e.target.value })}
                    className="w-full p-3 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl text-xs font-sans focus:ring-2 focus:ring-hds-blue focus:outline-none leading-relaxed resize-y transition-colors"
                  />
                </div>

                {/* Lý do hiệu chỉnh — BẮT BUỘC khi lưu bản sửa (kể cả bấm
                    "Đạt — nạp học" sau khi đã sửa). Máy chủ cũng chặn 422. */}
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
                      Lý do hiệu chỉnh{isEdited ? ' *' : ''}:
                    </span>
                    {LY_DO_NHANH.map((lyDo) => {
                      const active = state.edit_reason.trim() === lyDo;
                      return (
                        <button
                          key={lyDo}
                          type="button"
                          onClick={() => patchState(key, { edit_reason: lyDo })}
                          disabled={state.isSubmitting}
                          aria-pressed={active}
                          className={`px-2.5 py-1 rounded-full border text-xs font-semibold transition-colors disabled:opacity-50 ${
                            active
                              ? 'bg-hds-navy text-hds-gold border-hds-navy'
                              : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-200 dark:hover:bg-slate-700'
                          }`}
                        >
                          {lyDo}
                        </button>
                      );
                    })}
                  </div>
                  <input
                    type="text"
                    placeholder="Lý do hiệu chỉnh — bấm một lý do ở trên hoặc gõ cụ thể (vd: Nghị định mới thay thế…)"
                    value={state.edit_reason}
                    onChange={(e) => patchState(key, { edit_reason: e.target.value })}
                    aria-label="Lý do hiệu chỉnh"
                    aria-invalid={thieuLyDo || undefined}
                    className={`w-full px-3 py-2 border dark:bg-slate-800 dark:text-slate-100 rounded-lg text-xs placeholder-slate-500 dark:placeholder-slate-400 focus:ring-2 focus:ring-hds-blue focus:outline-none transition-colors ${
                      thieuLyDo
                        ? 'border-amber-400 dark:border-amber-700'
                        : 'border-slate-200 dark:border-slate-700'
                    }`}
                  />
                  {thieuLyDo && (
                    <p className="text-xs text-amber-700 dark:text-amber-300">
                      Đã sửa nội dung — cần ghi lý do trước khi lưu hoặc nạp học.
                    </p>
                  )}
                </div>

                {/* Phạm vi bản ghi sẽ nạp — trước đây luôn là 'nội bộ' vì màn
                    hình không hỏi, nên câu trả lời hay mấy cũng không dùng được
                    cho kênh người dân. */}
                <div className="flex flex-wrap items-center gap-2">
                  <label
                    htmlFor={`scope-${msg.message_id}`}
                    className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5"
                  >
                    <Globe className="w-3.5 h-3.5 text-hds-blue" />
                    <span>Ai được dùng câu này</span>
                  </label>
                  <select
                    id={`scope-${msg.message_id}`}
                    value={state.access_level}
                    onChange={(e) =>
                      patchState(key, { access_level: e.target.value as 'internal' | 'public' })
                    }
                    className="px-3 py-1.5 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-lg text-xs font-medium focus:ring-2 focus:ring-hds-blue focus:outline-none"
                  >
                    <option value="internal">Nội bộ — chỉ nhân viên</option>
                    <option value="public">Công khai — cả kênh hỏi đáp người dân</option>
                  </select>
                  {state.access_level === 'public' && (
                    <span className="text-xs text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border border-amber-300 dark:border-amber-800 px-2 py-0.5 rounded-lg">
                      Người ngoài công ty sẽ đọc được nội dung này
                    </span>
                  )}
                </div>

                {/* Ba hành động */}
                <div className="flex flex-wrap items-center justify-end gap-2 max-sm:flex-col max-sm:items-stretch pt-3 border-t border-slate-100 dark:border-slate-800">
                  <button
                    onClick={() => handleAction(msg.message_id, 'reject', msg.answer)}
                    disabled={state.isSubmitting}
                    className="px-4 py-2 bg-red-50 dark:bg-red-950/50 hover:bg-red-100 dark:hover:bg-red-950 text-hds-red dark:text-red-300 border border-red-200 dark:border-red-900 font-bold text-xs rounded-xl flex items-center gap-1.5 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <XCircle className="w-4 h-4" />
                    <span>Bỏ qua</span>
                  </button>

                  <button
                    onClick={() => handleAction(msg.message_id, 'edit', msg.answer)}
                    disabled={state.isSubmitting}
                    className="px-4 py-2 bg-hds-soft dark:bg-slate-800 hover:bg-blue-100 dark:hover:bg-slate-700 text-hds-navy dark:text-blue-300 border border-blue-200 dark:border-slate-700 font-bold text-xs rounded-xl flex items-center gap-1.5 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <Save className="w-4 h-4" />
                    <span>Lưu bản sửa</span>
                  </button>

                  <button
                    onClick={() => handleAction(msg.message_id, 'approve', msg.answer)}
                    disabled={state.isSubmitting}
                    title={
                      isEdited
                        ? 'Đã sửa nội dung — sẽ nạp BẢN ĐÃ SỬA kèm lý do hiệu chỉnh'
                        : 'Nạp nguyên câu trả lời hiện tại vào kho tri thức'
                    }
                    className="px-5 py-2 bg-hds-green hover:bg-emerald-800 text-white font-bold text-xs rounded-xl shadow-sm flex items-center gap-1.5 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    <span>{state.isSubmitting ? 'Đang xử lý…' : 'Đạt — nạp học'}</span>
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
