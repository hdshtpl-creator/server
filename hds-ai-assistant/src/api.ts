/**
 * api.ts — Cầu nối có kiểu cho `api.js`.
 * Logic thật nằm ở api.js; file này chỉ khai báo chữ ký để TypeScript kiểm tra.
 */
import * as ApiJs from './api.js';
import type {
  Stats,
  PendingReviewDoc,
  ReviewBoLoc,
  ReviewChunk,
  PendingLearnMessage,
  MethodTemplate,
  User,
  LearnedDocument,
  BrowseDocument,
  Client,
  Client360Data,
  MasterKhachData,
  MasterHanItem,
  Department,
  AppSettings,
  FeedbackItem,
  UploadResult,
  KhoTang,
  KhoKetQuaTim,
  KhoDanhSachKhach,
  KhoTepTrongThuMucKhach,
  KhoHocKetQua,
  KhoTaiLenKetQua,
  KhoGoKetQua,
  KhoDanhSachPhienBan,
  KhoKhoiPhucKetQua,
  DriveSyncStatus,
  MatterAlerts,
  ModelInfo,
  BenchmarkResult,
  ChatSearchHit,
  ServerMessage,
  ChatStreamEvent,
  ConversationSummary,
  Note,
  DraftDocument,
  DraftCreateInput,
  DraftTemplate,
  DocumentDetail,
} from './types';

export const setAccessToken = ApiJs.setAccessToken as (token: string) => void;
export const setApiBaseUrl = ApiJs.setApiBaseUrl as (url: string) => void;
export const getDefaultApiBaseUrl = ApiJs.getDefaultApiBaseUrl as () => string;
export const apiTuyetDoi = ApiJs.apiTuyetDoi as () => string;
export const mayChuGoc = ApiJs.mayChuGoc as () => string;
export const setUseMockMode = ApiJs.setUseMockMode as (enabled: boolean) => void;

/** Báo lỗi kết nối; api.js không tự chuyển sang dữ liệu giả lập. */
export const onMatKetNoi = ApiJs.onMatKetNoi as (
  listener: ((baseUrl: string) => void) | null
) => void;

/** Báo khi lời gọi có token bị 401 (hết phiên) — AppContext đăng xuất. */
export const onUnauthorized = ApiJs.onUnauthorized as (
  listener: (() => void) | null
) => void;

/** Báo khi máy chủ trả 403 "đang dùng mật khẩu tạm" (F-04) — AppContext nạp
 *  lại /auth/me để hộp bắt đổi mật khẩu hiện ra. */
export const onMustChangePassword = ApiJs.onMustChangePassword as (
  listener: (() => void) | null
) => void;

export const login = ApiJs.login as (params: {
  email: string;
  password?: string;
}) => Promise<{ access_token: string; token_type: string; user: User }>;

export const getMe = ApiJs.getMe as () => Promise<User>;

export const changePassword = ApiJs.changePassword as (params: {
  old_password: string;
  new_password: string;
}) => Promise<{ ok?: boolean; message?: string }>;

export const chatStream = ApiJs.chatStream as (
  params: {
    question: string;
    conversation_id?: number | null;
    use_temp?: boolean;
    use_method?: boolean;
    model?: string;
    source_document_ids?: number[];
    /** Tab "Kiểm tra pháp lý": 'legal_review', 'template_check' và ba công cụ
     *  'du_bao_tranh_tung' / 'chuan_bi_phien_toa' / 'dich_ban_dia_hoa'. */
    mode?: import('./types').ChatStreamMode | null;
    /** Điền chủ thể vào file mẫu này (kệ HỢP ĐỒNG MẪU / THƯ MẪU). */
    template_doc_id?: number | null;
    /** "Tạo bộ file": AI tự lên danh sách văn bản cần soạn từ hồ sơ đính kèm. */
    make_files?: boolean;
    /** Bộ mẫu hồ sơ đang chọn dưới khung chat — máy chủ chỉ điền khi lượt là
     *  lệnh tạo file (make_files hoặc câu "tạo bộ hồ sơ…"); bo_mau_file_ids
     *  thu hẹp về vài file trong bộ. */
    bo_mau_id?: number | null;
    bo_mau_file_ids?: number[];
    /** Skill chọn tay: AI làm theo đúng quy trình này (chỉ nhân viên). */
    skill_id?: number | null;
    /** Nút "Dừng" của giao diện. Huỷ signal là đóng kết nối, và chính việc
     *  đóng kết nối báo cho máy chủ ngừng sinh chữ (xem rag.answer_stream). */
    signal?: AbortSignal;
  },
  onEvent: (evt: ChatStreamEvent) => void
) => Promise<ChatStreamEvent | null>;

