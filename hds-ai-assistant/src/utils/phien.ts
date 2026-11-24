/**
 * Mốc "phiên đăng nhập" dùng chung cho các lượt chạy nền (stream trả lời).
 *
 * Đăng xuất là lúc khung chat bị THÁO khỏi màn hình (App.tsx dựng màn đăng
 * nhập), nên chốt dựa vào render như LegalCheckWorkspace chỉ chạy khi người
 * sau đã vào. Trong khoảng giữa đó lượt cũ vẫn chạy và từng ghi được mã hội
 * thoại, tin nhắn của người trước vào khung chat của người sau (rà soát
 * 11/11/2026, A12). AppContext gọi ketThucPhien() ngay trong logout; nơi nào
 * giữ lượt chạy nền thì đăng ký khiKetThucPhien() để cắt nó, và so layPhien()
 * trước mỗi lần ghi để vứt sự kiện về muộn.
 */
let phien = 0;
const nguoiNghe = new Set<() => void>();

export const layPhien = (): number => phien;

export function ketThucPhien(): void {
  phien += 1;
  nguoiNghe.forEach((f) => {
    try {
      f();
    } catch {
      /* một nơi dọn lỗi không được chặn các nơi còn lại */
    }
  });
}

export function khiKetThucPhien(f: () => void): () => void {
  nguoiNghe.add(f);
  return () => {
    nguoiNghe.delete(f);
  };
}
