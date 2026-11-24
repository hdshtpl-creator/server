import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import * as api from '../../api';
import { useApp } from '../../context/AppContext';
import { xacNhan } from './XacNhan';
import type { MethodTemplate } from '../../types';
import { FileUp, Loader2, Save, Sparkles, X } from 'lucide-react';

/** Khớp ky_nang.MAX_TEN / MAX_NOI_DUNG ở máy chủ — máy chủ vẫn là chốt cuối. */
const MAX_TEN = 120;
const MAX_NOI_DUNG = 12_000;

export const noiDungSkill = (m: MethodTemplate): string =>
  Array.isArray(m.steps) ? m.steps.join('\n') : String(m.steps || '');

/**
 * Hộp thêm / sửa một skill. Mở từ hai nơi: nút Skill dưới khung Kiểm tra pháp lý và
 * trang Quản trị → Skill.
 *
 * Dựng qua portal và KHÔNG dùng thẻ <form>: hộp này được mở từ trong form chat, mà
 * sự kiện submit của React nổi theo cây component kể cả qua portal — bấm Lưu sẽ
 * thành gửi câu hỏi.
 */
export const SkillEditorModal: React.FC<{
  /** null = thêm mới. */
  skill: MethodTemplate | null;
  onClose: () => void;
  onSaved: (skill: MethodTemplate) => void;
}> = ({ skill, onClose, onSaved }) => {
  const { showToast } = useApp();
  const [ten, setTen] = useState(skill?.case_type ?? '');
  const [noiDung, setNoiDung] = useState(skill ? noiDungSkill(skill) : '');
  const [dangLuu, setDangLuu] = useState(false);
  const [dangDoc, setDangDoc] = useState(false);
  const oTep = useRef<HTMLInputElement>(null);
  const oTen = useRef<HTMLInputElement>(null);

  const daSua = ten !== (skill?.case_type ?? '') || noiDung !== (skill ? noiDungSkill(skill) : '');
  const quaDai = noiDung.trim().length > MAX_NOI_DUNG;

  useEffect(() => {
    oTen.current?.focus();
  }, []);

  const dong = async () => {
    if (dangLuu) return;
    if (
      daSua &&
      !(await xacNhan('Bỏ phần đang soạn?\n\nNội dung skill chưa lưu sẽ mất.', {
        nutXacNhan: 'Bỏ',
        nguyHiem: true,
      }))
    )
      return;
    onClose();
  };

  const docTep = async (file: File | undefined) => {
    if (!file) return;
    setDangDoc(true);
    try {
      const res = await api.readSkillFile(file);
      // Đang có chữ thì hỏi trước: đọc tệp là THAY cả ô soạn.
      if (
        noiDung.trim() &&
        !(await xacNhan('Thay nội dung đang soạn?\n\nChữ trong tệp sẽ thay toàn bộ ô nội dung.', {
          nutXacNhan: 'Thay',
        }))
      )
        return;
      setNoiDung(res.noi_dung);
      if (!ten.trim()) setTen(res.ten);
      showToast(
        res.qua_dai
          ? `Nội dung «${file.name}» dài quá ${MAX_NOI_DUNG.toLocaleString('vi-VN')} ký tự — rút gọn rồi mới lưu được.`
          : `Đã đọc «${file.name}». Xem lại rồi bấm Lưu.`,
        res.qua_dai ? 'error' : 'info'
      );
    } catch (err: any) {
      showToast(err?.message || `Không đọc được «${file.name}».`, 'error');
    } finally {
      setDangDoc(false);
      if (oTep.current) oTep.current.value = '';
    }
  };

  const luu = async () => {
    const t = ten.trim();
    const n = noiDung.trim();
    if (!t || !n) {
      showToast('Nhập tên skill và nội dung AI cần làm theo.', 'error');
      return;
    }
    if (quaDai) return;
    setDangLuu(true);
    try {
      let id = skill?.id;
      if (skill) {
        await api.updateMethod(skill.id, { case_type: t, steps: n });
      } else {
        id = (await api.createMethod({ case_type: t, steps: n })).method_id;
      }
      showToast(skill ? `Đã lưu skill «${t}».` : `Đã thêm skill «${t}».`, 'success');
      onSaved({ id: id as number, case_type: t, steps: n, approved: skill ? skill.approved : true });
    } catch (err: any) {
      showToast(err?.message || 'Không lưu được skill.', 'error');
    } finally {
      setDangLuu(false);
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="skill-editor-title"
      onKeyDown={(e) => {
        if (e.key === 'Escape') void dong();
      }}
    >
      <div className="w-full max-w-2xl max-h-[92vh] flex flex-col bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl">
        <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-slate-800 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3
              id="skill-editor-title"
              className="font-bold text-sm text-slate-900 dark:text-slate-100 flex items-center gap-2"
            >
              <Sparkles className="w-4 h-4 text-hds-blue dark:text-blue-300 shrink-0" />
              {skill ? 'Sửa skill' : 'Thêm skill'}
            </h3>
            <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
              Viết như dặn một chuyên viên mới: làm việc gì, theo thứ tự nào, trả ra cái gì.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void dong()}
            aria-label="Đóng"
            className="p-1 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-4 sm:p-5 space-y-3.5 overflow-y-auto">
          <div>
            <label
              htmlFor="skill-ten"
              className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1"
            >
              Tên skill
            </label>
            <input
              id="skill-ten"
              ref={oTen}
              value={ten}
              maxLength={MAX_TEN}
              onChange={(e) => setTen(e.target.value)}
              placeholder="Ví dụ: Rà soát hợp đồng thuê nhà cho bên thuê"
              className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl focus:ring-2 focus:ring-hds-blue focus:outline-none"
            />
          </div>
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
              <label
                htmlFor="skill-noi-dung"
                className="text-xs font-semibold text-slate-700 dark:text-slate-300"
              >
                Nội dung AI đọc và làm theo
              </label>
              <button
                type="button"
                onClick={() => oTep.current?.click()}
                disabled={dangDoc || dangLuu}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold text-hds-navy dark:text-blue-300 hover:bg-hds-soft dark:hover:bg-slate-800 disabled:opacity-50"
              >
                {dangDoc ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <FileUp className="w-3.5 h-3.5" />
                )}
                Đọc từ tệp (.md, .txt, .docx)
              </button>
              <input
                ref={oTep}
                type="file"
                accept=".md,.txt,.docx"
                className="hidden"
                onChange={(e) => void docTep(e.target.files?.[0])}
              />
            </div>
            <textarea
              id="skill-noi-dung"
              rows={14}
              value={noiDung}
              onChange={(e) => setNoiDung(e.target.value)}
              placeholder={
                'Bước 1: Lập bảng các bên, đối tượng thuê, giá, thời hạn.\n' +
                'Bước 2: Đối chiếu từng điều khoản với Bộ luật Dân sự 2015 và Luật Nhà ở 2023.\n' +
                'Bước 3: Nêu điều khoản bất lợi cho bên thuê, kèm câu chữ đề xuất sửa.\n\n' +
                'Kết quả: bảng 4 cột Điều khoản | Vấn đề | Căn cứ | Đề xuất sửa, rồi 3 dòng kết luận.'
              }
              className="w-full p-3 text-sm leading-relaxed border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl focus:ring-2 focus:ring-hds-blue focus:outline-none resize-y"
            />
            <div className="flex flex-wrap justify-between gap-2 text-xs">
              <span className="text-slate-600 dark:text-slate-400">
                Đừng ghi tên, số liệu của một khách cụ thể — skill dùng chung cho mọi hồ sơ.
              </span>
              <span
                className={`tabular-nums ${quaDai ? 'font-bold text-hds-red dark:text-red-400' : 'text-slate-500 dark:text-slate-400'}`}
              >
                {noiDung.trim().length.toLocaleString('vi-VN')}/{MAX_NOI_DUNG.toLocaleString('vi-VN')} ký tự
              </span>
            </div>
          </div>
        </div>

        <div className="p-4 sm:px-5 border-t border-slate-200 dark:border-slate-800 flex justify-end gap-2">
          <button
            type="button"
            onClick={() => void dong()}
            disabled={dangLuu}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-50"
          >
            Huỷ
          </button>
          <button
            type="button"
            onClick={() => void luu()}
            disabled={dangLuu || quaDai || !ten.trim() || !noiDung.trim()}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-hds-navy text-white hover:bg-hds-navy-light disabled:opacity-50 inline-flex items-center gap-1.5"
          >
            {dangLuu ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Save className="w-3.5 h-3.5" />
            )}
            Lưu
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
};
