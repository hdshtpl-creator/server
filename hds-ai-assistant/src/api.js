// src/api.js
// Module API tập trung cho frontend HDS AI.
// Tự động đính kèm Authorization: Bearer <token> cho mọi request.
//
// Backend tham chiếu: hds-ai/app/api.py (FastAPI).
// LƯU Ý QUAN TRỌNG VỀ KIỂU DỮ LIỆU — backend dùng Pydantic nên sai kiểu là 422:
//   - conversation_id : int | None   (KHÔNG phải chuỗi 'conv-...')
//   - client_id       : int | None   (KHÔNG phải mã chữ 'CLI-8821')
//   - doc_id / uid    : int
//   - methods.steps   : str          (cột TEXT, không phải mảng)

// Địa chỉ backend mặc định.
//   - Khi dev: không đặt gì -> 'http://localhost:8000'.
//   - Khi build production (deploy một máy chủ): đặt VITE_API_BASE_URL=/api
//     trong .env.production; nginx sẽ reverse-proxy /api sang FastAPI cùng origin,
//     nhờ vậy KHÔNG cần CORS và KHÔNG dính mixed-content.
// Vite thay import.meta.env.VITE_API_BASE_URL bằng hằng số lúc build.
const DEFAULT_API_BASE_URL = String(
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '');

let accessToken = localStorage.getItem('hds_access_token') || '';
let apiBaseUrl = DEFAULT_API_BASE_URL;
let useMockBackend = false;

/** Luồng trả lời im lặng quá bấy nhiêu mili giây thì coi như kết nối đã chết.
 *  Máy chủ phát nhịp tim mỗi 15 giây (HEARTBEAT_SEC trong api.py) nên đây là
 *  5 nhịp liên tiếp mất tăm — đủ rộng để không cắt nhầm lượt trả lời chậm
 *  trên máy CPU, đủ chặt để người dùng không ngồi trước khung chat khoá cứng. */
const SSE_SILENCE_MS = 75_000;

/** Mã lỗi của lượt bị NGƯỜI DÙNG bấm "Dừng" — khác hẳn lỗi mạng: không phải
 *  sự cố, không báo đỏ, chỉ chốt lại phần chữ đã viết được. */
export const DUNG_BOI_NGUOI_DUNG = 'hds/dung-boi-nguoi-dung';

/** Địa chỉ backend mặc định lúc build (dùng làm giá trị khởi tạo cho context). */
export function getDefaultApiBaseUrl() {
  return DEFAULT_API_BASE_URL;
}

export function setAccessToken(token) {
  accessToken = token || '';
  if (token) {
    localStorage.setItem('hds_access_token', token);
  } else {
    localStorage.removeItem('hds_access_token');
  }
}

export function setApiBaseUrl(url) {
  apiBaseUrl = String(url || '').replace(/\/$/, '');
}

/** Địa chỉ API đầy đủ (có https://) để hiện cho bên tích hợp. Giao diện có thể
 *  đặt trên VPS riêng, khác máy chủ API (19/11/2026), nên không ghép từ
 *  location.origin khi địa chỉ build đã là địa chỉ tuyệt đối. */
export function apiTuyetDoi() {
  return /^https?:\/\//i.test(apiBaseUrl) ? apiBaseUrl : `${window.location.origin}${apiBaseUrl}`;
}

/** Gốc máy chủ AI — nơi phục vụ /embed/ và /api/. Bản giao diện trên VPS gọi
 *  API ở tên miền khác (https://<máy chủ>/api): khung chat nhúng phải lấy từ
 *  máy chủ đó vì chat.html gọi /api cùng origin với chính nó. */
export function mayChuGoc() {
  const m = apiBaseUrl.match(/^(https?:\/\/[^/]+)\/api$/i);
  return m ? m[1] : window.location.origin;
}

// Backend giả lập nằm ở api.mock.js, chỉ nạp khi được phép (G5, 11/11/2026).
// Chốt phải viết THẲNG import.meta.env... quanh import() để Vite thay bằng hằng
// false lúc build production và cắt cả nhánh lẫn tệp mock khỏi gói JS — đưa
// vào biến trung gian là Rollup không chắc gỡ được.
let mockState = null;
let handleMockRequest = null;
let mockChatStream = null;
let mockAiSoat = null;
let mockCauTraLoiKhac = null;
let mockDangNap = null;

function napMock() {
  if (import.meta.env.DEV || import.meta.env.VITE_ENABLE_MOCK_MODE === 'true') {
    return import('./api.mock.js').then((m) => {
      mockState = m.mockState;
      handleMockRequest = m.handleMockRequest;
      mockChatStream = m.mockChatStream;
      mockAiSoat = m.mockAiSoat;
      mockCauTraLoiKhac = m.mockCauTraLoiKhac;
    });
  }
  return Promise.reject(new Error('Bản build này không có chế độ giả lập.'));
}

/** Bật chế độ giả lập SAU KHI tệp mock đã nạp xong — bật trước thì các nhánh
 *  `if (useMockBackend)` chạm mockState còn null. Trong lúc nạp, request() chờ
 *  (xem choMock) để lượt /auth/me lúc khởi động không chạy sang máy chủ thật
 *  với token giả lập. Nạp lỗi thì ở nguyên dữ liệu thật (fail-closed). */
export function setUseMockMode(enabled) {
  if (!enabled) {
    useMockBackend = false;
    return;
  }
  if (handleMockRequest) {
    useMockBackend = true;
    return;
  }
  if (mockDangNap) return;
  mockDangNap = napMock()
    .then(() => {
      useMockBackend = true;
    })
    .catch((err) => {
      console.error('[HDS AI] Không nạp được chế độ giả lập.', err);
    })
    .finally(() => {
      mockDangNap = null;
    });
}

async function choMock() {
  if (mockDangNap) await mockDangNap;
}

/**
 * Báo mất kết nối máy chủ cho AppContext hiện toast. Tên cũ onMockFallback từ
 * thời lỗi mạng tự chuyển sang dữ liệu mẫu; nay lỗi mạng KHÔNG BAO GIỜ đổi dữ
 * liệu thật sang dữ liệu mẫu, chỉ báo — đổi tên 11/11/2026 cho khỏi hiểu nhầm.
 */
let matKetNoiListener = null;
export function onMatKetNoi(listener) {
  matKetNoiListener = typeof listener === 'function' ? listener : null;
}

/**
 * Token hết hạn giữa phiên (A12, 11/11/2026): trước đây mọi thao tác chỉ báo
 * lỗi 401 tới khi người dùng tự F5. Gặp 401 ở lời gọi CÓ token thì báo
 * AppContext đăng xuất về màn đăng nhập. Trừ /auth/login (sai mật khẩu cũng là
 * 401) và /auth/change-password (sai mật khẩu cũ) — hai cửa đó 401 là lỗi nhập,
 * không phải hết phiên. Token gửi đi khác token hiện tại (người khác vừa đăng
 * nhập) thì cũng im: 401 của phiên cũ không được đá phiên mới ra.
 */
const CUA_401_KHONG_DANG_XUAT = ['/auth/login', '/auth/change-password'];
let unauthorizedListener = null;
export function onUnauthorized(listener) {
  unauthorizedListener = typeof listener === 'function' ? listener : null;
}
function baoHetPhien(status, endpoint = '', tokenDaGui = accessToken) {
  if (status !== 401 || !unauthorizedListener || !tokenDaGui) return;
  if (tokenDaGui !== accessToken) return;
  if (CUA_401_KHONG_DANG_XUAT.some((p) => String(endpoint).startsWith(p))) return;
  try {
    unauthorizedListener();
  } catch {
    /* listener lỗi không được làm hỏng lời gọi gốc */
  }
}

/** Lỗi của các lời gọi fetch/XHR tự dựng (tải tệp, stream): mọi cửa này đều
 *  cần token, nên 401 ở đây luôn là hết phiên. */
function loiPhanHoi(rawText, status) {
  baoHetPhien(status);
  return parseErrorBody(rawText, status);
}

/**
 * Tài khoản đang dùng mật khẩu tạm do quản trị cấp (F-04): máy chủ trả 403 cho
 * MỌI cửa trừ GET /auth/me và POST /auth/change-password. Gặp đúng lỗi đó thì
 * báo AppContext nạp lại /auth/me — cờ must_change_password bật lên, App.tsx
 * chỉ còn dựng hộp đổi mật khẩu (ca: quản trị đặt lại mật khẩu khi người dùng
 * đang mở trang). Giãn cách 5 giây để một loạt 403 cùng lúc chỉ gây một lần hỏi.
 */
const DAU_HIEU_MAT_KHAU_TAM = 'mật khẩu tạm do quản trị cấp';
let mustChangeListener = null;
let mustChangeLastAt = 0;
export function onMustChangePassword(listener) {
  mustChangeListener = typeof listener === 'function' ? listener : null;
}
function baoPhaiDoiMatKhau(detail) {
  if (!mustChangeListener || !String(detail || '').includes(DAU_HIEU_MAT_KHAU_TAM)) return;
  const now = Date.now();
  if (now - mustChangeLastAt < 5000) return;
  mustChangeLastAt = now;
  try {
    mustChangeListener();
  } catch {
    /* listener lỗi không được làm hỏng lời gọi gốc */
  }
}

// ==================== TIỆN ÍCH ====================

/** Ép về số nguyên hợp lệ, ngược lại trả null. Dùng cho mọi id gửi lên backend. */
export function toIntOrNull(value) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) && Number.isInteger(n) ? n : null;
}

/**
 * Bóc thông điệp lỗi của FastAPI.
 * FastAPI trả {"detail": "..."} hoặc {"detail":[{loc,msg,...}]} cho lỗi 422.
 * Nếu không bóc được thì mới hiện nguyên văn — tránh đập raw JSON vào mặt người dùng.
 */
// Lỗi do tầng trước ứng dụng trả (nginx, Cloudflare) — thân là trang HTML
// ngắn chứ không phải JSON. Trước 29/09/2026 trang dưới 300 ký tự được hiện
// NGUYÊN VĂN, người dùng thấy cả một khối mã "<html><head><title>413…".
const LOI_HA_TANG = {
  413: 'Lượt tải quá lớn so với giới hạn của máy chủ — chia nhỏ tệp hoặc tải ít tệp hơn mỗi lần.',
  502: 'Máy chủ đang khởi động lại hoặc tạm ngừng — thử lại sau ít phút.',
  503: 'Máy chủ đang bận hoặc bảo trì — thử lại sau ít phút.',
  504: 'Máy chủ xử lý quá lâu nên kết nối bị cắt. Việc có thể vẫn đang chạy — tải lại trang để xem kết quả trước khi gửi lại.',
  524: 'Máy chủ xử lý quá lâu nên kết nối bị cắt. Việc có thể vẫn đang chạy — tải lại trang để xem kết quả trước khi gửi lại.',
};

function loiHaTang(status) {
  if (LOI_HA_TANG[status]) return LOI_HA_TANG[status];
  if (status >= 520 && status <= 530) {
    return `Không kết nối được tới máy chủ qua Cloudflare (mã ${status}) — thử lại sau ít phút.`;
  }
  return null;
}

function laTrangHtml(text) {
  return /<\s*(!doctype|html|head|body|title|center|h1)\b/i.test(text);
}

function parseErrorBody(rawText, status) {
  if (!rawText) return loiHaTang(status) || `Lỗi máy chủ (${status})`;
  try {
    const data = JSON.parse(rawText);
    const detail = data.detail ?? data.message ?? data.error;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) => {
          const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : '';
          return field ? `${field}: ${d.msg}` : d.msg;
        })
        .filter(Boolean);
      if (msgs.length) return `Dữ liệu gửi lên không hợp lệ — ${msgs.join('; ')}`;
    }
    if (detail) return String(detail);
  } catch {
    // không phải JSON — xét tiếp bên dưới
  }
  const haTang = loiHaTang(status);
  if (haTang) return haTang;
  if (laTrangHtml(rawText) || rawText.length > 300 || status >= 500) {
    return `Lỗi máy chủ (${status})`;
  }
  return rawText;
}

/**
 * Chuẩn hoá đối tượng người dùng.
 * GET /auth/me trả về {id, role, name, can_review, is_banqt, dept_ids}
 * còn GET /users trả {id, email, full_name, role, can_review, active}.
 * Frontend dùng chung một hình dạng nên phải ánh xạ lại, nếu không header
 * sẽ hiện trống sau khi đăng nhập.
 */
export function normalizeUser(u) {
  if (!u || typeof u !== 'object') return u;
  return {
    ...u,
    full_name: u.full_name ?? u.name ?? '',
    department_ids: u.department_ids ?? u.dept_ids ?? [],
  };
}

// Lớp bọc fetch
async function request(endpoint, options = {}) {
  await choMock();
  const tokenDaGui = accessToken;
  const headers = {
    'Content-Type': 'application/json',
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    ...(options.headers || {}),
  };

  const url = `${apiBaseUrl}${endpoint}`;

  if (useMockBackend) {
    return handleMockRequest(endpoint, options, headers);
  }

  let response;
  try {
    response = await fetch(url, { ...options, headers });
  } catch (err) {
    console.error(`[HDS AI] Không kết nối được ${url}.`, err);
    if (matKetNoiListener) matKetNoiListener(apiBaseUrl);
    throw new Error(
      `Không kết nối được backend tại ${apiBaseUrl}. ` +
        'Dữ liệu giả lập không được tự động sử dụng; hãy kiểm tra máy chủ hoặc CORS.'
    );
  }

  if (!response.ok) {
    const rawText = await response.text().catch(() => '');
    const detail = parseErrorBody(rawText, response.status);

    baoHetPhien(response.status, endpoint, tokenDaGui);
    if (response.status === 401) throw new Error(detail || 'Phiên đăng nhập đã hết hạn (401)');
    if (response.status === 403) {
      baoPhaiDoiMatKhau(detail);
      throw new Error(detail || 'Tài khoản không đủ quyền (403)');
    }
    if (response.status === 429) throw new Error(detail || 'Đã hết lượt hỏi trong tháng (429)');
    throw new Error(detail);
  }

  if (response.status === 204) return null;
  return response.json();
}

