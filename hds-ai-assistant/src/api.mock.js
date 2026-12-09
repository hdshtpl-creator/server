// src/api.mock.js
// Backend GIẢ LẬP để thử giao diện khi chưa chạy FastAPI (localStorage
// hds_mock_mode=1 ở vite dev).
//
// Tách khỏi api.js ngày 11/11/2026: nằm chung thì 94 KB mã mock cùng email các
// tài khoản mẫu đi vào gói JS công khai của production, dù production không bao
// giờ bật được chế độ này. api.js chỉ nạp tệp này bằng import() động sau chốt
// import.meta.env.DEV || VITE_ENABLE_MOCK_MODE — Vite cắt hẳn khỏi bản build.
import { DUNG_BOI_NGUOI_DUNG, setAccessToken, toIntOrNull } from './api.js';

/** Người đang đăng nhập lấy từ token giả lập `mock_token_<id>_<giờ>` — giống
 *  backend thật đọc danh tính từ JWT. Header X-User-Id đã bỏ (11/11/2026):
 *  backend không đọc nó nữa, giữ ở bản giả lập là thử một hành vi không có thật. */
function uidTuToken(headers) {
  const auth = String((headers && headers.Authorization) || '');
  const m = /mock_token_(\d+)_/.exec(auth);
  return m ? m[1] : '1';
}

// ==================== CHẾ ĐỘ GIẢ LẬP (MOCK) ====================
// Dữ liệu mẫu bám sát seed thật của backend:
//   - 4 bộ phận trong app/seed_departments.py
//   - tài khoản mẫu của app/seed_accounts.py --demo (máy thật chỉ có admin)
//   - enum doc_type / access_level / matters.status trong sql/schema.sql

