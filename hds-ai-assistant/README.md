# HDS AI Assistant — Giao diện Trợ lý Pháp lý & Quản trị

Giao diện web cho hệ thống trợ lý AI pháp lý nội bộ của **Công ty Luật HDS**.
Đây là phần frontend; toàn bộ nghiệp vụ, phân quyền và RAG nằm ở backend FastAPI
trong thư mục [`../hds-ai`](../hds-ai).

## Yêu cầu

- Node.js 20 trở lên
- Backend `hds-ai` đang chạy tại `http://localhost:8000` (không bắt buộc — xem
  phần Chế độ giả lập bên dưới)

## Chạy ứng dụng

```bash
npm install
```

```bash
npm run dev
```

Ứng dụng chạy tại `http://localhost:3000`.

Các lệnh khác:

```bash
npm run build
```

```bash
npm run lint
```

## Kết nối backend

Địa chỉ backend lấy từ `VITE_API_BASE_URL` lúc build: `npm run dev` mặc định
`http://localhost:8000`, bản production đọc `.env.production` (`/api`, nginx
chuyển tiếp sang FastAPI cùng origin). Chỉ ở `npm run dev` mới đổi tạm được địa
chỉ này trong hộp **Cấu hình kết nối** (biểu tượng máy chủ trên thanh tiêu đề,
có nút *Về mặc định*); bản production không có hộp này và không đọc địa chỉ đã
lưu trong trình duyệt.

Xác thực dùng **JWT**: sau khi `POST /auth/login` thành công, token được lưu vào
`localStorage` và tự đính kèm vào mọi request qua header
`Authorization: Bearer <token>`. Quyền hạn do backend đọc từ token, giao diện
không thể tự nâng quyền.

Token hết hạn giữa phiên (máy chủ trả 401) thì giao diện tự đăng xuất về màn
đăng nhập; đăng xuất cũng cắt lượt trả lời đang chạy.

### Chế độ giả lập

Mất kết nối backend thì ứng dụng **chỉ báo lỗi**, không bao giờ tự chuyển sang
dữ liệu mẫu (người dùng có thể nhầm dữ liệu mẫu là thật). Chế độ giả lập chỉ
bật được thủ công ở `npm run dev` (hoặc bản build có
`VITE_ENABLE_MOCK_MODE=true`): công tắc trong hộp Cấu hình kết nối, hoặc
`localStorage.hds_mock_mode = '1'`. Khi bật, huy hiệu trên thanh tiêu đề đổi
thành *Dữ liệu giả lập*. Mã và dữ liệu mẫu nằm ở `src/api.mock.js`, chỉ nạp khi
được phép nên không có trong gói production.

### Tài khoản

Tài khoản do backend tạo bằng `python -m app.seed_accounts` (chỉ tạo một tài
khoản admin). **Mật khẩu không được nhúng trong mã nguồn** và phải lấy từ đầu
ra của lệnh seed. Hãy đổi mật khẩu ngay sau lần đăng
nhập đầu tiên.

## Bí mật và cấu hình

Không có mật khẩu nào nằm trong mã nguồn. Mọi thành phần đọc bí mật từ biến môi
trường và **dừng lại kèm thông báo** nếu thiếu, thay vì âm thầm dùng một giá trị
mặc định mà bất kỳ ai đọc repo cũng biết:

| Biến | Nơi dùng | Khi thiếu |
| --- | --- | --- |
| `JWT_SECRET` | `hds-ai/app/auth.py` | Đăng nhập báo lỗi ngay; cũng bị từ chối nếu ngắn hơn 32 ký tự hoặc còn là chuỗi mẫu |
| `DB_PASSWORD`, `APP_DB_PASSWORD` | `hds-ai/app/db.py`, `docker-compose.yml` | Kết nối báo lỗi; `docker compose up` dừng kèm thông báo |

Thư mục này chỉ có biến `VITE_*` của giao diện (xem `.env.example`); bí mật
của backend nằm ở `hds-ai/.env`.

Sinh khoá JWT ngẫu nhiên:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`.gitignore` chặn `.env`, `backups/` và `*.dump`. Bản sao lưu CSDL chứa mật
khẩu vai PostgreSQL nên tuyệt đối không commit.

## Cấu trúc mã nguồn

