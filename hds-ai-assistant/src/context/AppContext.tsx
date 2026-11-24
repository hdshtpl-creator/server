import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';
import type {
  User,
  Conversation,
  ChatMessage,
  Note,
  ConversationSummary,
  TempAttachment,
  ServerMessage,
} from '../types';
import * as api from '../api';
import { denTinNhan } from '../utils/chung';
import { ketThucPhien } from '../utils/phien';

const MOCK_MODE_ALLOWED = import.meta.env.DEV || import.meta.env.VITE_ENABLE_MOCK_MODE === 'true';
/** Chỉ máy phát triển mới đổi được địa chỉ backend (A11, 11/11/2026). Ở bản
 *  production giá trị đã lưu từng đè VITE_API_BASE_URL vĩnh viễn: đổi tên miền
 *  là trình duyệt đó không đăng nhập được, cũng không mở được hộp để sửa, và
 *  token đi theo tới bất kỳ URL nào từng nhập. */
const API_URL_EDITABLE = import.meta.env.DEV;
const API_URL_KEY = 'hds_api_base_url';

const docApiBaseUrl = (): string => {
  const macDinh = api.getDefaultApiBaseUrl();
  try {
    if (!API_URL_EDITABLE) {
      localStorage.removeItem(API_URL_KEY); // dọn khoá cũ của các bản trước
      return macDinh;
    }
    return localStorage.getItem(API_URL_KEY) || macDinh;
  } catch {
    return macDinh;
  }
};

/** Giờ hiển thị của tin nhắn cũ. Trước đây cắt "HH:MM" thẳng từ chuỗi máy chủ
 *  — chuỗi đó theo giờ UTC/máy chủ nên lệch múi giờ người xem. Chuỗi không
 *  đọc được thì để trống còn hơn hiện giờ sai. */
const gioTinNhan = (createdAt: string | null | undefined): string => {
  if (!createdAt) return '';
  const d = new Date(createdAt);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
};

interface Toast {
  id: string;
  type: 'success' | 'error' | 'info';
  message: string;
}

interface AppContextType {
  // Xác thực
  token: string | null;
  isAuthenticated: boolean;
  isBootstrapping: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  refreshMe: () => Promise<void>;
  currentUser: User | null;

  // Danh sách người dùng (chỉ admin tải được)
  users: User[];
  reloadUsers: () => Promise<void>;

  // Điều hướng
  activeView: 'chat' | 'legal' | 'drafts' | 'admin';
  setActiveView: (view: 'chat' | 'legal' | 'drafts' | 'admin') => void;
  adminTab: string;
  setAdminTab: (tab: string) => void;

  // Cấu hình kết nối — chỉ đổi được ở bản phát triển (apiBaseUrlEditable).
  // setApiBaseUrl('') = về mặc định VITE_API_BASE_URL.
  apiBaseUrl: string;
  apiBaseUrlEditable: boolean;
  setApiBaseUrl: (url: string) => void;
  isMockMode: boolean;
  setIsMockMode: (enabled: boolean) => void;

  // Giao diện
  isDarkMode: boolean;
  toggleDarkMode: () => void;
  /** Bảng ghi chú bên phải khung chat đang mở. Nhớ theo trình duyệt. */
  ghiChuMo: boolean;
  setGhiChuMo: (mo: boolean) => void;

  // Hội thoại — NHIỀU cuộc trò chuyện như ChatGPT/Claude
  activeConvId: string;
  activeConversation: Conversation | null;
  isHistoryLoading: boolean;
  conversations: ConversationSummary[];
  loadConversations: () => Promise<ConversationSummary[]>;
  newConversation: () => void;
  selectConversation: (serverId: number, jumpToMessageId?: number) => Promise<void>;
  renameConversation: (serverId: number, title: string) => Promise<void>;
  deleteConversation: (serverId: number) => Promise<void>;
  addMessageToConv: (convId: string, msg: ChatMessage) => void;
  updateMessage: (msgId: string, patch: (prev: ChatMessage) => ChatMessage) => void;
  setConvServerId: (convId: string, serverId: number) => void;
  /**
   * Sửa danh sách file đính kèm — dạng hàm cập nhật để nhiều lượt tải lên
   * chạy song song không đè kết quả của nhau.
   *
   * `serverConvId` là mã hội thoại TRÊN MÁY CHỦ, không phải mã cục bộ: một
   * lượt tải file có thể còn đang chạy khi người dùng đã bấm sang cuộc trò
   * chuyện khác, và chip của hồ sơ khách mọc nhầm sang cuộc đang mở là chuyện
   * không chấp nhận được. Mã cục bộ không dùng được cho việc này vì nó tự đổi
   * (new-… → srv-…) ngay khi máy chủ cấp mã.
   */
  setConvAttachments: (
    serverConvId: number,
    update: (prev: TempAttachment[]) => TempAttachment[]
  ) => void;
  /** Khoá mọi lượt gửi mới cho tới khi backend phát sự kiện `done`. */
  isChatStreaming: boolean;
  setChatStreaming: (streaming: boolean) => void;