export const mockState = {
  // Bộ mẫu hồ sơ (chế độ giả lập bắt đầu trống — tạo qua tab Quản trị).
  boMau: [],
  // Bộ hồ sơ đã điền mà người dùng bấm Lưu (18/09/2026).
  hoSoDaLuu: [],
  // Khoá API tích hợp (28/09/2026) — giả lập bắt đầu trống, cấp ở tab Quản trị.
  khoaTichHop: [],
  // Lịch chạy tự động (01/10/2026) — giống crontab máy chủ thật.
  lichChay: [
    { ma: 'quet-kho', ten: 'Quét kho tài liệu', trang_thai: 'bat', lich: '*/3 * * * *', lich_mo_ta: 'Mỗi 3 phút',
      mo_ta: 'Học tệp mới / tệp đã sửa được thả vào kho (ổ mạng, chép tay). Tắt trong lúc chép lô lớn (USB, ổ mạng) để không học tệp chép dở, chép xong bật lại.',
      khi_tat: 'Tệp thả vào kho sẽ KHÔNG được học cho tới khi bật lại. Tải lên trên web và qua API vẫn học ngay.',
      ke_tiep: '2026-10-01T10:03', dang_chay: false, lan_cuoi: '2026-10-01T10:00',
      ket_qua_cuoi: '2026-10-01 10:00:01 → 10:00:11 rc=0 0 mới | 0 cập nhật | 106159 không đổi' },
    { ma: 'nguon-web', ten: 'Lấy văn bản pháp luật mới', trang_thai: 'chua_cai', cai_duoc: true,
      lich: '30 6 * * *', lich_mo_ta: 'Hằng ngày lúc 06:30',
      mo_ta: 'Mỗi sáng vào chinhphu.vn (và các nguồn trong web_sources) tải văn bản quy phạm mới mà kho chưa có về đúng ngăn; cập nhật hiệu lực tới hạn.',
      khi_tat: 'Văn bản mới ban hành không tự vào kho; nhãn hiệu lực tới hạn không tự hạ.',
      ke_tiep: null, dang_chay: false, lan_cuoi: null, ket_qua_cuoi: null },
    { ma: 'sao-luu', ten: 'Sao lưu CSDL + kho', trang_thai: 'chua_cai', cai_duoc: true, nguy_hiem: true,
      lich: '30 2 * * *', lich_mo_ta: 'Hằng ngày lúc 02:30',
      mo_ta: 'Sao lưu cơ sở dữ liệu (giữ 3 bản gần nhất) và toàn bộ kho tài liệu ra ~/hds-backup.',
      khi_tat: 'KHÔNG có bản sao lưu mới. Máy chủ là nơi giữ bản gốc duy nhất — chỉ tắt tạm thời, nhớ bật lại.',
      lan_cuoi: '2026-09-30T02:51', ket_qua_cuoi: '2026-09-30 02:30:01 → 02:51:04 rc=0 db=11G kho 83G' },
    { ma: 'tu-duyet', ten: 'Tự duyệt tài liệu đọc tốt', trang_thai: 'bat', lich: '*/15 * * * *', lich_mo_ta: 'Mỗi 15 phút',
      mo_ta: 'Duyệt bù các tài liệu đang chờ duyệt mà tỉ lệ chữ đọc lỗi ≤ 20%.',
      khi_tat: 'Tài liệu chờ duyệt phải duyệt tay ở tab Duyệt nhãn.', ke_tiep: '2026-10-01T10:15',
      lan_cuoi: '2026-10-01T10:00', ket_qua_cuoi: 'Đã duyệt 0 tài liệu.' },
    { ma: 'hieu-luc', ten: 'Cập nhật hiệu lực văn bản luật', trang_thai: 'tat', lich: '7 * * * *', lich_mo_ta: 'Mỗi giờ, phút 07',
      mo_ta: 'Lấy trạng thái hiệu lực chính thức từ vbpl.vn cho văn bản luật trong kho.',
      khi_tat: 'Trạng thái còn / hết hiệu lực của văn bản luật không được cập nhật.', lan_cuoi: '2026-10-01T09:07' },
    { ma: 'go-ban-thay-the', ten: 'Gỡ bản văn bản đã bị thay thế', trang_thai: 'bat', lich: '37 * * * *', lich_mo_ta: 'Mỗi giờ, phút 37',
      mo_ta: 'Gỡ bản cũ của văn bản luật khi tệp đã được tải lại ở định dạng khác.', dang_chay: true,
      khi_tat: 'Bản cũ không tự gỡ — trợ lý có thể trả lời từ cả bản cũ lẫn bản mới.', ke_tiep: '2026-10-01T10:37',
      lan_cuoi: '2026-10-01T09:37', ket_qua_cuoi: 'tep mat han, chua co thay the: 13  -> GIU NGUYEN' },
  ],
  stats: {
    tai_lieu: 148,
    da_duyet_nhan: 134,
    cho_duyet_nhan: 14,
    thieu_chu_so_huu: 2,
    so_doan: 4520,
    hoi_thoai_cho_duyet: 2,
    da_hoc: 96,
    so_mau_phuong_phap: 2,
    so_khach: 3,
    vu_viec_dang_mo: 4,
    so_bo_phan: 4,
    bao_cao_cho_xu_ly: 2,
  },
  departments: [
    { id: 1, code: 'dn-dt', name: 'Doanh nghiệp - Đầu tư' },
    { id: 2, code: 'htpl-tvtx', name: 'Hỗ trợ pháp lý - Tư vấn thường xuyên' },
    { id: 3, code: 'tranh-tung', name: 'Tranh tụng' },
    { id: 4, code: 'shtt', name: 'Sở hữu trí tuệ' },
  ],
  users: [
    { id: 1, email: 'admin@hdslaw.vn', full_name: 'Quản trị hệ thống', role: 'admin', can_review: true, can_view_finance: true, can_delete_docs: true, active: true, department_ids: [], head_of: [], monthly_quota: 0 },
    { id: 2, email: 'giamdoc@hdslaw.vn', full_name: 'Giám đốc (Ban QT)', role: 'ban_qt', can_review: true, can_view_finance: true, can_delete_docs: false, active: true, department_ids: [], head_of: [], monthly_quota: 0 },
    { id: 3, email: 'truong.dndt@hdslaw.vn', full_name: 'Trưởng phòng DN-ĐT', role: 'truong_bph', can_review: true, can_view_finance: false, can_delete_docs: false, active: true, department_ids: [1], head_of: [1], monthly_quota: 0 },
    { id: 4, email: 'cv.tranhtung@hdslaw.vn', full_name: 'Chuyên viên Tranh tụng', role: 'chuyen_vien', can_review: false, can_view_finance: false, can_delete_docs: false, active: true, department_ids: [3], head_of: [], monthly_quota: 0 },
    { id: 5, email: 'troly@hdslaw.vn', full_name: 'Trợ lý', role: 'tro_ly', can_review: false, can_view_finance: false, can_delete_docs: false, active: true, department_ids: [2], head_of: [], monthly_quota: 0 },
    { id: 6, email: 'lienhe@sungroup.vn', full_name: 'Đại diện SunGroup', role: 'client_plus', can_review: false, can_view_finance: false, can_delete_docs: false, active: true, client_id: 1, department_ids: [], head_of: [], monthly_quota: 50 },
  ],
  clients: [
    { id: 1, name: 'Tập đoàn SunGroup', code: '1729', department: 'Doanh nghiệp - Đầu tư', department_id: 1, department_name: 'Doanh nghiệp - Đầu tư' },
    { id: 2, name: 'Công ty CP Vinapharma', code: '9', department: 'Tranh tụng', department_id: 3, department_name: 'Tranh tụng' },
    { id: 3, name: 'Công ty TechLogistics', code: '712', department: 'Sở hữu trí tuệ', department_id: 4, department_name: 'Sở hữu trí tuệ' },
  ],
  clientProfiles: {
    1: {
      history: 'Khách hàng thân thiết từ năm 2021. Đã ký 14 hợp đồng tư vấn tái cấu trúc và M&A.',
      issues: 'Đang vướng tranh chấp đền bù giải phóng mặt bằng dự án nghỉ dưỡng tại Phú Quốc.',
      warnings: 'Chú ý thời hiệu khởi kiện vụ hợp đồng thầu phụ, dự kiến hết hạn 15/10/2026.',
      suggestions: 'Khuyến nghị đàm phán phụ lục gia hạn tiến độ và lập biên bản hoà giải có bên thứ ba xác nhận.',
    },
    2: {
      history: 'Khách hàng ký hợp đồng tư vấn thường xuyên theo năm.',
      issues: 'Rà soát hợp đồng nhượng quyền thương hiệu dòng sản phẩm dược đông y.',
      warnings: 'Đơn đăng ký nhãn hiệu đang bị Cục SHTT phản đối do trùng lắp hình ảnh.',
      suggestions: 'Soạn thư giải trình kèm tài liệu chứng minh sử dụng rộng rãi trước ngày nộp đơn.',
    },
    3: {
      history: 'Tư vấn đăng ký bản quyền phần mềm quản lý kho vận.',
      issues: 'Tranh chấp hợp đồng mua bán cổ phần với nhóm nhà đầu tư Singapore.',
      warnings: 'Nhà đầu tư đe doạ rút vốn và khởi kiện tại Trọng tài SIAC Singapore.',
      suggestions: 'Rà soát điều khoản giải quyết tranh chấp trong SHA để xác định luật áp dụng.',
    },
  },
  clientMatters: {
    1: [
      { id: 1, code: 'M-2026-001', title: 'Tái cấu trúc vốn công ty con SunPhuQuoc', matter_type: 'Doanh nghiệp', status: 'dang_xu_ly', deadline: '2026-09-30', opened_at: '2026-06-10' },
      { id: 2, code: 'M-2026-014', title: 'Thương lượng hợp đồng thuê đất thương mại', matter_type: 'Tư vấn thường xuyên', status: 'tiep_nhan', deadline: null, opened_at: '2026-07-01' },
      { id: 3, code: 'M-2025-088', title: 'Tư vấn phát hành trái phiếu doanh nghiệp', matter_type: 'Doanh nghiệp', status: 'hoan_thanh', deadline: null, opened_at: '2025-11-20' },
    ],
    2: [
      { id: 4, code: 'M-2026-021', title: 'Bảo hộ nhãn hiệu Vinapharma Đông Y', matter_type: 'Sở hữu trí tuệ', status: 'dang_xu_ly', deadline: '2026-10-15', opened_at: '2026-05-15' },
    ],
    3: [
      { id: 5, code: 'M-2026-033', title: 'Tranh chấp SHA với SIAC Investor Group', matter_type: 'Tranh tụng', status: 'tam_dung', deadline: '2026-08-30', opened_at: '2026-08-01' },
    ],
  },
  clientDocuments: {
    1: [
      { id: 11, title: 'Hợp đồng Li-xăng Nhãn hiệu Thương mại.pdf', doc_type: 'contract', summary: 'Quyền sử dụng nhãn hiệu độc quyền khu vực Đông Nam Á.', created_at: '2026-06-18' },
      { id: 12, title: 'Biên bản Thẩm định Pháp lý LDD-PhuQuoc.docx', doc_type: 'advisory', summary: 'Báo cáo thẩm định pháp lý dự án Phú Quốc.', created_at: '2026-06-25' },
    ],
    2: [
      { id: 13, title: 'Dự thảo Hợp đồng Chuyển nhượng Cổ phần Vinapharma.docx', doc_type: 'contract', summary: 'Chuyển nhượng 500.000 cổ phần phổ thông.', created_at: '2026-08-02' },
      // Nạp từ hội thoại → không có tệp gốc: nút Xem / Tải về phải tắt sẵn.
      { id: 15, title: 'Ghi chú trao đổi về điều khoản bảo đảm (nạp từ hội thoại)', doc_type: 'advisory', summary: 'Tóm tắt trao đổi, không có tệp đính kèm gốc.', created_at: '2026-08-11', has_file: false },
    ],
    3: [
      { id: 14, title: 'Ý kiến Pháp lý Thuế TNDN chuyển nhượng vốn.pdf', doc_type: 'advisory', summary: 'Phân tích nghĩa vụ thuế TNDN 20% khi chuyển nhượng vốn.', created_at: '2026-07-22' },
    ],
  },
  pendingReviews: [
    {
      id: 101,
      title: 'Hợp đồng Chuyển nhượng Cổ phần - Vinapharma 2026.txt',
      doc_type: 'contract',
      access_level: 'internal',
      client_id: 2,
      client_name: 'Công ty CP Vinapharma',
      confidence: 0.92,
      source_kind: 'chat',
      preview:
        'Bên Chuyển Nhượng đồng ý chuyển nhượng 500.000 cổ phần phổ thông với giá trị tương đương 15.000.000.000 VNĐ...',
      // Nạp từ hội thoại → KHÔNG nằm trong cây kho, không có tệp gốc để đối chiếu.
      trong_kho: false, duong_dan: null, thu_muc: null, ngan: '(ngoài kho)',
      ten_tep: null, duoi: null, co_tep: false, kich_thuoc: null,
      so_doan: 6, ty_le_rac: 0.02, created_at: '2026-09-18 09:12',
      nguoi_nap: 'Chuyên viên Doanh nghiệp', phong: 'Doanh nghiệp - Đầu tư',
    },
    {
      id: 102,
      title: 'Dự thảo Ý kiến Pháp lý Tranh chấp Đất đai Q.2.txt',
      doc_type: 'advisory',
      access_level: 'internal',
      client_id: null,
      client_name: null,
      confidence: null, // cố ý để trống — kiểm tra giao diện khi AI chưa chấm điểm
      source_kind: 'local',
      preview:
        'Dựa trên Luật Đất đai 2024 và Giấy chứng nhận QSDĐ cấp năm 2018, diện tích tranh chấp thuộc quyền thừa kế hợp pháp...',
      trong_kho: true,
      duong_dan: '7. Ý KIẾN PHÁP LÝ/2026/Tranh chấp đất đai Q2 - dự thảo.docx',
      thu_muc: '7. Ý KIẾN PHÁP LÝ/2026', ngan: '7. Ý KIẾN PHÁP LÝ',
      ten_tep: 'Tranh chấp đất đai Q2 - dự thảo.docx', duoi: '.docx',
      co_tep: true, kich_thuoc: 184320, so_doan: 11, ty_le_rac: 0.31,
      extraction_status: 'warning',
      extraction_warning: 'Trang 3-5 là ảnh scan, chữ đọc ra rời rạc.',
      created_at: '2026-09-17 15:40', nguoi_nap: 'Bộ quét kho', phong: null,
    },
    {
      id: 103,
      title: 'Quy trình Tranh tụng Lao động Ngoại tòa HDS-2026.txt',
      doc_type: 'quy_trinh',
      access_level: 'public',
      client_id: null,
      client_name: null,
      confidence: 0.95,
      source_kind: 'local',
      preview:
        'Các bước hoà giải tranh chấp lao động cá nhân theo Bộ luật Lao động 2019 trước khi gửi đơn ra Toà án nhân dân...',
      trong_kho: true,
      duong_dan: '6. QUY TRÌNH NỘI BỘ/Tranh tụng/Hoà giải lao động ngoài toà.docx',
      thu_muc: '6. QUY TRÌNH NỘI BỘ/Tranh tụng', ngan: '6. QUY TRÌNH NỘI BỘ',
      ten_tep: 'Hoà giải lao động ngoài toà.docx', duoi: '.docx',
      co_tep: true, kich_thuoc: 96500, so_doan: 8, ty_le_rac: 0.01,
      created_at: '2026-09-16 08:05', nguoi_nap: 'Bộ quét kho', phong: 'Tranh tụng',
    },
    {
      id: 104,
      title: '4. Hồ sơ yêu cầu bảo hiểm nhân thọ (dành cho khách hàng mua bảo hiểm cá nhân)',
      doc_type: 'ho_so_kh',
      access_level: 'client',
      client_id: null, // cố ý: mức "khách hàng" mà chưa có chủ sở hữu → duyệt nhanh phải BỎ QUA
      client_name: null,
      confidence: null,
      source_kind: 'local',
      preview:
        'Người yêu cầu bảo hiểm kê khai tình trạng sức khoẻ, nghề nghiệp và người thụ hưởng theo mẫu của doanh nghiệp bảo hiểm...',
      trong_kho: true,
      duong_dan: '9. HỒ SƠ KHÁCH HÀNG/[BH-07] Nguyễn Văn An/4. Hồ sơ yêu cầu bảo hiểm nhân thọ.pdf',
      thu_muc: '9. HỒ SƠ KHÁCH HÀNG/[BH-07] Nguyễn Văn An',
      ngan: '9. HỒ SƠ KHÁCH HÀNG',
      ten_tep: '4. Hồ sơ yêu cầu bảo hiểm nhân thọ.pdf', duoi: '.pdf',
      co_tep: true, kich_thuoc: 2411520, so_doan: 19, ty_le_rac: 0.24,
      created_at: '2026-09-19 11:48', nguoi_nap: 'Bộ quét kho', phong: null,
    },
  ],
  pendingLearns: [
    {
      message_id: 501,
      question: 'Thời hạn đăng ký thay đổi người đại diện theo pháp luật của công ty TNHH là bao lâu?',
      answer:
        'Theo Điều 12 Luật Doanh nghiệp 2020, doanh nghiệp phải đăng ký thay đổi người đại diện theo pháp luật trong thời hạn 10 ngày kể từ ngày có thay đổi.',
      created_at: '2026-08-07 09:15',
      note: 'Sai thời hạn — thực tế là trong 10 ngày nhưng dẫn nhầm Điều. Cần dẫn đúng Điều 30 Luật Doanh nghiệp 2020 về đăng ký thay đổi nội dung ĐKDN.',
      reporter: 'Chuyên viên Tranh tụng',
      report_count: 2,
      reported_at: '2026-08-07 09:40',
    },
    {
      message_id: 502,
      question: 'Thủ tục xin cấp Giấy phép Bưu chính quốc tế cần những văn bản gì?',
      answer:
        'Hồ sơ gồm: đơn đề nghị, bản sao Giấy chứng nhận ĐKKD, phương án kinh doanh bưu chính, mẫu hợp đồng cung ứng dịch vụ và văn bản xác nhận vốn tối thiểu 5 tỷ đồng.',
      created_at: '2026-08-07 10:30',
      note: 'Thiếu điều kiện về vốn pháp định thực tế và bản cam kết chất lượng dịch vụ.',
      reporter: 'Trưởng phòng DN-ĐT',
      report_count: 1,
      reported_at: '2026-08-07 10:52',
    },
  ],
  // steps là chuỗi nhiều dòng — giống hệt cột TEXT của backend
  methods: [
    {
      id: 1,
      case_type: 'Rà soát Hợp đồng M&A / Mua bán Doanh nghiệp',
      steps: [
        'Bước 1: Kiểm tra tư cách pháp lý của các bên và thẩm quyền ký kết',
        'Bước 2: Rà soát danh mục tài sản, khoản nợ và nghĩa vụ thuế tồn đọng',
        'Bước 3: Đánh giá điều khoản chuyển nhượng, thanh toán và điều kiện tiên quyết',
        'Bước 4: Phân tích rủi ro bồi thường và chế tài vi phạm',
        'Bước 5: Lập Báo cáo Thẩm định Pháp lý (Legal Due Diligence Report)',
      ].join('\n'),
      approved: true,
    },
    {
      id: 2,
      case_type: 'Giải quyết Tranh chấp Hợp đồng Thương mại',
      steps: [
        'Bước 1: Nghiên cứu hồ sơ hợp đồng, phụ lục và biên bản trao đổi',
        'Bước 2: Lập bảng hệ thống thời hiệu và nghĩa vụ vi phạm của đối phương',
        'Bước 3: Gửi Thư cảnh báo / Thương lượng lần cuối (Notice of Default)',
        'Bước 4: Nộp đơn khởi kiện tại Trung tâm Trọng tài Thương mại hoặc Toà án',
      ].join('\n'),
      approved: true,
    },
  ],
  documents: [
    {
      id: 1,
      title: 'Luật Doanh nghiệp số 59/2020/QH14',
      doc_type: 'law',
      access_level: 'public',
      summary:
        'Quy định về thành lập, tổ chức quản lý, tổ chức lại, giải thể và hoạt động có liên quan của doanh nghiệp.',
      source_kind: 'manual',
      created_at: '2026-01-10',
      client_name: null,
      so_doan: 1420,
      department: 'Doanh nghiệp - Đầu tư',
      can_open: true,
    },
    {
      id: 2,
      title: 'Bộ luật Lao động số 45/2019/QH14',
      doc_type: 'law',
      access_level: 'public',
      summary:
        'Quy định tiêu chuẩn lao động; quyền, nghĩa vụ và trách nhiệm của người lao động, người sử dụng lao động.',
      source_kind: 'manual',
      created_at: '2026-01-12',
      client_name: null,
      so_doan: 980,
      department: 'Hỗ trợ pháp lý - Tư vấn thường xuyên',
      can_open: true,
    },
    {
      id: 3,
      title: 'Hợp đồng Li-xăng Nhãn hiệu Thương mại - SunGroup',
      doc_type: 'contract',
      access_level: 'client',
      summary: 'Mẫu hợp đồng quyền sử dụng nhãn hiệu độc quyền tại khu vực Đông Nam Á.',
      source_kind: 'drive',
      created_at: '2026-06-18',
      client_name: 'Tập đoàn SunGroup',
      so_doan: 45,
      department: 'Doanh nghiệp - Đầu tư',
      can_open: false,
    },
    {
      id: 4,
      title: 'Ý kiến Pháp lý về Thuế TNDN khi chuyển nhượng vốn',
      doc_type: 'advisory',
      access_level: 'client',
      summary:
        'Phân tích nghĩa vụ kê khai thuế TNDN 20% trên thu nhập chịu thuế khi nhà đầu tư nước ngoài chuyển nhượng vốn.',
      source_kind: 'manual',
      created_at: '2026-07-22',
      client_name: 'Công ty TechLogistics',
      so_doan: 32,
      department: 'Sở hữu trí tuệ',
      can_open: false,
    },
    {
      id: 5,
      title: 'Dự thảo Hợp đồng Chuyển nhượng Cổ phần - Vinapharma',
      doc_type: 'contract',
      access_level: 'internal',
      summary: 'Chuyển nhượng 500.000 cổ phần phổ thông với giá trị 15.000.000.000 VNĐ.',
      source_kind: 'chat',
      created_at: '2026-08-02',
      client_name: 'Công ty CP Vinapharma',
      so_doan: 28,
      department: 'Tranh tụng',
      can_open: true,
    },
  ],
  settings: {
    prompt_public:
      'Bạn là trợ lý của Công ty Luật HDS, trả lời khách trên website. Chỉ dựa vào TÀI LIỆU THAM KHẢO. Trả lời NGẮN GỌN, khái quát. Nếu câu hỏi chưa rõ, hỏi lại một câu để làm rõ. Không đủ căn cứ thì nói rõ và mời liên hệ luật sư HDS.',
    prompt_internal:
      'Bạn là trợ lý pháp lý của HDS Law Firm — trò chuyện TỰ NHIÊN, THÂN THIỆN, chủ động như đồng nghiệp giỏi, không cộc lốc hay máy móc. Dựa trên TÀI LIỆU THAM KHẢO và DỮ LIỆU CÔNG TY. LUÔN đọc DIỄN BIẾN TRAO ĐỔI TRƯỚC ĐÓ để hiểu câu nối tiếp; nếu người dùng nói lại cho rõ ("ý tôi là…", "tôi hỏi X mà") thì hiểu là chỉnh lại câu trước và trả lời luôn. Trả lời rõ ràng, đủ ý, dễ đọc nhưng không lan man. Có ngày/thời hạn thì tự so với HÔM NAY để biết còn hạn hay đã hết. Dữ liệu chưa có thứ cần thì nói thẳng nhẹ nhàng và gợi ý bước tiếp theo, đừng bịa. Trích Điều/Khoản và [Nguồn n] khi dùng tài liệu. Bản nháp tham khảo; luật sư chịu trách nhiệm cuối cùng.',
    prompt_portal:
      'Bạn là trợ lý của HDS phục vụ khách hàng đã ký hợp đồng. Chỉ dùng tài liệu thuộc về khách đang đăng nhập, không nhắc tới khách khác. Trả lời NGẮN GỌN, dễ hiểu. Câu hỏi chưa rõ thì hỏi lại. Không đủ căn cứ thì đề nghị liên hệ luật sư phụ trách.',
    llm_temperature: '0.2',
    // Nhóm tham số quyết định tốc độ — giữ khớp DEFAULTS trong hds-ai/app/settings.py
    retrieval_top_k: '5',
    context_char_budget: '6000',
    chunk_char_limit: '1500',
    min_relevance: '0.25',
    // Chính sách duyệt 28/09/2026 + khoá ghi ngăn khách khi CRM vận hành
    tu_duyet_nguong_rac: '0.2',
    kho_khach_chi_doc: 'false',
    // Lấy văn bản mới từ chinhphu.vn + công tắc duyệt (09/12/2026)
    nguon_chinhphu_bat: 'true',
    web_watch_can_duyet: 'true',
    llm_num_ctx: '8192',
    llm_num_predict: '700',
    llm_num_thread: '0',
    chat_history_turns: '3',
    llm_model: '',
    // Bảng giá dịch vụ công khai cho khung chat website (mặc định rỗng = mời
    // liên hệ để được báo giá) — khớp DEFAULTS trong hds-ai/app/settings.py.
    bang_gia_dich_vu: '',
    // ChatGPT làm việc song song — bản giả lập BẬT sẵn để xem thử giao diện
    // (máy chủ thật mặc định TẮT, xem hds-ai/app/settings.py).
    cloud_scope: 'law_only',
    ai_soat_che_do: 'nut',
    ai_soat_model: 'api:gpt-6.1-sol',
    ai_soat_effort: 'low',
    ai_khac_bat: 'true',
    ai_khac_model: 'api:gpt-6.1-sol',
    ai_khac_effort: 'medium',
    ai_khac_tim_web: 'true',
    ai_khac_nho_lich_su: 'true',
    ai_khac_so_luot_nho: '6',
    ai_ngoai_che_dinh_danh: 'true',
    ai_ngoai_tran_luot_thang: '500',
    ai_ngoai_max_tokens: '12000',
    ai_soat_thay_doc_lai: 'false',
    drive_map: JSON.stringify(
      {
        categories: {
          'văn bản pháp luật': { doc_type: 'law', access_level: 'public' },
          'bản án - án lệ': { doc_type: 'ban_an', access_level: 'internal' },
          'hợp đồng mẫu': { doc_type: 'mau_hd', access_level: 'internal' },
          'quan điểm pháp lý': { doc_type: 'advisory', access_level: 'internal' },
        },
        client_roots: ['hồ sơ khách hàng'],
        client_subcategories: { 'dự án': 'ho_so_kh', 'hợp đồng': 'contract' },
      },
      null,
      2
    ),
  },
  driveSyncStatus: {
    folder_id: '1uoDwXCX1CO6F3KukOQOIlf2Byuy6U8ng',
    started_at: '2026-08-11T02:00:03+00:00',
    finished_at: '2026-08-11T02:00:41+00:00',
    finished: true,
    counts: {
      scanned: 18, new: 3, updated: 1, unchanged: 12, unmapped: 2, bad_format: 0, errors: 0,
    },
    new_items: [
      { name: '90_2025_QH15_662379', location: '1. Văn bản pháp luật', doc_type: 'law', access_level: 'public' },
      { name: '100_2026_ND-CP_695468', location: '1. Văn bản pháp luật', doc_type: 'law', access_level: 'public' },
      { name: 'Mau_HD_Tu_van_Phap_ly.docx', location: '3. Hợp đồng mẫu', doc_type: 'mau_hd', access_level: 'internal' },
    ],
    updated_items: [
      { name: '07_2022_QH15_458435.pdf', location: '1. Văn bản pháp luật', doc_type: 'law', access_level: 'public' },
    ],
    skipped_items: [
      {
        name: 'Ghi_chu_noi_bo_thang_8.docx',
        location: '(gốc)',
        reason: "nằm ở thư mục gốc (không rõ loại)",
      },
      {
        name: 'Hop_dong_dich_vu_ABC.pdf',
        location: '9. Hồ sơ khách hàng/Công ty ABC',
        reason:
          "chưa xác định được khách từ thư mục 'Công ty ABC'. Đặt tên dạng '[MÃ_KHÁCH] Tên khách' và tạo khách trong hệ thống trước",
      },
    ],
    error_items: [],
  },
  ingestFailures: [
    {
      id: 1,
      file_name: 'Quyet dinh 1234 (ban scan).pdf',
      location: 'Hồ sơ khách hàng / [SPQ] SunPhuQuoc / Hồ sơ nộp cơ quan',
      error_code: 'pdf_no_text',
      error_message: 'PDF không có lớp văn bản và OCR không đọc được nội dung.',
      hint: 'Cài gói OCR tiếng Việt trên máy chủ, hoặc thay bằng bản PDF gốc có chữ.',
      attempts: 3,
      first_seen_at: '2026-08-14 02:10:00',
      last_seen_at: '2026-08-19 02:10:00',
      drive_file_id: 'drv_err_1',
    },
    {
      id: 2,
      file_name: 'Bang ke chi phi Q2.xlsx',
      location: 'Hồ sơ khách hàng / [SPQ] SunPhuQuoc / Công nợ - Tài chính',
      error_code: 'office_archive_too_large',
      error_message: 'File Office sau giải nén vượt giới hạn cho phép.',
      hint: 'Tách file hoặc bỏ ảnh nhúng quá lớn rồi tải lại.',
      attempts: 1,
      first_seen_at: '2026-08-19 02:10:00',
      last_seen_at: '2026-08-19 02:10:00',
      drive_file_id: 'drv_err_2',
    },
  ],
  matterAlerts: [
    {
      matter_id: 1, matter_code: 'M-2026-001',
      matter_title: 'Tái cấu trúc vốn SunPhuQuoc', matter_type: 'Doanh nghiệp',
      status: 'dang_xu_ly', deadline: '2026-08-10', days_left: -3,
      client_id: 1, client_name: 'Tập đoàn SunGroup', client_code: 'SUNGROUP',
      kind: 'qua_han', kind_label: 'ĐÃ QUÁ HẠN', severity: 'gap',
      last_doc_at: '2026-07-28',
    },
    {
      matter_id: 2, matter_code: 'M-2026-014',
      matter_title: 'Thuê đất thương mại', matter_type: 'Đất đai',
      status: 'dang_xu_ly', deadline: '2026-08-18', days_left: 5,
      client_id: 1, client_name: 'Tập đoàn SunGroup', client_code: 'SUNGROUP',
      kind: 'den_han_gap', kind_label: 'sắp hết hạn trong 7 ngày', severity: 'gap',
      last_doc_at: '2026-08-09',
    },
    {
      matter_id: 3, matter_code: 'M-2026-009',
      matter_title: 'Tranh chấp hợp đồng phân phối', matter_type: 'Tranh tụng',
      status: 'dang_xu_ly', deadline: '2026-09-05', days_left: 23,
      client_id: 2, client_name: 'Công ty CP Vinapharma', client_code: 'VINAPHARMA',
      kind: 'den_han_gan', kind_label: 'đến hạn trong 30 ngày', severity: 'luu_y',
      last_doc_at: '2026-08-01',
    },
    {
      matter_id: 4, matter_code: 'M-2026-022',
      matter_title: 'Đăng ký nhãn hiệu nhóm 35', matter_type: 'SHTT',
      status: 'dang_xu_ly', deadline: null, days_left: null,
      client_id: 3, client_name: 'Công ty TechLogistics', client_code: 'TECHLOG',
      kind: 'thieu_han', kind_label: 'đang xử lý nhưng chưa đặt hạn',
      severity: 'luu_y', last_doc_at: '2026-08-05',
    },
  ],
  feedback: [
    {
      id: 1,
      message_id: 8001,
      rating: 'bad',
      note: 'Trả lời thiếu căn cứ điều khoản cụ thể, chỉ nói chung chung.',
      created_at: '2026-08-10 14:20',
      reporter: 'Nguyễn Chuyên Viên',
      reporter_role: 'chuyen_vien',
      question: 'Thời hạn góp vốn của công ty TNHH là bao lâu?',
      answer:
        'Công ty TNHH phải hoàn tất góp vốn trong thời hạn nhất định kể từ ngày được cấp Giấy chứng nhận đăng ký doanh nghiệp.',
    },
    {
      id: 2,
      message_id: 8002,
      rating: 'good',
      note: null,
      created_at: '2026-08-10 15:05',
      reporter: 'Phạm Trợ Lý',
      reporter_role: 'tro_ly',
      question: 'Người đại diện theo pháp luật có bắt buộc cư trú tại Việt Nam?',
      answer:
        'Theo khoản 3 Điều 12 Luật Doanh nghiệp 2020, doanh nghiệp phải bảo đảm luôn có ít nhất một người đại diện theo pháp luật cư trú tại Việt Nam.',
    },
  ],
  nextConversationId: 9000,
  nextMessageId: 8100,
  // Nhiều hội thoại (mô hình ChatGPT). Mỗi hội thoại có lịch sử riêng.
  conversations: [
    {
      id: 7001,
      title: 'Vụ việc SunGroup',
      updated_at: '2026-08-14 09:12',
      messages: [
        { id: 6001, role: 'user', content: 'Khách SUNGROUP đang có mấy vụ việc?', created_at: '2026-08-14 09:10' },
        { id: 6002, role: 'assistant', content: 'Tập đoàn SunGroup hiện có 2 vụ việc đang xử lý: [M-2026-001] Tái cấu trúc vốn SunPhuQuoc (đã quá hạn 3 ngày) và [M-2026-014] Thuê đất thương mại (còn 5 ngày).', created_at: '2026-08-14 09:10' },
      ],
    },
    {
      id: 7002,
      title: 'Thời hiệu khởi kiện thương mại',
      updated_at: '2026-08-13 15:02',
      messages: [
        { id: 6003, role: 'user', content: 'Thời hiệu khởi kiện tranh chấp hợp đồng thương mại là bao lâu?', created_at: '2026-08-13 15:00' },
        { id: 6004, role: 'assistant', content: 'Theo Điều 319 Luật Thương mại 2005, thời hiệu khởi kiện áp dụng đối với tranh chấp thương mại là 2 năm kể từ thời điểm quyền và lợi ích hợp pháp bị xâm phạm.', created_at: '2026-08-13 15:02' },
      ],
    },
  ],
  notes: [
    { id: 501, content: 'Thời hiệu khởi kiện tranh chấp thương mại: 2 năm (Điều 319 LTM 2005).', source_message_id: 6004, created_at: '2026-08-14 09:13' },
    { id: 502, content: 'Nhắc SunGroup gia hạn vụ M-2026-001 — đã quá hạn.', source_message_id: null, created_at: '2026-08-14 09:15' },
  ],
  nextNoteId: 600,
};

