/**
 * Tiện ích giao diện dùng chung (I8, 11/11/2026). Trước đây mỗi tệp chép một
 * bản; chỉ gom những bản GIỐNG NHAU về hành vi — bản nào khác có chủ ý thì giữ
 * tại chỗ kèm lý do (vd fmtLuc của LichChayCard bỏ năm cho cột hẹp).
 */
import type { UserRole } from '../types';

/** Ô nhập chuẩn của các tab quản trị. Nơi cần cỡ chữ riêng thì nối thêm
 *  `text-xs`/`text-sm` — không có lớp cỡ chữ nào ở đây để khỏi đè nhau. */
export const inputClass =
  'w-full px-3 py-2 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl focus:ring-2 focus:ring-hds-blue focus:outline-none transition-colors';

/** Thứ tự vai trong ô chọn vai — chung cho tạo mới và sửa tài khoản, lệch nhau
 *  là một màn chọn được vai mà màn kia không có. */
export const ROLE_OPTIONS: UserRole[] = [
  'admin',
  'ban_qt',
  'truong_bph',
  'chuyen_vien',
  'tro_ly',
  'client_free',
  'client_plus',
  'client_pro',
];

/** Giờ:phút hiện tại cho dấu thời gian tin nhắn mới. */
export const nowLabel = (): string =>
  new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });

/** Thời lượng mili giây → "850ms" / "3.2s"; không có số thì chuỗi rỗng. */
export const fmtSec = (ms?: number | null): string =>
  typeof ms !== 'number' ? '' : ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`;

/** Dung lượng tệp: B / KB (làm tròn) / MB (một chữ số lẻ). */
export function dinhDangDungLuong(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Cuộn tới một tin nhắn đang có trên màn và viền sáng nó một nhịp. Trả về false nếu tin
 *  đó không nằm trong phần đang hiển thị. Dùng chung: tìm hội thoại, ghi chú, mở từ kết quả. */
export function denTinNhan(id: number): boolean {
  const el = document.getElementById(`chatmsg-${id}`);
  if (!el) return false;
  el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  el.classList.add('ring-2', 'ring-hds-gold');
  setTimeout(() => el.classList.remove('ring-2', 'ring-hds-gold'), 1600);
  return true;
}