// ==================== 0. XÁC THỰC ====================

// POST /auth/login {email, password}
export async function login({ email, password }) {
  const data = await request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  if (data && data.access_token) {
    setAccessToken(data.access_token);
    if (data.user) data.user = normalizeUser(data.user);
  }
  return data;
}

// GET /auth/me
export async function getMe() {
  return normalizeUser(await request('/auth/me', { method: 'GET' }));
}

// POST /auth/change-password
export async function changePassword({ old_password, new_password }) {
  const res = await request('/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({ old_password, new_password }),
  });
  // Từ 11/11/2026 máy chủ vô hiệu mọi token cấp trước lần đổi mật khẩu, kể cả
  // token đang dùng — nó trả token mới, thiếu bước này là lời gọi kế tiếp 401.
  if (res?.access_token) setAccessToken(res.access_token);
  return res;
}

// ==================== 1. HỘI THOẠI ====================

/**
 * POST /chat/stream — hỏi và nhận câu trả lời CHẢY DẦN (Server-Sent Events).
 *
 * Dùng cho cả nhân viên nội bộ lẫn khách đã đăng nhập; máy chủ tự chọn kênh
 * theo vai của tài khoản. `onEvent` được gọi cho từng sự kiện:
 *   {type:'start', conversation_id}      mở dòng
 *   {type:'meta',  sources}              nguồn trích dẫn, biết trước khi viết
 *   {type:'delta', text}                 một mẩu chữ
 *   {type:'done',  message_id, timings}  viết xong, đã lưu
 *   {type:'error', message}              lỗi giữa chừng
 *
 * Trả về sự kiện 'done' cuối cùng để nơi gọi dùng tiếp.
 */
export async function chatStream(
  { question, conversation_id, use_temp, use_method, model, source_document_ids,
    mode, template_doc_id, make_files, bo_mau_id, bo_mau_file_ids, skill_id, signal },
  onEvent
) {
  const payload = {
    question,
    conversation_id: toIntOrNull(conversation_id),
    use_temp: Boolean(use_temp),
    use_method: Boolean(use_method),
    model: model || undefined,
    source_document_ids: Array.isArray(source_document_ids) && source_document_ids.length
      ? source_document_ids.map(toIntOrNull).filter((id) => id !== null)
      : undefined,
    // Tab "Kiểm tra pháp lý & tạo file mẫu" — backend bỏ qua với vai khách.
    mode: mode || undefined,
    template_doc_id: toIntOrNull(template_doc_id) ?? undefined,
    make_files: make_files ? true : undefined,
    // Bộ mẫu hồ sơ đang chọn dưới khung chat — máy chủ chỉ điền khi lượt là
    // lệnh tạo file (make_files hoặc câu "tạo bộ hồ sơ…").
    bo_mau_id: toIntOrNull(bo_mau_id) ?? undefined,
    bo_mau_file_ids: Array.isArray(bo_mau_file_ids) && bo_mau_file_ids.length
      ? bo_mau_file_ids.map(toIntOrNull).filter((id) => id !== null)
      : undefined,
    // Skill chọn tay — máy chủ trả 404 nếu skill đã bị gỡ (không âm thầm bỏ qua).
    skill_id: toIntOrNull(skill_id) ?? undefined,
  };

  // `signal` không đi vào thân yêu cầu (payload gửi lên máy chủ) — chỉ chuyền
  // riêng cho bản giả lập để nó cũng dừng được.
  await choMock();
  if (useMockBackend) return mockChatStream({ ...payload, signal }, onEvent);

  // ĐỒNG HỒ CANH IM LẶNG. Máy chủ phát nhịp tim ': hb' mỗi 15 giây kể cả khi
  // model đang nghĩ (HEARTBEAT_SEC trong api.py), nên byte luôn về đều đặn.
  // Im quá 5 nhịp = kết nối đã chết: backend khởi động lại giữa chừng, máy
  // tính ngủ dậy, rớt Wi-Fi, hoặc proxy giữ một socket rỗng. Trong những ca
  // đó reader.read() KHÔNG bao giờ trả về mà cũng KHÔNG báo lỗi — không có
  // đồng hồ này thì lời gọi treo vĩnh viễn, khối finally bên ChatLayout không
  // chạy, cờ isChatStreaming kẹt true và cả khung chat xám ngắt: ô nhập bị
  // khoá, nút "Cuộc trò chuyện mới" mờ 40%, người dùng phải tải lại trang mới
  // gõ tiếp được. Hết giờ thì huỷ kết nối để lỗi nổi lên và giao diện mở lại.
  const control = new AbortController();
  let lastByteAt = Date.now();
  let imLang = false;
  const watchdog = setInterval(() => {
    if (Date.now() - lastByteAt > SSE_SILENCE_MS) {
      imLang = true;
      control.abort();
    }
  }, 5000);
  const loiImLang = () =>
    new Error(
      'Máy chủ ngừng phản hồi giữa chừng (mất mạng hoặc backend vừa khởi động lại). ' +
        'Câu trả lời này chưa được lưu — hãy gửi lại câu hỏi.'
    );
  const loiDung = () =>
    Object.assign(new Error('Đã dừng theo yêu cầu.'), { code: DUNG_BOI_NGUOI_DUNG });

  // Nút "Dừng" của giao diện đi vào đây. Đóng kết nối cũng chính là cách báo
  // cho máy chủ: Starlette đóng generator SSE, backend bật cờ huỷ và model
  // ngừng sinh chữ ngay (xem rag.answer_stream) — không chỉ là giấu chữ đi.
  let nguoiDungDung = false;
  const dung = () => {
    nguoiDungDung = true;
    control.abort();
  };
  if (signal) {
    if (signal.aborted) dung();
    else signal.addEventListener('abort', dung, { once: true });
  }

  try {
    let response;
    try {
      response = await fetch(`${apiBaseUrl}/chat/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify(payload),
        signal: control.signal,
      });
    } catch (err) {
      if (nguoiDungDung) throw loiDung();
      if (imLang) throw loiImLang();
      console.error('[HDS AI] Không kết nối được /chat/stream.', err);
      if (matKetNoiListener) matKetNoiListener(apiBaseUrl);
      throw new Error(
        `Không kết nối được backend tại ${apiBaseUrl}. ` +
          'Câu hỏi chưa được gửi và hệ thống không thay bằng câu trả lời mẫu.'
      );
    }

    if (!response.ok || !response.body) {
      const rawText = await response.text().catch(() => '');
      throw new Error(loiPhanHoi(rawText, response.status));
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let last = null;

    // Một sự kiện SSE kết thúc bằng dòng trống. Mẩu dữ liệu từ mạng có thể cắt
    // ngang giữa sự kiện nên phải gom đệm rồi mới tách.
    for (;;) {
      let value;
      let done;
      try {
        ({ value, done } = await reader.read());
      } catch (err) {
        if (nguoiDungDung) throw loiDung();
        if (imLang) throw loiImLang();
        throw err;
      }
      if (done) break;
      // MỌI byte đều tính, kể cả nhịp tim ': hb' (không mở đầu bằng 'data:'
      // nên không sinh sự kiện) — chính nó chứng minh kết nối còn sống.
      lastByteAt = Date.now();
      buffer += decoder.decode(value, { stream: true });

      let sep;
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const raw = buffer.slice(0, sep).trim();
        buffer = buffer.slice(sep + 2);
        if (!raw.startsWith('data:')) continue;
        let evt;
        try {
          evt = JSON.parse(raw.slice(5).trim());
        } catch {
          continue;
        }
        if (evt.type === 'error') throw new Error(evt.message || 'Máy chủ báo lỗi giữa chừng.');
        onEvent?.(evt);
        last = evt;
      }
    }
    if (!last || last.type !== 'done') {
      throw new Error(
        'Kết nối bị đóng trước khi máy chủ xác nhận đã lưu xong câu trả lời.'
      );
    }
    return last;
  } finally {
    clearInterval(watchdog);
    if (signal) signal.removeEventListener('abort', dung);
  }
}

// ---------- ChatGPT làm việc song song (hds-ai/app/ai_ngoai.py) ----------
// Hai việc phụ cạnh câu trả lời của Qwen: SOÁT đầu ra, và "XEM CÂU TRẢ LỜI
// KHÁC". Cả hai trả luồng SSE (status/meta/delta… → done{ket_qua}) để máy chủ
// phát nhịp tim — model ngoài đọc prompt dài có thể im quá 100 giây.

/** POST một endpoint SSE ngắn của model ngoài; trả sự kiện 'done' cuối cùng. */
async function postSseAiNgoai(path, body, onEvent, signal) {
  const control = new AbortController();
  let lastByteAt = Date.now();
  let imLang = false;
  const watchdog = setInterval(() => {
    if (Date.now() - lastByteAt > SSE_SILENCE_MS) {
      imLang = true;
      control.abort();
    }
  }, 5000);
  let nguoiDungDung = false;
  const dung = () => {
    nguoiDungDung = true;
    control.abort();
  };
  if (signal) {
    if (signal.aborted) dung();
    else signal.addEventListener('abort', dung, { once: true });
  }
  const loi = () =>
    nguoiDungDung
      ? Object.assign(new Error('Đã dừng theo yêu cầu.'), { code: DUNG_BOI_NGUOI_DUNG })
      : imLang
        ? new Error('Máy chủ ngừng phản hồi giữa chừng — hãy thử lại.')
        : null;
  try {
    let response;
    try {
      response = await fetch(`${apiBaseUrl}${path}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify(body || {}),
        signal: control.signal,
      });
    } catch (err) {
      throw loi() || new Error(`Không kết nối được backend tại ${apiBaseUrl}.`);
    }
    if (!response.ok || !response.body) {
      const rawText = await response.text().catch(() => '');
      throw new Error(loiPhanHoi(rawText, response.status));
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let last = null;
    for (;;) {
      let value;
      let done;
      try {
        ({ value, done } = await reader.read());
      } catch (err) {
        throw loi() || err;
      }
      if (done) break;
      lastByteAt = Date.now();
      buffer += decoder.decode(value, { stream: true });
      let sep;
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const raw = buffer.slice(0, sep).trim();
        buffer = buffer.slice(sep + 2);
        if (!raw.startsWith('data:')) continue;
        let evt;
        try {
          evt = JSON.parse(raw.slice(5).trim());
        } catch {
          continue;
        }
        if (evt.type === 'error') throw new Error(evt.message || 'Máy chủ báo lỗi giữa chừng.');
        onEvent?.(evt);
        last = evt;
      }
    }
    if (!last || last.type !== 'done') {
      throw new Error('Kết nối bị đóng trước khi có kết quả.');
    }
    return last;
  } finally {
    clearInterval(watchdog);
    if (signal) signal.removeEventListener('abort', dung);
  }
}

// Cấu hình nút model ngoài: hỏi một lần, giữ 60 giây — mỗi câu trả lời trong
// khung chat đều cần biết có hiện nút hay không, không đáng mỗi cái một request.
let aiNgoaiCache = { at: 0, promise: null };

/** GET /ai-ngoai/cau-hinh — {soat: 'tat'|'nut'|'tu_dong', khac, ten_soat, ten_khac}. */
export function getAiNgoaiCauHinh(force = false) {
  const now = Date.now();
  if (!force && aiNgoaiCache.promise && now - aiNgoaiCache.at < 60_000) {
    return aiNgoaiCache.promise;
  }
  const p = request('/ai-ngoai/cau-hinh', { method: 'GET' }).catch(() => ({
    soat: 'tat',
    khac: false,
  }));
  aiNgoaiCache = { at: now, promise: p };
  return p;
}

/** POST /messages/{id}/ai-soat — model ngoài soát câu trả lời. */
export async function aiSoat(messageId, { lamLai = false, signal } = {}, onEvent) {
  if (useMockBackend) return mockAiSoat(messageId, lamLai, onEvent);
  return postSseAiNgoai(
    `/messages/${toIntOrNull(messageId)}/ai-soat`,
    { lam_lai: Boolean(lamLai) },
    onEvent,
    signal
  );
}

/** POST /messages/{id}/cau-tra-loi-khac — model ngoài trả lời lại câu hỏi. */
export async function cauTraLoiKhac(messageId, { lamLai = false, signal } = {}, onEvent) {
  if (useMockBackend) return mockCauTraLoiKhac(messageId, lamLai, onEvent, signal);
  return postSseAiNgoai(
    `/messages/${toIntOrNull(messageId)}/cau-tra-loi-khac`,
    { lam_lai: Boolean(lamLai) },
    onEvent,
    signal
  );
}