/** Mã lỗi ném ra khi lượt bị NGƯỜI DÙNG bấm "Dừng" — không phải sự cố. */
export const DUNG_BOI_NGUOI_DUNG: string = ApiJs.DUNG_BOI_NGUOI_DUNG;

export const createConversation = ApiJs.createConversation as (
  kind?: 'chat' | 'legal'
) => Promise<{ conversation_id: number; kind?: string }>;

/** Đuôi file máy chủ đọc được cho ô đính kèm — nguồn sự thật là máy chủ. */
export const getUploadFormats = ApiJs.getUploadFormats as () => Promise<{
  extensions: string[];
  max_mb: number;
}>;

export const uploadExtract = ApiJs.uploadExtract as (params: {
  conversation_id: number;
  file: File;
}) => Promise<{
  ok?: boolean;
  mode?: string;
  filename?: string;
  chunks?: number;
  /** Id bản ghi file tạm — để gỡ thật qua DELETE /temp-files/{id}. */
  temp_file_id?: number;
  warnings?: string[];
  status?: 'ok' | 'warning' | string;
  text_chars?: number;
  note?: string;
}>;

export const getConversationTempFiles = ApiJs.getConversationTempFiles as (
  convId: number
) => Promise<{ items: Array<{ id: number; filename: string; chunks: number }> }>;

export const deleteTempFile = ApiJs.deleteTempFile as (
  tempFileId: number
) => Promise<{ ok?: boolean; note?: string }>;

export const listTemplateFiles = ApiJs.listTemplateFiles as () => Promise<{
  items: import('./types').TemplateFile[];
}>;

export const previewDocument = ApiJs.previewDocument as (
  docId: number
) => Promise<void>;

/** Bản gốc dưới dạng blob URL để nhúng trong khung đối chiếu hai cột.
 *  Người gọi phải URL.revokeObjectURL khi đóng khung. */
export const previewDocumentBlob = ApiJs.previewDocumentBlob as (
  docId: number
) => Promise<{ url: string; mime: string }>;

export const downloadTemplateFill = ApiJs.downloadTemplateFill as (
  token: string,
  filename?: string
) => Promise<void>;

// ---- BỘ MẪU HỒ SƠ (15/09/2026) ----
export const listBoMau = ApiJs.listBoMau as () => Promise<import('./types').BoMauListResponse>;

export const createBoMau = ApiJs.createBoMau as (data: {
  ten: string;
  mo_ta?: string;
  department_id?: number | null;
}) => Promise<{ ok: boolean; id: number }>;

export const updateBoMau = ApiJs.updateBoMau as (
  boId: number,
  data: {
    ten?: string;
    mo_ta?: string;
    department_id?: number | null;
    /** true = áp department_id (kể cả null = cả công ty). */
    doi_pham_vi?: boolean;
    active?: boolean;
  }
) => Promise<{ ok: boolean; changed: boolean }>;

export const deleteBoMau = ApiJs.deleteBoMau as (boId: number) => Promise<{ ok: boolean }>;

export const uploadBoMauFiles = ApiJs.uploadBoMauFiles as (params: {
  boId: number;
  files: FileList | File[];
  onProgress?: (pct: number) => void;
}) => Promise<import('./types').BoMauUploadResult>;

export const deleteBoMauFile = ApiJs.deleteBoMauFile as (
  boId: number,
  fileId: number
) => Promise<{ ok: boolean }>;

export const downloadBoMauFile = ApiJs.downloadBoMauFile as (
  boId: number,
  fileId: number,
  filename?: string
) => Promise<void>;

// ---- Điền cả bộ từ tờ khai (18/09/2026) ----
export const getBoMauChoTrong = ApiJs.getBoMauChoTrong as (
  boId: number
) => Promise<import('./types').BoMauChoTrongResponse>;

export const downloadBoMauToKhai = ApiJs.downloadBoMauToKhai as (
  boId: number,
  filename?: string
) => Promise<void>;

export const dienBoMau = ApiJs.dienBoMau as (params: {
  boId: number;
  files?: FileList | File[];
  /** Rỗng = điền cả bộ. */
  fileIds?: number[];
  /** Ô gõ tay trên giao diện — thắng mọi nguồn khác. */
  giaTri?: Record<string, string>;
  dungAi?: boolean;
  onProgress?: (pct: number) => void;
}) => Promise<import('./types').BoMauDienResult>;