| Đường dẫn | Vai trò |
| --- | --- |
| `src/api.js` | Toàn bộ lệnh gọi backend. Nơi duy nhất biết về HTTP. |
| `src/api.mock.js` | Backend giả lập — chỉ nạp ở bản phát triển/demo. |
| `src/api.ts` | Khai báo kiểu cho `api.js`. |
| `src/types.ts` | Hình dạng dữ liệu trao đổi với backend. |
| `src/constants.ts` | Enum dùng chung: loại tài liệu, mức truy cập, trạng thái vụ việc, vai người dùng. |
| `src/context/AppContext.tsx` | Phiên đăng nhập, hội thoại, chủ đề sáng/tối, thông báo. |
| `src/components/chat/` | Màn hình hội thoại: danh sách hội thoại, bong bóng tin nhắn, tải tài liệu. |
| `src/components/admin/` | 13 tab quản trị (một số chỉ hiện theo vai). Tải riêng khi mở khu Quản trị. |
| `src/components/auth/` | Đăng nhập và đổi mật khẩu. |
| `src/utils/` | Tiện ích dùng chung (lớp ô nhập, định dạng giờ/dung lượng, mốc phiên đăng nhập). |
| `src/index.css` | Bảng màu thương hiệu HDS, biến thể chế độ tối, keyframes. |

### Khu vực quản trị

Danh sách tab nằm ở `TABS` trong `src/components/admin/AdminLayout.tsx`.

Vận hành:

1. **Tổng quan** — số liệu hệ thống, kho tài liệu, lịch chạy.
2. **Hồ sơ khách 360°** — lịch sử, vấn đề tồn đọng, cảnh báo thời hiệu, gợi ý
   chiến lược, danh sách vụ việc và tài liệu.
3. **Duyệt câu trả lời bị báo cáo** — thẩm định trước khi nạp vào kho tri thức.
4. **Khách quan tâm** — liên hệ để lại từ kênh public (theo quyền).
5. **Người dùng & Phòng ban** — chỉ `admin`.
6. **Cài đặt AI** — chỉ `admin`.
7. **Khoá API & tích hợp** — chỉ `admin`.
8. **Nhật ký hệ thống** — ban quản trị.

Tri thức:

9. **Tra cứu tài liệu** — danh mục toàn công ty, tự che tên hồ sơ ngoài phòng ban.
10. **Duyệt nhãn tài liệu** — gán loại, mức truy cập và khách hàng sở hữu.
11. **Kho tài liệu đã học** — tra cứu tri thức AI đã tiếp thu.
12. **Mẫu phương pháp** — quy trình phân tích chuẩn theo từng loại vụ việc.
13. **Bộ mẫu hồ sơ** — bộ file mẫu để điền cả bộ hồ sơ từ chat.

## Ràng buộc dữ liệu cần lưu ý

Các giá trị dưới đây có ràng buộc `CHECK` trong `hds-ai/sql/schema.sql`. Gửi sai
sẽ bị backend từ chối, nên khi bổ sung tính năng hãy lấy từ `src/constants.ts`
thay vì viết chuỗi trực tiếp.

- `doc_type`: `law`, `ban_an`, `an_le`, `mau_hd`, `nhan_hieu`, `thu_mau`,
  `quy_trinh`, `ho_so_ns`, `ho_so_kh`, `advisory`, `filing`, `contract`, `other`
- `access_level`: `public`, `internal`, `client`
- `matters.status`: `tiep_nhan`, `dang_xu_ly`, `tam_dung`, `hoan_thanh`
- `users.role`: `admin`, `ban_qt`, `truong_bph`, `chuyen_vien`, `tro_ly`,
  `client_free`, `client_plus`, `client_pro`

Ngoài ra:

- `conversation_id`, `client_id`, `document_id` đều là **số nguyên**.
- Tài liệu `access_level = 'client'` bắt buộc có `client_id`.
- Tài khoản vai `client_*` bắt buộc gắn với một khách hàng.
- File đính kèm gắn với một hội thoại (`conversation_id`). Thả file vào cuộc trò
  chuyện mới chưa có mã thì giao diện tự tạo hội thoại trước (`POST
  /conversations`) rồi mới tải lên — không cần hỏi câu đầu tiên.

## Giao diện

Bảng màu lấy đúng theo bộ biến của giao diện quản trị gốc
(`hds-ai/app/admin_ui.py`) và khai báo lại thành token Tailwind trong
`src/index.css`:

| Token | Mã màu | Dùng cho |
| --- | --- | --- |
| `hds-navy` | `#1f3864` | Màu chủ đạo: thanh tiêu đề, nút chính |
| `hds-blue` | `#2e74b5` | Nhấn phụ, viền focus |
| `hds-soft` | `#f2f6fb` | Nền trang ở chế độ sáng |
| `hds-gold` | `#f9a825` | Điểm nhấn thương hiệu, tab đang chọn |
| `hds-red` | `#c00000` | Cảnh báo, lỗi |
| `hds-green` | `#2e7d32` | Thành công, đã duyệt |

Chế độ tối bật bằng class `dark` trên thẻ `<html>` (khai báo qua
`@custom-variant` trong `src/index.css`) và được ghi nhớ trong `localStorage`.