// GET /chat/history — lịch sử khung chat bền của người đang đăng nhập
// GET /chat/history — tin nhắn của MỘT hội thoại (không truyền id thì lấy hội
// thoại mới hoạt động gần nhất).
export async function getChatHistory(conversationId = null, limit = 300) {
  const qs = new URLSearchParams({ limit: String(Number(limit) || 300) });
  if (conversationId) qs.set('conversation_id', String(conversationId));
  return request(`/chat/history?${qs.toString()}`, { method: 'GET' });
}

// ---------- Nhiều hội thoại (kiểu ChatGPT) ----------
export async function listConversations(limit = 100, kind = 'chat') {
  // kind: 'chat' (tab Hoi thoai AI) | 'legal' (tab Kiem tra phap ly) | 'all'.
  const qs = new URLSearchParams({ limit: String(Number(limit) || 100), kind });
  return request(`/conversations?${qs.toString()}`, { method: 'GET' });
}

export async function renameConversation(convId, title) {
  return request(`/conversations/${convId}`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(convId) {
  return request(`/conversations/${convId}`, { method: 'DELETE' });
}

// GET /chat/search — tìm trong lịch sử chat của chính mình
export async function searchChat(q, limit = 40) {
  return request(`/chat/search?q=${encodeURIComponent(q)}&limit=${Number(limit) || 40}`, {
    method: 'GET',
  });
}

// ---------- Ghi chú cá nhân ----------
export async function getNotes(limit = 100) {
  return request(`/notes?limit=${Number(limit) || 100}`, { method: 'GET' });
}

export async function addNote({ content, source_message_id }) {
  return request('/notes', {
    method: 'POST',
    body: JSON.stringify({ content, source_message_id: source_message_id ?? null }),
  });
}

export async function deleteNote(noteId) {
  return request(`/notes/${noteId}`, { method: 'DELETE' });
}

// ==================== 2. THỐNG KÊ ====================

export async function getStats() {
  return request('/stats', { method: 'GET' });
}

// ==================== 3. DUYỆT NHÃN TÀI LIỆU ====================

// Hàng chờ duyệt nhãn CÓ BỘ LỌC. Hàng chờ thật hàng nghìn tài liệu — không
// lọc được thì người duyệt chỉ nhìn thấy 50 cái đầu bảng.
export async function getPendingReviews(params = {}) {
  const qs = new URLSearchParams();
  const { limit, offset, q, ngan, doc_type, nguon, trang_thai, khach, sap_xep } = params || {};
  if (limit != null) qs.set('limit', String(limit));
  if (offset) qs.set('offset', String(offset));
  if (q) qs.set('q', q);
  if (ngan) qs.set('ngan', ngan);
  if (doc_type) qs.set('doc_type', doc_type);
  if (nguon) qs.set('nguon', nguon);
  if (trang_thai) qs.set('trang_thai', trang_thai);
  if (khach) qs.set('khach', String(khach));
  if (sap_xep) qs.set('sap_xep', sap_xep);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request(`/review/pending${suffix}`, { method: 'GET' });
}

/** Số liệu thanh bộ lọc: tổng hàng chờ, các ngăn, loại, nguồn, trạng thái đọc. */
export async function getReviewFilters() {
  return request('/review/pending/bo-loc', { method: 'GET' });
}

/** Các ĐOẠN đúng như bot đọc — cột phải của khung đối chiếu. */
export async function getReviewChunks(id, limit = 300) {
  return request(`/review/${id}/chunks?limit=${Number(limit) || 300}`, { method: 'GET' });
}

/** DUYỆT NHANH nhiều tài liệu bằng nhãn máy đã đoán (đã soát trên danh sách). */
export async function approveReviewBatch(items) {
  return request('/review/duyet-nhanh', {
    method: 'POST',
    body: JSON.stringify({
      items: (items || []).map((it) => ({
        id: toIntOrNull(it.id),
        doc_type: it.doc_type || 'other',
        access_level: it.access_level || 'internal',
        client_id: toIntOrNull(it.client_id),
      })),
    }),
  });
}

// POST /review/{id}/approve — client_id là khoá ngoại kiểu int
/** Nội dung TRÍCH XUẤT của tài liệu chờ duyệt — để người duyệt đọc và sửa
 * (PDF scan bắt buộc soát nội dung, không chỉ soát nhãn). */
export async function getReviewContent(id) {
  return request(`/review/${id}/content`);
}

/** Lưu nội dung người duyệt đã sửa: backend chia đoạn + tạo vector lại. */
// PUT /review/{id}/content — lưu bản sửa KÈM LÝ DO (kế hoạch ngày 3: mỗi lần
// chỉnh sửa ghi nhận vì sao). Backend cất bản cũ vào document_versions.
export async function saveReviewContent(id, content, edit_reason = 'sua_loi_trich_xuat', edit_note = '') {
  return request(`/review/${id}/content`, {
    method: 'PUT',
    body: JSON.stringify({ content, edit_reason, edit_note: edit_note || null }),
  });
}

// POST /review/{id}/goi-y-ly-do {content} — máy chủ đối chiếu bản sửa với bản
// đang lưu rồi GỢI Ý lý do sửa (quy tắc trước, AI sau). Chỉ là gợi ý: người
// duyệt vẫn phải bấm "Lưu nội dung đã sửa" — không tự lưu.
export async function goiYLyDoSua(id, content) {
  return request(`/review/${toIntOrNull(id)}/goi-y-ly-do`, {
    method: 'POST',
    body: JSON.stringify({ content }),
  });
}

// ==================== HOÀN THIỆN GIAI ĐOẠN 1 (15/09/2026) ====================

/** Tải file về từ một endpoint GET có xác thực; tên file lấy từ Content-Disposition. */
async function downloadGet(path, fallbackName) {
  if (useMockBackend) {
    triggerDownload(new Blob(['Bản demo — chỉ xuất tệp khi kết nối backend thật.'], {
      type: 'text/plain;charset=utf-8',
    }), fallbackName.replace(/\.docx$/, '.txt'));
    return;
  }
  const res = await fetch(`${apiBaseUrl}${path}`, {
    method: 'GET',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const rawText = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(rawText, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
  triggerDownload(blob, m ? decodeURIComponent(m[1]) : fallbackName);
}

async function downloadPost(path, body, fallbackName) {
  if (useMockBackend) {
    triggerDownload(new Blob(['Bản demo — chỉ xuất tệp khi kết nối backend thật.'], {
      type: 'text/plain;charset=utf-8',
    }), fallbackName.replace(/\.docx$/, '.txt'));
    return;
  }
  const res = await fetch(`${apiBaseUrl}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const rawText = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(rawText, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
  triggerDownload(blob, m ? decodeURIComponent(m[1]) : fallbackName);
}

// --- So sánh phiên bản bản thảo (kế hoạch ngày 8) ---
export async function compareDraftVersions(draftId, tu, den) {
  const qs = new URLSearchParams();
  if (tu) qs.set('tu', String(tu));
  if (den) qs.set('den', String(den));
  const q = qs.toString();
  return request(`/drafts/${toIntOrNull(draftId)}/compare${q ? `?${q}` : ''}`, { method: 'GET' });
}
export async function exportDraftCompare(draftId, tu, den, filename) {
  return downloadGet(
    `/drafts/${toIntOrNull(draftId)}/compare/export?tu=${tu}&den=${den}`,
    filename || `so-sanh-v${tu}-v${den}.docx`,
  );
}

// --- Kiểm tra mâu thuẫn pháp lý chạy nền (kế hoạch ngày 9) ---
export async function getDraftChecks(draftId) {
  const data = await request(`/drafts/${toIntOrNull(draftId)}/checks`, { method: 'GET' });
  return Array.isArray(data) ? data : data?.items || [];
}
export async function runDraftCheck(draftId, dongBo = false) {
  const data = await request(`/drafts/${toIntOrNull(draftId)}/checks${dongBo ? '?dong_bo=true' : ''}`, {
    method: 'POST',
  });
  return data?.items || [];
}

// --- Khách quan tâm từ website ---
export async function getLeads(status = '', limit = 200) {
  const qs = new URLSearchParams();
  if (status) qs.set('status', status);
  qs.set('limit', String(limit));
  return request(`/leads?${qs.toString()}`, { method: 'GET' });
}
export async function updateLead(leadId, { status, note } = {}) {
  return request(`/leads/${toIntOrNull(leadId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ status: status || null, note: note ?? null }),
  });
}

// --- Nhật ký hệ thống (chỉ đọc) ---
export async function getAuditLog({ limit = 100, offset = 0, action = '', user_id = null, q = '' } = {}) {
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (action) qs.set('action', action);
  if (user_id) qs.set('user_id', String(user_id));
  if (q) qs.set('q', q);
  return request(`/audit?${qs.toString()}`, { method: 'GET' });
}
export async function getAuditActions() {
  const data = await request('/audit/actions', { method: 'GET' });
  return data?.items || [];
}

// --- Lịch sử phiên bản tài liệu kho + so sánh ---
export async function getDocumentVersions(docId) {
  return request(`/documents/${toIntOrNull(docId)}/versions`, { method: 'GET' });
}
export async function compareDocumentVersions(docId, tu, den) {
  return request(`/documents/${toIntOrNull(docId)}/versions/compare?tu=${tu}&den=${den}`, { method: 'GET' });
}
export async function exportDocumentCompare(docId, tu, den, filename) {
  return downloadGet(
    `/documents/${toIntOrNull(docId)}/versions/compare/export?tu=${tu}&den=${den}`,
    filename || `tai-lieu-${docId}-so-sanh-v${tu}-v${den}.docx`,
  );
}

// --- Rà soát rủi ro theo danh mục điều khoản chuẩn (kế hoạch ngày 7–8) ---
export async function getRaSoatLoai() {
  const data = await request('/legal/ra-soat/loai', { method: 'GET' });
  return data?.items || [];
}
export async function raSoatHopDong({ text, temp_file_id, draft_id, document_id, loai, tieu_de, tra_luat = true } = {}) {
  return request('/legal/ra-soat', {
    method: 'POST',
    body: JSON.stringify({
      text: text || null,
      temp_file_id: toIntOrNull(temp_file_id),
      draft_id: toIntOrNull(draft_id),
      document_id: toIntOrNull(document_id),
      loai: loai || null,
      tieu_de: tieu_de || null,
      tra_luat: Boolean(tra_luat),
    }),
  });
}
export async function exportRaSoat(ket_qua, tieu_de, filename) {
  return downloadPost('/legal/ra-soat/export', { ket_qua, tieu_de }, filename || 'ra-soat-rui-ro.docx');
}

export async function approveReview(id, { doc_type, access_level, client_id, ...vanBanMeta }) {
  const clientId = toIntOrNull(client_id);
  if (access_level === 'client' && clientId === null) {
    throw new Error('Tài liệu mức "Hồ sơ khách hàng" bắt buộc phải chọn khách hàng.');
  }
  // vanBanMeta: so_hieu / loai_van_ban / trich_yeu / ngay_ban_hanh /
  // ngay_hieu_luc / trang_thai_hieu_luc — chỉ gửi trường có mặt (backend hiểu
  // "không gửi" là "không đổi").
  return request(`/review/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify({
      doc_type,
      access_level,
      client_id: clientId,
      ...vanBanMeta,
    }),
  });
}

// ==================== 4. DUYỆT HỘI THOẠI (TỰ HỌC) ====================

export async function getPendingLearns() {
  return request('/learn/pending', { method: 'GET' });
}

export async function reviewLearnMessage(
  message_id,
  { action, edited_content, edit_reason, access_level }
) {
  return request(`/learn/${message_id}`, {
    method: 'POST',
    body: JSON.stringify({
      action, // 'approve' | 'edit' | 'reject'
      edited_content: edited_content || undefined,
      edit_reason: edit_reason || undefined,
      // Không gửi thì máy chủ mặc định 'internal' — người duyệt phải chủ động
      // chọn 'public' nếu muốn câu này trả lời được cả ở kênh người dân.
      access_level: access_level || undefined,
    }),
  });
}

// ==================== 5. MẪU PHƯƠNG PHÁP ====================

export async function getMethods() {
  return request('/methods', { method: 'GET' });
}

// POST /methods — cột analysis_methods.steps là TEXT, phải gửi chuỗi
export async function createMethod({ case_type, steps }) {
  const stepsText = Array.isArray(steps) ? steps.join('\n') : String(steps || '');
  return request('/methods', {
    method: 'POST',
    body: JSON.stringify({ case_type, steps: stepsText }),
  });
}

// PUT /methods/{id} — sửa nội dung và/hoặc gỡ–bật lại (approved)
export async function updateMethod(id, { case_type, steps, approved } = {}) {
  return request(`/methods/${toIntOrNull(id)}`, {
    method: 'PUT',
    body: JSON.stringify({ case_type, steps, approved }),
  });
}

// POST /methods/doc-tep — đọc tệp skill để điền vào ô soạn, KHÔNG lưu
export async function readSkillFile(file) {
  await choMock();
  if (useMockBackend) {
    const noi_dung = (await file.text()).trim();
    return { ten: file.name.replace(/\.[^.]+$/, ''), noi_dung, qua_dai: noi_dung.length > 12000, gioi_han: 12000 };
  }
  const form = new FormData();
  form.append('file', file);
  let res;
  try {
    res = await fetch(`${apiBaseUrl}/methods/doc-tep`, {
      method: 'POST',
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      body: form,
    });
  } catch {
    throw new Error('Không kết nối được máy chủ khi tải tệp lên.');
  }
  if (!res.ok) throw new Error(loiPhanHoi(await res.text().catch(() => ''), res.status));
  return res.json();
}

// ==================== 6. TÀI LIỆU ====================

export async function getDocuments({ q = '', doc_type = '', limit = 50 } = {}) {
  const params = new URLSearchParams();
  if (q) params.append('q', q);
  if (doc_type) params.append('doc_type', doc_type);
  if (limit) params.append('limit', String(limit));
  const queryStr = params.toString();
  return request(`/documents${queryStr ? `?${queryStr}` : ''}`, { method: 'GET' });
}

// GET /documents/browse — danh mục che tên cho mọi nhân viên nội bộ
export async function getBrowseDocuments({ q = '' } = {}) {
  const params = new URLSearchParams();
  if (q) params.append('q', q);
  const queryStr = params.toString();
  return request(`/documents/browse${queryStr ? `?${queryStr}` : ''}`, { method: 'GET' });
}

// GET /documents/{id}/detail — thẻ căn cước tài liệu + văn bản liên quan hai chiều
export async function getDocumentDetail(docId) {
  return request(`/documents/${docId}/detail`, { method: 'GET' });
}

// POST /documents/{id}/relations — người duyệt nối tay một quan hệ văn bản
export async function addDocumentRelation(docId, { loai, so_hieu_dich, ten_dich, ghi_chu }) {
  return request(`/documents/${docId}/relations`, {
    method: 'POST',
    body: JSON.stringify({ loai, so_hieu_dich, ten_dich, ghi_chu }),
  });
}

// DELETE /documents/{id}/relations/{relId} — gỡ một dòng quan hệ sai
export async function deleteDocumentRelation(docId, relId) {
  return request(`/documents/${docId}/relations/${relId}`, { method: 'DELETE' });
}

// PUT /documents/{id}/van-ban — sửa danh tính văn bản của tài liệu đã duyệt
export async function updateDocumentVanBan(docId, meta) {
  return request(`/documents/${docId}/van-ban`, {
    method: 'PUT',
    body: JSON.stringify(meta),
  });
}

// ==================== 7. KHÁCH HÀNG 360° ====================

export async function getClients() {
  return request('/clients', { method: 'GET' });
}

export async function getClient360(clientId) {
  return request(`/clients/${clientId}/360`, { method: 'GET' });
}

// --- Master Data khách (04/12/2026): bảng Excel tổng hợp trong thư mục khách ---
export async function getClientMaster(clientId) {
  return request(`/clients/${toIntOrNull(clientId)}/master`, { method: 'GET' });
}

export async function nhapLaiClientMaster(clientId) {
  return request(`/clients/${toIntOrNull(clientId)}/master/nhap-lai`, { method: 'POST' });
}

export async function xuatClientMaster(clientId) {
  return downloadGet(`/clients/${toIntOrNull(clientId)}/master/xuat`, 'Master_Data.xlsx');
}

export async function taiMauMaster(viDu = true) {
  return downloadGet(`/master-khach/mau?vi_du=${viDu ? 'true' : 'false'}`, 'Master_Data_mau.xlsx');
}

export async function getMasterHan(ngay = 90) {
  return request(`/master-khach/han?ngay=${toIntOrNull(ngay) || 90}`, { method: 'GET' });
}

export async function updateClientProfile(
  clientId,
  { history_note, issues_note, warnings, suggestions }
) {
  return request(`/clients/${clientId}/profile`, {
    method: 'POST',
    body: JSON.stringify({
      history_note: history_note || undefined,
      issues_note: issues_note || undefined,
      warnings: warnings || undefined,
      suggestions: suggestions || undefined,
    }),
  });
}

export async function getDepartments() {
  return request('/departments', { method: 'GET' });
}

// PATCH /clients/{id} {department_id} — gán / bỏ gán phòng phụ trách (F-17).
// department_id = null là bỏ gán: mọi trưởng bộ phận và chuyên viên nội bộ mở
// được hồ sơ. Gán phòng: chỉ người của phòng đó (và Ban QT) mở được.
export async function updateClientDepartment(clientId, departmentId) {
  return request(`/clients/${toIntOrNull(clientId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ department_id: toIntOrNull(departmentId) }),
  });
}

// ==================== 8. NGƯỜI DÙNG ====================

export async function getUsers() {
  const list = await request('/users', { method: 'GET' });
  return Array.isArray(list) ? list.map(normalizeUser) : list;
}

// POST /users — client_id kiểu int; vai client_* bắt buộc có client_id (CHECK constraint)
// GET /tinh-nang — danh mục chức năng bật/tắt được cho một tài khoản.
export async function getTinhNang() {
  return request('/tinh-nang', { method: 'GET' });
}

// PATCH /users/{id}/tinh-nang — bật/tắt chức năng + đặt hạn mức câu hỏi.
// features = null nghĩa là trả tài khoản về mặc định của vai.
export async function updateUserFeatures(uid, { features, monthly_quota } = {}) {
  return request(`/users/${toIntOrNull(uid)}/tinh-nang`, {
    method: 'PATCH',
    body: JSON.stringify({
      features: features ?? null,
      monthly_quota: monthly_quota ?? null,
    }),
  });
}

export async function createUser({
  email,
  full_name,
  role,
  can_review,
  client_id,
  department_ids,
  head_of,
  monthly_quota,
  features,
  password,
}) {
  const clientId = toIntOrNull(client_id);
  if (String(role || '').startsWith('client_') && clientId === null) {
    throw new Error('Tài khoản vai Khách hàng bắt buộc phải gắn với một khách hàng.');
  }
  const created = await request('/users', {
    method: 'POST',
    body: JSON.stringify({
      email,
      full_name,
      role,
      can_review: Boolean(can_review),
      client_id: clientId,
      department_ids: Array.isArray(department_ids) ? department_ids : [],
      head_of: Array.isArray(head_of) ? head_of : [],
      monthly_quota: Number(monthly_quota) || 0,
      // null = để máy chủ áp mặc định của vai (khách chỉ hỏi đáp).
      features: features && Object.keys(features).length ? features : null,
      // null = máy chủ sinh mật khẩu tạm ngẫu nhiên, trả về một lần (mat_khau_tam).
      password: password || null,
    }),
  });
  return normalizeUser(created);
}

// POST /users/{uid}/review-permission?grant=true|false
export async function updateUserReviewPermission(uid, grant) {
  return request(`/users/${uid}/review-permission?grant=${Boolean(grant)}`, {
    method: 'POST',
  });
}

// POST /users/{uid}/delete-permission?grant=true|false (15/11/2026)
// Quyền gỡ tài liệu khỏi kho: chủ dự án muốn ngoài admin, nhân viên được admin
// cấp cũng gỡ được tài liệu sai/lỗi thời mà không phải nhờ admin. Tài khoản
// khách → 400. Chế độ giả lập: api.mock.js xử lý cùng đường.
export async function setDeletePermission(uid, grant) {
  return request(`/users/${toIntOrNull(uid)}/delete-permission?grant=${Boolean(grant)}`, {
    method: 'POST',
  });
}

// POST /users/{uid}/finance-permission?grant=true|false
// Quyền xem công nợ khách. Không có quyền thì tài liệu công nợ bị CSDL chặn.
export async function updateUserFinancePermission(uid, grant) {
  return request(`/users/${uid}/finance-permission?grant=${Boolean(grant)}`, {
    method: 'POST',
  });
}

// POST /users/{uid}/api-key — cấp khoá API mới cho tài khoản khách.
// Khoá thật chỉ trả về đúng lần này, backend chỉ lưu bản băm.
export async function issueApiKey(uid) {
  return request(`/users/${uid}/api-key`, { method: 'POST' });
}

// DELETE /users/{uid}/api-key — thu hồi khoá, chặn ngay mọi lời gọi bằng khoá cũ
export async function revokeApiKey(uid) {
  return request(`/users/${uid}/api-key`, { method: 'DELETE' });
}

// ==================== Lịch chạy tự động (01/10/2026) ====================
// GET /lich-chay — mọi lịch cron của hệ thống; POST /lich-chay/{ma} {bat} — bật/tắt;
// POST /lich-chay/{ma}/cai — cài lại lịch có trong mã nguồn mà crontab thiếu. Chỉ admin.
export async function getLichChay() {
  return request('/lich-chay', { method: 'GET' });
}
export async function datLichChay(ma, bat) {
  return request(`/lich-chay/${encodeURIComponent(ma)}`, { method: 'POST', body: JSON.stringify({ bat: Boolean(bat) }) });
}
export async function caiLichChay(ma) {
  return request(`/lich-chay/${encodeURIComponent(ma)}/cai`, { method: 'POST' });
}

// ==================== Văn bản pháp luật mới (09/12/2026) ====================
// GET /van-ban/ban-tin — văn bản mới tải từ chinhphu.vn, sắp có / sắp hết / vừa
// hết hiệu lực. POST /van-ban/lay-ngay — chạy ngay một lượt lấy văn bản.
// POST /van-ban/vbpl-excel — tệp "Xuất Excel" của vbpl.vn: xem trước / áp dụng.
// Bật/tắt nguồn và công tắc duyệt: updateSetting('nguon_chinhphu_bat' |
// 'web_watch_can_duyet', 'true' | 'false'). Chỉ admin.
export async function getBanTinVanBan(soNgay = 30) {
  return request(`/van-ban/ban-tin?so_ngay=${toIntOrNull(soNgay) || 30}`, { method: 'GET' });
}
export async function layVanBanNgay() {
  return request('/van-ban/lay-ngay', { method: 'POST' });
}
export async function napExcelVbpl(file, apDung = false) {
  if (useMockBackend) {
    return request('/van-ban/vbpl-excel', {
      method: 'POST',
      body: JSON.stringify({ ten: file && file.name, ap_dung: Boolean(apDung) }),
    });
  }
  const form = new FormData();
  form.append('file', file);
  form.append('ap_dung', String(Boolean(apDung)));
  const res = await fetch(`${apiBaseUrl}/van-ban/vbpl-excel`, {
    method: 'POST',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    body: form, // KHÔNG tự đặt Content-Type — trình duyệt phải tự thêm boundary
  });
  if (!res.ok) {
    const rawText = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(rawText, res.status));
  }
  return res.json();
}

// ==================== Khoá API tích hợp (28/09/2026) ====================
// Khoá `hdsi_…` cho HỆ THỐNG NGOÀI (CRM, chatbot bên thứ ba), có danh sách
// quyền — khác khoá `hds_…` gắn với tài khoản khách ở trên. Chỉ admin.

// GET /khoa-tich-hop/quyen — danh sách quyền + bộ quyền mẫu để vẽ ô tick
export async function getKhoaTichHopQuyen() {
  return request('/khoa-tich-hop/quyen', { method: 'GET' });
}

// GET /khoa-tich-hop — mọi khoá (đang hoạt động trước, đã thu hồi sau)
export async function getKhoaTichHop() {
  return request('/khoa-tich-hop', { method: 'GET' });
}

// POST /khoa-tich-hop — cấp khoá; trường `khoa` trong kết quả chỉ có đúng lần này
export async function taoKhoaTichHop({ ten, nguon, quyen, user_id, ghi_chu } = {}) {
  return request('/khoa-tich-hop', {
    method: 'POST',
    body: JSON.stringify({
      ten,
      nguon,
      quyen: Array.isArray(quyen) ? quyen : [],
      user_id: toIntOrNull(user_id),
      ghi_chu: ghi_chu || null,
    }),
  });
}

// PATCH /khoa-tich-hop/{id} — sửa quyền của khoá đang dùng; chuỗi khoá giữ nguyên
export async function suaKhoaTichHop(id, { quyen, ten, ip_cho_phep } = {}) {
  const body = {};
  if (Array.isArray(quyen)) body.quyen = quyen;
  if (ten !== undefined) body.ten = ten;
  if (Array.isArray(ip_cho_phep)) body.ip_cho_phep = ip_cho_phep;
  return request(`/khoa-tich-hop/${toIntOrNull(id)}`, { method: 'PATCH', body: JSON.stringify(body) });
}

// GET /khoa-tich-hop/webhook/{nguon} — địa chỉ nhận webhook của một nguồn
export async function getWebhookTichHop(nguon) {
  return request(`/khoa-tich-hop/webhook/${encodeURIComponent(nguon)}`, { method: 'GET' });
}

// PUT /khoa-tich-hop/webhook/{nguon} — `secret` chỉ có trong kết quả lần tạo / lần đổi khoá
export async function luuWebhookTichHop(nguon, { url, active = true, doi_khoa = false } = {}) {
  return request(`/khoa-tich-hop/webhook/${encodeURIComponent(nguon)}`, {
    method: 'PUT',
    body: JSON.stringify({ url, active, doi_khoa }),
  });
}

// DELETE /khoa-tich-hop/{id} — thu hồi, chặn ngay mọi lời gọi bằng khoá đó
export async function thuHoiKhoaTichHop(id) {
  return request(`/khoa-tich-hop/${toIntOrNull(id)}`, { method: 'DELETE' });
}

// PATCH /users/{uid} — sửa họ tên, vai, hồ sơ khách, phòng ban, khoá/mở tài
// khoản (22/09/2026). Trường không gửi = giữ nguyên.
export async function updateUser(uid, data = {}) {
  const body = {};
  if (data.full_name !== undefined) body.full_name = data.full_name;
  if (data.role !== undefined) body.role = data.role;
  if (data.client_id !== undefined) body.client_id = toIntOrNull(data.client_id);
  if (data.department_ids !== undefined) body.department_ids = data.department_ids;
  if (data.head_of !== undefined) body.head_of = data.head_of;
  if (data.active !== undefined) body.active = Boolean(data.active);
  return request(`/users/${toIntOrNull(uid)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

// POST /users/{uid}/reset-password — quản trị cấp mật khẩu tạm cho người quên.
// new_password = null → máy chủ tự sinh. Mật khẩu trả về ĐÚNG MỘT LẦN.
export async function resetUserPassword(uid, new_password = null) {
  return request(`/users/${toIntOrNull(uid)}/reset-password`, {
    method: 'POST',
    body: JSON.stringify({ new_password: new_password || null }),
  });
}

// GET /alerts — vụ việc quá hạn / sắp đến hạn / treo lâu, lọc theo phòng ban
export async function getMatterAlerts(limit = 100) {
  return request(`/alerts?limit=${Number(limit) || 100}`, { method: 'GET' });
}

// ==================== 9. CÀI ĐẶT AI ====================

export async function getSettings() {
  return request('/settings', { method: 'GET' });
}

// GET /models — model Ollama có trên máy chủ + model đang dùng
export async function getModels() {
  return request('/models', { method: 'GET' });
}

/** Đo tốc độ đọc/viết thật của máy chủ. Chạy lâu (vài chục giây trên máy yếu). */
export async function benchmarkModel(model) {
  const qs = model ? `?model=${encodeURIComponent(model)}` : '';
  return request(`/models/benchmark${qs}`, { method: 'GET' });
}

export async function updateSetting(key, value) {
  return request(`/settings/${key}`, {
    method: 'PUT',
    body: JSON.stringify({ value }),
  });
}

export async function resetSetting(key) {
  return request(`/settings/${key}/reset`, { method: 'POST' });
}

// GET /drive/sync-status — trạng thái lần bot quét Google Drive gần nhất
export async function getDriveSyncStatus() {
  return request('/drive/sync-status', { method: 'GET' });
}

// ==================== 9b. CÂY THƯ MỤC KHO TRÊN TRANG TỔNG QUAN ====================
// Backend: app/kho.py — đường dẫn là TƯƠNG ĐỐI trong kho, dấu / xuôi.

function mockKhoTang(path) {
  const goc = {
    path: '', ten: 'Kho tài liệu', root: '/home/pc/hds-ai-full/hds-ai/data/raw',
    thu_muc: [
      { ten: '1. VĂN BẢN LUẬT', path: '1. VĂN BẢN LUẬT', so_file: 63, da_hoc: 63, cho_duyet: 0, tong_ban_ghi: 63 },
      { ten: '2. BẢN ÁN - ÁN LỆ', path: '2. BẢN ÁN - ÁN LỆ', so_file: 32895, da_hoc: 32895, cho_duyet: 0, tong_ban_ghi: 32895 },
    ],
    tap_tin: [], tong_tap_tin: 0, offset: 0, limit: 200,
  };
  if (!path) return goc;
  return {
    path, ten: path.split('/').pop(), root: goc.root, thu_muc: [], offset: 0, limit: 200, tong_tap_tin: 2,
    tap_tin: [
      { ten: 'Bộ-luật-91-2015-QH13.docx', path: `${path}/Bộ-luật-91-2015-QH13.docx`, kich_thuoc: 812345,
        sua_luc: '2026-09-01 10:00', trang_thai: 'da_hoc', document_id: 399, title: 'Bộ-luật-91-2015-QH13',
        doc_type: 'law', access_level: 'public', so_hieu: '91/2015/QH13', client_name: null, so_doan: 690, loi: null,
        so_phien_ban: 2 },
      { ten: 'ghi-chu.pdf', path: `${path}/ghi-chu.pdf`, kich_thuoc: 12345, sua_luc: '2026-09-10 08:00',
        trang_thai: 'chua_hoc', document_id: null, title: null, doc_type: null, access_level: null,
        so_hieu: null, client_name: null, so_doan: null, loi: null, so_phien_ban: 0 },
    ],
  };
}

// Tên tệp giả lập ĐÃ CÓ trong ngăn — tải lên trùng tên thì ra "phiên bản mới".
const MOCK_KHO_TEN_DA_CO = ['Bộ-luật-91-2015-QH13.docx', 'ghi-chu.pdf'];

function mockPhienBanKho(path) {
  const ten = String(path || '').split('/').pop() || '';
  return {
    path, ten,
    items: [
      { so: 1, ten_file: ten, kich_thuoc: 798000, checksum: 'mock-1', ly_do: 'thay_ban',
        luu_luc: '2026-10-02T09:15:00', nguoi_luu: 'Quản trị hệ thống', hien_tai: false },
      { so: 2, ten_file: ten, kich_thuoc: 805120, checksum: 'mock-2', ly_do: 'khoi_phuc',
        luu_luc: '2026-11-01T14:30:00', nguoi_luu: null, hien_tai: false },
      { so: 3, ten_file: ten, kich_thuoc: 812345, checksum: 'mock-3', ly_do: null,
        luu_luc: '2026-11-14T10:00:00', nguoi_luu: 'Quản trị hệ thống', hien_tai: true },
    ],
  };
}

// GET /kho/cay — một tầng: thư mục con (kèm số đã học) + file trong thư mục
export async function getKhoTang({ path = '', q = '', offset = 0, limit = 200 } = {}) {
  if (useMockBackend) return mockKhoTang(path);
  const params = new URLSearchParams({ path, offset: String(offset), limit: String(limit) });
  if (q) params.append('q', q);
  return request(`/kho/cay?${params.toString()}`, { method: 'GET' });
}

// GET /kho/ho-so-khach — MỌI thư mục khách trên đĩa (kể cả trống) + số tệp theo nhãn học
function mockThuMucKhach(q, loc, offset, limit) {
  const dem = (o = {}) => ({ da_hoc: 0, canh_bao: 0, cho_duyet: 0, chua_hoc: 0, loi: 0, khong_ho_tro: 0, ...o });
  const goc = '9. HỒ SƠ KHÁCH HÀNG';
  const tat_ca = [
    { ten: '9. CHI NHÁNH CÔNG TY TNHH KIỂM TOÁN DFK VIỆT NAM', ma: '9', ten_khach: 'CHI NHÁNH CÔNG TY TNHH KIỂM TOÁN DFK VIỆT NAM',
      client_id: 3, client_name: 'CHI NHÁNH CÔNG TY TNHH KIỂM TOÁN DFK VIỆT NAM', ly_do: null, so_file: 380,
      dem: dem({ da_hoc: 366, cho_duyet: 9, chua_hoc: 2, loi: 1, khong_ho_tro: 2 }), tinh_trang: 'mot_phan' },
    { ten: '1000. Anh Huy Siam', ma: '1000', ten_khach: 'Anh Huy Siam', client_id: 41, client_name: 'Anh Huy Siam', ly_do: null,
      so_file: 2, dem: dem({ da_hoc: 2 }), tinh_trang: 'da_hoc' },
    { ten: '1001. Lâm Ngọc Minh', ma: '1001', ten_khach: 'Lâm Ngọc Minh', client_id: null, client_name: null, ly_do: null,
      so_file: 0, dem: dem(), tinh_trang: 'trong' },
    { ten: '1004. Hồ Ngọc Hiệp', ma: '1004', ten_khach: 'Hồ Ngọc Hiệp', client_id: 44, client_name: 'Hồ Ngọc Hiệp', ly_do: null,
      so_file: 5, dem: dem({ da_hoc: 3, cho_duyet: 2 }), tinh_trang: 'mot_phan' },
    { ten: '1006. CÔNG TY TNHH THƯƠNG MẠI VÀ DỊCH VỤ AGRITECK', ma: '1006', ten_khach: 'CÔNG TY TNHH THƯƠNG MẠI VÀ DỊCH VỤ AGRITECK',
      client_id: null, client_name: null, ly_do: null, so_file: 0, dem: dem(), tinh_trang: 'trong' },
    { ten: '1076. Đinh Thị Thu Thủy', ma: '1076', ten_khach: 'Đinh Thị Thu Thủy', client_id: null, client_name: null, ly_do: null,
      so_file: 2, dem: dem({ khong_ho_tro: 2 }), tinh_trang: 'khong_doc_duoc' },
    { ten: '1755. MAI NGỌC SƠN', ma: '1755', ten_khach: 'MAI NGỌC SƠN', client_id: 301, client_name: 'MAI NGỌC SƠN', ly_do: null,
      so_file: 4, dem: dem({ da_hoc: 1, loi: 1, chua_hoc: 2 }), tinh_trang: 'mot_phan' },
    { ten: 'Ms Vân (TEEL)', ma: null, ten_khach: null, client_id: null, client_name: null,
      ly_do: "Chưa tách được mã khách từ tên thư mục — đặt tên dạng '1729. Tên công ty' hoặc '[MÃ] Tên khách' rồi bộ quét sẽ học",
      so_file: 3, dem: dem({ chua_hoc: 3 }), tinh_trang: 'bo_qua' },
  ].map((d) => ({ ...d, path: `${goc}/${d.ten}` }));
  const tong = { tong_thu_muc: tat_ca.length, tong_tep: 0,
    theo_tinh_trang: { trong: 0, bo_qua: 0, khong_doc_duoc: 0, chua_hoc: 0, cho_duyet: 0, mot_phan: 0, da_hoc: 0 }, dem: dem() };
  for (const d of tat_ca) {
    tong.tong_tep += d.so_file;
    tong.theo_tinh_trang[d.tinh_trang] += 1;
    for (const k of Object.keys(tong.dem)) tong.dem[k] += d.dem[k];
  }
  const qq = (q || '').toLowerCase();
  const ket = tat_ca.filter((d) => {
    if (loc === 'co_tep' && d.so_file === 0) return false;
    if (loc === 'can_xu_ly' && (d.tinh_trang === 'trong' || d.tinh_trang === 'da_hoc')) return false;
    if (loc && loc !== 'co_tep' && loc !== 'can_xu_ly' && d.tinh_trang !== loc) return false;
    return !qq || d.ten.toLowerCase().includes(qq);
  });
  return { goc: [goc], tong, thu_muc: ket.slice(offset, offset + limit), tong_khop: ket.length, offset, limit };
}

function mockTepThuMucKhach(path) {
  const ten = path.split('/').pop();
  const tep = (t, sub, trang_thai, extra = {}) => ({
    ten: t, path: `${path}/${sub ? sub + '/' : ''}${t}`, kich_thuoc: 120000, sua_luc: '2026-09-12 08:00',
    trang_thai, document_id: null, title: null, doc_type: null, access_level: null, so_hieu: null,
    client_name: null, so_doan: null, loi: null, thu_muc_con: sub, ...extra });
  const tap_tin = ten.startsWith('1001.') || ten.startsWith('1006.') ? [] : [
    tep('CCCD.jpg', '1. Thông tin khách hàng', 'da_hoc', { document_id: 501, title: 'CCCD', so_doan: 1 }),
    tep('Giấy ủy quyền.docx', '2. Dự án/896. Thành lập chi nhánh/2. Hồ sơ soạn thảo', 'cho_duyet', { document_id: 502, title: 'Giấy ủy quyền' }),
    tep('Điều lệ.pdf', '2. Dự án/896. Thành lập chi nhánh/3. Hồ sơ hoàn thiện', 'chua_hoc'),
    tep('Scan GPKD.pdf', '2. Dự án/896. Thành lập chi nhánh/5. Kết quả', 'loi', { loi: { code: 'no_text', message: 'PDF scan không có lớp chữ', hint: 'OCR không đọc được — quét lại rõ hơn' } }),
    tep('ho-so.zip', '2. Dự án/896. Thành lập chi nhánh/5. Kết quả', 'khong_ho_tro'),
  ];
  const d = mockThuMucKhach('', '', 0, 100).thu_muc.find((x) => x.path === path) || {
    ten, path, ma: null, ten_khach: null, client_id: null, client_name: null, ly_do: null, so_file: tap_tin.length,
    dem: { da_hoc: 0, canh_bao: 0, cho_duyet: 0, chua_hoc: 0, loi: 0, khong_ho_tro: 0 }, tinh_trang: 'chua_hoc' };
  return { ...d, tap_tin, so_thu_muc_con: tap_tin.length ? 7 : 2 };
}

export async function getThuMucKhach({ q = '', loc = '', offset = 0, limit = 100 } = {}) {
  if (useMockBackend) return mockThuMucKhach(q, loc, offset, limit);
  const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (q) params.append('q', q);
  if (loc) params.append('loc', loc);
  return request(`/kho/ho-so-khach?${params.toString()}`, { method: 'GET' });
}

// GET /kho/ho-so-khach/tep?path= — từng tệp trong MỘT thư mục khách kèm nhãn học
export async function getTepThuMucKhach(path) {
  if (useMockBackend) return mockTepThuMucKhach(path);
  const params = new URLSearchParams({ path });
  return request(`/kho/ho-so-khach/tep?${params.toString()}`, { method: 'GET' });
}

// GET /kho/tim?q= — tìm tài liệu đã có bản ghi, trả kèm thư mục chứa
export async function timTrongKho(q) {
  if (useMockBackend) return [];
  const params = new URLSearchParams({ q });
  return request(`/kho/tim?${params.toString()}`, { method: 'GET' });
}

// POST /kho/go — gỡ tài liệu: bot xoá ngay các đoạn đã học, file sang thùng
// đã gỡ. Từ 15/11/2026 admin HOẶC người được cấp can_delete_docs gọi được;
// phản hồi kèm so_doan_da_xoa.
export async function goTaiLieuKho(documentId) {
  if (useMockBackend) return { ok: true, document_id: documentId, da_chuyen_toi: 'mock/_da_go', so_doan_da_xoa: 12 };
  return request('/kho/go', {
    method: 'POST',
    body: JSON.stringify({ document_id: toIntOrNull(documentId) }),
  });
}

// ---- Phiên bản tệp trong kho (15/11/2026) ----
// Tải tệp trùng tên vào cùng thư mục thì bản cũ được lưu thành phiên bản, bot
// chỉ dùng bản mới nhất. `path` là đường dẫn TƯƠNG ĐỐI của tệp như /kho/cay trả.

// GET /kho/phien-ban?path= — mọi bản, phần tử cuối (hien_tai) là bản đang dùng
export async function getPhienBanKho(path) {
  if (useMockBackend) return mockPhienBanKho(path);
  const params = new URLSearchParams({ path });
  return request(`/kho/phien-ban?${params.toString()}`, { method: 'GET' });
}

// GET /kho/phien-ban/tai?path=&so= — tải đúng một bản về máy. Đi qua
// downloadGet như các cửa tải khác: cần header Authorization, thẻ <a href>
// trần không gửi token được.
export async function taiPhienBanKho(path, so, tenFile) {
  const soBan = toIntOrNull(so);
  const ten = tenFile || String(path || '').split('/').pop() || `phien-ban-${soBan}`;
  if (useMockBackend) {
    triggerDownload(new Blob([`Bản demo — bản ${soBan} của "${ten}" sẽ tải về từ máy chủ thật.`], {
      type: 'text/plain;charset=utf-8',
    }), `${ten}.ban-${soBan}.txt`);
    return;
  }
  const params = new URLSearchParams({ path, so: String(soBan) });
  return downloadGet(`/kho/phien-ban/tai?${params.toString()}`, ten);
}

// POST /kho/phien-ban/khoi-phuc {path, so} — bản đang dùng được lưu thành
// phiên bản trước, rồi bản `so` thành bản hiện tại và được học lại.
export async function khoiPhucPhienBanKho(path, so) {
  if (useMockBackend) {
    return { ok: true, ket_qua: 'da_khoi_phuc', phien_ban_luu: 4, trang_thai: 'cho_duyet',
      note: 'Đã khôi phục (giả lập); bản đang dùng trước đó lưu thành bản 4.' };
  }
  return request('/kho/phien-ban/khoi-phuc', {
    method: 'POST',
    body: JSON.stringify({ path, so: toIntOrNull(so) }),
  });
}

// POST /kho/hoc — học ngay một file đang nằm trong kho
export async function hocFileKho({ path, auto_approve = false }) {
  if (useMockBackend) return { ok: true, document_id: Date.now(), trang_thai: 'cho_duyet', warnings: [], note: 'Đã học (giả lập).' };
  return request('/kho/hoc', {
    method: 'POST',
    body: JSON.stringify({ path, auto_approve: Boolean(auto_approve) }),
  });
}

// POST /kho/quet — khởi động bộ quét cả kho chạy nền (theo dõi qua /drive/sync-status)
export async function quetKho() {
  if (useMockBackend) return { ok: true, pid: 0, started_at: new Date().toISOString() };
  return request('/kho/quet', { method: 'POST' });
}

// GET /kho/tien-do — nhịp học tài liệu cho thẻ theo dõi trên Tổng quan.
// Nhẹ và thăm dò dày (8 giây/lần khi đang quét) nên mọi con số lấy từ CSDL,
// không đi đếm file trên đĩa.
export async function getTienDoHoc() {
  if (useMockBackend) {
    const dangChay = Math.floor(Date.now() / 20000) % 2 === 0;
    return {
      quet: {
        dang_chay: dangChay,
        started_at: dangChay ? new Date(Date.now() - 4 * 60000).toISOString() : null,
        pid: dangChay ? 12345 : null,
        nguon: dangChay ? 'web' : null,
        log_tail: dangChay
          ? ['   [MỚI] Hop dong thue nha.pdf  ← 3. HỢP ĐỒNG  → contract',
             '   [CẬP NHẬT] Quy trinh khoi kien.docx  ← 6. QUY TRÌNH  → quy_trinh']
          : [],
        ket_thuc: null,
      },
      nhip: { phut_10: dangChay ? 7 : 0, gio_1: 24, hom_nay: 96, cap_nhat_gio_1: 3 },
      tong: { tai_lieu: 1480, cho_duyet: 12, loi: 2 },
      tu_luc_quet: dangChay ? 7 : null,
      lan_cuoi: {
        finished_at: new Date(Date.now() - 9 * 60000).toISOString(),
        started_at: new Date(Date.now() - 12 * 60000).toISOString(),
        quet: 332, moi: 18, cap_nhat: 4, khong_doi: 310, loi: 0,
      },
    };
  }
  return request('/kho/tien-do');
}

// GET /users/su-dung — admin xem từng người dùng đã làm gì, giữ bao nhiêu dung lượng.
export async function getSuDungNguoiDung() {
  return request('/users/su-dung');
}

// POST /kho/thu-muc — tạo thư mục con trong kho
export async function taoThuMucKho({ path = '', ten }) {
  if (useMockBackend) return { ok: true, path: path ? `${path}/${ten}` : ten, ten };
  return request('/kho/thu-muc', {
    method: 'POST',
    body: JSON.stringify({ path, ten }),
  });
}

// POST /kho/tai-len — tải một hay nhiều file vào đúng thư mục rồi học ngay từng file
export async function taiLenKho({ path, files, auto_approve = false, onProgress }) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 300));
    if (onProgress) onProgress(100);
    return {
      ok: true,
      ket_qua: Array.from(files).map((f) => {
        // Trùng tên tệp giả lập đã có: tệp rỗng coi như giống hệt bản đang
        // dùng (khong_doi), còn lại là phiên bản mới — để xem đủ ba nhãn.
        const daCo = MOCK_KHO_TEN_DA_CO.includes(f.name);
        if (daCo && f.size === 0) {
          return { ok: true, filename: f.name, bytes: f.size, trang_thai: 'da_hoc', ket_qua: 'khong_doi',
            note: 'Nội dung giống hệt bản đang dùng — không học lại.' };
        }
        return {
          ok: true, filename: f.name, bytes: f.size, trang_thai: auto_approve ? 'da_hoc' : 'cho_duyet',
          ket_qua: daCo ? 'phien_ban_moi' : 'moi', phien_ban_luu: daCo ? 3 : undefined,
          note: auto_approve ? 'Đã học, bot dùng được ngay.' : 'Đã học, đang chờ duyệt nhãn.',
        };
      }),
    };
  }
  // Chia lượt (29/09/2026): nginx chặn CẢ request quá 50 MB
  // (client_max_body_size 50m, deploy/setup.sh), Cloudflare chặn quá 100 MB —
  // cả hai trả trang HTML trước khi tới máy chủ, nên một bộ hồ sơ scan gửi
  // chung một request là hỏng trọn bộ. Mỗi lượt ≤ 20 tệp (giới hạn máy chủ)
  // và ≤ 45 MB; tệp lớn hơn đi riêng một lượt.
  const ds = Array.from(files);
  const ketQua = [];
  const luot = [];
  let hienTai = [];
  let coHienTai = 0;
  for (const f of ds) {
    if (f.size > KHO_TEP_TOI_DA) {
      ketQua.push({
        ok: false, filename: f.name, bytes: f.size,
        loi: `Tệp ${(f.size / 1024 / 1024).toFixed(1)} MB vượt giới hạn ${KHO_TEP_TOI_DA_MB} MB mỗi tệp.`,
      });
      continue;
    }
    if (hienTai.length && (hienTai.length >= KHO_TEP_MOI_LUOT || coHienTai + f.size > KHO_BYTE_MOI_LUOT)) {
      luot.push(hienTai);
      hienTai = [];
      coHienTai = 0;
    }
    hienTai.push(f);
    coHienTai += f.size;
  }
  if (hienTai.length) luot.push(hienTai);

  const tongByte = luot.reduce((s, l) => s + l.reduce((a, f) => a + f.size, 0), 0) || 1;
  let daGui = 0;
  for (const l of luot) {
    const coLuot = l.reduce((a, f) => a + f.size, 0);
    try {
      const data = await guiMotLuotKho({
        path, files: l, auto_approve,
        onProgress: (phan) => {
          if (onProgress) onProgress(Math.min(100, Math.round(((daGui + phan * coLuot) / tongByte) * 100)));
        },
      });
      ketQua.push(...data.ket_qua);
    } catch (err) {
      const loi = err?.message || 'Tải lên thất bại.';
      l.forEach((f) => ketQua.push({ ok: false, filename: f.name, bytes: f.size, loi }));
    }
    daGui += coLuot;
    if (onProgress) onProgress(Math.round((daGui / tongByte) * 100));
  }
  return { ok: ketQua.every((k) => k.ok), ket_qua: ketQua };
}

const KHO_TEP_MOI_LUOT = 20;
const KHO_BYTE_MOI_LUOT = 45 * 1024 * 1024;
// MAX_UPLOAD_MB của máy chủ là 50 cho MỘT tệp, nhưng nginx tính cả phần bao
// multipart vào 50 MB — chừa 1 MB để tệp sát ngưỡng không bị nginx chặn.
const KHO_TEP_TOI_DA_MB = 49;
const KHO_TEP_TOI_DA = KHO_TEP_TOI_DA_MB * 1024 * 1024;

function guiMotLuotKho({ path, files, auto_approve, onProgress }) {
  const form = new FormData();
  form.append('path', path);
  form.append('auto_approve', String(Boolean(auto_approve)));
  files.forEach((f) => form.append('files', f));
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBaseUrl}/kho/tai-len`);
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (onProgress && e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* rơi xuống nhánh lỗi */ }
      if (xhr.status >= 200 && xhr.status < 300 && data && Array.isArray(data.ket_qua)) resolve(data);
      else if (xhr.status >= 200 && xhr.status < 300) {
        reject(new Error('Máy chủ trả về dữ liệu không đọc được — tải lại trang rồi xem tệp đã vào kho chưa.'));
      } else reject(new Error(loiPhanHoi(xhr.responseText, xhr.status)));
    };
    xhr.onerror = () => reject(new Error(
      'Mất kết nối khi đang tải lên (mạng chập chờn, hoặc lượt tải quá lớn bị chặn giữa đường).'));
    xhr.send(form);
  });
}