export const dienTheoBanCu = ApiJs.dienTheoBanCu as (params: {
  /** Bộ hồ sơ khách CŨ (.docx) — giữ nguyên định dạng, chỉ thay chủ thể. */
  cu: File[];
  /** Hồ sơ / form thông tin khách MỚI (mọi định dạng máy đọc được). */
  moi?: File[];
  ghiChu?: string;
  onProgress?: (pct: number) => void;
}) => Promise<import('./types').HoSoCuResult>;

// ---- Lưu bộ hồ sơ đã điền, mở lại trong 7 ngày (18/09/2026) ----
export const luuHoSoDaDien = ApiJs.luuHoSoDaDien as (body: {
  ten: string;
  kieu?: 'bo_mau' | 'ban_cu';
  bo_id?: number | null;
  bo_ten?: string;
  files: Array<{ token: string; ten_file: string; ten_ket_qua?: string; so_trong?: number }>;
  zip_token?: string | null;
  so_o?: number;
  da_dien?: Array<{ khoa: string; literal?: string; gia_tri?: string; nguon?: string }>;
  con_thieu?: Array<{ khoa: string; literal?: string; goi_y?: string }>;
}) => Promise<import('./types').HoSoDaLuu>;

export const listHoSoDaLuu = ApiJs.listHoSoDaLuu as () => Promise<{
  items: import('./types').HoSoDaLuu[];
  giu_ngay: number;
  toi_da: number;
}>;

export const getHoSoDaLuu = ApiJs.getHoSoDaLuu as (
  ma: string
) => Promise<import('./types').HoSoDaLuu>;

export const renameHoSoDaLuu = ApiJs.renameHoSoDaLuu as (
  ma: string,
  ten: string
) => Promise<import('./types').HoSoDaLuu>;

export const deleteHoSoDaLuu = ApiJs.deleteHoSoDaLuu as (
  ma: string
) => Promise<{ ok: boolean }>;

export const xemTemplateFill = ApiJs.xemTemplateFill as (
  token: string
) => Promise<{ ten_file: string; doan: string[]; cat_bot: boolean }>;

export const previewTemplateFill = ApiJs.previewTemplateFill as (
  token: string
) => Promise<void>;

/** Nút model ngoài (ChatGPT) nào dùng được lúc này — giữ đệm 60 giây. */
export const getAiNgoaiCauHinh = ApiJs.getAiNgoaiCauHinh as (
  force?: boolean
) => Promise<import('./types').AiNgoaiCauHinh>;

/** Model ngoài soát một câu trả lời (SSE → done.ket_qua). */
export const aiSoat = ApiJs.aiSoat as (
  messageId: number,
  opts?: { lamLai?: boolean; signal?: AbortSignal },
  onEvent?: (evt: import('./types').AiNgoaiEvent) => void
) => Promise<{ type: 'done'; ket_qua: import('./types').AiSoatKetQua }>;

/** Model ngoài trả lời lại câu hỏi của lượt này (SSE → done.ket_qua). */
export const cauTraLoiKhac = ApiJs.cauTraLoiKhac as (
  messageId: number,
  opts?: { lamLai?: boolean; signal?: AbortSignal },
  onEvent?: (evt: import('./types').AiNgoaiEvent) => void
) => Promise<{ type: 'done'; ket_qua: import('./types').AiKhacKetQua }>;

export const getChatHistory = ApiJs.getChatHistory as (
  conversationId?: number | null,
  limit?: number
) => Promise<{ conversation_id: number | null; messages: ServerMessage[] }>;

export const listConversations = ApiJs.listConversations as (
  limit?: number,
  kind?: 'chat' | 'legal' | 'all'
) => Promise<ConversationSummary[]>;

export const renameConversation = ApiJs.renameConversation as (
  convId: number,
  title: string
) => Promise<{ ok?: boolean; id?: number; title?: string }>;

export const deleteConversation = ApiJs.deleteConversation as (
  convId: number
) => Promise<{ ok?: boolean; id?: number }>;

export const searchChat = ApiJs.searchChat as (
  q: string,
  limit?: number
) => Promise<ChatSearchHit[]>;

export const getNotes = ApiJs.getNotes as (limit?: number) => Promise<Note[]>;