  // Ghi chú cá nhân trong khung chat
  notes: Note[];
  reloadNotes: () => Promise<void>;
  saveNote: (content: string, sourceMessageId?: number | null) => Promise<Note>;
  removeNote: (id: number) => Promise<void>;

  // Thông báo
  toasts: Toast[];
  showToast: (message: string, type?: 'success' | 'error' | 'info') => void;
  removeToast: (id: string) => void;
}

const AppContext = createContext<AppContextType | null>(null);

const WELCOME_TEXT =
  'Xin chào! Tôi là Trợ lý AI của HDS Law Firm. Hãy đặt câu hỏi pháp lý, hoặc kéo thả tài ' +
  'liệu vào khung chat (hợp đồng, PDF, ảnh chụp giấy tờ — định dạng nào cũng được) để tôi ' +
  'đọc rồi trả lời theo yêu cầu. File đính kèm chỉ dùng trong cuộc trò chuyện này, không ' +
  'vào kho tri thức.';

const welcomeMessage = (): ChatMessage => ({
  id: `welcome-${Date.now()}`,
  sender: 'ai',
  text: WELCOME_TEXT,
  timestamp: new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' }),
});

// Một "cuộc trò chuyện mới" chưa có mã máy chủ (server_id) — mã đó do backend
// cấp ở tin nhắn đầu tiên. Mã cục bộ đổi mỗi lần tạo mới để React dựng lại sạch.
const freshConversation = (): Conversation => ({
  id: `new-${Date.now()}`,
  title: 'Cuộc trò chuyện mới',
  created_at: new Date().toISOString(),
  messages: [welcomeMessage()],
});