// ==================== 10. BÁO CÁO CHẤT LƯỢNG ====================

export async function sendFeedback({ message_id, rating, note }) {
  return request('/feedback', {
    method: 'POST',
    body: JSON.stringify({
      message_id: toIntOrNull(message_id),
      rating,
      note: note || undefined,
    }),
  });
}

// DELETE /feedback/{id} — rút lại đánh giá vừa gửi (lỡ bấm nhầm)
export async function retractFeedback(feedbackId) {
  return request(`/feedback/${feedbackId}`, { method: 'DELETE' });
}

export async function getFeedbackPending() {
  return request('/feedback/pending', { method: 'GET' });
}

export async function reviewFeedback(fid, { action, corrected_answer, admin_note, access_level }) {
  return request(`/feedback/${fid}/review`, {
    method: 'POST',
    body: JSON.stringify({
      action,
      corrected_answer: corrected_answer || undefined,
      admin_note: admin_note || undefined,
      access_level: access_level || 'internal',
    }),
  });
}

// ==================== 11. SOẠN TÀI LIỆU ====================

export async function listDrafts() {
  const data = await request('/drafts', { method: 'GET' });
  // Chấp nhận cả response mảng và response phân trang {items:[...]}.
  return Array.isArray(data) ? data : data?.items || data?.drafts || [];
}