/**
 * Giả lập luồng chảy dần: nhả từng chữ với nhịp gần giống model chạy CPU.
 * Nhờ có bản này mà giao diện chảy chữ kiểm chứng được khi backend chưa chạy.
 */
export async function mockChatStream(payload, onEvent) {
  // Chế độ giả lập cũng phải tôn trọng nút "Dừng" — không thì demo và bản
  // thật cư xử khác nhau ở đúng chỗ người ta cần tin tưởng nhất.
  const { signal } = payload;
  const kiemTraDung = () => {
    if (signal?.aborted) {
      throw Object.assign(new Error('Đã dừng theo yêu cầu.'), {
        code: DUNG_BOI_NGUOI_DUNG,
      });
    }
  };
  const wait = (ms) =>
    new Promise((res, rej) => {
      const t = setTimeout(res, ms);
      signal?.addEventListener(
        'abort',
        () => {
          clearTimeout(t);
          rej(
            Object.assign(new Error('Đã dừng theo yêu cầu.'), {
              code: DUNG_BOI_NGUOI_DUNG,
            })
          );
        },
        { once: true }
      );
    });
  kiemTraDung();
  // Không có conversation_id → "cuộc trò chuyện mới": tạo hội thoại mới, đặt
  // tiêu đề từ câu hỏi, đúng như backend thật.
  let convObj = mockState.conversations.find(
    (c) => c.id === toIntOrNull(payload.conversation_id)
  );
  if (!convObj) {
    convObj = {
      id: ++mockState.nextConversationId,
      title: (payload.question || 'Cuộc trò chuyện mới').slice(0, 60),
      kind: 'chat',
      updated_at: new Date().toISOString().replace('T', ' ').slice(0, 16),
      messages: [],
    };
    mockState.conversations.unshift(convObj);
  }
  const conv = convObj.id;

  // Như máy chủ thật: skill đã gỡ thì báo lỗi, không trả lời như chưa từng chọn.
  const skill = payload.skill_id
    ? mockState.methods.find((m) => m.id === payload.skill_id && m.approved)
    : null;
  if (payload.skill_id && !skill) {
    throw new Error(
      'Skill đã chọn không còn dùng được (đã bị gỡ). Chọn skill khác hoặc bỏ chọn rồi gửi lại.'
    );
  }

  onEvent?.({ type: 'start', conversation_id: conv });
  await wait(1200); // giai đoạn model đọc ngữ cảnh — im lặng, chưa có chữ nào

  onEvent?.({
    type: 'meta',
    // Đúng hình dạng máy chủ thật: nguồn kho có số hiệu/điểm khớp, file đính
    // kèm có nhiều đoạn cùng tên (panel phải gom thành một thẻ), một đoạn bot
    // đọc mà không dẫn (phải thu gọn dưới "Xem thêm").
    sources: [
      { n: 1, kind: 'document', title: 'Luật Doanh nghiệp số 59/2020/QH14', so_hieu: '59/2020/QH14', loai_van_ban: 'Luật', trich_yeu: 'Doanh nghiệp', section_title: 'Điều 12', score: 0.94, document_id: 1, drive_file_id: '1AbCdEfGhIjKmock', quote: 'Doanh nghiệp phải thông báo với Cơ quan đăng ký kinh doanh khi thay đổi một trong các nội dung sau: ngành, nghề kinh doanh; cổ đông sáng lập và cổ đông là nhà đầu tư nước ngoài…' },
      { n: 2, kind: 'document', title: 'Nghị định 01/2021/NĐ-CP về Đăng ký Doanh nghiệp', so_hieu: '01/2021/NĐ-CP', loai_van_ban: 'Nghị định', section_title: 'Điều 15', score: 0.89, document_id: 9, quote: 'Trường hợp thay đổi nội dung đăng ký doanh nghiệp, doanh nghiệp nộp hồ sơ tới Phòng Đăng ký kinh doanh nơi doanh nghiệp đặt trụ sở chính…' },
      { n: 3, kind: 'attachment', attachment_name: 'HĐ mua bán căn hộ 005_2024.pdf', title: '[File: HĐ mua bán căn hộ 005_2024.pdf]', page_number: '1–2', score: 1, quote: 'Điều 3. Thời hạn bàn giao: Bên bán bàn giao căn hộ cho Bên mua trong vòng 30 ngày kể từ ngày Bên mua thanh toán đủ đợt 3…' },
      { n: 4, kind: 'attachment', attachment_name: 'HĐ mua bán căn hộ 005_2024.pdf', title: '[File: HĐ mua bán căn hộ 005_2024.pdf]', page_number: 3, score: 1, quote: 'Điều 7. Phạt vi phạm: Bên nào vi phạm nghĩa vụ thanh toán hoặc bàn giao phải chịu phạt 0,05%/ngày trên số tiền chậm…' },
      { n: 5, kind: 'attachment', attachment_name: 'HĐ mua bán căn hộ 005_2024.pdf', title: '[File: HĐ mua bán căn hộ 005_2024.pdf]', page_number: 5, score: 1, quote: 'Điều 12. Giải quyết tranh chấp: hai bên thương lượng, không được thì đưa ra Toà án có thẩm quyền…' },
    ],
    used_method: skill ? skill.case_type : null,
  });

  await wait(900); // mô phỏng giai đoạn đọc tài liệu — hiện chỉ báo "đang đọc…"

  const text =
    `Với câu hỏi "${payload.question}": doanh nghiệp **phải thông báo thay đổi** ` +
    'tới Cơ quan Đăng ký Kinh doanh trong thời hạn luật định [Nguồn 1].\n\n' +
    '**Căn cứ pháp lý:**\n' +
    '- khoản 1 Điều 12 Luật Doanh nghiệp số 59/2020/QH14 [Nguồn 1]\n' +
    '- Điều 15 Nghị định 01/2021/NĐ-CP về Đăng ký Doanh nghiệp [Nguồn 2]\n' +
    '- Điều 3 hợp đồng anh/chị đính kèm quy định thời hạn bàn giao 30 ngày [Nguồn 3]\n\n' +
    '| Tiêu chí | Theo luật | Theo hợp đồng đính kèm |\n' +
    '|---|---|---|\n' +
    '| Thời hạn | 10 ngày làm việc [Nguồn 1] | 30 ngày [Nguồn 3] |\n' +
    '| Cơ quan nhận | Phòng Đăng ký kinh doanh [Nguồn 2] | Không quy định |\n' +
    '| Chế tài | Phạt hành chính | Phạt 0,05%/ngày [Nguồn 4] |\n\n' +
    '**Lưu ý thực tiễn:** cần rà soát biên bản họp và quyết định của Hội đồng ' +
    'thành viên trước khi nộp hồ sơ [Nguồn 2].\n\n' +
    '---\n' +
    '*Đây là bản nháp tham khảo — luật sư phụ trách kiểm chứng lại trước khi gửi khách.*';

  const words = text.split(' ');
  for (let i = 0; i < words.length; i += 1) {
    onEvent?.({ type: 'delta', text: (i ? ' ' : '') + words[i] });
    await wait(45);
  }

  const done = {
    type: 'done',
    message_id: ++mockState.nextMessageId,
    latency_ms: 1200 + words.length * 45,
    timings: {
      tim_kiem_ms: 240,
      du_lieu_cong_ty_ms: 60,
      ai_ms: 1200 + words.length * 45,
      load_ms: 0,
      prefill_ms: 1200,
      gen_ms: words.length * 45,
      prompt_tokens: 1840,
      gen_tokens: words.length,
      num_ctx: 8192,
      model: mockState.settings.llm_model || 'qwen3:8b',
      so_doan: 2,
      bo_qua_doan_yeu: 3,
    },
  };
  // Ghi vào hội thoại mock để lịch sử + danh sách phản ánh đúng
  const now = new Date().toISOString().replace('T', ' ').slice(0, 16);
  convObj.messages.push(
    { id: ++mockState.nextMessageId, role: 'user', content: payload.question, created_at: now },
    { id: done.message_id, role: 'assistant', content: text, created_at: now,
      skill_ten: skill ? skill.case_type : null }
  );
  convObj.updated_at = now;
  onEvent?.(done);
  return done;
}

/** Tin nhắn trợ lý trong hội thoại giả lập — để lưu kết quả soát / trả lời
 *  khác, mở lại hội thoại vẫn thấy như máy chủ thật. */
function mockTimTinNhan(messageId) {
  const id = toIntOrNull(messageId);
  for (const c of mockState.conversations) {
    const m = (c.messages || []).find((x) => x.id === id);
    if (m) return m;
  }
  return null;
}

export async function mockAiSoat(messageId, lamLai, onEvent) {
  const m = mockTimTinNhan(messageId);
  if (m?.ai_soat && !lamLai) {
    const done = { type: 'done', ket_qua: m.ai_soat };
    onEvent?.(done);
    return done;
  }
  onEvent?.({ type: 'status', label: 'ChatGPT (gpt-5-mini) đang soát…' });
  await new Promise((res) => setTimeout(res, 1500));
  const ket_qua = {
    trang_thai: 'xong',
    ket_luan: 'can_xem_lai',
    tom_tat:
      'Kết luận chính đúng hướng, nhưng thời hạn thông báo cần dẫn đúng khoản và nêu hệ quả khi nộp muộn.',
    van_de: [
      {
        muc_do: 'vua',
        noi_dung:
          'Thời hạn "10 ngày làm việc" ở bảng so sánh không thấy trong đoạn [Nguồn 1] được gửi kèm.',
        goi_y: 'Dẫn đúng khoản quy định thời hạn hoặc ghi rõ là cần kiểm tra lại.',
      },
      {
        muc_do: 'thap',
        noi_dung: 'Chưa nêu mức phạt hành chính cụ thể khi chậm thông báo.',
        goi_y: 'Bổ sung nghị định xử phạt nếu kho có.',
      },
    ],
    model: 'api:gpt-5-mini',
    ten_model: 'ChatGPT (gpt-5-mini)',
    ms: 1500,
    cost_usd: 0.0031,
    nguon_gui: 2,
    nguon_bo: 3,
    da_che: 1,
    at: new Date().toISOString(),
  };
  if (m) m.ai_soat = ket_qua;
  const done = { type: 'done', ket_qua };
  onEvent?.(done);
  return done;
}

