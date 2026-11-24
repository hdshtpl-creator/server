/**
 * Danh sách mục của menu trái — NGUỒN DUY NHẤT (24/11/2026).
 *
 * Menu trái, hộp Tìm nhanh (Ctrl/⌘ + K) và tên trang trên thanh trên cùng đều
 * dựng từ đây; giao diện không viết cứng mục nào. Thêm trang mới: thêm một
 * dòng vào khu/nhóm phù hợp, kèm điều kiện `hien` khớp ĐÚNG cửa backend — hiện
 * mục mà máy chủ trả 403 thì người dùng tưởng hỏng.
 *
 * Mã mục (`id`) cũng là địa chỉ: 'chat' | 'legal' | 'drafts' là màn chính,
 * 'admin:<tab>' là một thẻ trong khu Quản trị, 'act:<việc>' là thao tác mở
 * hộp thoại (không đổi màn), 'nhom:<tên>' là mục cha chỉ để gập/mở.
 */
import type { LucideIcon } from 'lucide-react';
import {
  BookOpen,
  Boxes,
  CodeXml,
  FileCheck2,
  FilePenLine,
  FileSearch,
  KeyRound,
  LayoutDashboard,
  Layers,
  LockKeyhole,
  MessageSquare,
  MessageSquareWarning,
  Scale,
  ScrollText,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  UserRound,
  Users,
  UsersRound,
} from 'lucide-react';
import type { Stats } from '../../types';
import { canAccessAdmin, canSeeLeads, coTinhNang } from '../../constants';

type NguoiDung = Parameters<typeof coTinhNang>[0] & { role?: string; can_review?: boolean };

/** Màu biểu tượng — tên màu, CSS đổi sắc cho nền sáng/tối (app-sidebar.css, [data-c]). */
export type MauIcon = 'navy' | 'blue' | 'green' | 'gold' | 'red' | 'violet' | 'teal' | 'slate';

/** Số việc chờ lấy từ GET /stats (chỉ người vào được Quản trị mới gọi). */
type KhoaDem = keyof Pick<Stats, 'cho_duyet_nhan' | 'hoi_thoai_cho_duyet'>;

type MucGoc = {
  id: string;
  label: string;
  icon: LucideIcon;
  color?: MauIcon;
  /** Chú thích khi rê chuột. */
  hint?: string;
  /** Giữ id DOM cũ của nút điều hướng (nav-chat-btn, admin-tab-<id>) cho script kiểm thử. */
  domId?: string;
  dem?: KhoaDem;
  /** Câu đọc cho trình đọc màn hình, vd. "3 câu trả lời bị báo cáo chờ xử lý". */
  tipDem?: (n: number) => string;
  hien?: (u: NguoiDung) => boolean;
  children?: MucGoc[];
};

type KhuGoc = {
  key: string;
  label: string;
  icon: LucideIcon;
  home: string;
  hien?: (u: NguoiDung) => boolean;
  groups: { label: string; items: MucGoc[] }[];
};

/** Mục đã lọc theo quyền và gắn số việc chờ — giao diện chỉ làm việc với kiểu này. */
export type NavItem = {
  id: string;
  label: string;
  icon: LucideIcon;
  color?: MauIcon;
  hint?: string;
  domId?: string;
  badge?: number;
  tip?: string;
  children?: NavItem[];
};
export type NavGroup = { label: string; items: NavItem[] };
export type NavArea = { key: string; label: string; icon: LucideIcon; home: string; groups: NavGroup[] };

const laAdmin = (u: NguoiDung) => u?.role === 'admin';
const laBanQt = (u: NguoiDung) => u?.role === 'admin' || u?.role === 'ban_qt';