export async function listDraftTemplates() {
  const data = await request('/draft-templates', { method: 'GET' });
  return Array.isArray(data) ? data : data?.items || [];
}

export async function getDraft(draftId) {
  return request(`/drafts/${toIntOrNull(draftId)}`, { method: 'GET' });
}

// DELETE /drafts/{id} — xoá hẳn bản nháp cùng mọi phiên bản (không khôi phục).
export async function deleteDraft(draftId) {
  return request(`/drafts/${toIntOrNull(draftId)}`, { method: 'DELETE' });
}

export async function createDraft(data) {
  return request('/drafts', {
    method: 'POST',
    body: JSON.stringify({
      title: data.title,
      document_type: data.document_type || data.draft_type || 'other',
      template_id: toIntOrNull(data.template_id),
      instructions: data.instructions || '',
      client_id: toIntOrNull(data.client_id),
      matter_id: toIntOrNull(data.matter_id),
      department_id: toIntOrNull(data.department_id),
      input_data: data.input_data && typeof data.input_data === 'object' ? data.input_data : {},
      source_document_ids: Array.isArray(data.source_document_ids)
        ? data.source_document_ids.map(toIntOrNull).filter((id) => id !== null)
        : [],
    }),
  });
}

export async function generateDraft(draftId, data = {}) {
  return request(`/drafts/${toIntOrNull(draftId)}/generate`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function reviseDraft(draftId, data = {}) {
  return request(`/drafts/${toIntOrNull(draftId)}/revise`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function approveDraft(draftId, data = {}) {
  return request(`/drafts/${toIntOrNull(draftId)}/approve`, {
    method: 'POST',
    body: JSON.stringify({
      note: data.note || undefined,
      allow_placeholders: Boolean(data.allow_placeholders),
      confirm_needs_review: Boolean(data.confirm_needs_review),
    }),
  });
}

// POST /drafts/autofill (multipart) — tải MỘT hồ sơ (CCCD/sơ yếu/CV: PDF, ảnh,
// DOCX), backend trích văn bản (OCR nếu cần) rồi bóc các trường định danh để
// điền sẵn input_data. File dùng xong bỏ, không vào kho.
export async function autofillDraft(file) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 300));
    return {
      ok: true,
      fields: { ho_ten: 'Nguyễn Thị Ngân (demo)', so_cccd: '049195003678' },
      field_labels: { ho_ten: 'Họ và tên', so_cccd: 'Số CCCD/CMND' },
      warnings: [],
      method: 'demo',
      text_chars: 0,
    };
  }
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${apiBaseUrl}/drafts/autofill`, {
    method: 'POST',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    body: form, // KHÔNG tự đặt Content-Type — trình duyệt phải tự thêm boundary
  });
  if (!res.ok) {
    const rawText = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(rawText, res.status));
  }
  return res.json();
}

export async function exportDraft(draftId, filename, format = 'docx') {
  // format: 'docx' | 'pdf' | 'md'. PDF do LibreOffice tren may chu chuyen tu
  // chinh ban .docx nen bo cuc giong het, khong phai ban dung lai.
  const dinhDang = ['docx', 'pdf', 'md'].includes(format) ? format : 'docx';
  if (useMockBackend) {
    const blob = new Blob(['Bản demo — chỉ xuất tệp khi kết nối backend thật.'], {
      type: 'text/plain;charset=utf-8',
    });
    triggerDownload(blob, filename || `ban-nhap-${draftId}.txt`);
    return;
  }
  const res = await fetch(
    `${apiBaseUrl}/drafts/${toIntOrNull(draftId)}/export?format=${dinhDang}`, {
    method: 'GET',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const rawText = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(rawText, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  triggerDownload(
    blob, filename || (m ? decodeURIComponent(m[1]) : `ban-nhap-${draftId}.${dinhDang}`));
}

// ==================== 12. TỆP: TẢI LÊN / TẢI VỀ THẬT ====================

// POST /files/upload (multipart) — gửi tệp thật, server tự trích văn bản + OCR.
export async function uploadDocument({
  file,
  doc_type = 'other',
  access_level = 'internal',
  client_id,
  matter_id,
  department_id,
  auto_approve = false,
  onProgress,
}) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 400));
    if (onProgress) onProgress(100);
    mockState.stats.cho_duyet_nhan += auto_approve ? 0 : 1;
    mockState.stats.da_duyet_nhan += auto_approve ? 1 : 0;
    return {
      ok: true, document_id: Date.now(), filename: file.name, bytes: file.size,
      note: auto_approve ? 'Đã nạp vào kho.' : 'Đã vào hàng chờ duyệt nhãn.',
    };
  }

  const form = new FormData();
  form.append('file', file);
  form.append('doc_type', doc_type);
  form.append('access_level', access_level);
  form.append('auto_approve', String(Boolean(auto_approve)));
  if (client_id != null) form.append('client_id', String(client_id));
  if (matter_id != null) form.append('matter_id', String(matter_id));
  if (department_id != null) form.append('department_id', String(department_id));

  // XMLHttpRequest để có tiến trình tải lên; KHÔNG tự đặt Content-Type (trình
  // duyệt tự thêm boundary cho multipart).
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBaseUrl}/files/upload`);
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (onProgress && e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* để rơi xuống nhánh lỗi */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(loiPhanHoi(xhr.responseText, xhr.status)));
    };
    xhr.onerror = () => reject(new Error('Không kết nối được máy chủ khi tải tệp lên.'));
    xhr.send(form);
  });
}