export const addNote = ApiJs.addNote as (params: {
  content: string;
  source_message_id?: number | null;
}) => Promise<Note & { ok?: boolean }>;

export const deleteNote = ApiJs.deleteNote as (
  noteId: number
) => Promise<{ ok?: boolean; id?: number }>;

export const getStats = ApiJs.getStats as () => Promise<Stats>;

export const getPendingReviews = ApiJs.getPendingReviews as (params?: {
  limit?: number;
  offset?: number;
  q?: string;
  ngan?: string;
  doc_type?: string;
  nguon?: string;
  trang_thai?: string;
  khach?: number | null;
  sap_xep?: string;
}) => Promise<PendingReviewDoc[]>;

/** Số liệu thanh bộ lọc hàng chờ duyệt. */
export const getReviewFilters = ApiJs.getReviewFilters as () => Promise<ReviewBoLoc>;

/** Các đoạn RAG đúng như bot đọc — cột phải khung đối chiếu. */
export const getReviewChunks = ApiJs.getReviewChunks as (
  id: number,
  limit?: number
) => Promise<{ document_id: number; tong: number; items: ReviewChunk[] }>;

/** Duyệt nhanh nhiều tài liệu bằng nhãn máy đã đoán. */
export const approveReviewBatch = ApiJs.approveReviewBatch as (
  items: Array<{
    id: number;
    doc_type: string;
    access_level: string;
    client_id?: number | string | null;
  }>
) => Promise<{
  ok?: boolean;
  da_duyet: number;
  ids: number[];
  bo_qua: Array<{ id: number; ly_do: string }>;
}>;

export const approveReview = ApiJs.approveReview as (
  id: number,
  data: {
    doc_type: string;
    access_level: string;
    client_id?: number | string | null;
    /* Danh tính văn bản pháp lý — không gửi = giữ giá trị máy bóc. */
    so_hieu?: string | null;
    loai_van_ban?: string | null;
    trich_yeu?: string | null;
    ngay_ban_hanh?: string | null;
    ngay_hieu_luc?: string | null;
    trang_thai_hieu_luc?: string | null;
  }
) => Promise<{ ok?: boolean; document_id?: number }>;

/** Nội dung trích xuất để người duyệt soát/sửa trước khi duyệt (PDF bắt buộc). */
export const getReviewContent = ApiJs.getReviewContent as (id: number) => Promise<{
  document_id: number;
  title: string;
  doc_type: string;
  extraction_status: string | null;
  extraction_warning: string | null;
  approved: boolean;
  label_verified: boolean;
  client_name: string | null;
  chunk_count: number;
  content: string;
}>;

/** Lưu nội dung đã sửa — backend chia đoạn và tạo vector lại. */
export const saveReviewContent = ApiJs.saveReviewContent as (
  id: number,
  content: string,
  edit_reason?: string,
  edit_note?: string
) => Promise<{
  ok?: boolean;
  document_id?: number;
  chunks?: number;
  /** Danh tính bóc LẠI từ bản vừa sửa — form duyệt phải nạp đè giá trị cũ. */
  van_ban?: {
    so_hieu: string | null;
    loai_van_ban: string | null;
    trich_yeu: string | null;
    ngay_ban_hanh: string | null;
    ngay_hieu_luc: string | null;
    trang_thai_hieu_luc: string | null;
  };
}>;

/** Gợi ý lý do sửa nội dung trích xuất (POST /review/{id}/goi-y-ly-do). */
export const goiYLyDoSua = ApiJs.goiYLyDoSua as (
  id: number,
  content: string
) => Promise<import('./types').GoiYLyDoSua>;

export const getPendingLearns = ApiJs.getPendingLearns as () => Promise<PendingLearnMessage[]>;

export const reviewLearnMessage = ApiJs.reviewLearnMessage as (
  message_id: number,
  data: {
    action: 'approve' | 'edit' | 'reject';
    edited_content?: string;
    edit_reason?: string;
    access_level?: 'internal' | 'public';
  }
) => Promise<{ ok?: boolean; action?: string; document_id?: number }>;

export const getMethods = ApiJs.getMethods as () => Promise<MethodTemplate[]>;

export const createMethod = ApiJs.createMethod as (data: {
  case_type: string;
  steps: string | string[];
}) => Promise<{ ok?: boolean; method_id?: number } & Partial<MethodTemplate>>;