export async function mockCauTraLoiKhac(messageId, lamLai, onEvent, signal) {
  const m = mockTimTinNhan(messageId);
  if (m?.ai_khac && !lamLai) {
    const done = { type: 'done', ket_qua: m.ai_khac };
    onEvent?.(done);
    return done;
  }
  const wait = (ms) =>
    new Promise((res, rej) => {
      const t = setTimeout(res, ms);
      signal?.addEventListener(
        'abort',
        () => {
          clearTimeout(t);
          rej(Object.assign(new Error('Đã dừng theo yêu cầu.'), { code: DUNG_BOI_NGUOI_DUNG }));
        },
        { once: true }
      );
    });
  onEvent?.({ type: 'status', label: 'Đang tìm trong kho tài liệu…' });
  await wait(900);
  const sources = [
    { n: 1, kind: 'document', title: 'Luật Doanh nghiệp số 59/2020/QH14', so_hieu: '59/2020/QH14', loai_van_ban: 'Luật', section_title: 'Điều 31', score: 0.91, document_id: 1, quote: 'Doanh nghiệp phải đăng ký với Cơ quan đăng ký kinh doanh khi thay đổi nội dung Giấy chứng nhận đăng ký doanh nghiệp…' },
    { n: 2, kind: 'document', title: 'Nghị định 01/2021/NĐ-CP về Đăng ký Doanh nghiệp', so_hieu: '01/2021/NĐ-CP', loai_van_ban: 'Nghị định', section_title: 'Điều 15', score: 0.86, document_id: 9, quote: 'Trường hợp thay đổi nội dung đăng ký doanh nghiệp, doanh nghiệp nộp hồ sơ tới Phòng Đăng ký kinh doanh…' },
  ];
  const loc = { cong_no: 0, ho_so_khach: 0, tai_lieu_noi_bo: 1, dinh_kem: 3, du_lieu_cong_ty: false, lich_su: 2, tong: 4 };
  onEvent?.({ type: 'meta', sources, loc });
  onEvent?.({ type: 'status', label: 'ChatGPT (gpt-6.1-sol) đang tìm trên web và trả lời…' });
  await wait(1200);
  const text =
    '**Ngắn gọn:** doanh nghiệp phải đăng ký thay đổi trong **10 ngày** kể từ ngày có thay đổi [Nguồn 1].\n\n' +
    '**Trình tự:**\n' +
    '1. Lập hồ sơ theo Điều 15 Nghị định 01/2021/NĐ-CP [Nguồn 2]. Lưu ý Nghị định 01/2021 đã được thay bằng Nghị định 168/2025/NĐ-CP từ 01/07/2025 [Nguồn 3].\n' +
    '2. Nộp tới Phòng Đăng ký kinh doanh nơi đặt trụ sở chính [Nguồn 2].\n\n' +
    '*Lưu ý:* câu trả lời này không dựa trên file đính kèm (phạm vi dữ liệu không cho gửi ra ngoài).';
  sources.push({
    n: 3,
    kind: 'web',
    title: 'Nghị định 168/2025/NĐ-CP về đăng ký doanh nghiệp',
    url: 'https://vbpl.vn/vb/168-2025-nd-cp',
    domain: 'vbpl.vn',
    tu_tim_kiem: true,
    quote: '',
    score: 0,
  });
  const words = text.split(' ');
  for (let i = 0; i < words.length; i += 1) {
    onEvent?.({ type: 'delta', text: (i ? ' ' : '') + words[i] });
    await wait(35);
  }
  const ket_qua = {
    trang_thai: 'xong',
    text,
    sources,
    grounding_status: 'grounded',
    model: 'api:gpt-6.1-sol',
    ten_model: 'ChatGPT (gpt-6.1-sol)',
    ms: 1200 + words.length * 35,
    cost_usd: 0.051,
    loc,
    da_che: 0,
    tim_web: true,
    nguon_web: 1,
    truy_van: ['thời hạn đăng ký thay đổi nội dung đăng ký doanh nghiệp 2026'],
    so_lan_tim: 1,
    nho_lich_su: 2,
    at: new Date().toISOString(),
  };
  if (m) m.ai_khac = ket_qua;
  const done = { type: 'done', ket_qua };
  onEvent?.(done);
  return done;
}