// GET /files/{id}/download → tải bản gốc về máy người dùng.
export async function downloadDocument(docId, filename) {
  if (useMockBackend) {
    const blob = new Blob(
      [`Bản demo — nội dung tệp gốc của tài liệu #${docId} sẽ tải về từ máy chủ thật.`],
      { type: 'text/plain' }
    );
    triggerDownload(blob, filename || `tai-lieu-${docId}.txt`);
    return;
  }
  const res = await fetch(`${apiBaseUrl}/files/${docId}/download`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  const tuMayChu = m ? decodeURIComponent(m[1]) : null;
  // Tên các màn hình truyền vào là TIÊU ĐỀ tài liệu, thường KHÔNG có đuôi
  // ("Thư tư vấn mẫu") — lưu ra máy thành file không đuôi thì Windows không
  // biết mở bằng gì. Giữ tiêu đề tiếng Việt cho dễ đọc nhưng mượn đuôi của
  // tên máy chủ trả về.
  const coDuoi = (n) => /\.[A-Za-z0-9]{1,8}$/.test(n || '');
  const duoi = tuMayChu && coDuoi(tuMayChu) ? tuMayChu.match(/\.[A-Za-z0-9]{1,8}$/)[0] : '';
  let ten = filename || tuMayChu || `tai-lieu-${docId}`;
  if (filename && !coDuoi(filename) && duoi) ten = filename + duoi;
  triggerDownload(blob, ten);
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  // Tiêu đề tài liệu có thể chứa dấu gạch chéo ("HĐ 05/2026") — thay đi để
  // trình duyệt không cắt tên file thành thư mục.
  a.download = String(filename || '').replace(/[\\/]+/g, '-');
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ==================== 13. KIỂM TRA PHÁP LÝ & TẠO FILE MẪU ====================

// POST /conversations — tạo hội thoại nội bộ TRƯỚC câu hỏi đầu tiên, để đính
// kèm file trước rồi mới hỏi. `kind` quyết định hội thoại hiện ở cột lịch sử
// nào: 'legal' = tab Kiểm tra pháp lý, 'chat' = tab Hội thoại AI.
export async function createConversation(kind = 'legal') {
  const safeKind = kind === 'chat' ? 'chat' : 'legal';
  if (useMockBackend) {
    // Tao ban ghi THAT trong mockState — khong thi danh sach "phien truoc"
    // cua tab Kiem tra phap ly trong che do gia lap luon trong.
    const stamp = new Date().toLocaleString('vi-VN', {
      day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
    });
    const conv = {
      id: ++mockState.nextConversationId,
      title: `${safeKind === 'legal' ? 'Kiểm tra pháp lý' : 'Cuộc trò chuyện'} ${stamp}`,
      kind: safeKind,
      updated_at: new Date().toISOString().replace('T', ' ').slice(0, 16),
      messages: [],
    };
    mockState.conversations.unshift(conv);
    return { conversation_id: conv.id, kind: safeKind };
  }
  return request(`/conversations?kind=${safeKind}`, { method: 'POST' });
}

// GET /upload/formats — đuôi file máy chủ đọc được. Lấy từ máy chủ thay vì
// chép tay vào giao diện: chép tay là có ngày hộp thoại chặn đúng cái file mà
// máy chủ đọc được (hoặc ngược lại) mà không ai biết vì sao.
export async function getUploadFormats() {
  if (useMockBackend) {
    return {
      extensions: ['.pdf', '.docx', '.doc', '.txt', '.md', '.csv', '.xlsx', '.jpg',
                   '.png', '.eml', '.pptx', '.rtf'],
      max_mb: 50,
    };
  }
  return request('/upload/formats', { method: 'GET' });
}

// POST /upload/extract — file 'dùng xong bỏ' mọi định dạng (.pdf/.docx/ảnh…),
// máy chủ tự trích văn bản + OCR. Không vào kho, tự xoá sau 6 giờ.
export async function uploadExtract({ conversation_id, file }) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 300));
    return { ok: true, mode: 'temp', filename: file.name, chunks: 3,
             temp_file_id: Date.now(), warnings: [], status: 'ok', text_chars: 1234,
             note: 'File dùng xong bỏ — tự xóa sau 6 giờ, không vào kho.' };
  }
  const form = new FormData();
  form.append('conversation_id', String(toIntOrNull(conversation_id)));
  form.append('file', file);
  // KHÔNG tự đặt Content-Type — trình duyệt thêm boundary cho multipart.
  const res = await fetch(`${apiBaseUrl}/upload/extract`, {
    method: 'POST',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    body: form,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  return res.json();
}

// GET /templates/files — danh sách file trong kệ mẫu cho menu "Tạo file mẫu".
export async function listTemplateFiles() {
  if (useMockBackend) {
    return { items: [
      { id: 901, title: 'Hợp đồng lao động mẫu 2026', doc_type: 'mau_hd',
        folder: '3.3 Lao động', fillable: true },
      { id: 902, title: 'Hợp đồng dịch vụ pháp lý mẫu', doc_type: 'mau_hd',
        folder: '3.2 Thương mại', fillable: true },
      { id: 903, title: 'Thư tư vấn mẫu', doc_type: 'thu_mau',
        folder: '5.1 Thư tư vấn mẫu', fillable: false },
    ] };
  }
  return request('/templates/files');
}

// GET /files/{id}/preview — XEM TRƯỚC bản gốc trong tab mới của trình duyệt.
// Phải fetch bằng token rồi mở blob URL (thẻ <a> trần không mang được token).
// Tab được MỞ NGAY trong cú bấm (trước fetch): lần đầu xem file Word máy chủ
// còn phải chạy LibreOffice chuyển PDF, chờ xong mới window.open thì đã ra
// ngoài "user activation" và trình popup-blocker chặn mất.
export async function previewDocument(docId) {
  if (useMockBackend) {
    const blob = new Blob(
      [`Bản demo — bản xem trước của tài liệu #${docId} sẽ mở từ máy chủ thật.`],
      { type: 'text/plain' }
    );
    window.open(URL.createObjectURL(blob), '_blank');
    return;
  }
  const win = window.open('', '_blank');
  try {
    const res = await fetch(`${apiBaseUrl}/files/${docId}/preview`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(loiPhanHoi(text, res.status));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    if (win) {
      win.opener = null;
      win.location = url;
    } else {
      // Popup vẫn bị chặn — mở tại chỗ còn hơn nuốt cú bấm.
      window.location.assign(url);
    }
    // Thu hồi sau khi tab mới kịp nạp — thu ngay là tab trắng.
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    if (win) win.close(); // đừng bỏ lại tab trắng khi máy chủ báo lỗi
    throw err;
  }
}

// GET /files/{id}/preview — bản gốc dưới dạng blob URL để NHÚNG NGAY trong
// khung đối chiếu hai cột (không mở tab mới). Người gọi phải gọi
// URL.revokeObjectURL khi đóng khung, không thì blob nằm lại trong bộ nhớ tab.
export async function previewDocumentBlob(docId) {
  if (useMockBackend) {
    const blob = new Blob(
      [`Bản demo — bản gốc của tài liệu #${docId} sẽ hiện ở đây khi chạy với máy chủ thật.`],
      { type: 'text/plain' }
    );
    return { url: URL.createObjectURL(blob), mime: 'text/plain' };
  }
  const res = await fetch(`${apiBaseUrl}/files/${docId}/preview`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  const blob = await res.blob();
  return { url: URL.createObjectURL(blob), mime: blob.type || '' };
}

// DELETE /temp-files/{id} — gỡ file 'dùng xong bỏ' THẬT trên máy chủ.
// File 'dung xong bo' con han cua mot hoi thoai — de tab Kiem tra phap ly
// mo lai phien cu dung lai dung cac chip dinh kem con dung duoc.
export async function getConversationTempFiles(convId) {
  if (useMockBackend) return { items: [] };
  return request(`/conversations/${convId}/temp-files`, { method: 'GET' });
}

export async function deleteTempFile(tempFileId) {
  if (useMockBackend) return { ok: true };
  return request(`/temp-files/${toIntOrNull(tempFileId)}`, { method: 'DELETE' });
}

// GET /template-fills/{token}/download — tải file mẫu ĐÃ ĐIỀN chủ thể.
export async function downloadTemplateFill(token, filename) {
  if (useMockBackend) {
    const blob = new Blob(['Bản demo — file đã điền sẽ tải về từ máy chủ thật.'],
                          { type: 'text/plain' });
    triggerDownload(blob, filename || 'file-da-dien.txt');
    return;
  }
  const res = await fetch(`${apiBaseUrl}/template-fills/${encodeURIComponent(token)}/download`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  triggerDownload(blob, filename || (m ? decodeURIComponent(m[1]) : 'file-da-dien.docx'));
}

// ==================== BỘ MẪU HỒ SƠ (15/09/2026) ====================
// Nhóm .docx mẫu tải lên từ Quản trị; trong chat chọn bộ (hoặc gọi tên bộ
// trong câu) là AI điền dữ liệu khách vào từng file của bộ.

// GET /bo-mau — bộ mẫu người đang đăng nhập dùng được, kèm file từng bộ.
export async function listBoMau() {
  if (useMockBackend) {
    return { items: [...mockState.boMau], max_bo: 100, max_file_moi_bo: 100, co_quyen_sua: true };
  }
  return request('/bo-mau');
}

// POST /bo-mau {ten, mo_ta, department_id}
export async function createBoMau({ ten, mo_ta, department_id }) {
  if (useMockBackend) {
    const id = Date.now() % 100000;
    mockState.boMau.push({ id, ten, mo_ta: mo_ta || '', department_id: department_id ?? null,
                           active: true, created_at: new Date().toISOString(), so_file: 0, files: [] });
    return { ok: true, id };
  }
  return request('/bo-mau', {
    method: 'POST',
    body: JSON.stringify({ ten, mo_ta: mo_ta || undefined, department_id: department_id ?? null }),
  });
}

// PUT /bo-mau/{id}
export async function updateBoMau(boId, data) {
  if (useMockBackend) {
    const bo = mockState.boMau.find((b) => b.id === toIntOrNull(boId));
    if (bo) Object.assign(bo, { ...data, doi_pham_vi: undefined });
    return { ok: true, changed: Boolean(bo) };
  }
  return request(`/bo-mau/${toIntOrNull(boId)}`, { method: 'PUT', body: JSON.stringify(data) });
}

// DELETE /bo-mau/{id}
export async function deleteBoMau(boId) {
  if (useMockBackend) {
    mockState.boMau = mockState.boMau.filter((b) => b.id !== toIntOrNull(boId));
    return { ok: true };
  }
  return request(`/bo-mau/${toIntOrNull(boId)}`, { method: 'DELETE' });
}

// POST /bo-mau/{id}/files — multipart nhiều file .docx, có tiến trình tải lên.
export async function uploadBoMauFiles({ boId, files, onProgress }) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 300));
    if (onProgress) onProgress(100);
    const bo = mockState.boMau.find((b) => b.id === toIntOrNull(boId));
    const base = bo ? bo.files.length : 0;
    const ket_qua = Array.from(files).map((f, i) => {
      const item = { id: Date.now() + i, ten_file: f.name, thu_tu: base + i + 1,
                     placeholders: ['{{ten_ben_a}}'], so_placeholder: 1, so_ky_tu: 1200 };
      if (bo) { bo.files.push(item); bo.so_file = bo.files.length; }
      return { ok: true, ...item };
    });
    return { ok: true, ket_qua };
  }
  const form = new FormData();
  Array.from(files).forEach((f) => form.append('files', f));
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBaseUrl}/bo-mau/${toIntOrNull(boId)}/files`);
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (onProgress && e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* rơi xuống nhánh lỗi */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(loiPhanHoi(xhr.responseText, xhr.status)));
    };
    xhr.onerror = () => reject(new Error('Không kết nối được máy chủ khi tải tệp lên.'));
    xhr.send(form);
  });
}

// DELETE /bo-mau/{id}/files/{fid}
export async function deleteBoMauFile(boId, fileId) {
  if (useMockBackend) {
    const bo = mockState.boMau.find((b) => b.id === toIntOrNull(boId));
    if (bo) { bo.files = bo.files.filter((f) => f.id !== toIntOrNull(fileId)); bo.so_file = bo.files.length; }
    return { ok: true };
  }
  return request(`/bo-mau/${toIntOrNull(boId)}/files/${toIntOrNull(fileId)}`, { method: 'DELETE' });
}

// GET /bo-mau/{id}/files/{fid}/download — tải bản gốc một file mẫu trong bộ.
export async function downloadBoMauFile(boId, fileId, filename) {
  if (useMockBackend) {
    triggerDownload(new Blob(['Bản demo'], { type: 'text/plain' }), filename || 'mau.txt');
    return;
  }
  const res = await fetch(
    `${apiBaseUrl}/bo-mau/${toIntOrNull(boId)}/files/${toIntOrNull(fileId)}/download`,
    { headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {} }
  );
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  triggerDownload(blob, filename || (m ? decodeURIComponent(m[1]) : 'mau.docx'));
}

// ==================== ĐIỀN CẢ BỘ TỪ TỜ KHAI (18/09/2026) ====================
// Nhân viên tải TỜ KHAI về, điền, tải lên → máy điền vào từng file của bộ rồi
// trả bản xem nhanh ngay trên giao diện.

// GET /bo-mau/{id}/cho-trong — mọi ô {{…}} của bộ (gộp trùng theo khoá).
export async function getBoMauChoTrong(boId) {
  if (useMockBackend) {
    const bo = mockState.boMau.find((b) => b.id === toIntOrNull(boId));
    return {
      bo: { id: toIntOrNull(boId), ten: bo ? bo.ten : 'Bộ mẫu' },
      items: [
        { khoa: 'ten_ben_a', literal: '{{ten_ben_a}}', goi_y: 'Bên A',
          files: ['01 Hop dong.docx'], so_lan: 2 },
      ],
      loi_mau: [],
      so_file: bo ? bo.so_file : 0,
    };
  }
  return request(`/bo-mau/${toIntOrNull(boId)}/cho-trong`);
}

// GET /bo-mau/{id}/to-khai — tải file TỜ KHAI THÔNG TIN (.docx) của bộ.
export async function downloadBoMauToKhai(boId, filename) {
  if (useMockBackend) {
    triggerDownload(new Blob(['Bản demo — tờ khai sẽ tải về từ máy chủ thật.'],
                             { type: 'text/plain' }), filename || 'to-khai.txt');
    return;
  }
  const res = await fetch(`${apiBaseUrl}/bo-mau/${toIntOrNull(boId)}/to-khai`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(loiPhanHoi(text, res.status));
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  triggerDownload(blob, filename || (m ? decodeURIComponent(m[1]) : 'to-khai.docx'));
}

// POST /bo-mau/{id}/dien — multipart: tờ khai đã điền / hồ sơ rời + ô gõ tay.
export async function dienBoMau({ boId, files = [], fileIds = [], giaTri = {},
                                  dungAi = true, onProgress } = {}) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 400));
    if (onProgress) onProgress(100);
    const bo = mockState.boMau.find((b) => b.id === toIntOrNull(boId));
    const dsFile = (bo ? bo.files : []).map((f, i) => ({
      file_id: f.id, ten_file: f.ten_file, ten_ket_qua: f.ten_file,
      token: `mock${i}`, so_thay: 3, loi: null,
      da_dien: [{ literal: '{{ten_ben_a}}', gia_tri: 'Công ty TNHH ABC', so_cho: 1,
                  nguon: 'tờ khai «to-khai.docx»' }],
      con_trong: [],
    }));
    return {
      bo: { id: toIntOrNull(boId), ten: bo ? bo.ten : 'Bộ mẫu' },
      files: dsFile, zip_token: dsFile.length > 1 ? 'mockzip' : null,
      so_o: 1,
      da_dien: [{ khoa: 'ten_ben_a', literal: '{{ten_ben_a}}',
                  gia_tri: 'Công ty TNHH ABC', nguon: 'tờ khai «to-khai.docx»' }],
      con_thieu: [], doc_file: [], loi_mau: [], loi_tai_len: [],
      gia_tri_thua: 0, ghi_chu_ai: '',
    };
  }
  const form = new FormData();
  Array.from(files || []).forEach((f) => form.append('files', f));
  form.append('file_ids', JSON.stringify((fileIds || []).map((x) => Number(x))));
  form.append('gia_tri', JSON.stringify(giaTri || {}));
  form.append('dung_ai', dungAi ? 'true' : 'false');
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBaseUrl}/bo-mau/${toIntOrNull(boId)}/dien`);
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (onProgress && e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* rơi xuống nhánh lỗi */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(loiPhanHoi(xhr.responseText, xhr.status)));
    };
    xhr.onerror = () => reject(new Error('Không kết nối được máy chủ khi tải tệp lên.'));
    xhr.send(form);
  });
}