export const updateMethod = ApiJs.updateMethod as (
  id: number,
  data: { case_type?: string; steps?: string; approved?: boolean }
) => Promise<{ ok?: boolean; method_id?: number }>;

/** Đọc tệp skill (.md/.txt/.docx) để điền vào ô soạn — chưa lưu. */
export const readSkillFile = ApiJs.readSkillFile as (
  file: File
) => Promise<{ ten: string; noi_dung: string; qua_dai: boolean; gioi_han: number }>;

export const getUsers = ApiJs.getUsers as () => Promise<User[]>;

export const createUser = ApiJs.createUser as (data: {
  email: string;
  full_name: string;
  role: string;
  can_review: boolean;
  client_id?: number | string | null;
  department_ids?: number[];
  head_of?: number[];
  monthly_quota?: number;
  /** Chức năng mở cho tài khoản; null = theo mặc định của vai. */
  features?: Record<string, boolean> | null;
  /** Để trống = máy chủ tự sinh mật khẩu tạm. */
  password?: string | null;
}) => Promise<User & { ok?: boolean; user_id?: number; mat_khau_tam?: string }>;

export const updateUserReviewPermission = ApiJs.updateUserReviewPermission as (
  uid: number,
  grant: boolean
) => Promise<{ ok?: boolean; user_id?: number; can_review?: boolean }>;

/** Cấp/thu quyền gỡ tài liệu khỏi kho (15/11/2026). Tài khoản khách → 400. */
export const setDeletePermission = ApiJs.setDeletePermission as (
  uid: number,
  grant: boolean
) => Promise<{ ok?: boolean; user_id?: number; can_delete_docs?: boolean }>;

export const updateUserFinancePermission = ApiJs.updateUserFinancePermission as (
  uid: number,
  grant: boolean
) => Promise<{ ok?: boolean; user_id?: number; can_view_finance?: boolean }>;

export const issueApiKey = ApiJs.issueApiKey as (
  uid: number
) => Promise<{ ok?: boolean; user_id?: number; api_key: string; note?: string }>;

export const revokeApiKey = ApiJs.revokeApiKey as (
  uid: number
) => Promise<{ ok?: boolean; user_id?: number }>;

/** PATCH /users/{uid} — sửa tài khoản đã tạo; trường không gửi = giữ nguyên (22/09/2026). */
export const updateUser = ApiJs.updateUser as (
  uid: number,
  data: {
    full_name?: string;
    role?: string;
    client_id?: number | string | null;
    department_ids?: number[];
    head_of?: number[];
    active?: boolean;
  }
) => Promise<{
  ok?: boolean;
  user_id?: number;
  role?: string;
  active?: boolean;
  client_id?: number | null;
  full_name?: string;
}>;

/** POST /users/{uid}/reset-password — mật khẩu tạm trả về đúng một lần. */
export const resetUserPassword = ApiJs.resetUserPassword as (
  uid: number,
  new_password?: string | null
) => Promise<{ ok?: boolean; user_id?: number; mat_khau_tam: string }>;

export const getDocuments = ApiJs.getDocuments as (params?: {
  q?: string;
  doc_type?: string;
  limit?: number;
}) => Promise<LearnedDocument[]>;

export const getBrowseDocuments = ApiJs.getBrowseDocuments as (params?: {
  q?: string;
}) => Promise<BrowseDocument[]>;

export const getDocumentDetail = ApiJs.getDocumentDetail as (
  docId: number
) => Promise<DocumentDetail>;

export const addDocumentRelation = ApiJs.addDocumentRelation as (
  docId: number,
  data: { loai: string; so_hieu_dich?: string | null; ten_dich?: string | null; ghi_chu?: string | null }
) => Promise<{ ok: boolean; id: number }>;

export const deleteDocumentRelation = ApiJs.deleteDocumentRelation as (
  docId: number,
  relId: number
) => Promise<{ ok: boolean }>;

export const updateDocumentVanBan = ApiJs.updateDocumentVanBan as (
  docId: number,
  meta: {
    so_hieu?: string | null;
    loai_van_ban?: string | null;
    trich_yeu?: string | null;
    ngay_ban_hanh?: string | null;
    ngay_hieu_luc?: string | null;
    trang_thai_hieu_luc?: string | null;
  }
) => Promise<{ ok: boolean; document_id: number }>;

export const getClients = ApiJs.getClients as () => Promise<Client[]>;

export const getClient360 = ApiJs.getClient360 as (clientId: number) => Promise<Client360Data>;

