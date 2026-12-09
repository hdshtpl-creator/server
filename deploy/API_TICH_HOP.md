# HDS INTEGRATION API v1 — CRM VÀ HỆ THỐNG NGOÀI

Tài liệu tham chiếu trong mã nguồn (cập nhật 08/12/2026). Hiện có **47 đường** dưới `/integration/v1`:
31 đường v1 (mục 2) + 13 đường v2 cho HDS Work (mục 2b) + 3 đường MCP (mục 7). Bản Word gửi đội CRM `HDS_Integration_API_v1.docx`
là bản 29/09 — chưa có các đường xem thẳng (01/10) và v2 (04/11).

> 04/11/2026: thêm API v2 cho HDS Work — bảng đầy đủ ở mục 2b (đường dẫn vẫn `/integration/v1`, 31 đường
> cũ không đổi): vụ việc + thành viên (`/cases`), sửa thông tin / khôi phục / xoá
> vĩnh viễn tài liệu, hỏi AI theo nhân viên và khách (`/chat/staff`,
> `/chat/customer`, `/chat/conversations`), webhook, giới hạn IP theo khoá, 429.
> Gửi tệp nay nhận mọi loại trừ tệp chạy được (loại trợ lý không đọc: `unsupported`).
> Mã: `app/tich_hop_vu_viec.py`, `app/tich_hop_hoi.py`, `app/tich_hop_su_kien.py`;
> quyền đọc của hai kênh riêng nằm trong `sql/schema.sql` (mức `work`, `work_khach`).
> Kiểm trên máy chủ thật bằng khách thử: `deploy/kiem-thu-api-v2.py`.

