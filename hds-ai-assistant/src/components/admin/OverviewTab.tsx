import React, { useEffect, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { Stats } from '../../types';
import {
  FileText,
  CheckCircle2,
  Clock,
  AlertTriangle,
  Layers,
  GraduationCap,
  Boxes,
  RefreshCw,
  ArrowRight,
  Users2,
  Briefcase,
  Building,
  MessageSquareWarning,
} from 'lucide-react';
import { MatterAlertsCard } from './MatterAlertsCard';
import { KhoTaiLieuCard } from './KhoTaiLieuCard';
import { TienDoHocCard } from './TienDoHocCard';
import { VanBanMoiCard } from './VanBanMoiCard';

type IconType = React.ComponentType<{ className?: string }>;

interface StatCardProps {
  label: string;
  value: number | null | undefined;
  hint: string;
  icon: IconType;
  /** Lớp màu cho ô biểu tượng và con số. */
  tone: { icon: string; value: string };
  onClick?: () => void;
}

/** Hiển thị "—" khi backend không trả về số, thay vì bịa một giá trị mặc định. */
const StatCard: React.FC<StatCardProps> = ({ label, value, hint, icon: Icon, tone, onClick }) => {
  const isMissing = value === null || value === undefined;
  const Wrapper = onClick ? 'button' : 'div';

  return (
    <Wrapper
      onClick={onClick}
      className={`bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm text-left w-full flex flex-col transition-colors ${
        onClick
          ? 'hover:border-hds-blue dark:hover:border-blue-600 cursor-pointer'
          : 'hover:border-slate-300 dark:hover:border-slate-700'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
          {label}
        </span>
        <span className={`p-2 rounded-xl shrink-0 ${tone.icon}`}>
          <Icon className="w-5 h-5" />
        </span>
      </div>
      <div className="mt-3">
        <div className={`text-2xl font-bold ${isMissing ? 'text-slate-500 dark:text-slate-400' : tone.value}`}>
          {isMissing ? '—' : value.toLocaleString('vi-VN')}
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 flex items-center gap-1">
          <span>{hint}</span>
          {onClick && <ArrowRight className="w-3 h-3 shrink-0" />}
        </p>
      </div>
    </Wrapper>
  );
};

// Số thường một màu; chỉ việc cần làm (vàng) và cảnh báo (đỏ) mới khác màu.
const TONES = {
  thuong: { icon: 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300', value: 'text-slate-900 dark:text-slate-100' },
  canLam: { icon: 'bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-400', value: 'text-slate-900 dark:text-slate-100' },
};

export const OverviewTab: React.FC = () => {
  const { showToast, setAdminTab } = useApp();
  const [stats, setStats] = useState<Stats | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const fetchStats = async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      setStats(await api.getStats());
    } catch (err: any) {
      const msg = err?.message || 'Không tải được số liệu tổng quan.';
      setLoadError(msg);
      showToast(msg, 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchStats();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center p-12 text-slate-500 dark:text-slate-400 gap-2 text-sm">
        <RefreshCw className="w-5 h-5 animate-spin text-hds-navy dark:text-blue-400" />
        <span>Đang tải số liệu thống kê hệ thống…</span>
      </div>
    );
  }

  if (loadError || !stats) {
    return (
      <div className="bg-white dark:bg-slate-900 rounded-2xl p-10 text-center border border-slate-200 dark:border-slate-800 space-y-3">
        <AlertTriangle className="w-10 h-10 text-hds-red mx-auto" />
        <h3 className="font-bold text-slate-800 dark:text-slate-100">
          Không tải được số liệu tổng quan
        </h3>
        <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
          {loadError || 'Máy chủ không trả về dữ liệu.'}
        </p>
        <button
          onClick={fetchStats}
          className="mt-2 px-4 py-2 bg-hds-navy hover:bg-hds-navy-light text-white text-xs font-semibold rounded-xl inline-flex items-center gap-1.5 transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Thử lại</span>
        </button>
      </div>
    );
  }

  const missingOwner = stats.thieu_chu_so_huu ?? 0;

  return (
    <div className="space-y-6">
      {/* Tiêu đề khu vực */}
      <div className="dau-trang">
        <div>
          <p>
            Thống kê tài liệu, trạng thái kiểm duyệt, hồ sơ khách hàng và vụ việc đang mở
          </p>
        </div>
        <button
          onClick={fetchStats}
          className="nut nut-phu"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Cập nhật số liệu</span>
        </button>
      </div>

      {/* Hạn chót vụ việc — việc cần làm hôm nay, đặt trước mọi số liệu */}
      <MatterAlertsCard />

      {/* Máy đang học tới đâu — người đổ tài liệu vào kho nhìn thẳng vào đây */}
      <TienDoHocCard onMoKho={() => setAdminTab('documents')} />

      {/* Văn bản pháp luật mới lấy từ chinhphu.vn + sắp/hết hiệu lực (09/12/2026) */}
      <VanBanMoiCard />

      {/* Cảnh báo tài liệu thiếu chủ sở hữu */}
      {missingOwner > 0 && (
        <div
          role="alert"
          className="p-4 bg-hds-red text-white rounded-2xl shadow-md flex flex-col sm:flex-row sm:items-center justify-between gap-4"
        >
          <div className="flex items-start gap-3">
            <span className="p-2.5 bg-white/20 rounded-xl shrink-0">
              <AlertTriangle className="w-6 h-6" />
            </span>
            <div>
              <h4 className="font-bold text-sm">
                Cảnh báo an toàn dữ liệu
              </h4>
              <p className="text-xs text-red-50 mt-0.5 leading-relaxed">
                Có <span className="font-bold text-sm">{missingOwner}</span> tài liệu ở mức "Hồ sơ
                khách hàng" nhưng chưa gán chủ sở hữu. Con số này phải luôn bằng 0.
              </p>
            </div>
          </div>
          <button
            onClick={() => setAdminTab('review')}
            className="px-4 py-2 bg-white text-hds-red hover:bg-red-50 font-bold text-xs rounded-xl shadow-sm flex items-center justify-center gap-1 shrink-0 transition-colors"
          >
            <span>Duyệt bổ sung ngay</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Lưới số liệu */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Tài liệu"
          value={stats.tai_lieu}
          hint="Tổng số văn bản trong hệ thống"
          icon={FileText}
          tone={TONES.thuong}
        />
        <StatCard
          label="Đã duyệt nhãn"
          value={stats.da_duyet_nhan}
          hint="Đã gán nhãn phân quyền chuẩn"
          icon={CheckCircle2}
          tone={TONES.thuong}
        />
        <StatCard
          label="Chờ duyệt nhãn"
          value={stats.cho_duyet_nhan}
          hint="Hàng chờ kiểm duyệt"
          icon={Clock}
          tone={TONES.canLam}
          onClick={() => setAdminTab('review')}
        />

        {/* Thẻ thiếu chủ sở hữu — tô đỏ nổi bật khi > 0 */}
        <div
          className={`p-5 rounded-2xl border transition-colors ${
            missingOwner > 0
              ? 'bg-white dark:bg-slate-900 border-red-300 dark:border-red-800 shadow-sm'
              : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-sm'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span
              className={`text-xs font-semibold ${
                missingOwner > 0 ? 'text-hds-red dark:text-red-400' : 'text-slate-500 dark:text-slate-400'
              }`}
            >
              Thiếu chủ sở hữu
            </span>
            <span
              className={`p-2 rounded-xl shrink-0 ${
                missingOwner > 0
                  ? 'bg-red-50 dark:bg-red-950 text-hds-red dark:text-red-400'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
              }`}
            >
              <AlertTriangle className="w-5 h-5" />
            </span>
          </div>
          <div className="mt-3">
            <div
              className={`font-bold ${
                missingOwner > 0 ? 'text-2xl text-hds-red dark:text-red-400' : 'text-2xl text-slate-900 dark:text-slate-100'
              }`}
            >
              {missingOwner}
            </div>
            <p
              className={`text-xs mt-0.5 ${
                missingOwner > 0
                  ? 'text-hds-red dark:text-red-400 font-semibold'
                  : 'text-slate-500 dark:text-slate-400'
              }`}
            >
              {missingOwner > 0
                ? 'Bắt buộc duyệt bổ sung khách hàng sở hữu'
                : 'Tất cả tài liệu đều đủ thông tin'}
            </p>
          </div>
        </div>

        <StatCard
          label="Khách hàng"
          value={stats.so_khach}
          hint="Hồ sơ khách hàng 360°"
          icon={Users2}
          tone={TONES.thuong}
          onClick={() => setAdminTab('clients_360')}
        />
        <StatCard
          label="Vụ việc đang mở"
          value={stats.vu_viec_dang_mo}
          hint="Hồ sơ chưa hoàn thành"
          icon={Briefcase}
          tone={TONES.thuong}
          onClick={() => setAdminTab('clients_360')}
        />
        <StatCard
          label="Phòng / Bộ phận"
          value={stats.so_bo_phan}
          hint="Cấu trúc bộ phận nội bộ"
          icon={Building}
          tone={TONES.thuong}
        />
        <StatCard
          label="Số đoạn trích"
          value={stats.so_doan}
          hint="Đoạn văn bản trợ lý dùng để tra cứu"
          icon={Layers}
          tone={TONES.thuong}
        />
        <StatCard
          label="Câu trả lời bị báo cáo"
          value={stats.hoi_thoai_cho_duyet}
          hint="Người dùng báo chưa ổn — cần sửa và dạy lại"
          icon={MessageSquareWarning}
          tone={TONES.canLam}
          onClick={() => setAdminTab('learn')}
        />
        <StatCard
          label="Đã tiếp thu"
          value={stats.da_hoc}
          hint="Câu trả lời đã nạp thành tri thức"
          icon={GraduationCap}
          tone={TONES.thuong}
        />
        <StatCard
          label="Skill (mẫu phương pháp)"
          value={stats.so_mau_phuong_phap}
          hint="Quy trình xử lý vụ việc"
          icon={Boxes}
          tone={TONES.thuong}
          onClick={() => setAdminTab('methods')}
        />
      </div>

      {/* Kho tài liệu trên máy chủ: cây thư mục thật, trạng thái học từng file,
          tìm, gỡ, tải lên, học ngay — kiểm soát kho không cần SSH (11/09/2026) */}
      <KhoTaiLieuCard />
    </div>
  );
};