export const getClientMaster = ApiJs.getClientMaster as (clientId: number) => Promise<MasterKhachData>;
export const nhapLaiClientMaster = ApiJs.nhapLaiClientMaster as (
  clientId: number
) => Promise<{ bo_qua: boolean; so_dong?: number; canh_bao?: string[] }>;
export const xuatClientMaster = ApiJs.xuatClientMaster as (clientId: number) => Promise<void>;
export const taiMauMaster = ApiJs.taiMauMaster as (viDu?: boolean) => Promise<void>;
export const getMasterHan = ApiJs.getMasterHan as (ngay?: number) => Promise<MasterHanItem[]>;

export const updateClientProfile = ApiJs.updateClientProfile as (
  clientId: number,
  data: { history_note?: string; issues_note?: string; warnings?: string; suggestions?: string }
) => Promise<{ ok?: boolean; client_id?: number }>;

export const getDepartments = ApiJs.getDepartments as () => Promise<Department[]>;

export const updateClientDepartment = ApiJs.updateClientDepartment as (
  clientId: number,
  departmentId: number | null
) => Promise<import('./types').ClientDepartmentResult>;

export const getMatterAlerts = ApiJs.getMatterAlerts as (
  limit?: number
) => Promise<MatterAlerts>;

// ---------- Cài đặt AI ----------
export const getSettings = ApiJs.getSettings as () => Promise<AppSettings>;

export const updateSetting = ApiJs.updateSetting as (
  key: string,
  value: string
) => Promise<{ ok?: boolean; key?: string }>;

export const resetSetting = ApiJs.resetSetting as (
  key: string
) => Promise<{ ok?: boolean; key?: string; value?: string }>;

export const getDriveSyncStatus = ApiJs.getDriveSyncStatus as () => Promise<DriveSyncStatus>;

export const getModels = ApiJs.getModels as () => Promise<ModelInfo>;

export const benchmarkModel = ApiJs.benchmarkModel as (
  model?: string
) => Promise<BenchmarkResult>;

// ---------- Báo cáo chất lượng ----------
export const sendFeedback = ApiJs.sendFeedback as (params: {
  message_id: number;
  rating: 'good' | 'bad';
  note?: string;
}) => Promise<{ ok?: boolean; feedback_id?: number }>;

export const retractFeedback = ApiJs.retractFeedback as (
  feedbackId: number
) => Promise<{ ok?: boolean; id?: number }>;

export const getFeedbackPending = ApiJs.getFeedbackPending as () => Promise<FeedbackItem[]>;

export const reviewFeedback = ApiJs.reviewFeedback as (
  fid: number,
  data: {
    action: 'apply' | 'reject';
    corrected_answer?: string;
    admin_note?: string;
    access_level?: string;
  }
) => Promise<{ ok?: boolean; feedback_id?: number; action?: string; document_id?: number }>;

// ---------- Soạn tài liệu ----------
export const listDrafts = ApiJs.listDrafts as () => Promise<DraftDocument[]>;

export const listDraftTemplates = ApiJs.listDraftTemplates as () => Promise<DraftTemplate[]>;

export const getDraft = ApiJs.getDraft as (draftId: number) => Promise<DraftDocument>;

export const deleteDraft = ApiJs.deleteDraft as (
  draftId: number
) => Promise<{ ok: boolean; id: number }>;

export const createDraft = ApiJs.createDraft as (
  data: DraftCreateInput
) => Promise<DraftDocument & { ok?: boolean; draft_id?: number }>;

export const generateDraft = ApiJs.generateDraft as (
  draftId: number,
  data?: { instructions?: string }
) => Promise<DraftDocument & { ok?: boolean }>;

export const reviseDraft = ApiJs.reviseDraft as (
  draftId: number,
  data: {
    instructions?: string;
    content_markdown?: string;
    source_document_ids?: number[];
    input_data?: Record<string, unknown>;
    model?: string;
    change_note?: string;
  }
) => Promise<DraftDocument & { ok?: boolean }>;

export const approveDraft = ApiJs.approveDraft as (
  draftId: number,
  data?: { note?: string; allow_placeholders?: boolean; confirm_needs_review?: boolean }
) => Promise<DraftDocument & { ok?: boolean }>;

export const exportDraft = ApiJs.exportDraft as (
  draftId: number,
  filename?: string,
  format?: 'docx' | 'pdf' | 'md'
) => Promise<void>;

