import React from 'react';
import { AppProvider, useApp } from './context/AppContext';
import { Header } from './components/Header';
import { BanMoiBanner } from './components/BanMoiBanner';
import { ToastContainer } from './components/ToastContainer';
import { XacNhanHost } from './components/common/XacNhan';
import { ChatLayout } from './components/chat/ChatLayout';
import { LoginScreen } from './components/auth/LoginScreen';
import { ChangePasswordModal } from './components/auth/ChangePasswordModal';
import { AppSidebar } from './components/nav/AppSidebar';
import { canAccessAdmin, coTinhNang } from './constants';
import { Loader2 } from 'lucide-react';

// Khu Quản trị (13 tab) tách gói riêng (G5, 11/11/2026): khách và nhân viên
// thường không bao giờ mở nó mà trước đây vẫn tải về cùng gói chính.
const AdminLayout = React.lazy(() =>
  import('./components/admin/AdminLayout').then((module) => ({
    default: module.AdminLayout,
  }))
);

const DraftsWorkspace = React.lazy(() =>
  import('./components/drafts/DraftsWorkspace').then((module) => ({
    default: module.DraftsWorkspace,
  }))
);

const LegalCheckWorkspace = React.lazy(() =>
  import('./components/legal/LegalCheckWorkspace').then((module) => ({
    default: module.LegalCheckWorkspace,
  }))
);

const MainContent: React.FC = () => {
  const { activeView, adminTab, isAuthenticated, isBootstrapping, currentUser } = useApp();
  const [menuMo, setMenuMo] = React.useState(false);
  const dongMenu = React.useCallback(() => setMenuMo(false), []);
  // Sang trang khác thì về đầu trang: phần cuộn dùng chung, không đặt lại thì mở trang mới
  // đã nằm giữa chừng.
  const cuon = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    cuon.current?.scrollTo({ top: 0 });
  }, [activeView, adminTab]);

  // Đang khôi phục phiên từ token đã lưu — tránh chớp màn hình đăng nhập khi F5
  if (isBootstrapping) {
    return (
      <div className="min-h-screen bg-hds-navy-dark dark:bg-slate-950 flex flex-col items-center justify-center gap-3 text-blue-100">
        <Loader2 className="w-8 h-8 animate-spin text-hds-gold" />
        <p className="text-sm">Đang khôi phục phiên đăng nhập…</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <>
        <LoginScreen />
        <ToastContainer />
      </>
    );
  }

  // Đang dùng mật khẩu tạm do quản trị cấp (vừa tạo / vừa đặt lại): máy chủ
  // trả 403 cho MỌI cửa trừ GET /auth/me và POST /auth/change-password. Dựng
  // khung chat / Quản trị phía sau hộp đổi mật khẩu là kéo theo cả loạt lời
  // gọi nạp dữ liệu (hội thoại, model, mẫu phương pháp, bộ mẫu, thống kê…) —
  // cái nào cũng 403 và bắn toast đỏ chồng lên hộp. Nên chỉ dựng nền trống +
  // hộp đổi mật khẩu. Hộp không đóng được cho tới khi đổi xong — refreshMe()
  // sau đó tắt cờ, trang dựng lại đầy đủ và nạp dữ liệu như thường.
  if (currentUser?.must_change_password) {
    return (
      <div className="min-h-screen bg-hds-navy-dark dark:bg-slate-950 flex flex-col text-slate-900 dark:text-slate-100 font-sans antialiased">
        <ToastContainer />
        <ChangePasswordModal isOpen forced onClose={() => {}} />
      </div>
    );
  }

  // Chặn ở tầng giao diện luôn, khớp với require_reviewer / require(admin) của backend
  const showAdmin = activeView === 'admin' && canAccessAdmin(currentUser);
  // Khách VÀO ĐƯỢC hai khu này nếu quản trị đã bật chức năng tương ứng
  // (20/09/2026). Backend chặn lần nữa nên đây chỉ là ẩn/hiện.
  const showDrafts = activeView === 'drafts' && coTinhNang(currentUser, 'soan_thao');
  const showLegal = activeView === 'legal' && coTinhNang(currentUser, 'kiem_tra');

  // Menu trái (24/11/2026) thay 4 tab giữa thanh trên + dải tab Quản trị. Trên máy tính
  // là cột cố định; màn hẹp là ngăn kéo, mở bằng nút ☰ trên thanh trên cùng.
  // Bố cục khung + lớp .khung*: components/nav/app-sidebar.css.
  return (
    <div className="khung text-slate-900 dark:text-slate-100 font-sans antialiased">
      <AppSidebar open={menuMo} onClose={dongMenu} />
      <div className="khung-giay">
        {/* Deploy bản mới mà tab này còn chạy bản cũ → dải vàng mời tải lại */}
        <BanMoiBanner />
        <Header menuMo={menuMo} onMoMenu={() => setMenuMo(true)} />
        <div className="khung-cuon" ref={cuon}>
          {showAdmin ? (
            <React.Suspense
              fallback={
                <div className="flex-1 flex items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400">
                  <Loader2 className="w-5 h-5 animate-spin" /> Đang mở khu quản trị…
                </div>
              }
            >
              <AdminLayout />
            </React.Suspense>
          ) : showLegal ? (
            <React.Suspense
              fallback={
                <div className="flex-1 flex items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400">
                  <Loader2 className="w-5 h-5 animate-spin" /> Đang mở khu kiểm tra pháp lý…
                </div>
              }
            >
              <LegalCheckWorkspace />
            </React.Suspense>
          ) : showDrafts ? (
            <React.Suspense
              fallback={
                <div className="flex-1 flex items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400">
                  <Loader2 className="w-5 h-5 animate-spin" /> Đang mở khu soạn tài liệu…
                </div>
              }
            >
              <DraftsWorkspace />
            </React.Suspense>
          ) : (
            <ChatLayout />
          )}
        </div>
      </div>
      <ToastContainer />
    </div>
  );
};

export default function App() {
  return (
    <AppProvider>
      <MainContent />
      <XacNhanHost />
    </AppProvider>
  );
}