> 29/09/2026: đổi toàn bộ API công khai sang tiếng Anh (chủ dự án: "cho chuyên
> nghiệp") trước khi CRM tích hợp. Đường cũ `/tich-hop/v1/*` đã bỏ; mã quyền cũ
> (`khach:doc`…) vẫn được hiểu và `schema.sql` tự đổi các khoá đã cấp.

## 0. Nguyên tắc

- **Máy chủ HDS là nơi lưu bản gốc DUY NHẤT** của hồ sơ khách, hợp đồng và hồ sơ
  nhân viên. **CRM chỉ là đầu cầu**: không giữ tệp, gọi API để gửi, liệt kê, tải
  về, xem phiên bản cũ và gỡ.
- Mọi tệp của một hồ sơ — kể cả tệp cũ không do CRM gửi — CRM xem và tải được.
  Bản cũ không bao giờ mất: gửi bản sửa / đổi tên / gỡ đều lưu bản trước.
- **Xoá phải đi qua API.** Chỉ xoá tệp trên đĩa thì trợ lý vẫn trả lời bằng nội
  dung đã học.
- **Duyệt:** tài liệu gửi sang **tự duyệt** (trợ lý dùng ngay) trừ khi máy đọc
  lỗi quá 20% chữ — khi đó `pending_review`, chờ người duyệt trên web.
- Đường dẫn, tên trường, giá trị trạng thái, mã quyền: **tiếng Anh**. Nội dung
  `detail` (lỗi) và `description`: tiếng Việt cho người dùng cuối đọc.

## 1. Kết nối và xác thực

| | |
|---|---|
| Base URL | `https://<tên-miền>/api/integration/v1`; cùng máy chủ: `http://127.0.0.1:8000/integration/v1` |
| Khoá | `X-API-Key: hdsi_…` **hoặc** `Authorization: Bearer hdsi_…` |
| User-Agent | Cloudflare chặn `Python-urllib/*` (403, thân `error code: 1010`, chưa tới máy chủ). `requests`, `axios`, Node, Go, Java, Postman đều qua (đo 05/11/2026) |
| Ai cấp | Admin: **Quản trị → Khoá API & tích hợp → Cấp khoá mới**, bộ quyền *CRM* |
| Khoá hiện | **đúng một lần** lúc cấp; máy chủ chỉ giữ bản băm |
| Mất khoá | thu hồi rồi cấp khoá mới **cùng tên nguồn** (`crm`) — dữ liệu đã gửi vẫn nhận ra |
| Sửa quyền | nút **Sửa quyền** trên khoá đang dùng — chuỗi khoá không đổi |

| Permission | Cho phép |
|---|---|
| `clients:read` | Xem khách; cần có để thao tác tài liệu của khách |
| `clients:write` | Tạo khách, xin cấp mã |
| `employees:read` | Xem nhân viên; cần có để thao tác tài liệu của nhân viên |
| `employees:write` | Tạo / cập nhật nhân viên, xin cấp mã NV |
| `documents:read` | Liệt kê tệp, trạng thái, đối soát, tải tệp gốc và phiên bản cũ |
| `documents:write` | Gửi tài liệu, link `external_id` cho tệp cũ |
| `documents:delete` | Gỡ tài liệu |
| `chat` | Hỏi trợ lý (khoá riêng gắn một tài khoản khách, mục 5) |
| `cases:read`, `cases:write`, `documents:purge`, `chat:staff`, `chat:customer` | Quyền của v2 — xem mục 2b |

Lỗi: `401` khoá sai/thu hồi (khoá `hds_…` của tài khoản khách cũng 401) · `403`
thiếu quyền (`detail` nêu tên quyền) hoặc gọi từ IP ngoài danh sách cho phép của khoá · `429` quá
giới hạn tần suất, chờ đúng số giây ở header `Retry-After` · `404` không có mã · `400` dữ liệu sai ·
`409` `external_id` đã dùng cho tệp/hồ sơ khác · `410` tệp đã gỡ · `413`/`415`
tệp quá 50 MB / sai định dạng · `5xx` thử lại sau 1–5 phút (mọi thao tác gọi lặp
lại được).

## 2. Endpoint

| # | Method | Endpoint | Permission | Việc |
|---|---|---|---|---|
| 1 | GET | `/me` | — | Thử kết nối: `name`, `source`, `permissions`, `queued` |
| 2 | GET | `/clients?q=&external_id=&offset=&limit=` | `clients:read` | Danh sách / tìm khách (mã mới nhất trước, `limit` ≤500) |
| 3 | POST | `/clients` `{name, code?, external_id?}` | `clients:write` | Tạo khách; thiếu `code` → máy chủ cấp mã kế tiếp; trùng → `existed: true` |
| 4 | GET | `/clients/{code}` | `clients:read` | Một khách |
| 5 | GET | `/clients/{code}/files` | `clients:read` + `documents:read` | MỌI tệp trong hồ sơ (kể cả tệp cũ) |
| 6 | GET | `/clients/{code}/files/download?path=` | `clients:read` + `documents:read` | Tải một tệp theo `path` |
| 7 | POST | `/clients/{code}/documents` (multipart) | `clients:read` + `documents:write` | Gửi tệp / bộ hồ sơ |
| 8 | POST | `/clients/{code}/files/link` `{path, external_id, metadata?}` | `clients:read` + `documents:write` | Gắn `external_id` cho tệp cũ |
| 9 | GET | `/clients/{code}/documents?updated_since=` | `clients:read` + `documents:read` | Tài liệu có `external_id` của khách |
| 10–17 | | `/employees…` | `employees:*` | Như 2–9, thay `/clients/{code}` bằng `/employees/{code}` |
| 18 | GET | `/documents?client_code=&employee_code=&updated_since=` | `documents:read` | Đối soát (≤1000/trang) |
| 19 | GET | `/documents/{external_id}` | `documents:read` | Trạng thái |
| 20 | GET | `/documents/{external_id}/download` | `documents:read` | Tệp gốc bản đang dùng + `X-Checksum-MD5` |
| 21 | GET | `/documents/{external_id}/versions` | `documents:read` | Phiên bản đã lưu + bản hiện tại |
| 22 | GET | `/documents/{external_id}/versions/{version}/download` | `documents:read` | Tải một phiên bản |
| 23 | DELETE | `/documents/{external_id}?username=` | `documents:delete` | Gỡ: trợ lý xoá ngay phần đã học, bản cuối được lưu (khôi phục được). Có `username` thì người đó phải có `delete_access` (mục 2c) |
| 24 | GET | `/documents/{external_id}/preview` | `documents:read` | Xem thẳng (inline): PDF/ảnh/văn bản nguyên bản, Word/Excel → PDF |
| 25 | GET | `/clients/{code}/files/preview?path=` | `clients:read` + `documents:read` | Như 24, theo `path` (tệp cũ chưa có mã) |
| 26 | GET | `/employees/{code}/files/preview?path=` | `employees:read` + `documents:read` | Như 25 cho nhân viên |
| 27 | POST | `/documents/{external_id}/view-link` `{mode?, expires_in?}` | `documents:read` | Link tạm cho TRÌNH DUYỆT mở thẳng (không cần khoá) |
| 28 | POST | `/clients/{code}/files/view-link` `{path, mode?, expires_in?}` | `clients:read` + `documents:read` | Như 27, theo `path` |
| 29 | POST | `/employees/{code}/files/view-link` `{path, mode?, expires_in?}` | `employees:read` + `documents:read` | Như 28 cho nhân viên |
| 30 | GET | `/view/{token}` | — (link là quyền) | Mở link tạm: xem inline hoặc tải về |
| 31 | POST | `/chat` `{question, conversation_id?}` | `chat` | Hỏi trợ lý |

Gửi tệp (7, 15) — `multipart/form-data`: `files` (lặp), `external_id` (lặp cùng
thứ tự; bỏ trống → `<code>__<tên tệp>`), `folder` (loại giấy tờ: `Hợp đồng`, `Thư
tư vấn`, `Hồ sơ nộp cơ quan`, `Bản án`, `Công nợ`…; tối đa 3 tầng), `metadata`
(JSON tự do). ≤50 tệp/lần, ≤50 MB/tệp. Nhận mọi loại tệp trừ tệp chạy được (.exe, .msi, .bat, .cmd, .ps1, .vbs, .js, .dll, .scr).
Tệp **trùng tên** với tệp đã có trong cùng thư mục hồ sơ = **phiên bản mới** của tệp đó (mục 2c).

Nhân viên (11) — `{full_name, code?, title?, status?, external_id?, folder?, username?,
department?, role?, all_cases?, hr_access?, finance_access?, delete_access?}`;
thiếu `code` → `NVxxxx`; `folder` = thư mục có sẵn để nhận về (danh sách ở
`unassigned_folders` của đường 10). `status`: `active`, `on_leave`, `inactive`,
`terminated`. Trợ lý đếm quân số theo danh sách nhân viên — **đăng ký đủ**.

## 2b. API v2 — HDS Work theo vụ việc (04/11/2026)

Cùng tiền tố `/integration/v1` (31 đường ở mục 2 không đổi). Tổng cộng **44 đường**: 31 của v1 + 13 dưới đây.
Mã: `app/tich_hop_api.py` (định tuyến), `app/tich_hop_vu_viec.py`, `app/tich_hop_hoi.py`. Bộ quyền gợi ý trên
màn cấp khoá: *HDS Work — tài liệu, vụ việc, nhân viên* (`hds_work`) và **khoá riêng** *HDS Work — hỏi đáp*
(`hds_work_hoi` = `chat:staff` + `chat:customer`).

| # | Method | Endpoint | Permission | Việc |
|---|---|---|---|---|
| 32 | GET | `/cases?customer_id=&client_code=&status=&updated_since=&offset=&limit=` | `cases:read` | Danh sách vụ (`limit` ≤500) |
| 33 | POST | `/cases` `{case_id, case_name, customer_id?, client_code?, case_code?, lead_lawyer?, status?}` | `cases:write` | Tạo / cập nhật vụ theo `case_id`; khách phải có sẵn |
| 34 | GET | `/cases/{case_id}` | `cases:read` | Một vụ |
| 35 | GET | `/cases/{case_id}/documents?updated_since=&offset=&limit=` | `cases:read` + `documents:read` + `clients:read` | Tài liệu của vụ (≤1000/trang) |
| 36 | PUT | `/cases/{case_id}/members` `{members: [...]}` | `cases:write` | **Thay cả danh sách** thành viên; luật sư chính tự tính, không cần liệt kê. Trả `member_count`, `unknown_usernames` |
| 37 | POST | `/cases/{case_id}/attach-legacy` | `cases:write` + `documents:write` + `clients:read` | Gắn mọi tệp của khách chưa thuộc vụ nào vào vụ này; gọi lặp an toàn. Trả `attached`, `new_external_ids`, `skipped` |
| 38 | PATCH | `/documents/{external_id}` `{case_id?, is_shared?, shared_expire_at?, folder?, file_name?, metadata?}` | `documents:write` | Sửa thông tin không gửi lại tệp; chỉ trường có mặt mới đổi (`shared_expire_at: null` là xoá hạn) |
| 39 | POST | `/documents/{external_id}/versions/{version}/restore` | `documents:write` + `documents:read` | Đưa một phiên bản cũ thành bản đang dùng (bản hiện tại được lưu trước) |
| 40 | POST | `/documents/{external_id}/purge` `{requested_by, reason}` | `documents:purge` | **XOÁ VĨNH VIỄN, không khôi phục được**: tệp, mọi phiên bản, dữ liệu đã học, trích đoạn trong lịch sử |
| 41 | POST | `/chat/staff` `{username, question, case_id?, conversation_id?}` | `chat:staff` | Nhân viên hỏi AI. Phạm vi do **máy chủ tự tính** từ thành viên vụ đã đồng bộ — lời gọi không mang quyền nào. Trả `answer`, `sources`, `conversation_id`, `username` |
| 42 | POST | `/chat/customer` `{customer_id, portal_user, question, conversation_id?}` | `chat:customer` | Khách hỏi trên cổng: chỉ tài liệu chia sẻ còn hạn của đúng khách đó + văn bản pháp luật |
| 43 | GET | `/chat/conversations?username=` hoặc `?customer_id=&portal_user=` (`offset`, `limit` ≤200) | `chat:staff` (theo `username`) / `chat:customer` (theo khách) | Danh sách hội thoại |
| 44 | GET | `/chat/conversations/{conversation_id}?username=` hoặc `?customer_id=&portal_user=` | như 43 | Nội dung hội thoại; nguồn người xem không còn quyền (rời vụ, thôi chia sẻ, hết hạn) bị bỏ, `hidden_sources` cho biết số lượng |

Đường 18 (`GET /documents`) nhận thêm `case_id=` để lọc theo vụ.

**Quyền mới** (thêm vào bảng ở mục 1):

| Permission | Cho phép |
|---|---|
| `cases:read` | Xem vụ, thành viên và tài liệu của vụ |
| `cases:write` | Tạo / cập nhật vụ và thành viên — thành viên quyết định ai hỏi AI được trên tài liệu của vụ |
| `documents:purge` | Xoá vĩnh viễn tài liệu (đường 40). **Chỉ cấp khi cần** |
| `chat:staff` | Hỏi AI dưới danh nghĩa nhân viên theo `username` — ai giữ khoá này hỏi được dưới tên **bất kỳ** nhân viên nào, nên cấp khoá riêng và giới hạn IP |
| `chat:customer` | Hỏi AI dưới danh nghĩa khách trên cổng HDS Work |

**Giới hạn và lỗi riêng của v2:**

- **`403` theo IP**: khoá có danh sách IP cho phép (admin đặt ở màn khoá) thì gọi từ IP khác bị
  `403 "Địa chỉ IP … không được phép dùng khoá này"`. Khoá cũ chưa đặt danh sách thì không giới hạn — nên
  đặt cho mọi khoá có `documents:read` hoặc `chat:staff`.
- **`429` + header `Retry-After`** (giây): mỗi khoá tối đa `TICH_HOP_API_MOI_PHUT` lời gọi/phút (mặc định 600);
  riêng `/chat/staff` và `/chat/customer` tối đa `TICH_HOP_CAU_HOI_MOI_PHUT` câu hỏi/phút (mặc định 30). Chờ đúng
  số giây trong `Retry-After` rồi gọi lại.
- **Webhook**: admin đặt URL nhận sự kiện cho từng nguồn qua `GET/PUT /khoa-tich-hop/webhook/{nguon}`
  (đăng nhập web, không phải khoá `hdsi_`); mỗi lần gửi kèm `X-HDS-Signature` (HMAC-SHA256). Sự kiện tài liệu:
  `document.status_changed`, `document.removed`, `document.purged`.

Hướng dẫn chính thức gửi đội HDS Work (có ví dụ từng đường): `HDS_Integration_API_v2_05-11-2026`.

## 2c. Phiên bản khi trùng tên, quyền xoá, trợ lý chỉ dùng bản mới nhất (15/11/2026)

**Trùng tên = phiên bản mới.** Gửi tệp (đường 7, 15) mà thư mục đích đã có tệp cùng tên:

| Tệp đang có | Kết quả |
|---|---|
| Đã gắn `external_id` khác (cùng nguồn, cùng hồ sơ) | Thành bản mới của tài liệu đó. Kết quả trả `external_id` = **mã cũ**, kèm `requested_external_id` = mã vừa gửi và `merged_into_existing: true`. **Từ đây dùng mã cũ**; mã vừa gửi không được lưu (GET theo mã đó → `404`) |
| Chưa gắn mã (tệp cũ, thả tay, tải từ web) | Mã vừa gửi được gắn cho tệp đó, bản cũ thành phiên bản 1 |
| Nội dung y hệt bản đang dùng | `result: unchanged` (hoặc `linked_existing_file`), không thêm phiên bản |
| Đang được nhiều mã / hệ thống khác dùng chung | Như trước: lưu thành tệp riêng, tên có hậu tố `[mã]` |

Gửi lại cùng `external_id` vẫn là bản mới như trước. Lịch sử: đường 21–22, khôi phục: đường 39.

**Tên tệp giữ nguyên, số bản nằm trong dữ liệu.** Gửi lại `abc.doc` thì trên máy chủ vẫn chỉ có một
tệp `abc.doc` (bản mới nhất) — không đổi thành `abc-v2.doc`, vì tên + vị trí là danh tính tài liệu.
Kết quả gửi và trạng thái tài liệu có `version` = số của bản đang dùng (`null` khi đã gỡ); kết quả
gửi bản mới có thêm `archived_version` = số của bản cũ vừa lưu. Tải một phiên bản (đường 22) trả tên
kèm số bản: `abc (v1).doc`.

```json
POST /clients/1729/documents  (abc.doc, external_id=HD-1, đã có bản 1)
→ {"result":"new_version","external_id":"HD-1","file_name":"abc.doc","archived_version":1,"version":2,…}
GET /documents/HD-1/versions
→ {"items":[{"version":1,"file_name":"abc.doc","reason":"replaced","current":false},
            {"version":2,"file_name":"abc.doc","current":true}]}
```

**Bản cũ nằm ở đâu, trợ lý học bản nào.** Bản đang dùng nằm trong thư mục hồ sơ trong kho; trợ lý CHỈ
học tệp trong kho. Bản cũ được chép ra NGOÀI kho — `data/_phien_ban/<nguồn>/<external_id>/<số>__<tên>`
(tải từ web: `data/_phien_ban_kho/<đường dẫn tệp>/<số>__<tên>`) — bộ quét không thấy nên không bao giờ
học; chúng chỉ để tải về và khôi phục, và được sao lưu hằng đêm (`sao-luu.sh`). Khôi phục bản 1 thì
nội dung bản 1 được chép lại vào kho thành bản mới nhất (bản 3), trợ lý học lại và chỉ dùng bản đó.

**Trợ lý chỉ dùng bản mới nhất.** Khi bản mới thay vào, phần trợ lý đã học từ bản cũ bị xoá NGAY lúc
nhận tệp, không chờ học xong bản mới. Trong lúc bản mới đang học (`status: processing`, có khi vài phút
với bản scan) trợ lý không trả lời theo tài liệu đó; bản mới học hỏng (`failed`) thì trợ lý cũng không
quay về dùng bản cũ — gửi lại bản đọc được hoặc khôi phục phiên bản cũ (đường 39).

**Quyền xoá theo người.** `POST /employees` nhận `delete_access` (mặc định `false`; bật cho cả quản
trị bên HDS Work). Gỡ (đường 23) kèm `?username=<Username>`: máy chủ kiểm người đó đã đồng bộ, đang
làm việc (`status: active`) và có `delete_access` — thiếu một điều kiện là `403`, không gỡ; thành công
thì kết quả có `removed_by`. Không kèm `username` thì chỉ xét quyền `documents:delete` của khoá (như
trước) — **nên luôn gửi `username`** để máy chủ chặn và nhật ký ghi đúng người.

**Gỡ = trợ lý xoá phần đã học.** Gỡ (đường 23) xoá hẳn các đoạn và vector đã học khỏi CSDL; tệp gốc được
lưu thành phiên bản cuối và chuyển sang thùng đã gỡ — khôi phục bằng đường 39. Xoá vĩnh viễn (đường
40) vẫn là thao tác riêng, cần `documents:purge`.

Trên web trợ lý (không qua API): admin cấp **Quyền xoá tài liệu** cho từng tài khoản nội bộ ở
Quản trị → Người dùng (`POST /users/{id}/delete-permission?grant=`); tải trùng tên trong Kho tài liệu
thành phiên bản mới (`GET /kho/phien-ban?path=`, `GET /kho/phien-ban/tai?path=&so=`,
`POST /kho/phien-ban/khoi-phuc {path, so}`), bản cũ ở `data/_phien_ban_kho/`. Tệp do HDS Work quản lý
không thay được từ web (lịch sử phiên bản của nó nằm theo `external_id`).

## 2d. Xem thẳng trong trình duyệt (01/10/2026)

Mục tiêu: người dùng CRM bấm vào tệp là **xem ngay trong trang**, không phải tải
về; tải lên xong xem được luôn; sửa thì theo luồng tải về → sửa → gửi lại cùng
`external_id` (máy chủ giữ bản cũ).

- **Khoá `hdsi_` KHÔNG được xuống trình duyệt.** Máy chủ CRM xin **link tạm**
  (đường 27–29), trình duyệt mở link đó trực tiếp — nhúng `<iframe src=…>`,
  `<embed>` hoặc mở tab mới. Link ký bằng khoá bí mật máy chủ, gắn đúng một tệp
  + một chế độ (`preview` | `download`), hết hạn sau `expires_in` giây (60–3600,
  mặc định 600). Sửa một ký tự → 401; hết hạn → 410; khoá tạo link bị thu hồi hay
  bị bỏ quyền → link chết ngay.
- **Tải lên xong xem luôn:** kết quả gửi tệp (đường 7, 15) có sẵn `preview_url` +
  `preview_expires_at` cho mỗi tệp xem được.
- **Mở hồ sơ bất kỳ xem nhanh:** `GET /clients/{code}/files?with_links=true` trả
  `preview_url` + `download_url` cho TỪNG tệp (kể cả tệp cũ) trong một lời gọi.
- **Loại xem được:** PDF, PNG/JPG/WEBP, TXT/MD phát nguyên bản; DOCX/DOC/XLSX/CSV
  đổi sang PDF bằng LibreOffice một lần rồi giữ lại (tệp CRM gửi được đổi sẵn ngay
  sau khi học — mở lần đầu cũng nhanh; tệp cũ mở lần đầu chờ vài giây). Loại khác
  (ZIP, TIFF…) → `415`, xin link `mode=download`.
- Phản hồi có `Cache-Control: private, no-store` (Cloudflare / trình duyệt dùng
  chung không lưu bản sao), `X-Content-Type-Options: nosniff`; tệp khách không
  bao giờ phát dạng HTML. Mỗi lần mở được ghi nhật ký (`tich_hop_xem`).
- `PUBLIC_API_BASE` trong `.env` (tuỳ chọn) ép địa chỉ gốc của link; không đặt
  thì dựng `https://<tên miền>/api`.

```json
POST /integration/v1/documents/HD-2026-0001/view-link   {"expires_in": 300}
→ {"url":"https://<tên-miền>/api/integration/v1/view/eyJ2Ijox…","mode":"preview",
   "expires_in":300,"expires_at":"2026-10-01T03:10:00+00:00"}
```

## 3. Giá trị trả về

| Trường | Giá trị |
|---|---|
| `status` (tài liệu) | `received` → `processing` → `learned` / `pending_review` / `failed`; `removed` |
| `status` (tệp, đường 5/13) | `learned`, `learned_with_warnings`, `pending_review`, `not_learned`, `failed`, `unsupported` |
| `result` (gửi / link / gỡ) | `created`, `new_version`, `unchanged`, `linked_existing_file`, `linked`, `already_linked`, `removed`, `already_removed` |
| `requested_external_id`, `merged_into_existing` | Chỉ có khi tệp trùng tên được gộp vào tài liệu đã có — `external_id` là mã cần dùng tiếp (mục 2c) |
| `removed_by` | Username đã gỡ (đường 23 kèm `username`) |
| `version` | Số phiên bản của bản đang dùng; `null` khi đã gỡ |
| `archived_version` | Kết quả gửi bản mới / gỡ: số của bản cũ vừa được lưu |
| `reason` (phiên bản) | `replaced`, `renamed`, `removed` |
| `owner_type` | `client`, `employee` |
| `path` | đường dẫn TRONG hồ sơ — dùng cho `/files/download` |
| `storage_path` | vị trí trong kho máy chủ (chỉ để tham khảo) |
| `unreadable_ratio` | 0–1, phần chữ máy không đọc được; >0,2 → `pending_review` |

Ví dụ trạng thái một tài liệu:

```json
{"external_id":"HD-2026-0001","owner_type":"client","client_code":"1729","employee_code":null,
 "status":"learned","description":"Đã học — trợ lý dùng được ngay","file_name":"HD-01-2026.pdf",
 "path":"Hợp đồng/HD-01-2026.pdf","storage_path":"9. HỒ SƠ KHÁCH HÀNG/1729. …/Hợp đồng/HD-01-2026.pdf",
 "md5":"9e107d…","document_id":51234,"title":"HD-01-2026","unreadable_ratio":0.012,
 "extraction_quality":"ready","error":null,"received_at":"…","updated_at":"…"}
```

## 4. Cơ chế phía máy chủ

- Tệp được đặt vào ĐÚNG thư mục hồ sơ trong kho (`9. HỒ SƠ KHÁCH HÀNG/<mã>. <tên>/`
  hoặc `8. HỒ SƠ NHÂN SỰ/<thư mục người>/`), danh tính `local:<đường dẫn>` như tệp
  thả tay — bộ quét 3 phút thấy "không đổi", không học lại. Ánh xạ
  (nguồn, `external_id`) ↔ tệp ở bảng `tich_hop_tai_lieu`.
- Học nền một luồng, giữ khoá `/tmp/hds-ai-quet-kho.lock` cùng cron quét kho.
  Máy chủ khởi động lại → tài liệu còn `received/processing` được xếp lại ở lời
  gọi API đầu tiên.
- Phiên bản: trước ghi đè / đổi tên / gỡ, bản hiện tại được CHÉP sang
  `data/_phien_ban/<nguồn>/<external_id>/<số>__<tên>` (ngoài kho), bảng
  `tich_hop_phien_ban`. Tải trùng tên từ web: `data/_phien_ban_kho/<đường dẫn>/`,
  bảng `kho_phien_ban`. `sao-luu.sh` sao lưu cả hai thư mục cùng `data/_da_go`.
- Thay bản tại chỗ → `kho.bo_doan_ban_cu` xoá đoạn của bản cũ ngay; gỡ →
  `kho.go_tai_lieu` xoá đoạn (`bo_doan_da_hoc`). Bộ quét gặp tệp bị ghi đè qua ổ mạng
  cũng bỏ đoạn bản cũ trước khi học (15/11/2026).
- Mã khách mới = mã số lớn nhất (CSDL ∪ tên thư mục trên đĩa) + 1. Mã có chữ →
  thư mục `[MÃ] Tên` (bộ quét chỉ tách được `số. Tên` hoặc `[MÃ] Tên`).
- Dịch tiếng Anh nằm GỌN ở `app/tich_hop_api.py` (`*_en`); lõi `app/tich_hop.py`
  và CSDL giữ tên tiếng Việt.

## 5. Hỏi đáp cho chatbot bên thứ ba

Khoá có quyền `chat` phải gắn **một tài khoản khách đại diện** lúc cấp. Câu hỏi
chạy như chính khách đó đăng nhập: cùng hạn mức, cùng chức năng, **chỉ thấy hồ sơ
của khách đó** (RLS). Hết hạn mức → `429`.

## 6. Kiểm thử thật 29/09/2026 (bản 28/09 trên máy chủ)

Khách thử `0999` ("KHÁCH THỬ NGHIỆM API (xoá được)"), gửi 1 DOCX + 1 PDF có lớp
chữ trong một lời gọi: nhận trong 0,9 giây, học xong sau 10–14 giây, tự duyệt
(rác 1% / 1,9%), loại `contract` theo thư mục, 3/3 câu hỏi thử tìm ra đúng tài
liệu ở vị trí số 1 trên kho ~106.000 tài liệu.

## 7. MCP — trợ lý AI bên ngoài (Javis OS, Claude Desktop…), 08/12/2026

MCP (Model Context Protocol) là chuẩn để một ứng dụng chat có AI gọi "công cụ"
của hệ thống khác. Cổng `POST /integration/v1/mcp` cho ứng dụng đó **3 công cụ chỉ đọc**:

| Công cụ | Việc | Ai sinh chữ |
|---|---|---|
| `hoi_dap_luat` `{question}` | Hỏi đáp có trích nguồn | Qwen trên máy chủ HDS |
| `tim_tai_lieu` `{query, doc_type?, limit?}` | Tìm tài liệu, trả `document_id`, tên, số hiệu, trích đoạn | Tìm kiếm của kho |
| `doc_tai_lieu` `{document_id, offset?, max_chars?}` | Đọc nội dung chữ, từng phần ≤ 30.000 ký tự | Nguyên văn |

**Phạm vi (chủ dự án chốt 08/12/2026): tài liệu nội bộ dùng chung** — luật, bản án,
án lệ, mẫu HĐ, thư mẫu, quy trình nội bộ, chỉ khi KHÔNG gắn khách. Không bao giờ
thấy hồ sơ khách, hợp đồng/hồ sơ vụ, hồ sơ nhân sự, công nợ. Ba lớp chặn: RLS mức
`work`, kiểm phạm vi trong `app/mcp_hds.py`, ma trận `access_rules` của vai
`MCP_VAI` (mặc định `chuyen_vien`, `.env` đổi được; `MCP_PHONG` = mã phòng, cách
nhau dấu phẩy). **Lưu ý:** ứng dụng gọi thường dùng model đám mây — mọi chữ công cụ
trả ra đều tới model đó.

- Quyền khoá: `mcp` (bộ mẫu "Trợ lý AI ngoài qua MCP"). Khoá chỉ có `mcp`, không kèm quyền khác.

**Toàn quyền đọc — quyền `mcp:full`** (chủ dự án chốt 09/12/2026 sau khi được nêu rủi ro;
Javis tự kiểm tài khoản nhân viên và lọc): đọc như Ban QT trên kênh nội bộ — mọi phòng,
hồ sơ khách, hợp đồng, hồ sơ nhân sự — **trừ công nợ** (RLS + `can_open_doc`).
Máy chủ KHÔNG biết ai ở đầu bên kia: giới hạn theo nhân viên là việc của Javis.
- **Bắt buộc giới hạn IP**: khoá `mcp:full` không có danh sách IP → mọi lời gọi `403`.
  Cấp khoá xong bấm **Sửa quyền** điền IP máy chạy Javis.
- Lộ khoá = lộ cả kho trừ công nợ: thu hồi ngay trên trang Khoá API.
- `hoi_dap_luat` chạy kênh `internal`, không gắn tài khoản nên không tạo file / soạn nháp.
- Nhật ký `mcp_tim` / `mcp_doc` / `mcp_hoi` có `"toan_quyen": true` và id tài liệu.
- Giao thức: Streamable HTTP, không phiên, trả JSON (bản 2025-06-18 / 2025-03-26 / 2024-11-05).
  `GET`/`DELETE` → 405. Notification → 202.
- Tần suất: chung `TICH_HOP_API_MOI_PHUT`; `hoi_dap_luat` thêm `TICH_HOP_CAU_HOI_MOI_PHUT`.
  Vượt trần thì công cụ trả lỗi đọc được (`isError`), không phải HTTP 429.
- Nhật ký: `audit_log` hành động `mcp_hoi` / `mcp_tim` / `mcp_doc`. Câu hỏi lưu ở
  `conversations` kênh `work`, `nguoi_ngoai = 'mcp'`.

### Nối Javis OS

1. Web HDS: **Quản trị → Khoá API & tích hợp → Cấp khoá mới**, nguồn `javis`, bộ quyền
   *Trợ lý AI ngoài qua MCP* (chỉ dùng chung) hoặc *… toàn quyền đọc*. Chép khoá `hdsi_…`
   (chỉ hiện một lần). Điền IP máy chạy Javis vào giới hạn IP (toàn quyền: bắt buộc).
2. Javis: **Kết nối → Tự thêm (nâng cao)** → kiểu **HTTP**:
   - URL: `https://<tên-miền>/api/integration/v1/mcp`
   - Header: `Authorization: Bearer hdsi_…` (hoặc `X-API-Key: hdsi_…`)
3. Bấm kết nối: Javis phải liệt kê đủ 3 công cụ. Thử: "Tìm điều luật về thời hiệu khởi kiện hợp đồng".
4. Nên thêm vào hướng dẫn của bot Javis: *câu hỏi pháp lý dùng hoi_dap_luat; giữ
   nguyên số hiệu và trích dẫn, không tự bổ sung từ trí nhớ.*

Thử tay bằng curl (đặt khoá vào biến môi trường trước):

```bash
curl -s https://<tên-miền>/api/integration/v1/mcp -H "Authorization: Bearer $HDS_MCP_KEY"   -H "Content-Type: application/json" -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Mã: `hds-ai/app/mcp_hds.py`; test `hds-ai/tests/test_mcp_hds.py`.

---

Mã nguồn: `hds-ai/app/tich_hop.py` (nghiệp vụ), `hds-ai/app/tich_hop_api.py`
(HTTP + dịch tiếng Anh), test `hds-ai/tests/test_tich_hop.py`.