/** Bóc thông tin cá nhân từ MỘT hồ sơ (CCCD/sơ yếu/CV — PDF, ảnh, DOCX) để
 *  điền sẵn input_data của bản nháp. File dùng xong bỏ, không vào kho. */
export const autofillDraft = ApiJs.autofillDraft as (file: File) => Promise<{
  ok: boolean;
  fields: Record<string, string>;
  field_labels: Record<string, string>;
  warnings: string[];
  method: string;
  text_chars: number;
}>;

// ---------- Tệp ----------
export const uploadDocument = ApiJs.uploadDocument as (params: {
  file: File;
  doc_type?: string;
  access_level?: string;
  client_id?: number | null;
  matter_id?: number | null;
  department_id?: number | null;
  auto_approve?: boolean;
  onProgress?: (percent: number) => void;
}) => Promise<UploadResult>;

export const downloadDocument = ApiJs.downloadDocument as (
  docId: number,
  filename?: string
) => Promise<void>;

/* ---------- Cây thư mục kho (Tổng quan) ---------- */
export const getKhoTang = ApiJs.getKhoTang as (params?: {
  path?: string;
  q?: string;
  offset?: number;
  limit?: number;
}) => Promise<KhoTang>;

export const timTrongKho = ApiJs.timTrongKho as (q: string) => Promise<KhoKetQuaTim[]>;

/* Thư mục hồ sơ khách nhìn từ phía đĩa (18/09/2026) */
export const getThuMucKhach = ApiJs.getThuMucKhach as (params?: {
  q?: string;
  loc?: string;
  offset?: number;
  limit?: number;
}) => Promise<KhoDanhSachKhach>;

export const getTepThuMucKhach = ApiJs.getTepThuMucKhach as (
  path: string
) => Promise<KhoTepTrongThuMucKhach>;

export const goTaiLieuKho = ApiJs.goTaiLieuKho as (
  documentId: number
) => Promise<KhoGoKetQua>;

/* Phiên bản tệp trong kho (15/11/2026): tải đè tệp trùng tên lưu bản cũ lại. */
export const getPhienBanKho = ApiJs.getPhienBanKho as (
  path: string
) => Promise<KhoDanhSachPhienBan>;

export const taiPhienBanKho = ApiJs.taiPhienBanKho as (
  path: string,
  so: number,
  tenFile?: string
) => Promise<void>;

export const khoiPhucPhienBanKho = ApiJs.khoiPhucPhienBanKho as (
  path: string,
  so: number
) => Promise<KhoKhoiPhucKetQua>;

export const hocFileKho = ApiJs.hocFileKho as (params: {
  path: string;
  auto_approve?: boolean;
}) => Promise<KhoHocKetQua>;

export const quetKho = ApiJs.quetKho as () => Promise<{ ok: boolean; pid: number; started_at: string }>;

export const getTienDoHoc = ApiJs.getTienDoHoc as () =>
  Promise<import('./types').TienDoHoc>;

export const getSuDungNguoiDung = ApiJs.getSuDungNguoiDung as () =>
  Promise<import('./types').SuDungNguoiDung>;

export const taoThuMucKho = ApiJs.taoThuMucKho as (params: {
  path?: string;
  ten: string;
}) => Promise<{ ok: boolean; path: string; ten: string }>;

export const taiLenKho = ApiJs.taiLenKho as (params: {
  path: string;
  files: File[] | FileList;
  auto_approve?: boolean;
  onProgress?: (percent: number) => void;
}) => Promise<KhoTaiLenKetQua>;

// ==================== HOÀN THIỆN GIAI ĐOẠN 1 (15/09/2026) ====================
export const compareDraftVersions = ApiJs.compareDraftVersions as (
  draftId: number, tu?: number | null, den?: number | null
) => Promise<import('./types').SoSanhKetQua & { draft_id: number }>;
export const exportDraftCompare = ApiJs.exportDraftCompare as (
  draftId: number, tu: number, den: number, filename?: string
) => Promise<void>;
export const getDraftChecks = ApiJs.getDraftChecks as (draftId: number) => Promise<import('./types').DraftCheck[]>;
export const runDraftCheck = ApiJs.runDraftCheck as (
  draftId: number, dongBo?: boolean
) => Promise<import('./types').DraftCheck[]>;

export const getLeads = ApiJs.getLeads as (status?: string, limit?: number) => Promise<import('./types').LeadsResponse>;
export const updateLead = ApiJs.updateLead as (
  leadId: number, data: { status?: string | null; note?: string | null }
) => Promise<{ ok: boolean }>;