/** Chuyển tin nhắn từ server (getChatHistory) sang dạng khung chat. */
const mapServerMessages = (rows: ServerMessage[]): ChatMessage[] =>
  (rows || []).map((m) => ({
    id: `h-${m.id}`,
    sender: m.role === 'user' ? 'user' : 'ai',
    text: m.content,
    timestamp: gioTinNhan(m.created_at),
    serverMessageId: m.id,
    sources: m.evidence ?? m.sources,
    grounding_status: m.grounding_status,
    answer_mode: m.answer_mode,
    ai_soat: m.ai_soat ?? null,
    ai_khac: m.ai_khac ?? null,
  }));

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('hds_access_token'));
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  // Đang khôi phục phiên từ token đã lưu — tránh chớp màn hình đăng nhập khi tải lại trang
  const [isBootstrapping, setIsBootstrapping] = useState<boolean>(() =>
    Boolean(localStorage.getItem('hds_access_token'))
  );

  const [activeView, setActiveView] = useState<'chat' | 'legal' | 'drafts' | 'admin'>('chat');
  const [adminTab, setAdminTab] = useState<string>('overview');

  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(docApiBaseUrl);
  const [isMockMode, setIsMockModeState] = useState<boolean>(
    () => MOCK_MODE_ALLOWED && localStorage.getItem('hds_mock_mode') === '1'
  );

  const [isDarkMode, setIsDarkMode] = useState<boolean>(
    () => localStorage.getItem('hds_theme') === 'dark'
  );
  const [ghiChuMo, setGhiChuMoState] = useState<boolean>(
    () =>
      // Màn hẹp thì bảng phủ kín khung chat: không tự mở lại lúc tải trang.
      localStorage.getItem('hds_ghi_chu_mo') === '1' && window.matchMedia('(min-width: 1280px)').matches
  );
  const setGhiChuMo = useCallback((mo: boolean) => {
    localStorage.setItem('hds_ghi_chu_mo', mo ? '1' : '0');
    setGhiChuMoState(mo);
  }, []);

  const [conversation, setConversation] = useState<Conversation>(freshConversation);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isHistoryLoading, setIsHistoryLoading] = useState(false);
  const [notes, setNotes] = useState<Note[]>([]);
  const [isChatStreaming, setChatStreaming] = useState(false);

  const [toasts, setToasts] = useState<Toast[]>([]);

  /* ---------------- Thông báo ---------------- */

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback(
    (message: string, type: 'success' | 'error' | 'info' = 'info') => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev, { id, type, message }]);
      setTimeout(() => removeToast(id), 5000);
    },
    [removeToast]
  );

  /* ---------------- Giao diện ---------------- */

  useEffect(() => {
    document.documentElement.classList.toggle('dark', isDarkMode);
    localStorage.setItem('hds_theme', isDarkMode ? 'dark' : 'light');
  }, [isDarkMode]);

  const toggleDarkMode = useCallback(() => setIsDarkMode((prev) => !prev), []);

  /* ---------------- Cấu hình kết nối ---------------- */

  const handleSetApiBaseUrl = useCallback((url: string) => {
    if (!API_URL_EDITABLE) return;
    const v = String(url || '').trim();
    const dich = v || api.getDefaultApiBaseUrl();
    setApiBaseUrlState(dich);
    api.setApiBaseUrl(dich);
    try {
      if (v) localStorage.setItem(API_URL_KEY, v);
      else localStorage.removeItem(API_URL_KEY);
    } catch {
      /* trình duyệt chặn storage: vẫn dùng được trong phiên này */
    }
  }, []);

  const handleSetIsMockMode = useCallback((enabled: boolean) => {
    const safeEnabled = MOCK_MODE_ALLOWED && enabled;
    setIsMockModeState(safeEnabled);
    api.setUseMockMode(safeEnabled);
    localStorage.setItem('hds_mock_mode', safeEnabled ? '1' : '0');
  }, []);

  /* ---------------- Xác thực ---------------- */

  const refreshMe = useCallback(async () => {
    const me = await api.getMe();
    if (me) setCurrentUser(me);
  }, []);

  const dangXuat = useCallback((lyDo?: string) => {
    // Cắt lượt stream đang chạy TRƯỚC khi xoá state: sự kiện về muộn của người
    // này không được rơi vào khung chat của người đăng nhập sau (A12).
    ketThucPhien();
    setToken(null);
    setCurrentUser(null);
    setUsers([]);
    api.setAccessToken('');
    setActiveView('chat');
    setConversation(freshConversation());
    setConversations([]);
    setNotes([]);
    setChatStreaming(false);
    showToast(lyDo || 'Đã đăng xuất khỏi hệ thống.', 'info');
  }, [showToast]);

  const logout = useCallback(() => dangXuat(), [dangXuat]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login({ email, password });
    if (!res?.access_token) {
      throw new Error('Máy chủ không trả về mã đăng nhập hợp lệ.');
    }
    // /auth/login chỉ trả id, vai, tên. Quyền duyệt, danh sách chức năng được
    // tick, phòng ban… nằm ở /auth/me — thiếu bước này thì người vừa đăng nhập
    // không thấy tab Quản trị hay chức năng được cấp cho tới khi F5.
    // Hỏi /auth/me TRƯỚC khi đặt token vào state để hồ sơ đầy đủ và token vào
    // cùng một lượt vẽ (api.login đã tự giữ token cho lời gọi này).
    let me: User | null = null;
    try {
      me = await api.getMe();
    } catch {
      /* lùi về phần tối thiểu máy chủ trả kèm lúc đăng nhập */
    }
    const user = me || res.user;
    if (user) setCurrentUser(user);
    setToken(res.access_token);
  }, []);

  // Nạp cấu hình đã lưu vào lớp api ngay khi khởi động
  useEffect(() => {
    api.setApiBaseUrl(apiBaseUrl);
    api.setUseMockMode(MOCK_MODE_ALLOWED && isMockMode);
    if (!MOCK_MODE_ALLOWED) localStorage.removeItem('hds_mock_mode');
    if (token) api.setAccessToken(token);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Lỗi mạng phải fail-closed: báo lỗi và giữ nguyên chế độ dữ liệu.
  // Tuyệt đối không bật Mock Mode vì người dùng có thể nhầm dữ liệu mẫu là thật.
  useEffect(() => {
    api.onMatKetNoi((baseUrl: string) => {
      showToast(
        `Mất kết nối máy chủ tại ${baseUrl}. Hệ thống không chuyển sang dữ liệu giả lập.`,
        'error'
      );
    });
    return () => api.onMatKetNoi(null);
  }, [showToast]);

  // Token hết hạn giữa phiên → về màn đăng nhập ngay, thay vì để mọi thao tác
  // báo lỗi 401 tới khi người dùng tự F5 (A12). api.js chỉ báo khi lời gọi có
  // token và không phải /auth/login, /auth/change-password; đăng xuất xoá token
  // nên loạt 401 cùng lúc phía sau tự im.
  // Chưa có currentUser = đang khôi phục phiên hoặc đang đăng nhập: hai đường
  // đó tự xử lý lỗi /auth/me của mình, báo thêm ở đây là hai toast trùng nhau.
  const currentUserRef = useRef<User | null>(null);
  currentUserRef.current = currentUser;
  useEffect(() => {
    api.onUnauthorized(() => {
      if (!currentUserRef.current) return;
      dangXuat('Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.');
    });
    return () => api.onUnauthorized(null);
  }, [dangXuat]);

  // Máy chủ trả 403 "đang dùng mật khẩu tạm" giữa phiên (quản trị vừa đặt lại
  // mật khẩu) → nạp lại /auth/me; cờ must_change_password bật và App.tsx chỉ
  // còn dựng hộp đổi mật khẩu, không để người dùng đứng giữa loạt lỗi 403.
  useEffect(() => {
    api.onMustChangePassword(() => {
      refreshMe().catch(() => {
        /* /auth/me lỗi thì giữ nguyên — lỗi của lời gọi gốc đã được báo */
      });
    });
    return () => api.onMustChangePassword(null);
  }, [refreshMe]);

  // Khôi phục phiên: có token trong localStorage thì hỏi lại /auth/me.
  // Thiếu bước này, tải lại trang sẽ vào thẳng ứng dụng mà không biết mình là ai.
  useEffect(() => {
    if (!token) {
      setIsBootstrapping(false);
      return;
    }
    if (currentUser) return;

    let cancelled = false;
    (async () => {
      try {
        await refreshMe();
      } catch {
        if (!cancelled) {
          api.setAccessToken('');
          setToken(null);
          showToast('Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.', 'info');
        }
      } finally {
        if (!cancelled) setIsBootstrapping(false);
      }
    })();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const reloadUsers = useCallback(async () => {
    const fetched = await api.getUsers();
    if (Array.isArray(fetched)) setUsers(fetched);
  }, []);

  /* ---------------- Hội thoại (nhiều cuộc, kiểu ChatGPT) ---------------- */

  const activeConversation = conversation;
  const luotMoHoiThoai = useRef(0);

  const loadConversations = useCallback(async (): Promise<ConversationSummary[]> => {
    try {
      const list = await api.listConversations();
      const arr = Array.isArray(list) ? list : [];
      setConversations(arr);
      return arr;
    } catch {
      return [];
    }
  }, []);

  const newConversation = useCallback(() => {
    setConversation(freshConversation());
  }, []);

  const selectConversation = useCallback(
    async (serverId: number, jumpToMessageId?: number) => {
      // Bấm hội thoại A rồi B thật nhanh: phản hồi của A có thể về sau B.
      // Chỉ lượt mở mới nhất được vẽ ra, không thì nội dung A nằm dưới tên B.
      const luot = ++luotMoHoiThoai.current;
      setIsHistoryLoading(true);
      try {
        // File đính kèm còn hạn phải dựng lại cùng lúc với tin nhắn: không có
        // chip thì người dùng tưởng hồ sơ đã rời hội thoại, trong khi máy chủ
        // vẫn đọc nó ở lượt hỏi sau. Lỗi lấy chip không được chặn việc mở
        // hội thoại — mất chip còn hơn mất cả cuộc trao đổi.
        const [res, tf] = await Promise.all([
          api.getChatHistory(serverId),
          api.getConversationTempFiles(serverId).catch(() => ({ items: [] })),
        ]);
        if (luot !== luotMoHoiThoai.current) return;
        const msgs = mapServerMessages(res.messages);
        const attachments: TempAttachment[] = (tf.items || []).map((f) => ({
          id: f.id,
          filename: f.filename,
          chunks: f.chunks,
          status: 'ok',
          warnings: [],
          textChars: 0,
        }));
        setConversations((prev) => {
          const summary = prev.find((c) => c.id === serverId);
          setConversation({
            id: `srv-${serverId}`,
            server_id: serverId,
            title: summary?.title || 'Cuộc trò chuyện',
            created_at: new Date().toISOString(),
            messages: msgs.length ? msgs : [welcomeMessage()],
            attachments,
          });
          return prev;
        });
        // Đợi khung chat dựng xong rồi cuộn tới đúng đoạn
        if (jumpToMessageId) setTimeout(() => denTinNhan(jumpToMessageId), 250);
      } finally {
        if (luot === luotMoHoiThoai.current) setIsHistoryLoading(false);
      }
    },
    []
  );

  const renameConversation = useCallback(async (serverId: number, title: string) => {
    await api.renameConversation(serverId, title);
    setConversations((prev) => prev.map((c) => (c.id === serverId ? { ...c, title } : c)));
    setConversation((c) => (c.server_id === serverId ? { ...c, title } : c));
  }, []);

  const deleteConversation = useCallback(async (serverId: number) => {
    await api.deleteConversation(serverId);
    setConversations((prev) => prev.filter((c) => c.id !== serverId));
    // Đang xem đúng cuộc bị xoá → chuyển về một cuộc mới trống
    setConversation((c) => (c.server_id === serverId ? freshConversation() : c));
  }, []);

  const addMessageToConv = useCallback((_convId: string, msg: ChatMessage) => {
    setConversation((c) => ({ ...c, messages: [...c.messages, msg] }));
  }, []);

  /**
   * Sửa một tin nhắn đã có, tìm theo mã cục bộ.
   *
   * Cần cho câu trả lời chảy dần: mỗi mẩu chữ về là một lần cập nhật đúng tin
   * nhắn đó, thay vì thêm tin nhắn mới. `patch` nhận tin nhắn hiện tại để nối
   * thêm chữ vào phần đã có — dùng dạng hàm nên không bị đè khi nhiều mẩu về
   * dồn dập trong cùng một nhịp dựng hình.
   */
  const updateMessage = useCallback(
    (msgId: string, patch: (prev: ChatMessage) => ChatMessage) => {
      setConversation((c) => ({
        ...c,
        messages: c.messages.map((m) => (m.id === msgId ? patch(m) : m)),
      }));
    },
    []
  );

  // Tin nhắn đầu của "cuộc trò chuyện mới" → backend cấp mã. Ghi mã vào cuộc
  // đang mở, rồi làm mới danh sách để cuộc mới hiện ở cột trái với tiêu đề
  // backend tự đặt từ câu hỏi.
  const setConvServerId = useCallback(
    (_convId: string, serverId: number) => {
      setConversation((c) =>
        c.server_id ? c : { ...c, id: `srv-${serverId}`, server_id: serverId }
      );
      // Làm mới danh sách sau MỖI lượt: cuộc mới xuất hiện, cuộc đang mở nhảy
      // lên đầu (mới hoạt động nhất), và cập nhật tiêu đề backend tự đặt. Không
      // dựa vào cờ đọc-ngay-sau-setState vì updater của React chạy trễ.
      loadConversations().then((list) => {
        const summary = list.find((c) => c.id === serverId);
        if (summary) {
          setConversation((c) =>
            c.server_id === serverId && c.title !== summary.title
              ? { ...c, title: summary.title }
              : c
          );
        }
      });
    },
    [loadConversations]
  );

  const setConvAttachments = useCallback(
    (serverConvId: number, update: (prev: TempAttachment[]) => TempAttachment[]) => {
      setConversation((c) =>
        c.server_id === serverConvId
          ? { ...c, attachments: update(c.attachments || []) }
          : c
      );
    },
    []
  );

  // Nạp lịch sử khung chat bền + ghi chú khi đăng nhập. Nhờ vậy tải lại trang
  // vẫn thấy nguyên mạch trao đổi, và bot hiểu được toàn bộ lịch sử.
  const reloadNotes = useCallback(async () => {
    try {
      const data = await api.getNotes();
      if (Array.isArray(data)) setNotes(data);
    } catch {
      /* im lặng — notes không phải chức năng chặn */
    }
  }, []);

  const saveNote = useCallback(
    async (content: string, sourceMessageId?: number | null): Promise<Note> => {
      const created = (await api.addNote({
        content,
        source_message_id: sourceMessageId ?? null,
      })) as Note;
      setNotes((prev) => [created, ...prev]);
      return created;
    },
    []
  );

  const removeNote = useCallback(async (id: number) => {
    await api.deleteNote(id);
    setNotes((prev) => prev.filter((n) => n.id !== id));
  }, []);

  // Khi đăng nhập: nạp DANH SÁCH hội thoại rồi mở một KHUNG CHAT TRỐNG.
  //
  // KHÔNG tự khôi phục cuộc trò chuyện gần nhất. Nhân viên báo 28/08/2026:
  // máy trong công ty dùng chung, đăng nhập vào là thấy ngay đoạn chat dở của
  // lượt trước — vừa lộ nội dung công việc giữa các nhân sự, vừa cắt ngang
  // mạch làm việc vì phải bấm tạo cuộc mới. Lịch sử KHÔNG mất gì: mọi cuộc cũ
  // vẫn nằm ở cột trái, bấm vào là selectConversation mở lại đầy đủ tin nhắn
  // kèm file đính kèm còn hạn.
  //
  // Đang dùng mật khẩu tạm (must_change_password) thì CHƯA nạp gì: máy chủ trả
  // 403 cho mọi cửa trừ /auth/me và /auth/change-password. Đổi xong, refreshMe()
  // tắt cờ → effect chạy lại và nạp như thường.
  const phaiDoiMatKhau = Boolean(currentUser?.must_change_password);
  useEffect(() => {
    if (!currentUser || phaiDoiMatKhau) return;
    let cancelled = false;
    setIsHistoryLoading(true);
    (async () => {
      try {
        await loadConversations();
        if (cancelled) return;
        setConversation(freshConversation());
      } catch {
        /* giữ màn chào nếu không tải được danh sách hội thoại */
      } finally {
        if (!cancelled) setIsHistoryLoading(false);
      }
    })();
    reloadNotes();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.id, phaiDoiMatKhau]);

  // Giá trị context dựng lại CHỈ khi một phần của nó đổi (G4, 11/11/2026):
  // object mới mỗi lần render là mọi nơi dùng useApp() dựng lại theo, kể cả
  // khi AppProvider render vì lý do không liên quan tới chúng.
  const value = useMemo<AppContextType>(
    () => ({
        token,
        isAuthenticated: Boolean(token),
        isBootstrapping,
        login,
        logout,
        refreshMe,
        currentUser,
        users,
        reloadUsers,
        activeView,
        setActiveView,
        adminTab,
        setAdminTab,
        apiBaseUrl,
        apiBaseUrlEditable: API_URL_EDITABLE,
        setApiBaseUrl: handleSetApiBaseUrl,
        isMockMode,
        setIsMockMode: handleSetIsMockMode,
        isDarkMode,
        toggleDarkMode,
        ghiChuMo,
        setGhiChuMo,
        activeConvId: conversation.id,
        activeConversation,
        isHistoryLoading,
        conversations,
        loadConversations,
        newConversation,
        selectConversation,
        renameConversation,
        deleteConversation,
        addMessageToConv,
        updateMessage,
        setConvServerId,
        setConvAttachments,
        isChatStreaming,
        setChatStreaming,
        notes,
        reloadNotes,
        saveNote,
        removeNote,
        toasts,
        showToast,
        removeToast,
    }),
    [
      token,
      isBootstrapping,
      login,
      logout,
      refreshMe,
      currentUser,
      users,
      reloadUsers,
      activeView,
      setActiveView,
      adminTab,
      setAdminTab,
      apiBaseUrl,
      handleSetApiBaseUrl,
      isMockMode,
      handleSetIsMockMode,
      isDarkMode,
      toggleDarkMode,
      ghiChuMo,
      setGhiChuMo,
      conversation,
      activeConversation,
      isHistoryLoading,
      conversations,
      loadConversations,
      newConversation,
      selectConversation,
      renameConversation,
      deleteConversation,
      addMessageToConv,
      updateMessage,
      setConvServerId,
      setConvAttachments,
      isChatStreaming,
      setChatStreaming,
      notes,
      reloadNotes,
      saveNote,
      removeNote,
      toasts,
      showToast,
      removeToast,
    ]
  );

  return (
    <AppContext.Provider value={value}>
      {children}
    </AppContext.Provider>
  );
};

export const useApp = () => {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp phải được dùng bên trong AppProvider');
  }
  return context;
};
