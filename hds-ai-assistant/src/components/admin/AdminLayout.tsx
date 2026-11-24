import React from 'react';
import { useApp } from '../../context/AppContext';
import { OverviewTab } from './OverviewTab';
import { DocumentReviewTab } from './DocumentReviewTab';
import { LearnReviewTab } from './LearnReviewTab';
import { MethodTemplatesTab } from './MethodTemplatesTab';
import { UserManagementTab } from './UserManagementTab';
import { LearnedDocsTab } from './LearnedDocsTab';
import { Client360Tab } from './Client360Tab';
import { BrowseDocsTab } from './BrowseDocsTab';
import { AiSettingsTab } from './AiSettingsTab';
import { FeedbackReviewTab } from './FeedbackReviewTab';
import { BoMauTab } from './BoMauTab';
import { LeadsTab } from './LeadsTab';
import { AuditLogTab } from './AuditLogTab';
import { KhoaTichHopTab } from './KhoaTichHopTab';
import { ShieldAlert } from 'lucide-react';
import { canSeeLeads } from '../../constants';

// Danh sách thẻ, nhóm Vận hành / Tri thức và điều kiện ẩn/hiện từng thẻ đã chuyển sang
// menu trái (components/nav/navData.ts, 24/11/2026) — dải tab trên đầu khu Quản trị bỏ.
// Các chốt render bên dưới GIỮ NGUYÊN: menu chỉ ẩn/hiện, đây mới là chặn ở tầng giao diện.
// 'feedback' (Đánh giá của người dùng) đã gỡ khỏi menu 18/09/2026 nhưng màn vẫn render
// được — cần lại thì thêm một dòng vào navData.

export const AdminLayout: React.FC = () => {
  const { adminTab, currentUser } = useApp();
  const isAdmin = currentUser?.role === 'admin';
  const isBanQt = isAdmin || currentUser?.role === 'ban_qt';

  return (
    <div className="flex-1 bg-hds-soft dark:bg-slate-950 px-4 py-4 sm:px-6 sm:py-5 lg:px-8">
      <div className="max-w-7xl mx-auto space-y-6">
        {!currentUser?.can_review && currentUser?.role !== 'admin' && (
          <div className="p-4 bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800 rounded-2xl text-amber-900 dark:text-amber-200 flex items-start gap-3 text-xs shadow-sm">
            <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Chế độ xem hạn chế</p>
              <p className="mt-0.5 leading-relaxed">
                Tài khoản <strong>{currentUser?.full_name}</strong> chưa được cấp quyền kiểm duyệt. Các
                thao tác duyệt tài liệu, duyệt hội thoại và xem kho tri thức sẽ bị từ chối. Liên hệ
                quản trị viên nếu bạn cần quyền này.
              </p>
            </div>
          </div>
        )}

        <div>
          {adminTab === 'overview' && <OverviewTab />}
          {adminTab === 'clients_360' && <Client360Tab />}
          {adminTab === 'learn' && <LearnReviewTab />}
          {adminTab === 'feedback' && <FeedbackReviewTab />}
          {adminTab === 'users' && isAdmin && <UserManagementTab />}
          {adminTab === 'settings' && isAdmin && <AiSettingsTab />}
          {adminTab === 'tich_hop' && isAdmin && <KhoaTichHopTab />}
          {adminTab === 'browse_docs' && <BrowseDocsTab />}
          {adminTab === 'review' && <DocumentReviewTab />}
          {adminTab === 'documents' && <LearnedDocsTab />}
          {adminTab === 'methods' && <MethodTemplatesTab />}
          {adminTab === 'bo_mau' && <BoMauTab />}
          {adminTab === 'leads' && canSeeLeads(currentUser) && <LeadsTab />}
          {adminTab === 'audit' && isBanQt && <AuditLogTab />}
        </div>
      </div>
    </div>
  );
};