export async function handleMockRequest(endpoint, options, headers) {
  await new Promise((res) => setTimeout(res, 200));
  const method = (options.method || 'GET').toUpperCase();
  // Chỉ CÂU TRẢ LỜI (POST) mới cần trễ để giống model suy nghĩ và thấy chỉ báo
  // "đang trả lời…". History/search/notes phải nhanh.
  const isChatAnswer =
    method === 'POST' &&
    (endpoint === '/chat/internal' || endpoint === '/chat/portal' || endpoint === '/chat/public');
  if (isChatAnswer) {
    await new Promise((res) => setTimeout(res, 1300));
  }
  const body = options.body ? JSON.parse(options.body) : {};

  // ---------- Xác thực ----------
  if (endpoint === '/auth/login' && method === 'POST') {
    const email = String(body.email || '').trim().toLowerCase();
    const user = mockState.users.find((u) => u.email.toLowerCase() === email);
    // Mock không kiểm mật khẩu — chỉ để thử giao diện khi backend chưa chạy.
    if (!user) throw new Error('Sai email hoặc mật khẩu');
    const token = `mock_token_${user.id}_${Date.now()}`;
    setAccessToken(token);
    return { access_token: token, token_type: 'bearer', user: { ...user } };
  }

  if (endpoint === '/auth/me') {
    const uid = uidTuToken(headers);
    const user = mockState.users.find((u) => String(u.id) === String(uid)) || mockState.users[0];
    // Máy chủ thật trả quyền gỡ CÓ HIỆU LỰC: admin luôn có (15/11/2026).
    return { ...user, can_delete_docs: user.role === 'admin' || Boolean(user.can_delete_docs) };
  }

  if (endpoint === '/auth/change-password' && method === 'POST') {
    // Khớp chính sách máy chủ thật (app/auth.py kiem_tra_mat_khau_moi).
    const pw = String(body.new_password || '');
    if (pw.length < 8) throw new Error('Mật khẩu tối thiểu 8 ký tự');
    if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) throw new Error('Mật khẩu phải có cả chữ và số');
    // Đổi xong là hết "mật khẩu tạm" — máy chủ thật tắt cờ must_change_password.
    const meId = uidTuToken(headers);
    const meUser = mockState.users.find((u) => String(u.id) === String(meId));
    if (meUser) meUser.must_change_password = false;
    return { ok: true, message: 'Cập nhật mật khẩu thành công.' };
  }

  // Bảng "Ai đang dùng đến đâu" (tab Quản trị) — dời từ api.js sang đây
  // 11/11/2026 để email mẫu không nằm trong gói production.
  if (endpoint === '/users/su-dung') {
    return {
      giu_ngay: 7,
      tong_dung_luong: 18_432_000,
      khong_ro_chu: { so_file: 2, bytes: 240_000 },
      items: [
        { id: 1, full_name: 'Quản trị hệ thống', email: 'admin@hdslaw.vn', role: 'admin',
          active: true, hoi_thoai: 42, tin_nhan: 318, ban_nhap: 9, tai_lieu_da_nap: 120,
          file_dang_giu: 14, dung_luong: 12_800_000, hoat_dong_cuoi: '2026-09-18 11:20:00' },
        { id: 4, full_name: 'Nguyễn Thị Hương', email: 'huong@hdslaw.vn', role: 'chuyen_vien',
          active: true, hoi_thoai: 15, tin_nhan: 96, ban_nhap: 3, tai_lieu_da_nap: 8,
          file_dang_giu: 5, dung_luong: 5_392_000, hoat_dong_cuoi: '2026-09-18 09:05:00' },
      ],
    };
  }

  const uid = uidTuToken(headers);
  const me = mockState.users.find((u) => String(u.id) === uid) || mockState.users[0];
  const isReviewer = me.role === 'admin' || me.role === 'ban_qt' || me.can_review;

  // Mô phỏng require_reviewer của backend
  const needsReviewer =
    endpoint.startsWith('/review') ||
    endpoint.startsWith('/learn') ||
    (endpoint.startsWith('/documents') &&
      !endpoint.startsWith('/documents/browse') &&
      // Chi tiết tài liệu mở cho mọi nhân viên nội bộ (backend: INTERNAL_ROLES)
      !/^\/documents\/\d+\/detail$/.test(endpoint));
  if (needsReviewer && !isReviewer) {
    throw new Error('Chỉ admin hoặc người được cấp quyền duyệt mới thực hiện được (403)');
  }
  if (endpoint.startsWith('/users') && me.role !== 'admin') {
    throw new Error('Không đủ quyền (403) — chỉ admin quản lý người dùng');
  }

  // ---------- Nhiều hội thoại + tìm kiếm + ghi chú ----------
  if (endpoint.startsWith('/conversations')) {
    const convId = toIntOrNull(endpoint.split('/')[2]);
    if (method === 'GET') {
      const params = new URLSearchParams(endpoint.split('?')[1] || '');
      const kind = params.get('kind') || 'chat';
      return mockState.conversations
        .filter((c) => kind === 'all' || (c.kind || 'chat') === kind)
        .map((c) => ({
          id: c.id,
          title: c.title,
          updated_at: c.updated_at,
          message_count: c.messages.length,
        }));
    }
    if (method === 'PATCH') {
      const c = mockState.conversations.find((x) => x.id === convId);
      if (c) c.title = (body.title || 'Cuộc trò chuyện').slice(0, 120);
      return { ok: true, id: convId, title: c ? c.title : '' };
    }
    if (method === 'DELETE') {
      mockState.conversations = mockState.conversations.filter((x) => x.id !== convId);
      return { ok: true, id: convId };
    }
  }
  if (endpoint.startsWith('/chat/history')) {
    const params = new URLSearchParams((endpoint.split('?')[1] || ''));
    const wantId = toIntOrNull(params.get('conversation_id'));
    const c =
      mockState.conversations.find((x) => x.id === wantId) || mockState.conversations[0] || null;
    return c
      ? { conversation_id: c.id, messages: [...c.messages] }
      : { conversation_id: null, messages: [] };
  }
  if (endpoint.startsWith('/chat/search')) {
    const q = decodeURIComponent((endpoint.split('q=')[1] || '').split('&')[0]).toLowerCase();
    if (q.length < 2) return [];
    const hits = [];
    for (const c of mockState.conversations) {
      for (const m of c.messages) {
        if (m.content.toLowerCase().includes(q)) {
          hits.push({ ...m, conversation_id: c.id, conversation_title: c.title });
        }
      }
    }
    return hits.reverse();
  }
  if (endpoint.startsWith('/notes')) {
    const noteId = endpoint.split('/')[2];
    if (method === 'GET') return [...mockState.notes];
    if (method === 'POST') {
      const item = {
        id: ++mockState.nextNoteId,
        content: (body.content || '').trim(),
        source_message_id: body.source_message_id ?? null,
        created_at: new Date().toLocaleString('vi-VN'),
      };
      mockState.notes.unshift(item);
      return { ok: true, ...item };
    }
    if (method === 'DELETE') {
      mockState.notes = mockState.notes.filter((n) => String(n.id) !== String(noteId));
      return { ok: true, id: Number(noteId) };
    }
  }

  // ---------- Hội thoại ----------
  if (endpoint === '/chat/internal' && method === 'POST') {
    const { question, use_temp, use_method } = body;
    let prefix = '';
    if (use_method) {
      prefix +=
        '📋 **[Đã áp dụng mẫu phương pháp phân tích của HDS]**\n' +
        '- Bước 1: Xác định căn cứ pháp luật áp dụng.\n' +
        '- Bước 2: Phân tích quyền và nghĩa vụ các bên.\n' +
        '- Bước 3: Đưa ra khuyến nghị và phương án xử lý.\n\n';
    }
    if (use_temp) {
      prefix += '📎 *(Có tham chiếu tài liệu tạm bạn vừa tải lên trong phiên này)*\n\n';
    }

    return {
      answer: `${prefix}Dựa trên kho văn bản pháp luật và tiền lệ tư vấn của HDS Law Firm:

Với câu hỏi "${question}":

1. **Cơ sở pháp lý**
   - Căn cứ quy định tại Điều 12 Luật Doanh nghiệp 2020 và các văn bản hướng dẫn thi hành hiện hành.
   - Doanh nghiệp có nghĩa vụ tuân thủ trình tự thủ tục hành chính và bảo đảm hồ sơ hợp lệ khi làm việc với Cơ quan Đăng ký Kinh doanh.

2. **Khuyến nghị của luật sư HDS**
   - Rà soát kỹ biên bản họp và quyết định của Hội đồng thành viên / Đại hội đồng cổ đông.
   - Kiểm tra trường hợp có cần chấp thuận trước của cơ quan quản lý chuyên ngành hay không.
   - Chuẩn bị đầy đủ tờ khai và giấy uỷ quyền đại diện thực hiện thủ tục.`,
      sources: [
        { title: 'Luật Doanh nghiệp số 59/2020/QH14 (Điều 12, Điều 15)', relevance_score: 0.94, doc_id: '1' },
        { title: 'Nghị định 01/2021/NĐ-CP về Đăng ký Doanh nghiệp', relevance_score: 0.89, doc_id: '9' },
        { title: 'Sổ tay Thủ tục Pháp lý Doanh nghiệp — HDS Law Firm', relevance_score: 0.82, doc_id: '12' },
      ],
      conversation_id: toIntOrNull(body.conversation_id) ?? ++mockState.nextConversationId,
      latency_ms: 8420,
      message_id: ++mockState.nextMessageId,
      // Số liệu giả nhưng đúng hình dạng máy chủ thật trả về, để bảng phân tích
      // thời gian trong khung chat có cái mà hiển thị khi chạy chế độ giả lập.
      timings: {
        tim_kiem_ms: 240,
        du_lieu_cong_ty_ms: 60,
        ai_ms: 8420,
        load_ms: 0,
        prefill_ms: 2100,
        gen_ms: 6300,
        prompt_tokens: 1840,
        gen_tokens: 320,
        num_ctx: 4096,
        model: 'qwen3:8b',
        so_doan: 3,
        bo_qua_doan_yeu: 2,
      },
    };
  }

  if (endpoint === '/chat/portal' && method === 'POST') {
    return {
      answer: `[Cổng thông tin Khách hàng HDS] Cảm ơn quý khách đã đặt câu hỏi "${body.question}". Luật sư phụ trách sẽ phản hồi chi tiết trong thời gian sớm nhất.`,
      sources: [{ title: 'Tài liệu hướng dẫn dịch vụ pháp lý HDS', relevance_score: 0.9 }],
      conversation_id: toIntOrNull(body.conversation_id) ?? ++mockState.nextConversationId,
      latency_ms: 290,
      quota: { used: 1, limit: me.monthly_quota || 50 },
      message_id: ++mockState.nextMessageId,
    };
  }

  // ---------- Thống kê ----------
  if (endpoint === '/stats') return { ...mockState.stats };

  // ---------- Duyệt nhãn ----------
  if (endpoint.startsWith('/review/pending/bo-loc')) {
    const ds = mockState.pendingReviews;
    const dem = (lay) => {
      const m = new Map();
      ds.forEach((d) => { const k = lay(d); m.set(k, (m.get(k) || 0) + 1); });
      return [...m.entries()].sort((a, b) => b[1] - a[1]);
    };
    return {
      tong: ds.length,
      ngan: dem((d) => d.ngan || '(ngoài kho)').map(([ten, so]) => ({ ten, so })),
      loai: dem((d) => d.doc_type || 'other').map(([ma, so]) => ({ ma, so })),
      nguon: dem((d) => d.source_kind || '?').map(([ma, so]) => ({ ma, so })),
      nguong_doc_loi: 0.2,
      trang_thai: {
        doc_loi: ds.filter((d) => (d.ty_le_rac ?? 0) >= 0.2).length,
        canh_bao: ds.filter((d) => d.extraction_status === 'warning').length,
        da_sua: ds.filter((d) => d.extraction_status === 'edited').length,
        chua_cham: ds.filter((d) => d.ty_le_rac == null).length,
        sach: ds.filter((d) => d.ty_le_rac != null && d.ty_le_rac < 0.2
          && d.extraction_status !== 'warning').length,
      },
    };
  }

  if (endpoint.startsWith('/review/pending')) {
    const p = new URLSearchParams(endpoint.split('?')[1] || '');
    const q = (p.get('q') || '').toLowerCase();
    const ngan = p.get('ngan');
    const loai = p.get('doc_type');
    const nguon = p.get('nguon');
    const tt = p.get('trang_thai');
    const sap = p.get('sap_xep') || 'can_soat';
    let ds = mockState.pendingReviews.filter((d) => {
      if (q && !`${d.title} ${d.duong_dan || ''}`.toLowerCase().includes(q)) return false;
      if (ngan && (d.ngan || '(ngoài kho)') !== ngan) return false;
      if (loai && (d.doc_type || 'other') !== loai) return false;
      if (nguon && d.source_kind !== nguon) return false;
      if (tt === 'doc_loi' && !((d.ty_le_rac ?? 0) >= 0.2)) return false;
      if (tt === 'canh_bao' && d.extraction_status !== 'warning') return false;
      if (tt === 'da_sua' && d.extraction_status !== 'edited') return false;
      if (tt === 'chua_cham' && d.ty_le_rac != null) return false;
      if (tt === 'sach' && !(d.ty_le_rac != null && d.ty_le_rac < 0.2
        && d.extraction_status !== 'warning')) return false;
      return true;
    });
    const rac = (d) => (d.ty_le_rac == null ? -1 : d.ty_le_rac);
    ds = [...ds].sort((a, b) => {
      if (sap === 'de_duyet') return rac(a) - rac(b);
      if (sap === 'ten') return String(a.title).localeCompare(String(b.title), 'vi');
      if (sap === 'moi_nhat') return String(b.created_at || '').localeCompare(String(a.created_at || ''));
      if (sap === 'cu_nhat') return String(a.created_at || '').localeCompare(String(b.created_at || ''));
      if (sap === 'duong_dan') return String(a.duong_dan || '').localeCompare(String(b.duong_dan || ''), 'vi');
      return rac(b) - rac(a);
    });
    const offset = Number(p.get('offset') || 0);
    const limit = Number(p.get('limit') || 50);
    return ds.slice(offset, offset + limit);
  }

  const mockChunks = endpoint.match(/^\/review\/(\d+)\/chunks/);
  if (mockChunks) {
    const doc = mockState.pendingReviews.find((d) => String(d.id) === mockChunks[1]);
    const goc = (doc?.preview || 'Nội dung demo của tài liệu chờ duyệt.').repeat(3);
    const items = [0, 1, 2].map((i) => ({
      chunk_index: i,
      content: `[Tài liệu: ${doc?.title || 'demo'}]\n${goc}`,
      so_ky_tu: goc.length + 20,
      ty_le_rac: i === 1 ? (doc?.ty_le_rac ?? 0.05) : 0.02,
      section_title: i === 0 ? 'Phần mở đầu' : null,
      page_number: i + 1,
    }));
    return { document_id: Number(mockChunks[1]), tong: items.length, items };
  }

  const mockContent = endpoint.match(/^\/review\/(\d+)\/content$/);
  if (mockContent && method === 'GET') {
    const doc = mockState.pendingReviews.find((d) => String(d.id) === mockContent[1]);
    return {
      document_id: Number(mockContent[1]), title: doc?.title || 'Tài liệu demo',
      doc_type: doc?.doc_type || 'other', extraction_status: doc?.extraction_status || 'ready',
      extraction_warning: doc?.extraction_warning || null, approved: false,
      label_verified: false, client_name: doc?.client_name || null,
      chunk_count: doc?.so_doan || 3,
      content: (doc?.preview || 'Nội dung demo.').repeat(6),
    };
  }
  if (mockContent && method === 'PUT') {
    return { ok: true, document_id: Number(mockContent[1]), chunks: 4, van_ban: null };
  }

  // Gợi ý lý do sửa — giả lập phần "quy tắc" của máy chủ bằng vài từ khoá.
  if (/^\/review\/\d+\/goi-y-ly-do$/.test(endpoint) && method === 'POST') {
    const text = String(body.content || '').toLowerCase();
    if (/(sửa đổi|thay thế|hết hiệu lực|luật mới|nghị định mới|bãi bỏ)/.test(text)) {
      return { ok: true, ly_do: 'luat_thay_doi', nguon: 'quy_tac',
               giai_thich: 'Bản sửa nhắc tới văn bản sửa đổi / thay thế — có vẻ do luật thay đổi.' };
    }
    if (/(rủi ro|phạt|bồi thường|vi phạm)/.test(text)) {
      return { ok: true, ly_do: 'rui_ro', nguon: 'quy_tac',
               giai_thich: 'Phần sửa chạm điều khoản phạt / bồi thường — xếp vào nhóm rủi ro.' };
    }
    if (/(khách hàng yêu cầu|theo yêu cầu)/.test(text)) {
      return { ok: true, ly_do: 'yeu_cau_khach', nguon: 'quy_tac',
               giai_thich: 'Bản sửa ghi rõ "theo yêu cầu" — có vẻ là yêu cầu của khách hàng.' };
    }
    return { ok: true, ly_do: 'sua_loi_trich_xuat', nguon: 'ai',
             giai_thich: 'Chỗ sửa chủ yếu là chính tả / ký tự đọc lỗi — giống sửa lỗi trích xuất (giả lập).' };
  }

  if (endpoint === '/review/duyet-nhanh' && method === 'POST') {
    const items = body.items || [];
    const bo_qua = [];
    const ids = [];
    items.forEach((it) => {
      if (it.access_level === 'client' && !it.client_id) {
        bo_qua.push({ id: it.id, ly_do: 'Mức "Hồ sơ khách hàng" chưa chọn khách hàng sở hữu' });
        return;
      }
      ids.push(it.id);
    });
    mockState.pendingReviews = mockState.pendingReviews.filter(
      (d) => !ids.some((id) => String(id) === String(d.id))
    );
    mockState.stats.cho_duyet_nhan = Math.max(0, mockState.stats.cho_duyet_nhan - ids.length);
    mockState.stats.da_duyet_nhan += ids.length;
    return { ok: true, da_duyet: ids.length, ids, bo_qua };
  }

  if (/^\/review\/[^/]+\/approve$/.test(endpoint) && method === 'POST') {
    const id = endpoint.split('/')[2];
    mockState.pendingReviews = mockState.pendingReviews.filter((d) => String(d.id) !== String(id));
    mockState.stats.cho_duyet_nhan = Math.max(0, mockState.stats.cho_duyet_nhan - 1);
    mockState.stats.da_duyet_nhan += 1;
    const client = mockState.clients.find((c) => c.id === body.client_id);
    mockState.documents.unshift({
      id: Number(id),
      title: `Tài liệu đã duyệt #${id}`,
      doc_type: body.doc_type || 'other',
      access_level: body.access_level || 'internal',
      summary: 'Tài liệu đã được kiểm duyệt và nạp vào kho tri thức của HDS AI.',
      source_kind: 'chat',
      created_at: new Date().toISOString().slice(0, 10),
      client_name: client ? client.name : null,
      so_doan: 15,
      department: client ? client.department : 'Doanh nghiệp - Đầu tư',
      can_open: true,
    });
    return { ok: true, document_id: Number(id) };
  }

  // ---------- Duyệt hội thoại ----------
  if (endpoint === '/learn/pending') return [...mockState.pendingLearns];

  if (/^\/learn\/[^/]+$/.test(endpoint) && method === 'POST') {
    // Khớp 422 của máy chủ (F-08): bản hiệu chỉnh phải có nội dung + lý do.
    if (body.action === 'edit') {
      if (!String(body.edited_content || '').trim()) {
        throw new Error('Nội dung hiệu chỉnh không được để trống.');
      }
      if (!String(body.edit_reason || '').trim()) {
        throw new Error('Cần ghi lý do hiệu chỉnh (luật thay đổi / rủi ro / yêu cầu khách hàng / …).');
      }
    }
    const msgId = endpoint.split('/')[2];
    mockState.pendingLearns = mockState.pendingLearns.filter(
      (m) => String(m.message_id) !== String(msgId)
    );
    mockState.stats.hoi_thoai_cho_duyet = Math.max(0, mockState.stats.hoi_thoai_cho_duyet - 1);
    if (body.action !== 'reject') mockState.stats.da_hoc += 1;
    return { ok: true, action: body.action };
  }

  // ---------- Mẫu phương pháp (POST phải xét TRƯỚC GET) ----------
  if (endpoint === '/methods' && method === 'POST') {
    const newMethod = {
      id: mockState.methods.length + 1,
      case_type: body.case_type,
      steps: body.steps,
      approved: true,
    };
    mockState.methods.push(newMethod);
    mockState.stats.so_mau_phuong_phap += 1;
    return { ok: true, method_id: newMethod.id };
  }

  const suaMethod = /^\/methods\/(\d+)$/.exec(endpoint);
  if (suaMethod && method === 'PUT') {
    const m = mockState.methods.find((x) => x.id === Number(suaMethod[1]));
    if (!m) throw new Error('Không thấy skill này');
    if (body.case_type !== undefined) m.case_type = body.case_type;
    if (body.steps !== undefined) m.steps = body.steps;
    if (body.approved !== undefined) m.approved = Boolean(body.approved);
    mockState.stats.so_mau_phuong_phap = mockState.methods.filter((x) => x.approved).length;
    return { ok: true, method_id: m.id };
  }

  if (endpoint === '/methods') return mockState.methods.map((m) => ({ ...m })).reverse();

  // ---------- Tài liệu ----------
  if (endpoint.startsWith('/documents/browse')) {
    const q = (new URL(`http://x${endpoint}`).searchParams.get('q') || '').toLowerCase();
    return mockState.documents
      .filter((d) => !q || d.title.toLowerCase().includes(q) || (d.summary || '').toLowerCase().includes(q))
      .map((d) => {
        const canOpen = isReviewer || d.can_open || d.access_level !== 'client';
        return {
          id: d.id,
          title: canOpen
            ? d.title
            : `[Hồ sơ khách hàng - ${d.department}] 🔒 Tài khoản chưa có quyền xem`,
          doc_type: d.doc_type,
          access_level: d.access_level,
          department: d.department,
          can_open: canOpen,
          summary: canOpen ? d.summary : null,
          created_at: d.created_at,
        };
      });
  }

  // Chi tiết tài liệu + quan hệ văn bản — demo trả bộ khung tối thiểu.
  const detailMatch = endpoint.match(/^\/documents\/(\d+)\/detail$/);
  if (detailMatch) {
    const doc = mockState.documents.find((d) => d.id === Number(detailMatch[1]));
    if (!doc) throw new Error('Không thấy tài liệu (404)');
    return {
      ...doc,
      ten_day_du: doc.title,
      so_hieu: doc.so_hieu || null,
      trang_thai_hieu_luc: doc.trang_thai_hieu_luc || 'chua_ro',
      so_doan: 3,
      can_open: true,
      quan_he_xuoi: [],
      quan_he_nguoc: [],
    };
  }
  if (/^\/documents\/\d+\/relations/.test(endpoint) || /^\/documents\/\d+\/van-ban$/.test(endpoint)) {
    return { ok: true, id: 1 };
  }

  if (endpoint.startsWith('/documents')) {
    const params = new URL(`http://x${endpoint}`).searchParams;
    const q = (params.get('q') || '').toLowerCase();
    const docType = params.get('doc_type') || '';
    return mockState.documents.filter(
      (d) =>
        (!q || d.title.toLowerCase().includes(q) || (d.summary || '').toLowerCase().includes(q)) &&
        (!docType || d.doc_type === docType)
    );
  }

  // ---------- Khách hàng ----------
  if (endpoint === '/clients') return [...mockState.clients];

  // Master Data khách (04/12/2026) — dữ liệu hư cấu để xem giao diện.
  if (/^\/clients\/[^/]+\/master\/nhap-lai$/.test(endpoint)) {
    return { bo_qua: false, so_dong: 4, canh_bao: [] };
  }
  if (/^\/clients\/[^/]+\/master$/.test(endpoint)) {
    return {
      co_du_lieu: true,
      xem_mat: false,
      nhap: { id: 1, ten_tep: 'Master_Data_ABC.xlsx', khoa_kho: null, so_dong: 4, luc: '2026-12-04T09:15:00' },
      canh_bao: ['1_DKKD!dòng 4 (Mã số doanh nghiệp / MST): mã số 100000001 lưu dạng SỐ nên mất số 0 đầu — đã thêm lại; định dạng cột thành Văn bản.'],
      tom_tat: { tom_tat: 'Công ty cổ phần CNTT, vốn 20 tỷ; HĐ dịch vụ cloud đang tự gia hạn.', diem_nong: 'Báo cáo năm giấy phép chưa ghi nhận.', ls_chinh: 'LS. Nguyễn A' },
      cot: {
        '1_DKKD': [
          { key: 'ma_kh', nhan: 'Mã KH', co: 'Có' },
          { key: 'ten_vn', nhan: 'Tên công ty tiếng Việt', co: 'Có' },
          { key: 'von_dieu_le', nhan: 'Vốn điều lệ (VNĐ)', co: 'Có' },
          { key: 'phien_ban', nhan: 'Phiên bản', co: 'Có' },
        ],
        '6_Hop_Dong': [
          { key: 'so_hd', nhan: 'Số hợp đồng', co: 'Có' },
          { key: 'doi_tac', nhan: 'Đối tác', co: 'Có' },
          { key: 'ngay_het_han', nhan: 'Ngày hết hạn', co: 'Có' },
          { key: 'phat', nhan: 'Phạt vi phạm', co: 'Có' },
        ],
      },
      tabs: {
        '1_DKKD': [
          { ma_dong: 'KH-0100000001-v1', ma_kh: 'KH-0100000001', ten_vn: 'CÔNG TY CỔ PHẦN ABC', von_dieu_le: 10000000000, phien_ban: 1, trang_thai: 'Đã thay thế' },
          { ma_dong: 'KH-0100000001-v2', ma_kh: 'KH-0100000001', ten_vn: 'CÔNG TY CỔ PHẦN ABC', von_dieu_le: 20000000000, phien_ban: 2, trang_thai: 'Đang hiệu lực' },
        ],
        '6_Hop_Dong': [
          { ma_dong: 'HD-1', so_hd: '18/2023/HĐDV-ABC/XYZ', doi_tac: 'Công ty XYZ', ngay_het_han: '2025-08-31', phat: 0.08, han_ke_tiep: '2027-08-31', han_tu_choi: '2027-07-02', con_ngay: 270, trang_thai: 'Đang hiệu lực' },
          { ma_dong: 'HD-2', so_hd: '05/2024/HĐMB', doi_tac: 'Công ty DEF', ngay_het_han: '2027-01-15', han_ke_tiep: '2027-01-15', con_ngay: 42, trang_thai: 'Sắp hết hạn' },
        ],
      },
      nhan_tu_tinh: { trang_thai: 'Trạng thái hiệu lực (tính hôm nay)', han_ke_tiep: 'Hạn kế tiếp', han_tu_choi: 'Hạn gửi văn bản từ chối gia hạn', con_ngay: 'Còn (ngày)' },
    };
  }
  if (endpoint.startsWith('/master-khach/han')) {
    const c = mockState.clients[0] || { id: 1, name: 'Công ty ABC', code: '9' };
    return [
      { client_id: c.id, client_name: c.name, client_code: c.code, tab: '7_Vu_Viec', ma_dong: 'VV-1', mo_ta: 'Phản hồi công văn thuế', loai: 'Hạn xử lý', han: '2026-12-01', con_ngay: -3, trang_thai: null },
      { client_id: c.id, client_name: c.name, client_code: c.code, tab: '10_Nghia_Vu_Dinh_Ky', ma_dong: 'NV-1', mo_ta: 'Báo cáo năm giấy phép ATTT', loai: 'Nghĩa vụ định kỳ', han: '2026-12-20', con_ngay: 16, trang_thai: null },
      { client_id: c.id, client_name: c.name, client_code: c.code, tab: '6_Hop_Dong', ma_dong: 'HD-2', mo_ta: 'Hợp đồng mua bán DEF', loai: 'Hết hạn', han: '2027-01-15', con_ngay: 42, trang_thai: 'Sắp hết hạn' },
    ];
  }

  if (/^\/clients\/[^/]+\/360$/.test(endpoint)) {
    const cid = endpoint.split('/')[2];
    const client = mockState.clients.find((c) => String(c.id) === String(cid)) || mockState.clients[0];
    return {
      client,
      profile:
        mockState.clientProfiles[client.id] || {
          history: null,
          issues: null,
          warnings: null,
          suggestions: null,
        },
      matters: mockState.clientMatters[client.id] || [],
      // Backend thật trả kèm has_file/can_open (cửa can_open_doc) — giả lập
      // theo để nút Xem / Tải về hiện đúng trạng thái khi xem thử giao diện.
      documents: (mockState.clientDocuments[client.id] || []).map((d) => ({
        has_file: true,
        can_open: true,
        ...d,
      })),
    };
  }

  // PATCH /clients/{id} — đổi phòng phụ trách (F-17), chỉ admin / Ban QT.
  if (/^\/clients\/\d+$/.test(endpoint) && method === 'PATCH') {
    if (me.role !== 'admin' && me.role !== 'ban_qt') {
      throw new Error('Chỉ admin hoặc Ban Quản trị đổi được phòng phụ trách (403)');
    }
    const cid = Number(endpoint.split('/')[2]);
    const client = mockState.clients.find((c) => c.id === cid);
    if (!client) throw new Error('Không thấy khách hàng (404)');
    const depId = body.department_id == null ? null : Number(body.department_id);
    const dep = depId == null ? null : mockState.departments.find((d) => d.id === depId);
    if (depId != null && !dep) throw new Error('Không thấy phòng ban (404)');
    client.department_id = dep ? dep.id : null;
    client.department_name = dep ? dep.name : null;
    client.department = dep ? dep.name : null;
    return {
      ok: true,
      client_id: cid,
      department_id: client.department_id,
      department_name: client.department_name,
    };
  }

  if (/^\/clients\/[^/]+\/profile$/.test(endpoint) && method === 'POST') {
    const cid = endpoint.split('/')[2];
    const stamp = new Date().toLocaleDateString('vi-VN');
    const p = (mockState.clientProfiles[cid] ??= {
      history: '',
      issues: '',
      warnings: '',
      suggestions: '',
    });
    if (body.history_note) p.history = `${p.history || ''}\n- [${stamp}] ${body.history_note}`.trim();
    if (body.issues_note) p.issues = `${p.issues || ''}\n- [${stamp}] ${body.issues_note}`.trim();
    if (body.warnings !== undefined) p.warnings = body.warnings;
    if (body.suggestions !== undefined) p.suggestions = body.suggestions;
    return { ok: true, client_id: Number(cid) };
  }

  if (endpoint === '/departments') return [...mockState.departments];

  // ---------- Chức năng bật/tắt cho tài khoản (20/09/2026) ----------
  if (endpoint === '/tinh-nang') {
    return {
      items: [
        { ma: 'chat', ten: 'Hỏi đáp với trợ lý', mo_ta: 'Đặt câu hỏi và nhận câu trả lời kèm trích dẫn nguồn.' },
        { ma: 'dinh_kem', ten: 'Đính kèm tệp trong khung trò chuyện', mo_ta: 'Tải hợp đồng, giấy tờ lên để hỏi về chính tệp đó.' },
        { ma: 'tai_lieu', ten: 'Xem và tải tài liệu của mình', mo_ta: 'Mở bản gốc tài liệu thuộc hồ sơ của mình.' },
        { ma: 'kiem_tra', ten: 'Kiểm tra pháp lý & rà soát rủi ro', mo_ta: 'Tải hợp đồng lên, đối chiếu điều khoản chuẩn và luật.' },
        { ma: 'soan_thao', ten: 'Soạn tài liệu', mo_ta: 'Tự tạo bản nháp, điền mẫu và tải về .docx.' },
      ],
      mac_dinh_khach: { chat: true, dinh_kem: false, tai_lieu: false, kiem_tra: false, soan_thao: false },
      mac_dinh_noi_bo: { chat: true, dinh_kem: true, tai_lieu: true, kiem_tra: true, soan_thao: true },
    };
  }
  const tnMatch = endpoint.match(/^\/users\/(\d+)\/tinh-nang$/);
  if (tnMatch && method === 'PATCH') {
    const u = mockState.users.find((x) => String(x.id) === tnMatch[1]);
    if (u) {
      u.features = { ...(u.features || {}), ...(body.features || {}) };
      if (body.monthly_quota != null) u.monthly_quota = body.monthly_quota;
    }
    return { ok: true, features: u?.features || {}, features_tick: body.features || null };
  }

  // ---------- Lịch chạy tự động (01/10/2026) ----------
  if (endpoint.startsWith('/lich-chay') && me.role !== 'admin') {
    throw new Error('Không đủ quyền (403)');
  }
  if (endpoint === '/lich-chay' && method === 'GET') {
    return mockState.lichChay.map((l) => ({ ...l }));
  }
  const lichMa = endpoint.match(/^\/lich-chay\/([a-z0-9-]+)(\/cai)?$/);
  if (lichMa && method === 'POST') {
    const l = mockState.lichChay.find((x) => x.ma === lichMa[1]);
    if (!l) throw new Error('Không thấy lịch này (404)');
    if (lichMa[2]) {
      if (l.trang_thai !== 'chua_cai') throw new Error('Lịch đã có trên máy chủ (409)');
      l.trang_thai = 'bat';
      l.cai_duoc = false;
    } else {
      if (l.trang_thai === 'chua_cai') throw new Error('Lịch này chưa có trên máy chủ — bấm Cài lại (404)');
      l.trang_thai = body.bat ? 'bat' : 'tat';
    }
    return { ...l };
  }

  // ---------- Văn bản pháp luật mới (09/12/2026) ----------
  if (endpoint.startsWith('/van-ban/') && me.role !== 'admin') {
    throw new Error('Không đủ quyền (403)');
  }
  if (endpoint.startsWith('/van-ban/ban-tin') && method === 'GET') {
    const ngay = (n) => {
      const d = new Date();
      d.setDate(d.getDate() + n);
      return d.toISOString().slice(0, 10);
    };
    const luc = new Date(Date.now() - 3 * 3600_000).toISOString();
    return {
      so_ngay: 30,
      hom_nay: ngay(0),
      cai_dat: {
        chinhphu_bat: mockState.settings.nguon_chinhphu_bat !== 'false',
        can_duyet: mockState.settings.web_watch_can_duyet !== 'false',
      },
      lan_quet: {
        started_at: luc, finished_at: luc,
        counts: { moi: 3, bo_qua: 0, loi: 0 },
        nguon: [{ ten: 'chinhphu.vn — văn bản mới', url: 'https://chinhphu.vn/he-thong-van-ban',
          so_link: 61, loi: null, da_co: 22, khong_phai_qppl: 36, moi: [], bo_qua: [] }],
      },
      vbpl: null,
      moi: [
        { luc, url: 'https://datafiles.chinhphu.vn/a.pdf', so_hieu: '436/2026/NĐ-CP', loai: 'Nghị định',
          trich_yeu: 'Sửa đổi, bổ sung một số điều của Nghị định số 52/2024/NĐ-CP về thanh toán không dùng tiền mặt',
          ngay_ban_hanh: ngay(-4), trang: 'https://chinhphu.vn/?pageid=27160&docid=220500',
          document_id: 9001, ngay_hieu_luc: ngay(41), trang_thai: 'cho_duyet', phu_luc: 0 },
        { luc, url: 'https://datafiles.chinhphu.vn/b.pdf', so_hieu: '21/2026/TT-BTP', loai: 'Thông tư',
          trich_yeu: 'Sửa đổi Thông tư 07/2025/TT-BTP quy định thời hạn lưu trữ hồ sơ ngành Tư pháp',
          ngay_ban_hanh: ngay(-5), document_id: 9002, ngay_hieu_luc: ngay(40), trang_thai: 'da_vao_kho', phu_luc: 1 },
        { luc, url: 'https://datafiles.chinhphu.vn/c.pdf', so_hieu: '141/2026/VBHN-TT-BCT', loai: 'Văn bản hợp nhất',
          trich_yeu: 'Quy định hoạt động kiểm định kỹ thuật an toàn lao động', ngay_ban_hanh: ngay(-2),
          trang_thai: 'cho_hoc', phu_luc: 0 },
      ],
      sap_hieu_luc: [
        { document_id: 9002, so_hieu: '21/2026/TT-BTP', title: 'Thông tư 21/2026/TT-BTP', ngay: ngay(40), da_duyet: true,
          loai_van_ban: 'Thông tư', trich_yeu: 'Sửa đổi Thông tư 07/2025/TT-BTP' },
        { document_id: 8800, so_hieu: '90/2026/QH15', title: 'Luật Thuế thu nhập cá nhân (sửa đổi)', ngay: ngay(23), da_duyet: true,
          loai_van_ban: 'Luật', trich_yeu: 'Thuế thu nhập cá nhân' },
      ],
      sap_het_hieu_luc: [
        { so_hieu: '04/2007/QH12', ten: 'Luật Thuế thu nhập cá nhân 2007', loai_quan_he: 'thay_the',
          boi_so_hieu: '90/2026/QH15', boi_title: 'Luật Thuế thu nhập cá nhân (sửa đổi)', boi_document_id: 8800,
          ngay: ngay(23), document_id: 120, trang_thai_hieu_luc: 'con_hieu_luc', nguon: 'quan_he' },
      ],
      vua_het_hieu_luc: [
        { so_hieu: '01/2021/NĐ-CP', ten: 'Nghị định về đăng ký doanh nghiệp', loai_quan_he: 'thay_the',
          boi_so_hieu: '168/2025/NĐ-CP', boi_title: 'Nghị định 168/2025/NĐ-CP', boi_document_id: 7001,
          ngay: ngay(-6), document_id: 300, trang_thai_hieu_luc: 'het_hieu_luc', nguon: 'quan_he' },
      ],
    };
  }
  if (endpoint === '/van-ban/lay-ngay' && method === 'POST') {
    return { ok: true };
  }
  if (endpoint === '/van-ban/vbpl-excel' && method === 'POST') {
    return {
      da_ghi: Boolean(body.ap_dung), so_dong: 1240, so_khop: 412, khong_ro: 3,
      so_doi: 2, so_ngay: 1, so_lech: 1,
      doi: [
        { document_id: 120, so_hieu: '45/2013/QH13', tu: 'con_hieu_luc', thanh: 'het_hieu_luc', chu: 'Hết hiệu lực toàn bộ' },
        { document_id: 121, so_hieu: '59/2020/QH14', tu: 'chua_ro', thanh: 'het_hieu_luc_mot_phan', chu: 'Hết hiệu lực một phần' },
      ],
      lech: [{ document_id: 122, so_hieu: '68/2014/QH13', tu: 'het_hieu_luc', thanh: 'con_hieu_luc', chu: 'Còn hiệu lực' }],
      ngay: [{ document_id: 9001, so_hieu: '436/2026/NĐ-CP', ngay_hieu_luc: '2027-01-20' }],
    };
  }

  // ---------- Khoá API tích hợp (28/09/2026) ----------
  if (endpoint.startsWith('/khoa-tich-hop') && me.role !== 'admin') {
    throw new Error('Không đủ quyền (403) — chỉ admin cấp khoá tích hợp');
  }
  if (endpoint === '/khoa-tich-hop/quyen') {
    return {
      tien_to: 'hdsi_',
      quyen: [
        { ma: 'clients:read', ten: 'Xem danh sách khách hàng', mo_ta: 'Tra mã, tên khách và số tài liệu đã có trong kho.' },
        { ma: 'clients:write', ten: 'Tạo khách hàng / cấp mã mới', mo_ta: 'Tạo bản ghi khách và thư mục khách trong kho; thiếu mã thì máy chủ cấp mã kế tiếp.' },
        { ma: 'employees:read', ten: 'Xem danh sách nhân viên', mo_ta: 'Tra mã, họ tên, thư mục hồ sơ nhân viên. Cần có để thao tác tài liệu nhân viên.' },
        { ma: 'employees:write', ten: 'Tạo / cập nhật nhân viên', mo_ta: 'Tạo nhân viên và thư mục hồ sơ trong ngăn nhân sự; thiếu mã thì máy chủ cấp mã NV kế tiếp.' },
        { ma: 'documents:read', ten: 'Xem và tải tài liệu', mo_ta: 'Danh sách tệp, trạng thái, tải tệp gốc và các phiên bản cũ.' },
        { ma: 'documents:write', ten: 'Gửi tài liệu / bộ hồ sơ vào kho', mo_ta: 'Tệp được đặt vào đúng thư mục hồ sơ và học ngay; gửi lại cùng mã là thay bản mới (bản cũ được lưu).' },
        { ma: 'documents:delete', ten: 'Gỡ tài liệu khỏi kho', mo_ta: 'Trợ lý ngừng dùng ngay; bản gốc được lưu lại, không xoá hẳn.' },
        { ma: 'chat', ten: 'Hỏi đáp với trợ lý', mo_ta: 'Dưới danh nghĩa tài khoản khách gắn với khoá — phạm vi dữ liệu đúng bằng của khách đó.' },
        { ma: 'cases:read', ten: 'Xem vụ việc', mo_ta: 'Danh sách vụ, thành viên và tài liệu của vụ (HDS Work).' },
        { ma: 'cases:write', ten: 'Tạo / cập nhật vụ việc', mo_ta: 'Đồng bộ vụ và thành viên từ HDS Work.' },
        { ma: 'documents:purge', ten: 'Xoá vĩnh viễn tài liệu', mo_ta: 'Không khôi phục được. Chỉ cấp khi cần.' },
        { ma: 'chat:staff', ten: 'Nhân viên hỏi AI qua HDS Work', mo_ta: 'Hỏi theo Username; kho tính vụ được dùng từ thành viên đã đồng bộ.' },
        { ma: 'chat:customer', ten: 'Khách hỏi AI trên cổng HDS Work', mo_ta: 'Chỉ dùng tài liệu được chia sẻ còn hạn của đúng khách đó và văn bản pháp luật.' },
        { ma: 'mcp', ten: 'Kết nối MCP — chỉ đọc tài liệu nội bộ dùng chung', mo_ta: 'Hỏi đáp luật, tìm và đọc luật, bản án, án lệ, mẫu, quy trình không gắn khách. Không thấy hồ sơ khách, nhân sự, công nợ. Nội dung đọc được sẽ tới model của ứng dụng gọi.' },
        { ma: 'mcp:full', ten: 'Kết nối MCP — TOÀN QUYỀN ĐỌC (như Ban QT, trừ công nợ)', mo_ta: 'Đọc mọi tài liệu: hồ sơ khách, hợp đồng, hồ sơ nhân sự. Máy chủ KHÔNG lọc theo người dùng — ứng dụng gọi chịu trách nhiệm. Bắt buộc giới hạn IP. Nội dung tới model của ứng dụng gọi.' },
      ],
      bo_mau: [
        { ma: 'crm', ten: 'CRM — hồ sơ khách, hợp đồng, nhân viên', quyen: ['clients:read', 'clients:write', 'employees:read', 'employees:write', 'documents:read', 'documents:write', 'documents:delete'] },
        { ma: 'chatbot', ten: 'Chatbot bên thứ ba — chỉ hỏi đáp', quyen: ['chat'] },
        { ma: 'doi_soat', ten: 'Chỉ đọc — đối soát', quyen: ['clients:read', 'documents:read'] },
        { ma: 'hds_work', ten: 'HDS Work — tài liệu, vụ việc, nhân viên', quyen: ['clients:read', 'clients:write', 'employees:read', 'employees:write', 'documents:read', 'documents:write', 'documents:delete', 'cases:read', 'cases:write'] },
        { ma: 'hds_work_hoi', ten: 'HDS Work — hỏi đáp (khoá riêng)', quyen: ['chat:staff', 'chat:customer'] },
        { ma: 'mcp', ten: 'Trợ lý AI ngoài qua MCP (Javis…) — chỉ đọc', quyen: ['mcp'] },
        { ma: 'mcp_full', ten: 'Trợ lý AI ngoài qua MCP — toàn quyền đọc (bắt buộc giới hạn IP)', quyen: ['mcp:full'] },
      ],
    };
  }
  const webhookNguon = endpoint.match(/^\/khoa-tich-hop\/webhook\/([^/]+)$/);
  if (webhookNguon) {
    mockState.webhookTichHop = mockState.webhookTichHop || {};
    const nguon = decodeURIComponent(webhookNguon[1]);
    if (method === 'PUT') {
      if (!String(body.url || '').startsWith('https://')) throw new Error('Địa chỉ webhook phải là https://… hợp lệ (400)');
      const moi = !mockState.webhookTichHop[nguon];
      mockState.webhookTichHop[nguon] = { nguon, url: body.url, active: body.active !== false, updated_at: new Date().toISOString() };
      return { ...mockState.webhookTichHop[nguon], ...(moi || body.doi_khoa ? { secret: 'mock-webhook-secret' } : {}) };
    }
    return mockState.webhookTichHop[nguon] || { nguon, url: null, active: false };
  }
  if (endpoint === '/khoa-tich-hop' && method === 'POST') {
    if (!body.ten) throw new Error('Tên khoá trống (400)');
    if (!/^[a-z0-9][a-z0-9_-]{1,29}$/.test(String(body.nguon || ''))) throw new Error('Tên nguồn không hợp lệ (400)');
    if (!Array.isArray(body.quyen) || !body.quyen.length) throw new Error('Khoá phải có ít nhất một quyền (400)');
    if (body.quyen.includes('chat') && !body.user_id) throw new Error('Quyền hỏi đáp phải gắn tài khoản khách đại diện (400)');
    const dd = mockState.users.find((u) => u.id === body.user_id);
    const raw = `hdsi_giaLap${Math.random().toString(36).slice(2, 12)}${Date.now().toString(36)}`;
    const khoa = {
      id: (mockState.khoaTichHop.reduce((m, k) => Math.max(m, k.id), 0) || 0) + 1,
      ten: body.ten, nguon: body.nguon, key_dau: raw.slice(0, 12), quyen: body.quyen,
      user_id: body.user_id ?? null, ghi_chu: body.ghi_chu || null,
      created_at: new Date().toISOString(), last_used_at: null, so_lan_goi: 0, revoked_at: null,
      email: dd?.email || null, full_name: dd?.full_name || null, client_name: dd?.client_name || null,
      so_tai_lieu: 0, hoat_dong: true,
    };
    mockState.khoaTichHop.unshift(khoa);
    return { ...khoa, khoa: raw, note: 'Lưu lại ngay — khoá này không hiển thị lại lần nào nữa.' };
  }
  if (endpoint === '/khoa-tich-hop') {
    return [...mockState.khoaTichHop].sort((a, b) => Number(b.hoat_dong) - Number(a.hoat_dong));
  }
  const suaKhoa = endpoint.match(/^\/khoa-tich-hop\/(\d+)$/);
  if (suaKhoa && method === 'PATCH') {
    const k = mockState.khoaTichHop.find((x) => String(x.id) === suaKhoa[1] && x.hoat_dong);
    if (!k) throw new Error('Không thấy khoá hoặc khoá đã thu hồi (404)');
    if (Array.isArray(body.quyen)) {
      if (!body.quyen.length) throw new Error('Khoá phải có ít nhất một quyền (400)');
      if (body.quyen.includes('chat') && !k.user_id) throw new Error('Quyền hỏi đáp phải gắn tài khoản khách đại diện (400)');
      k.quyen = body.quyen;
    }
    if (body.ten) k.ten = body.ten;
    if (Array.isArray(body.ip_cho_phep)) k.ip_cho_phep = body.ip_cho_phep;
    return { ok: true, id: k.id, ten: k.ten, quyen: k.quyen, user_id: k.user_id };
  }
  const thuHoiKhoa = endpoint.match(/^\/khoa-tich-hop\/(\d+)$/);
  if (thuHoiKhoa && method === 'DELETE') {
    const k = mockState.khoaTichHop.find((x) => String(x.id) === thuHoiKhoa[1] && x.hoat_dong);
    if (!k) throw new Error('Không thấy khoá hoặc khoá đã thu hồi trước đó (404)');
    k.hoat_dong = false;
    k.revoked_at = new Date().toISOString();
    return { ok: true, id: k.id, ten: k.ten };
  }

  // ---------- Người dùng (POST phải xét TRƯỚC GET) ----------
  if (endpoint === '/users' && method === 'POST') {
    const newUser = {
      id: Math.max(...mockState.users.map((u) => u.id)) + 1,
      email: body.email,
      full_name: body.full_name,
      role: body.role || 'chuyen_vien',
      can_review: Boolean(body.can_review),
      can_delete_docs: body.role === 'admin',
      active: true,
      client_id: body.client_id ?? null,
      department_ids: body.department_ids || [],
      head_of: body.head_of || [],
      monthly_quota: body.monthly_quota || 0,
      client_name:
        mockState.clients.find((c) => c.id === body.client_id)?.name || null,
      features: {
        ...(String(body.role || '').startsWith('client_')
          ? { chat: true, dinh_kem: false, tai_lieu: false, kiem_tra: false, soan_thao: false }
          : { chat: true, dinh_kem: true, tai_lieu: true, kiem_tra: true, soan_thao: true }),
        ...(body.features || {}),
      },
    };
    mockState.users.push(newUser);
    // Máy chủ thật sinh mật khẩu tạm và chỉ trả về đúng lần này.
    return { ...newUser, ok: true, user_id: newUser.id, mat_khau_tam: 'GiaLap2026x' };
  }

  // ---------- Sửa / khoá / đặt lại mật khẩu (22/09/2026) ----------
  const patchMatch = endpoint.match(/^\/users\/(\d+)$/);
  if (patchMatch && method === 'PATCH') {
    const u = mockState.users.find((x) => String(x.id) === patchMatch[1]);
    if (!u) throw new Error('Không thấy người dùng (404)');
    if (String(u.id) === String(me.id) && body.active === false) {
      throw new Error('Không tự khoá tài khoản của chính mình (400)');
    }
    if (body.full_name !== undefined) u.full_name = body.full_name;
    if (body.role !== undefined) u.role = body.role;
    if (body.client_id !== undefined) u.client_id = body.client_id;
    if (body.department_ids !== undefined) u.department_ids = body.department_ids;
    if (body.head_of !== undefined) u.head_of = body.head_of;
    if (body.active !== undefined) u.active = body.active;
    if (!u.role.startsWith('client_')) u.client_id = null;
    return { ok: true, user_id: u.id, role: u.role, active: u.active, client_id: u.client_id };
  }
  const resetMatch = endpoint.match(/^\/users\/(\d+)\/reset-password$/);
  if (resetMatch && method === 'POST') {
    const u = mockState.users.find((x) => String(x.id) === resetMatch[1]);
    if (!u) throw new Error('Không thấy người dùng (404)');
    u.must_change_password = true;
    return { ok: true, user_id: u.id, mat_khau_tam: body.new_password || 'GiaLap2026y' };
  }

  if (endpoint === '/users') {
    return mockState.users.map((u) => ({
      ...u,
      can_delete_docs: u.role === 'admin' || Boolean(u.can_delete_docs),
      client_name:
        u.client_name ||
        mockState.clients.find((c) => c.id === u.client_id)?.name ||
        null,
      features:
        u.features ||
        (String(u.role || '').startsWith('client_')
          ? { chat: true, dinh_kem: false, tai_lieu: false, kiem_tra: false, soan_thao: false }
          : { chat: true, dinh_kem: true, tai_lieu: true, kiem_tra: true, soan_thao: true }),
    }));
  }

  if (endpoint.includes('/review-permission')) {
    const targetId = endpoint.split('/')[2];
    const grant = endpoint.includes('grant=true');
    const u = mockState.users.find((x) => String(x.id) === String(targetId));
    if (u) u.can_review = grant;
    return { ok: true, user_id: Number(targetId), can_review: grant };
  }

  // Quyền gỡ tài liệu khỏi kho (15/11/2026) — khớp backend: tài khoản khách
  // không được cấp (400), admin luôn có.
  if (endpoint.includes('/delete-permission')) {
    const targetId = endpoint.split('/')[2];
    const grant = endpoint.includes('grant=true');
    const u = mockState.users.find((x) => String(x.id) === String(targetId));
    if (!u) throw new Error('Không thấy người dùng (404)');
    if (String(u.role || '').startsWith('client_')) {
      throw new Error('Tài khoản khách không được cấp quyền xoá tài liệu (400)');
    }
    u.can_delete_docs = grant;
    return { ok: true, user_id: u.id, can_delete_docs: u.role === 'admin' || grant };
  }

  if (endpoint.includes('/finance-permission')) {
    const targetId = endpoint.split('/')[2];
    const grant = endpoint.includes('grant=true');
    const u = mockState.users.find((x) => String(x.id) === String(targetId));
    if (u) u.can_view_finance = grant;
    return { ok: true, user_id: Number(targetId), can_view_finance: grant };
  }

  if (endpoint.includes('/api-key')) {
    const targetId = Number(endpoint.split('/')[2]);
    const u = mockState.users.find((x) => x.id === targetId);
    if (method === 'DELETE') {
      if (u) u.has_api_key = false;
      return { ok: true, user_id: targetId };
    }
    if (u) u.has_api_key = true;
    return {
      ok: true,
      user_id: targetId,
      api_key: 'hds_GIA_LAP_khong_dung_that_' + Math.random().toString(36).slice(2, 14),
      note: 'Lưu lại ngay — khoá này không hiển thị lại lần nào nữa.',
    };
  }

  // ---------- ChatGPT làm việc song song ----------
  if (endpoint === '/ai-ngoai/cau-hinh' && method === 'GET') {
    const s = mockState.settings;
    const ten = (m) => {
      const t = String(m || '').replace(/^(api|claude|gemini):/, '');
      return /^claude/.test(t)
        ? `Claude (${t})`
        : /^gemini/.test(t)
        ? `Gemini (${t})`
        : `ChatGPT (${t})`;
    };
    const timWebDuoc = /^(api|gemini):/.test(String(s.ai_khac_model || ''));
    return {
      soat: s.ai_soat_che_do || 'tat',
      khac: s.ai_khac_bat === 'true',
      ten_soat: ten(s.ai_soat_model),
      ten_khac: ten(s.ai_khac_model),
      tim_web: s.ai_khac_tim_web !== 'false' && timWebDuoc,
      nho_lich_su: s.ai_khac_nho_lich_su !== 'false' && Number(s.ai_khac_so_luot_nho ?? 6) > 0,
      quan_tri: {
        co_khoa_openai: true,
        co_khoa_claude: false,
        co_khoa_gemini: false,
        dia_chi_api: 'https://api.openai.com/v1',
        su_dung_thang: { luot: 37, soat: 29, khac: 8, usd: 0.4123 },
        tran_luot_thang: Number(s.ai_ngoai_tran_luot_thang || 0),
        pham_vi: s.cloud_scope || 'law_only',
      },
    };
  }

  // ---------- Cài đặt AI ----------
  if (endpoint === '/settings' && method === 'GET') {
    return {
      settings: { ...mockState.settings },
      editable_keys: Object.keys(mockState.settings),
      defaults: { ...mockState.settings },
    };
  }

  if (/^\/settings\/[^/]+$/.test(endpoint) && method === 'PUT') {
    const key = endpoint.split('/')[2];
    if (key === 'drive_map') JSON.parse(body.value);
    mockState.settings[key] = body.value;
    return { ok: true, key };
  }

  if (/^\/settings\/[^/]+\/reset$/.test(endpoint) && method === 'POST') {
    const key = endpoint.split('/')[2];
    // Bảng giá: mặc định trong mã nguồn là rỗng — đặt lại là xoá trắng.
    if (key === 'bang_gia_dich_vu') {
      mockState.settings[key] = '';
      return { ok: true, key, value: '' };
    }
    return { ok: true, key, value: mockState.settings[key] };
  }

  if (endpoint === '/drive/sync-status') {
    return {
      configured: true,
      last_run: mockState.driveSyncStatus,
      failures: mockState.ingestFailures,
    };
  }

  if (endpoint.startsWith('/alerts')) {
    const items = [...mockState.matterAlerts];
    return {
      total: items.length,
      urgent: items.filter((x) => x.severity === 'gap').length,
      items,
    };
  }

  if (endpoint.startsWith('/models/benchmark')) {
    return {
      ok: true,
      model: mockState.settings.llm_model || 'qwen3:8b',
      prompt_tokens: 1340,
      gen_tokens: 12,
      load_ms: 0,
      prefill_ms: 1850,
      gen_ms: 900,
      total_ms: 2750,
      read_tok_s: 724,
      write_tok_s: 13.3,
      uoc_tinh_giay: 56.4,
    };
  }

  if (endpoint === '/models') {
    return {
      ollama: true,
      available: ['qwen3:8b', 'qwen2.5:14b', 'llama3.1:8b', 'bge-m3'],
      generation: ['qwen3:8b', 'qwen2.5:14b', 'llama3.1:8b'],
      loaded: ['qwen3:8b', 'bge-m3'],
      current: mockState.settings.llm_model || 'qwen3:8b',
      current_ready: true,
      embed_model: 'bge-m3',
      embed_ready: true,
    };
  }

  // ---------- Báo cáo chất lượng ----------
  if (/^\/feedback\/\d+$/.test(endpoint) && method === 'DELETE') {
    const fid = Number(endpoint.split('/')[2]);
    mockState.feedback = mockState.feedback.filter((f) => f.id !== fid);
    return { ok: true, id: fid };
  }

  if (endpoint === '/feedback' && method === 'POST') {
    const item = {
      id: Date.now(),
      message_id: body.message_id,
      rating: body.rating,
      note: body.note || null,
      created_at: new Date().toLocaleString('vi-VN'),
      reporter: me.full_name,
      reporter_role: me.role,
      question: '(câu hỏi trong phiên chat hiện tại)',
      answer: '(câu trả lời được báo cáo)',
    };
    mockState.feedback.unshift(item);
    // Báo cáo 'chưa tốt' đi thẳng vào hàng chờ Duyệt câu trả lời bị báo cáo
    if (body.rating === 'bad') {
      mockState.pendingLearns.unshift({
        message_id: body.message_id,
        question: '(câu hỏi trong phiên chat hiện tại)',
        answer: '(câu trả lời bị báo cáo — bạn sửa lại rồi lưu để dạy AI)',
        created_at: new Date().toLocaleString('vi-VN'),
        note: body.note || null,
        reporter: me.full_name,
        report_count: 1,
        reported_at: new Date().toLocaleString('vi-VN'),
      });
      mockState.stats.hoi_thoai_cho_duyet += 1;
    }
    return { ok: true, feedback_id: item.id };
  }

  if (endpoint === '/feedback/pending') return [...mockState.feedback];

  if (/^\/feedback\/[^/]+\/review$/.test(endpoint) && method === 'POST') {
    const fid = endpoint.split('/')[2];
    mockState.feedback = mockState.feedback.filter((f) => String(f.id) !== String(fid));
    mockState.stats.bao_cao_cho_xu_ly = Math.max(0, mockState.stats.bao_cao_cho_xu_ly - 1);
    if (body.action === 'apply') mockState.stats.da_hoc += 1;
    return { ok: true, feedback_id: Number(fid), action: body.action };
  }

  // ---------- Soạn tài liệu: chỉ đủ để thử danh sách / mở / xoá bản nháp ----------
  if (endpoint.startsWith('/drafts')) {
    if (!mockState.drafts) {
      mockState.drafts = [
        { id: 501, title: 'Đơn khởi kiện tranh chấp hợp đồng thuê đất', document_type: 'petition', status: 'draft', current_version: 1, created_by: 4, creator_name: 'Chuyên viên Tranh tụng', updated_at: '2026-09-14 16:20', client_id: 1 },
        { id: 502, title: 'Thư tư vấn phát hành trái phiếu', document_type: 'advisory', status: 'approved', current_version: 2, created_by: 4, creator_name: 'Chuyên viên Tranh tụng', updated_at: '2026-09-10 10:05', approved_at: '2026-09-11 08:00', client_id: 1 },
        { id: 503, title: 'Hợp đồng dịch vụ pháp lý Vinapharma', document_type: 'contract', status: 'generated', current_version: 1, created_by: 1, creator_name: 'Quản trị hệ thống', updated_at: '2026-09-12 14:40', client_id: 2 },
      ];
    }
    if (endpoint === '/drafts' && method === 'GET') return { items: [...mockState.drafts] };
    const dm = endpoint.match(/^\/drafts\/(\d+)$/);
    if (dm) {
      const idx = mockState.drafts.findIndex((d) => String(d.id) === dm[1]);
      if (idx < 0) throw new Error('Không thấy bản nháp (404)');
      const d = mockState.drafts[idx];
      if (method === 'GET') {
        return {
          ...d,
          input_data: {},
          source_documents: [],
          versions: [],
          latest_version: d.current_version
            ? { version_no: d.current_version, content_markdown: `# ${d.title}\n\n(nội dung giả lập)`, evidence: [] }
            : null,
        };
      }
      if (method === 'DELETE') {
        // Cùng luật với DELETE /drafts thật: người tạo xoá bản chưa duyệt; Ban QT xoá mọi bản.
        const me = mockState.users.find((u) => String(u.id) === String(uid)) || mockState.users[0];
        const banQt = me.role === 'admin' || me.role === 'ban_qt';
        if (!banQt && d.created_by !== me.id) throw new Error('Chỉ người tạo hoặc Ban quản trị được sửa bản nháp (403)');
        if (!banQt && d.status === 'approved') throw new Error('Bản đã duyệt chỉ Ban quản trị mới xoá được (409)');
        mockState.drafts.splice(idx, 1);
        return { ok: true, id: d.id };
      }
    }
  }

  // ---------- Hoàn thiện giai đoạn 1 (15/09/2026): mock đủ để xem thử giao diện ----------
  const cmpMatch = endpoint.match(/^\/drafts\/(\d+)\/compare(?:\?.*)?$/);
  if (cmpMatch) {
    return {
      draft_id: Number(cmpMatch[1]), tu: 1, den: 2,
      doan: [
        { op: 'equal', cu: '# Hợp đồng dịch vụ pháp lý', moi: '# Hợp đồng dịch vụ pháp lý', phan: [{ op: 'equal', text: '# Hợp đồng dịch vụ pháp lý' }] },
        { op: 'replace', cu: 'Thời hạn hợp đồng là 12 tháng kể từ ngày ký.', moi: 'Thời hạn hợp đồng là 24 tháng kể từ ngày ký.',
          phan: [{ op: 'equal', text: 'Thời hạn hợp đồng là ' }, { op: 'delete', text: '12' }, { op: 'insert', text: '24' }, { op: 'equal', text: ' tháng kể từ ngày ký.' }] },
        { op: 'delete', cu: 'Phí dịch vụ thanh toán một lần.', moi: null, phan: [{ op: 'delete', text: 'Phí dịch vụ thanh toán một lần.' }] },
        { op: 'insert', cu: null, moi: 'Phí dịch vụ thanh toán theo 2 đợt: 50% khi ký, 50% khi nghiệm thu.', phan: [{ op: 'insert', text: 'Phí dịch vụ thanh toán theo 2 đợt: 50% khi ký, 50% khi nghiệm thu.' }] },
      ],
      thong_ke: { them: 14, xoa: 7, doan_them: 1, doan_xoa: 1, doan_sua: 1, giong_nhau: 0.62 },
      tom_tat: 'Thêm 14 từ, xoá 7 từ; 1 đoạn sửa, 1 đoạn thêm, 1 đoạn xoá; giống nhau 62%',
    };
  }
  const chkMatch = endpoint.match(/^\/drafts\/(\d+)\/checks(?:\?.*)?$/);
  if (chkMatch) {
    mockState.draftChecks = mockState.draftChecks || {};
    const id = chkMatch[1];
    if (method === 'POST') {
      mockState.draftChecks[id] = [{
        version_no: 2, status: 'done', ket_luan: 'canh_bao', so_canh_bao: 1, so_muc: 3, phuong_phap: 'quy_tac+ai',
        items: [
          { loai: 'lai_suat', trich: 'lãi suất chậm thanh toán 3%/tháng', vi_tri: 'Điều 5', ket_luan: 'canh_bao', ly_do: 'Quy ra 36%/năm, vượt trần 20%/năm', can_cu: 'Điều 468 Bộ luật Dân sự 2015' },
          { loai: 'phat_vi_pham', trich: 'phạt vi phạm 8% giá trị phần nghĩa vụ bị vi phạm', vi_tri: 'Điều 7', ket_luan: 'hop_le', ly_do: 'Đúng mức tối đa', can_cu: 'Điều 301 Luật Thương mại 2005' },
          { loai: 'thoi_han', trich: 'trong vòng 15 ngày làm việc', vi_tri: 'Điều 4', ket_luan: 'khong_ro', ly_do: 'Thoả thuận, không có ngưỡng luật' },
        ],
        started_at: new Date().toISOString(), finished_at: new Date().toISOString(),
      }];
    }
    return { ok: true, items: mockState.draftChecks[id] || [] };
  }
  if (endpoint.startsWith('/leads')) {
    mockState.leads = mockState.leads || [
      { id: 1, name: 'Nguyễn Văn An', phone: '0912345678', email: null, need: 'Tranh chấp hợp đồng thuê mặt bằng, muốn được tư vấn khởi kiện.', status: 'moi', created_at: '2026-09-15 09:12', source: 'website' },
      { id: 2, name: 'Trần Thị Bích', phone: null, email: 'bich.tran@example.com', need: 'Đăng ký nhãn hiệu cho quán cà phê.', status: 'da_lien_he', note: 'Đã gọi, hẹn gặp thứ 5', created_at: '2026-09-14 15:40', handled_at: '2026-09-14 16:00', handled_by_name: 'Giám đốc (Ban QT)', source: 'website' },
    ];
    const lm = endpoint.match(/^\/leads\/(\d+)$/);
    if (lm && method === 'PATCH') {
      const body = JSON.parse(options.body || '{}');
      const l = mockState.leads.find((x) => String(x.id) === lm[1]);
      if (l) { if (body.status) l.status = body.status; if (body.note != null) l.note = body.note; l.handled_at = new Date().toISOString(); l.handled_by_name = me.full_name; }
      return { ok: true };
    }
    const counts = { moi: 0, da_lien_he: 0, bo_qua: 0 };
    mockState.leads.forEach((l) => { counts[l.status] = (counts[l.status] || 0) + 1; });
    return { items: [...mockState.leads], counts, statuses: { moi: 'Mới', da_lien_he: 'Đã liên hệ', bo_qua: 'Bỏ qua' } };
  }
  if (endpoint === '/audit/actions') {
    return { items: [{ action: 'chat_query', count: 368, label: 'Hỏi AI' }, { action: 'approve_label', count: 99, label: 'Duyệt nhãn tài liệu' }, { action: 'auto_learn', count: 40043, label: 'Bộ quét học tài liệu' }] };
  }
  if (endpoint.startsWith('/audit')) {
    const rows = [
      { id: 40714, user_id: 1, user_name: 'Quản trị hệ thống', action: 'chat_query', entity: 'conversations', entity_id: 43, detail: { question: 'Thời hiệu khởi kiện tranh chấp hợp đồng?' }, created_at: '2026-09-15 11:20', tom_tat: 'Hỏi AI · conversations#43 · question=Thời hiệu khởi kiện tranh chấp hợp đồng?' },
      { id: 40713, user_id: 2, user_name: 'Giám đốc (Ban QT)', action: 'approve_label', entity: 'documents', entity_id: 40291, detail: { doc_type: 'ho_so_kh' }, created_at: '2026-09-15 10:02', tom_tat: 'Duyệt nhãn tài liệu · documents#40291' },
      { id: 40712, user_id: null, user_name: 'Hệ thống', action: 'auto_learn', entity: 'documents', entity_id: 40290, detail: { file: 'BCTC.pdf' }, created_at: '2026-09-15 09:58', tom_tat: 'Bộ quét học tài liệu · documents#40290 · file=BCTC.pdf' },
    ];
    return { items: rows, total: 40714, limit: 100, offset: 0 };
  }
  const verCmp = endpoint.match(/^\/documents\/(\d+)\/versions\/compare/);
  if (verCmp) {
    return { document_id: Number(verCmp[1]), tu: 1, den: 2,
      doan: [{ op: 'replace', cu: 'Số: 91/2015/QH13', moi: 'Số: 91/2015/QH13 (đã soát OCR)', phan: [{ op: 'equal', text: 'Số: 91/2015/QH13' }, { op: 'insert', text: ' (đã soát OCR)' }] }],
      thong_ke: { them: 3, xoa: 0, doan_them: 0, doan_xoa: 0, doan_sua: 1, giong_nhau: 0.9 }, tom_tat: 'Thêm 3 từ, xoá 0 từ; 1 đoạn sửa, 0 đoạn thêm, 0 đoạn xoá; giống nhau 90%' };
  }
  const verList = endpoint.match(/^\/documents\/(\d+)\/versions$/);
  if (verList) {
    return { document_id: Number(verList[1]), reasons: { luat_thay_doi: 'Luật thay đổi', rui_ro: 'Rủi ro', yeu_cau_khach: 'Yêu cầu khách hàng', sua_loi_trich_xuat: 'Sửa lỗi trích xuất / OCR', khac: 'Khác' },
      items: [
        { version_no: 2, edit_reason: 'sua_loi_trich_xuat', edit_reason_label: 'Sửa lỗi trích xuất / OCR', edit_note: 'Chữa số hiệu OCR đọc sai', created_at: '2026-09-15 10:30', edited_by_name: 'Giám đốc (Ban QT)', characters: 12040 },
        { version_no: 1, edit_reason: 'ban_goc', edit_reason_label: 'Bản gốc', edit_note: 'Bản trích xuất ban đầu', created_at: '2026-09-15 10:30', edited_by_name: 'Hệ thống', characters: 12010 },
      ] };
  }
  if (endpoint === '/legal/ra-soat/loai') {
    return { items: [
      { ma: 'hop_dong_lao_dong', ten: 'Hợp đồng lao động', so_dieu_khoan: 10, so_nguong: 5 },
      { ma: 'hop_dong_dich_vu', ten: 'Hợp đồng dịch vụ', so_dieu_khoan: 10, so_nguong: 2 },
      { ma: 'hop_dong_thue', ten: 'Hợp đồng thuê', so_dieu_khoan: 8, so_nguong: 1 },
    ] };
  }
  if (endpoint === '/legal/ra-soat' && method === 'POST') {
    return {
      loai: 'hop_dong_dich_vu', ten_loai: 'Hợp đồng dịch vụ', do_tin_cay: 0.8, so_dieu_khoan: 9, tieu_de: 'HĐ dịch vụ (demo)', so_ky_tu: 8210, thoi_gian_ms: 120,
      muc: [
        { ma: 'tranh_chap', ten: 'Giải quyết tranh chấp', trang_thai: 'thieu', giai_thich: 'Không thấy điều khoản chọn toà án / trọng tài.', de_xuat: 'Bổ sung điều khoản giải quyết tranh chấp (toà án có thẩm quyền hoặc trọng tài).', can_cu: 'Điều 513–520 Bộ luật Dân sự 2015', can_cu_kho: [{ document_id: 12, title: 'Bộ luật Dân sự 2015', so_hieu: '91/2015/QH13', trich: 'Điều 513. Hợp đồng dịch vụ…' }] },
        { ma: 'phat_vi_pham', ten: 'Phạt vi phạm', trang_thai: 'canh_bao', dieu_khoan: 'Điều 8. Phạt vi phạm', trich: 'phạt 12% giá trị hợp đồng', giai_thich: 'Mức phạt 12% vượt trần 8% với hợp đồng thương mại.', de_xuat: 'Hạ mức phạt về tối đa 8% giá trị phần nghĩa vụ bị vi phạm.', can_cu: 'Điều 301 Luật Thương mại 2005' },
        { ma: 'gia_thanh_toan', ten: 'Giá và thanh toán', trang_thai: 'dat', dieu_khoan: 'Điều 3. Phí dịch vụ', trich: 'Phí dịch vụ 120.000.000 đồng, thanh toán 2 đợt', giai_thich: 'Có điều khoản.', de_xuat: '', can_cu: 'Điều 519 Bộ luật Dân sự 2015' },
      ],
      tong_ket: { dat: 1, canh_bao: 1, thieu: 1, muc_rui_ro: 'cao' },
    };
  }

  throw new Error(`Đường dẫn chưa được hỗ trợ trong chế độ giả lập: ${endpoint}`);
}