export const getAuditLog = ApiJs.getAuditLog as (params?: {
  limit?: number; offset?: number; action?: string; user_id?: number | null; q?: string;
}) => Promise<import('./types').AuditResponse>;
export const getAuditActions = ApiJs.getAuditActions as () => Promise<Array<{ action: string; count: number; label: string }>>;

export const getDocumentVersions = ApiJs.getDocumentVersions as (docId: number) => Promise<{
  document_id: number; reasons: Record<string, string>; items: import('./types').DocumentVersion[];
}>;
export const compareDocumentVersions = ApiJs.compareDocumentVersions as (
  docId: number, tu: number, den: number
) => Promise<import('./types').SoSanhKetQua & { document_id: number }>;
export const exportDocumentCompare = ApiJs.exportDocumentCompare as (
  docId: number, tu: number, den: number, filename?: string
) => Promise<void>;

export const getRaSoatLoai = ApiJs.getRaSoatLoai as () => Promise<import('./types').RaSoatLoai[]>;
export const raSoatHopDong = ApiJs.raSoatHopDong as (params: {
  text?: string | null; temp_file_id?: number | null; draft_id?: number | null;
  document_id?: number | null; loai?: string | null; tieu_de?: string | null; tra_luat?: boolean;
}) => Promise<import('./types').RaSoatKetQua>;
export const exportRaSoat = ApiJs.exportRaSoat as (
  ket_qua: import('./types').RaSoatKetQua, tieu_de?: string, filename?: string
) => Promise<void>;

// ============ Lịch chạy tự động (01/10/2026) ============
export const getLichChay = ApiJs.getLichChay as () => Promise<import('./types').LichChay[]>;
export const datLichChay = ApiJs.datLichChay as (ma: string, bat: boolean) => Promise<import('./types').LichChay>;
export const caiLichChay = ApiJs.caiLichChay as (ma: string) => Promise<import('./types').LichChay>;

// ============ Văn bản pháp luật mới (09/12/2026) ============
export const getBanTinVanBan = ApiJs.getBanTinVanBan as (soNgay?: number) => Promise<import('./types').BanTinVanBan>;
export const layVanBanNgay = ApiJs.layVanBanNgay as () => Promise<{ ok: boolean }>;
export const napExcelVbpl = ApiJs.napExcelVbpl as (file: File, apDung?: boolean) => Promise<import('./types').KetQuaVbpl>;

// ============ Khoá API tích hợp cho hệ thống ngoài (28/09/2026) ============
export const getKhoaTichHopQuyen = ApiJs.getKhoaTichHopQuyen as () => Promise<import('./types').QuyenTichHopResponse>;
export const getKhoaTichHop = ApiJs.getKhoaTichHop as () => Promise<import('./types').KhoaTichHop[]>;
export const taoKhoaTichHop = ApiJs.taoKhoaTichHop as (data: {
  ten: string; nguon: string; quyen: string[]; user_id?: number | null; ghi_chu?: string | null;
}) => Promise<import('./types').KhoaTichHopMoi>;
export const suaKhoaTichHop = ApiJs.suaKhoaTichHop as (
  id: number,
  data: { quyen?: string[]; ten?: string; ip_cho_phep?: string[] }
) => Promise<{ ok: boolean; id: number; ten: string; quyen: string[]; user_id: number | null }>;
export const thuHoiKhoaTichHop = ApiJs.thuHoiKhoaTichHop as (
  id: number
) => Promise<{ ok: boolean; id: number; ten: string }>;
export const getWebhookTichHop = ApiJs.getWebhookTichHop as (
  nguon: string
) => Promise<import('./types').WebhookTichHop>;
export const luuWebhookTichHop = ApiJs.luuWebhookTichHop as (
  nguon: string,
  data: { url: string; active?: boolean; doi_khoa?: boolean }
) => Promise<import('./types').WebhookTichHop>;

// ============ Bật/tắt chức năng cho tài khoản (20/09/2026) ============
export const getTinhNang = ApiJs.getTinhNang as () => Promise<import('./types').TinhNangResponse>;
export const updateUserFeatures = ApiJs.updateUserFeatures as (
  uid: number,
  data: { features?: Record<string, boolean> | null; monthly_quota?: number | null }
) => Promise<{ ok: boolean; features: Record<string, boolean>; features_tick: Record<string, boolean> | null }>;