// POST /ho-so/theo-ban-cu — dựng bộ hồ sơ khách MỚI theo bộ hồ sơ khách CŨ
// (không cần mã chỗ trống; AI đọc hiểu rồi thay thông tin chủ thể).
export async function dienTheoBanCu({ cu = [], moi = [], ghiChu = '', onProgress } = {}) {
  if (useMockBackend) {
    await new Promise((r) => setTimeout(r, 500));
    if (onProgress) onProgress(100);
    return {
      files: Array.from(cu).map((f, i) => ({
        ten_file: f.name, ten_ket_qua: `${f.name} - khach moi.docx`, token: `mockcu${i}`,
        so_thay: 6, loi: null, ghi_chu: '',
        da_thay: [
          { cu: 'CÔNG TY TNHH ABC', moi: 'CÔNG TY CỔ PHẦN XYZ', so_cho: 3 },
          { cu: '0101234567', moi: '0209988776', so_cho: 1 },
        ],
        khong_thay: [{ cu: 'Ông Trần Văn A', ly_do: 'không tìm thấy nguyên văn trong file' }],
      })),
      zip_token: cu.length > 1 ? 'mockcuzip' : null,
      so_file_cu: cu.length,
      truong_doc_duoc: [{ khoa: 'ho_ten', nhan: 'Họ tên', gia_tri: 'Lê Thị B' }],
      chua_thay_duoc: [],
      loi_tai_len: [],
      canh_bao: ['Bộ này được dựng bằng cách thay thông tin khách cũ — hãy đọc TOÀN VĂN từng file.'],
    };
  }
  const form = new FormData();
  Array.from(cu).forEach((f) => form.append('cu', f));
  Array.from(moi).forEach((f) => form.append('moi', f));
  form.append('ghi_chu', ghiChu || '');
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBaseUrl}/ho-so/theo-ban-cu`);
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (onProgress && e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* rơi xuống nhánh lỗi */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(loiPhanHoi(xhr.responseText, xhr.status)));
    };
    xhr.onerror = () => reject(new Error('Không kết nối được máy chủ khi tải tệp lên.'));
    xhr.send(form);
  });
}

// GET /template-fills/{token}/xem — XEM NHANH nội dung file đã điền (không tải về).
export async function xemTemplateFill(token) {
  if (useMockBackend) {
    return { ten_file: 'ban-demo.docx', cat_bot: false,
             doan: ['CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM',
                    'Bên A: Công ty TNHH ABC'] };
  }
  return request(`/template-fills/${encodeURIComponent(token)}/xem`);
}

// GET /template-fills/{token}/preview — bản PDF giữ nguyên định dạng Word.
// Mở tab NGAY trong cú bấm (giống previewDocument) để popup-blocker không chặn.
export async function previewTemplateFill(token) {
  if (useMockBackend) {
    const blob = new Blob(['Bản demo — bản xem trước sẽ mở từ máy chủ thật.'],
                          { type: 'text/plain' });
    window.open(URL.createObjectURL(blob), '_blank');
    return;
  }
  const win = window.open('', '_blank');
  try {
    const res = await fetch(
      `${apiBaseUrl}/template-fills/${encodeURIComponent(token)}/preview`,
      { headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {} }
    );
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(loiPhanHoi(text, res.status));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    if (win) {
      win.opener = null;
      win.location = url;
    } else {
      window.location.assign(url);
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    if (win) win.close();
    throw err;
  }
}

// ---- BỘ HỒ SƠ ĐÃ ĐIỀN: LƯU LẠI ĐỂ MỞ TRONG 7 NGÀY (18/09/2026) ----
// Chỉ lưu con trỏ tới file đã điền (token), không tải file lên lần nữa.

// POST /ho-so-da-luu
export async function luuHoSoDaDien(body = {}) {
  if (useMockBackend) {
    const files = (body.files || []).map((f) => ({ ...f, con: true }));
    const ghi = {
      ma: `${Date.now().toString(16)}${'0'.repeat(32)}`.slice(0, 32),
      ten: body.ten || 'Bộ hồ sơ đã điền',
      kieu: body.kieu || 'bo_mau',
      bo_id: body.bo_id ?? null,
      bo_ten: body.bo_ten || '',
      luc: Date.now() / 1000,
      so_o: body.so_o || 0,
      so_da_dien: (body.da_dien || []).length,
      so_thieu: (body.con_thieu || []).length,
      so_file: files.length,
      so_file_con: files.length,
      con_lai_ngay: 7,
      zip_token: body.zip_token || null,
      zip_con: Boolean(body.zip_token),
      files,
      da_dien: body.da_dien || [],
      con_thieu: body.con_thieu || [],
    };
    mockState.hoSoDaLuu = [ghi, ...(mockState.hoSoDaLuu || [])];
    return ghi;
  }
  return request('/ho-so-da-luu', { method: 'POST', body: JSON.stringify(body) });
}

// GET /ho-so-da-luu
export async function listHoSoDaLuu() {
  if (useMockBackend) {
    return { items: mockState.hoSoDaLuu || [], giu_ngay: 7, toi_da: 50 };
  }
  return request('/ho-so-da-luu');
}

// GET /ho-so-da-luu/{ma}
export async function getHoSoDaLuu(ma) {
  if (useMockBackend) {
    const ghi = (mockState.hoSoDaLuu || []).find((x) => x.ma === ma);
    if (!ghi) throw new Error('Hồ sơ đã lưu không còn.');
    return ghi;
  }
  return request(`/ho-so-da-luu/${encodeURIComponent(ma)}`);
}

// PUT /ho-so-da-luu/{ma}
export async function renameHoSoDaLuu(ma, ten) {
  if (useMockBackend) {
    const ghi = (mockState.hoSoDaLuu || []).find((x) => x.ma === ma);
    if (ghi) ghi.ten = ten;
    return ghi || {};
  }
  return request(`/ho-so-da-luu/${encodeURIComponent(ma)}`, {
    method: 'PUT', body: JSON.stringify({ ten }),
  });
}

// DELETE /ho-so-da-luu/{ma}
export async function deleteHoSoDaLuu(ma) {
  if (useMockBackend) {
    mockState.hoSoDaLuu = (mockState.hoSoDaLuu || []).filter((x) => x.ma !== ma);
    return { ok: true };
  }
  return request(`/ho-so-da-luu/${encodeURIComponent(ma)}`, { method: 'DELETE' });
}