const KHU: KhuGoc[] = [
  {
    key: 'tro-ly',
    label: 'Trợ lý',
    icon: MessageSquare,
    home: 'chat',
    groups: [
      {
        label: '',
        items: [
          { id: 'chat', label: 'Hội thoại AI', icon: MessageSquare, color: 'blue', domId: 'nav-chat-btn' },
          // Khách vào được hai khu này nếu quản trị đã bật chức năng (20/09/2026).
          {
            id: 'legal',
            label: 'Kiểm tra pháp lý & mẫu',
            icon: Scale,
            color: 'violet',
            domId: 'nav-legal-btn',
            hien: (u) => coTinhNang(u, 'kiem_tra'),
          },
          {
            id: 'drafts',
            label: 'Soạn tài liệu',
            icon: FilePenLine,
            color: 'teal',
            domId: 'nav-drafts-btn',
            hien: (u) => coTinhNang(u, 'soan_thao'),
          },
        ],
      },
    ],
  },
  {
    key: 'quan-tri',
    label: 'Quản trị',
    icon: ShieldCheck,
    home: 'admin:overview',
    // Khớp require_reviewer / require(admin) của backend.
    hien: (u) => canAccessAdmin(u),
    groups: [
      {
        label: '',
        items: [{ id: 'admin:overview', label: 'Tổng quan', icon: LayoutDashboard, color: 'navy' }],
      },
      {
        label: 'Vận hành',
        items: [
          { id: 'admin:clients_360', label: 'Hồ sơ khách 360°', icon: UsersRound, color: 'blue' },
          {
            id: 'admin:learn',
            label: 'Duyệt câu trả lời bị báo cáo',
            icon: MessageSquareWarning,
            color: 'red',
            dem: 'hoi_thoai_cho_duyet',
            tipDem: (n) => `${n} câu trả lời bị báo cáo chờ xử lý`,
          },
          // Khách để lại liên hệ qua khung chat website — đúng nhóm GET /leads cho phép.
          { id: 'admin:leads', label: 'Khách quan tâm', icon: UserRound, color: 'green', hien: canSeeLeads },
          // 'feedback' (Đánh giá của người dùng) đã gỡ khỏi menu 18/09/2026 — mã màn vẫn còn.
        ],
      },
      {
        label: 'Tri thức',
        items: [
          { id: 'admin:browse_docs', label: 'Tra cứu tài liệu', icon: FileSearch, color: 'blue' },
          {
            id: 'admin:review',
            label: 'Duyệt nhãn tài liệu',
            icon: FileCheck2,
            color: 'gold',
            dem: 'cho_duyet_nhan',
            tipDem: (n) => `${n} tài liệu chờ duyệt nhãn`,
          },
          { id: 'admin:documents', label: 'Kho tài liệu đã học', icon: BookOpen, color: 'green' },
          {
            id: 'nhom:mau',
            label: 'Mẫu',
            icon: Boxes,
            color: 'violet',
            hint: 'Skill (cách làm việc) và bộ .docx mẫu để AI điền.',
            children: [
              // Nhãn cũ "Mẫu phương pháp" giữ trong ngoặc: tài liệu hướng dẫn và ô
              // tích trong Hội thoại AI vẫn gọi tên đó.
              { id: 'admin:methods', label: 'Skill (mẫu phương pháp)', icon: Boxes, color: 'violet' },
              // Bộ .docx mẫu đi cùng nhau (hợp đồng + phụ lục + biên bản…) — AI điền cả bộ.
              { id: 'admin:bo_mau', label: 'Bộ mẫu hồ sơ', icon: Layers, color: 'teal' },
            ],
          },
        ],
      },
    ],
  },
];

/** Ghim dưới cùng menu, dùng chung mọi khu. */
const CAI_DAT: MucGoc = {
  id: 'nhom:cai-dat',
  label: 'Cài đặt',
  icon: Settings,
  color: 'slate',
  children: [
    { id: 'admin:users', label: 'Người dùng & Phòng ban', icon: Users, color: 'green', hien: laAdmin },
    { id: 'admin:settings', label: 'Cài đặt AI', icon: SlidersHorizontal, color: 'navy', hien: laAdmin },
    // Nhật ký chỉ đọc — admin + Ban QT (backend: SEE_ALL).
    { id: 'admin:audit', label: 'Nhật ký hệ thống', icon: ScrollText, color: 'slate', hien: laBanQt },
    {
      id: 'nhom:developers',
      label: 'Developers',
      icon: CodeXml,
      color: 'violet',
      hint: 'Khoá cho hệ thống ngoài (CRM, HDS Work, chatbot bên thứ ba) gọi API.',
      children: [{ id: 'admin:tich_hop', label: 'Khoá API & tích hợp', icon: KeyRound, color: 'gold', hien: laAdmin }],
    },
    { id: 'act:doi-mat-khau', label: 'Đổi mật khẩu', icon: LockKeyhole, color: 'blue' },
  ],
};

