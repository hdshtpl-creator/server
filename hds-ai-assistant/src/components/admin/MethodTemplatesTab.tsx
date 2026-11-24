import React, { useEffect, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { MethodTemplate } from '../../types';
import { xacNhan } from '../common/XacNhan';
import { SkillEditorModal, noiDungSkill } from '../common/SkillEditorModal';
import { Plus, RefreshCw, Pencil, Power, PowerOff, Sparkles } from 'lucide-react';

/** Dài hơn thì gập lại, có nút xem hết. */
const GAP_TREN_DONG = 8;

/**
 * Quản trị → Skill: các quy trình HDS tự soạn để AI làm theo. Cùng một danh sách dùng
 * cho hai nơi — nút "Chọn skill" ở Kiểm tra pháp lý (áp đúng skill được chọn) và ô
 * tích "Mẫu phương pháp" ở Hội thoại AI (hệ thống tự tìm mẫu gần câu hỏi).
 */
export const MethodTemplatesTab: React.FC = () => {
  const { showToast, currentUser } = useApp();
  // Ban QT vào được Quản trị nhưng không có quyền duyệt thì máy chủ trả 403 —
  // ẩn nút thay vì để bấm rồi mới báo lỗi.
  const duocSua = currentUser?.role === 'admin' || Boolean(currentUser?.can_review);
  const [methods, setMethods] = useState<MethodTemplate[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [moRong, setMoRong] = useState<number[]>([]);
  const [dangDoi, setDangDoi] = useState<number | null>(null);
  /** undefined = đóng; null = thêm mới. */
  const [dangSoan, setDangSoan] = useState<MethodTemplate | null | undefined>(undefined);

  const fetchMethods = async () => {
    try {
      const data = await api.getMethods();
      setMethods(Array.isArray(data) ? data : []);
    } catch (err: any) {
      showToast(err?.message || 'Lỗi khi tải danh sách skill', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    void fetchMethods();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const batTat = async (m: MethodTemplate) => {
    if (
      m.approved &&
      !(await xacNhan(
        `Gỡ skill «${m.case_type}»?\n\nNhân viên sẽ không chọn được skill này nữa. Bật lại được bất cứ lúc nào.`,
        { nutXacNhan: 'Gỡ' }
      ))
    )
      return;
    setDangDoi(m.id);
    try {
      await api.updateMethod(m.id, { approved: !m.approved });
      showToast(m.approved ? `Đã gỡ «${m.case_type}».` : `Đã bật lại «${m.case_type}».`, 'success');
      await fetchMethods();
    } catch (err: any) {
      showToast(err?.message || 'Không đổi được trạng thái skill.', 'error');
    } finally {
      setDangDoi(null);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center p-12 text-slate-500 dark:text-slate-400 gap-2 text-sm">
        <RefreshCw className="w-5 h-5 animate-spin text-hds-navy dark:text-blue-400" />
        <span>Đang tải danh sách skill…</span>
      </div>
    );
  }

  const dangBat = methods.filter((m) => m.approved);
  const daGo = methods.filter((m) => !m.approved);

  const the = (m: MethodTemplate) => {
    const noiDung = noiDungSkill(m);
    const dong = noiDung.split('\n');
    const dai = dong.length > GAP_TREN_DONG;
    const mo = moRong.includes(m.id);
    return (
      <div
        key={m.id}
        className={`bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-3 ${
          m.approved ? '' : 'opacity-75'
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 dark:border-slate-800 pb-2.5">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="p-2 bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-400 rounded-xl font-bold text-xs shrink-0">
              #{m.id}
            </span>
            <h4 className="font-bold text-sm text-slate-900 dark:text-slate-100 break-words min-w-0">
              {m.case_type}
            </h4>
          </div>
          {duocSua && (
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => setDangSoan(m)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <Pencil className="w-3.5 h-3.5" /> Sửa
              </button>
              <button
                type="button"
                onClick={() => void batTat(m)}
                disabled={dangDoi === m.id}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold disabled:opacity-50 ${
                  m.approved
                    ? 'border-red-200 dark:border-red-900 text-hds-red dark:text-red-300 hover:bg-red-50 dark:hover:bg-red-950/50'
                    : 'border-emerald-300 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50'
                }`}
              >
                {m.approved ? <PowerOff className="w-3.5 h-3.5" /> : <Power className="w-3.5 h-3.5" />}
                {m.approved ? 'Gỡ' : 'Bật lại'}
              </button>
            </div>
          )}
        </div>
        <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-wrap break-words">
          {dai && !mo ? dong.slice(0, GAP_TREN_DONG).join('\n') : noiDung}
        </p>
        {dai && (
          <button
            type="button"
            onClick={() => setMoRong((prev) => (mo ? prev.filter((x) => x !== m.id) : [...prev, m.id]))}
            className="text-xs font-semibold text-hds-navy dark:text-blue-300 hover:underline"
          >
            {mo ? 'Thu gọn' : `Xem hết (${dong.length} dòng)`}
          </button>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">
            Skill (mẫu phương pháp)
          </h2>
          <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">
            Dạy AI cách làm từng loại việc. Nhân viên chọn ở nút "Chọn skill" dưới khung Kiểm tra
            pháp lý; trong Hội thoại AI, tích "Mẫu phương pháp" để hệ thống tự tìm skill gần câu hỏi.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => void fetchMethods()}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Cập nhật</span>
          </button>
          {duocSua && (
            <button
              type="button"
              onClick={() => setDangSoan(null)}
              className="flex items-center gap-1.5 px-3.5 py-2 bg-hds-navy hover:bg-hds-navy-light text-white font-bold text-xs rounded-xl transition-colors"
            >
              <Plus className="w-3.5 h-3.5 text-hds-gold" />
              <span>Thêm skill</span>
            </button>
          )}
        </div>
      </div>

      <section className="space-y-3.5">
        <h3 className="font-bold text-sm text-slate-800 dark:text-slate-200 flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-hds-gold" />
          <span>Đang dùng ({dangBat.length})</span>
        </h3>
        {dangBat.length === 0 ? (
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-8 text-center border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 text-sm">
            Chưa có skill nào.{duocSua ? ' Bấm "Thêm skill" để viết quy trình đầu tiên.' : ''}
          </div>
        ) : (
          dangBat.map(the)
        )}
      </section>

      {daGo.length > 0 && (
        <section className="space-y-3.5">
          <h3 className="font-bold text-sm text-slate-600 dark:text-slate-400">Đã gỡ ({daGo.length})</h3>
          {daGo.map(the)}
        </section>
      )}

      {dangSoan !== undefined && (
        <SkillEditorModal
          skill={dangSoan}
          onClose={() => setDangSoan(undefined)}
          onSaved={() => {
            setDangSoan(undefined);
            void fetchMethods();
          }}
        />
      )}
    </div>
  );
};