/** Lọc theo quyền + gắn số việc chờ. Mục cha không còn mục con nào thì bỏ luôn. */
function loc(list: MucGoc[], u: NguoiDung, dem: Partial<Stats> | null): NavItem[] {
  const out: NavItem[] = [];
  for (const m of list) {
    if (m.hien && !m.hien(u)) continue;
    const { hien: _h, dem: k, tipDem, children, ...rest } = m;
    if (children) {
      const con = loc(children, u, dem);
      if (con.length) out.push({ ...rest, children: con });
      continue;
    }
    const n = k && dem ? Number(dem[k] || 0) : 0;
    out.push({ ...rest, ...(n > 0 ? { badge: n, tip: tipDem ? tipDem(n) : `${n} việc chờ` } : {}) });
  }
  return out;
}

export function dungMenu(u: NguoiDung, dem: Partial<Stats> | null): { areas: NavArea[]; settings: NavItem | null } {
  const areas = KHU.filter((a) => !a.hien || a.hien(u)).map(({ hien: _h, groups, ...a }) => ({
    ...a,
    groups: groups.map((g) => ({ label: g.label, items: loc(g.items, u, dem) })).filter((g) => g.items.length),
  }));
  const [settings = null] = loc([CAI_DAT], u, dem);
  return { areas, settings };
}

/** Đường từ mục gốc tới mục `id` (gồm các mục cha), rỗng nếu không có. */
export function trail(roots: NavItem[], id: string): NavItem[] {
  for (const it of roots) {
    if (it.id === id) return [it];
    if (it.children) {
      const t = trail(it.children, id);
      if (t.length) return [it, ...t];
    }
  }
  return [];
}

/** Mã trang đang xem, cùng hệ với `id` ở trên ('chat', 'admin:review'…). */
export const maTrang = (view: string, adminTab: string) => (view === 'admin' ? `admin:${adminTab}` : view);

export const rootsOf = (a: NavArea) => a.groups.flatMap((g) => g.items);
/** Khu chứa trang `id`; trang trong Cài đặt (chung mọi khu) thì không thuộc khu nào. */
export const areaOf = (areas: NavArea[], id: string) => areas.find((a) => trail(rootsOf(a), id).length > 0);
export const leafSum = (list: NavItem[]): number =>
  list.reduce((n, it) => n + (it.children ? leafSum(it.children) : it.badge ?? 0), 0);
export const tipsOf = (list: NavItem[]): string[] =>
  list.flatMap((it) => (it.children ? tipsOf(it.children) : it.tip ? [it.tip] : []));

/** Tên trang + đường nhóm, cho thanh trên cùng ("Quản trị › Tri thức"). */
export function timTrang(menu: { areas: NavArea[]; settings: NavItem | null }, id: string) {
  for (const a of menu.areas) {
    for (const g of a.groups) {
      const t = trail(g.items, id);
      if (t.length) {
        const muc = t[t.length - 1];
        return { muc, path: [a.label, g.label, ...t.slice(0, -1).map((x) => x.label)].filter(Boolean) };
      }
    }
  }
  if (menu.settings) {
    const t = trail([menu.settings], id);
    if (t.length) return { muc: t[t.length - 1], path: t.slice(0, -1).map((x) => x.label) };
  }
  return null;
}

/** Bỏ dấu tiếng Việt để tìm không cần gõ dấu: "duyet nhan" khớp "Duyệt nhãn". */
export const boDau = (s: string) =>
  s
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase();
