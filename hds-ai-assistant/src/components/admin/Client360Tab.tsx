import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { Client, Client360Data, Department } from '../../types';
import { MATTER_STATUS_BADGES, DOC_TYPE_LABELS } from '../../constants';
import { ThuMucKhachPanel } from './ThuMucKhachPanel';
import { MasterDataPanel, MasterHanPanel } from './MasterDataPanel';
import {
  Building2,
  History,
  AlertCircle,
  ShieldAlert,
  Lightbulb,
  Briefcase,
  FileText,
  RefreshCw,
  Save,
  Plus,
  Users2,
  CalendarClock,
  Loader2,
  Search,
  ArrowDownUp,
  Eye,
  Download,
  Lock,
  HardDrive,
} from 'lucide-react';
import { inputClass } from '../../utils/chung';

const selectClass =
  'px-3 py-2 border border-slate-300 dark:border-slate-700 rounded-xl bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 text-xs font-bold focus:ring-2 focus:ring-hds-blue focus:outline-none disabled:opacity-60 transition-colors';

type SortMode = 'code_asc' | 'code_desc' | 'name_asc';

const SORT_OPTIONS: { value: SortMode; label: string }[] = [
  { value: 'code_asc', label: 'Mã khách: nhỏ → lớn' },
  { value: 'code_desc', label: 'Mã khách: lớn → nhỏ' },
  { value: 'name_asc', label: 'Tên khách: A → Z' },
];

// Mã khách trong kho phần lớn là SỐ ('9', '712', '1729') nên so sánh chuỗi
// thuần sẽ xếp '1729' trước '9'. numeric:true đọc cụm chữ số như số thật.
const compareCode = (a: string, b: string) =>
  (a || '').localeCompare(b || '', 'vi', { numeric: true, sensitivity: 'base' });

// Bỏ dấu để gõ 'vinapharma' vẫn ra 'Vinapharma', gõ 'co phan' ra 'Cổ phần'.
const boDau = (s: string) =>
  (s || '')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase();

export const Client360Tab: React.FC = () => {
  const { showToast, currentUser } = useApp();
  // Thư mục trong kho là cây thật trên máy chủ (mọi khách) — cùng cửa quyền
  // với thẻ Kho tài liệu: admin hoặc người được cấp quyền duyệt.
  const canReview = Boolean(
    currentUser && (currentUser.role === 'admin' || currentUser.can_review)
  );
  // 'ho_so': khách đã học (CSDL) · 'thu_muc': mọi thư mục khách trên đĩa, kể
  // cả trống — để thấy vì sao một khách chưa có trong hồ sơ 360°.
  const [cheDo, setCheDo] = useState<'ho_so' | 'thu_muc' | 'han'>('ho_so');
  const [clients, setClients] = useState<Client[]>([]);
  const [selectedClientId, setSelectedClientId] = useState<string>('');
  const [data360, setData360] = useState<Client360Data | null>(null);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoading360, setIsLoading360] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<number | null>(null);

  // Ô tìm tên khách và thứ tự của danh sách chọn khách
  const [clientQuery, setClientQuery] = useState('');
  const [sortMode, setSortMode] = useState<SortMode>('code_asc');

  // Ghi chú bổ sung (nối thêm) và hai trường ghi đè
  const [historyNote, setHistoryNote] = useState('');
  const [issuesNote, setIssuesNote] = useState('');
  const [warnings, setWarnings] = useState('');
  const [suggestions, setSuggestions] = useState('');

  // Phòng phụ trách (F-17): chỉ admin / Ban QT đổi được (PATCH /clients/{id}).
  // Quyền mở hồ sơ khách đi theo phòng này — xem dòng giải thích dưới ô chọn.
  const canEditDept = currentUser?.role === 'admin' || currentUser?.role === 'ban_qt';
  const [departments, setDepartments] = useState<Department[]>([]);
  // '' = chưa gán; còn lại là id phòng dạng chuỗi (giá trị của <select>).
  const [deptDraft, setDeptDraft] = useState('');
  const [savingDept, setSavingDept] = useState(false);

  const sortedClients = useMemo(() => {
    const list = [...clients];
    if (sortMode === 'name_asc') {
      list.sort((a, b) => (a.name || '').localeCompare(b.name || '', 'vi'));
    } else {
      list.sort((a, b) => compareCode(a.code, b.code));
      if (sortMode === 'code_desc') list.reverse();
    }
    return list;
  }, [clients, sortMode]);

  const matchedClients = useMemo(() => {
    const q = boDau(clientQuery.trim());
    if (!q) return sortedClients;
    return sortedClients.filter(
      (c) => boDau(c.name).includes(q) || boDau(c.code).includes(q)
    );
  }, [sortedClients, clientQuery]);

  // Gõ tìm mà khách đang xem rớt khỏi kết quả thì ô chọn sẽ trống trơn trong
  // khi hồ sơ bên dưới vẫn là của họ. Ghim khách đang xem lên đầu danh sách
  // thay vì tự nhảy sang khách khác — nhảy là kéo theo một lượt tải hồ sơ
  // mới sau mỗi phím gõ.
  const optionClients = useMemo(() => {
    const current = clients.find((c) => String(c.id) === selectedClientId);
    if (!current || matchedClients.some((c) => c.id === current.id)) {
      return matchedClients.map((c) => ({ client: c, ghim: false }));
    }
    return [
      { client: current, ghim: true },
      ...matchedClients.map((c) => ({ client: c, ghim: false })),
    ];
  }, [matchedClients, clients, selectedClientId]);

  const handlePreview = async (docId: number) => {
    try {
      await api.previewDocument(docId);
    } catch (err: any) {
      showToast(err?.message || 'Không mở được bản xem trước.', 'error');
    }
  };

  const handleDownload = async (docId: number, title: string) => {
    setDownloadingId(docId);
    try {
      await api.downloadDocument(docId, title);
    } catch (err: any) {
      showToast(err?.message || 'Không tải được tệp gốc.', 'error');
    } finally {
      setDownloadingId(null);
    }
  };

  const fetchClientsList = async () => {
    setIsLoadingList(true);
    try {
      const list = await api.getClients();
      setClients(list);
    } catch (err: any) {
      showToast(err?.message || 'Lỗi khi tải danh sách khách hàng', 'error');
    } finally {
      setIsLoadingList(false);
    }
  };

  const luotTai360 = useRef(0);

  const fetch360Detail = async (id: string) => {
    if (!id) return;
    // Chọn khách A rồi B thật nhanh: phản hồi của A về sau sẽ đổ cảnh báo và
    // gợi ý của A vào form, mà nút Lưu lại ghi theo khách B đang chọn.
    // Chỉ lượt tải mới nhất được đưa lên màn hình.
    const luot = ++luotTai360.current;
    setIsLoading360(true);
    setDetailError(null);
    try {
      const res = await api.getClient360(Number(id));
      if (luot !== luotTai360.current) return;
      setData360(res);
      setHistoryNote('');
      setIssuesNote('');
      setWarnings(res.profile?.warnings || '');
      setSuggestions(res.profile?.suggestions || '');
    } catch (err: any) {
      if (luot !== luotTai360.current) return;
      const msg = err?.message || 'Lỗi khi tải hồ sơ khách hàng 360°';
      setDetailError(msg);
      setData360(null);
      showToast(msg, 'error');
    } finally {
      if (luot === luotTai360.current) setIsLoading360(false);
    }
  };

  useEffect(() => {
    fetchClientsList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!canEditDept) return;
    api
      .getDepartments()
      .then((list) => setDepartments(Array.isArray(list) ? list : []))
      .catch(() => setDepartments([]));
  }, [canEditDept]);

  /** Mã phòng đang gán của khách đang xem. Máy chủ cũ chưa trả department_id
   *  thì dò theo tên phòng — vẫn hơn hiện "chưa gán" sai sự thật. */
  const currentDeptId = useMemo<number | null>(() => {
    const c = data360?.client;
    if (!c) return null;
    if (typeof c.department_id === 'number') return c.department_id;
    const ten = (c.department_name ?? c.department ?? '').trim();
    if (!ten) return null;
    return departments.find((d) => d.name === ten)?.id ?? null;
  }, [data360, departments]);

  const currentDeptName = data360
    ? data360.client.department_name ??
      data360.client.department ??
      departments.find((d) => d.id === currentDeptId)?.name ??
      null
    : null;

  useEffect(() => {
    setDeptDraft(currentDeptId != null ? String(currentDeptId) : '');
  }, [currentDeptId, data360?.client.id]);

  const deptChanged = deptDraft !== (currentDeptId != null ? String(currentDeptId) : '');

  const handleSaveDept = async () => {
    if (!data360 || !canEditDept || !deptChanged) return;
    const clientId = data360.client.id;
    setSavingDept(true);
    try {
      const res = await api.updateClientDepartment(clientId, deptDraft ? Number(deptDraft) : null);
      const depId = res?.department_id ?? null;
      const depName =
        res?.department_name ?? departments.find((d) => d.id === depId)?.name ?? null;
      setData360((prev) =>
        prev && prev.client.id === clientId
          ? {
              ...prev,
              client: {
                ...prev.client,
                department_id: depId,
                department_name: depName,
                department: depName,
              },
            }
          : prev
      );
      setClients((prev) =>
        prev.map((c) =>
          c.id === clientId
            ? { ...c, department_id: depId, department_name: depName, department: depName }
            : c
        )
      );
      showToast('Đã cập nhật phòng phụ trách.', 'success');
    } catch (err: any) {
      showToast(err?.message || 'Không cập nhật được phòng phụ trách.', 'error');
    } finally {
      setSavingDept(false);
    }
  };

  // Chọn sẵn khách đầu tiên THEO THỨ TỰ ĐANG HIỂN THỊ, không theo thứ tự API
  // trả về — nếu không, danh sách xếp theo mã mà hồ sơ mở sẵn lại là khách
  // khác với dòng đầu.
  useEffect(() => {
    if (!selectedClientId && sortedClients.length > 0) {
      setSelectedClientId(String(sortedClients[0].id));
    }
  }, [sortedClients, selectedClientId]);

  useEffect(() => {
    if (selectedClientId) fetch360Detail(selectedClientId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedClientId]);

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClientId) return;

    if (!historyNote.trim() && !issuesNote.trim() && !warnings.trim() && !suggestions.trim()) {
      showToast('Chưa có nội dung nào để cập nhật.', 'error');
      return;
    }

    setIsSubmitting(true);
    try {
      // Lưu theo khách ĐANG HIỆN trên form, không theo ô chọn: trong lúc hồ sơ
      // khách mới còn đang tải, form vẫn là nội dung của khách trước.
      await api.updateClientProfile(data360?.client?.id ?? Number(selectedClientId), {
        history_note: historyNote.trim() || undefined,
        issues_note: issuesNote.trim() || undefined,
        warnings: warnings.trim() || undefined,
        suggestions: suggestions.trim() || undefined,
      });
      showToast('Đã cập nhật hồ sơ khách hàng 360°.', 'success');
      await fetch360Detail(selectedClientId);
    } catch (err: any) {
      showToast(err?.message || 'Lỗi khi cập nhật hồ sơ khách hàng', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const blocks = data360
    ? [
        {
          title: 'Lịch sử vụ việc và quan hệ hợp tác',
          icon: History,
          text: data360.profile?.history,
          empty: 'Chưa ghi nhận lịch sử tư vấn.',
          accent: 'text-hds-blue dark:text-blue-400',
        },
        {
          title: 'Vấn đề pháp lý tồn đọng',
          icon: AlertCircle,
          text: data360.profile?.issues,
          empty: 'Chưa ghi nhận vướng mắc cần xử lý.',
          accent: 'text-amber-700 dark:text-amber-400',
        },
        {
          title: 'Cảnh báo rủi ro và thời hiệu',
          icon: ShieldAlert,
          text: data360.profile?.warnings,
          empty: 'Hiện không có cảnh báo thời hiệu.',
          accent: 'text-hds-red dark:text-red-400',
        },
        {
          title: 'Gợi ý phương án và chiến lược',
          icon: Lightbulb,
          text: data360.profile?.suggestions,
          empty: 'Chưa có gợi ý chiến lược bổ sung.',
          accent: 'text-hds-green dark:text-emerald-400',
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      {/* Tiêu đề và ô chọn khách hàng */}
      <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4">
        <div className="space-y-3">
          <div>
            <p className="text-sm text-slate-600 dark:text-slate-400 max-w-xl">
              {cheDo === 'ho_so'
                ? 'Tổng hợp lịch sử tư vấn, vấn đề tồn đọng, cảnh báo thời hiệu và gợi ý phương án pháp lý'
                : cheDo === 'han'
                  ? 'Mốc hạn của mọi khách bạn được xem, lấy từ bảng Master Data của từng khách'
                  : 'Mọi thư mục khách trong kho trên máy chủ, kể cả thư mục trống, và nhãn học của từng tệp'}
            </p>
          </div>
          <div
            role="tablist"
            aria-label="Cách xem hồ sơ khách"
            className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 p-0.5 text-xs font-bold"
          >
            <button
              type="button"
              role="tab"
              aria-selected={cheDo === 'ho_so'}
              onClick={() => setCheDo('ho_so')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors ${
                cheDo === 'ho_so'
                  ? 'bg-white dark:bg-slate-900 text-hds-navy dark:text-blue-300 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100'
              }`}
            >
              <Users2 className="w-3.5 h-3.5" />
              Khách đã học ({clients.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={cheDo === 'thu_muc'}
              onClick={() => setCheDo('thu_muc')}
              disabled={!canReview}
              title={canReview ? undefined : 'Cần quyền duyệt tài liệu để xem thư mục kho'}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
                cheDo === 'thu_muc'
                  ? 'bg-white dark:bg-slate-900 text-hds-navy dark:text-blue-300 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100'
              }`}
            >
              <HardDrive className="w-3.5 h-3.5" />
              Thư mục trong kho
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={cheDo === 'han'}
              onClick={() => setCheDo('han')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors ${
                cheDo === 'han'
                  ? 'bg-white dark:bg-slate-900 text-hds-navy dark:text-blue-300 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100'
              }`}
            >
              <CalendarClock className="w-3.5 h-3.5" />
              Hạn sắp tới
            </button>
          </div>
        </div>

        {cheDo === 'ho_so' && (
        <div className="w-full lg:w-auto space-y-2">
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            {/* Ô tìm tên khách — lọc ngay danh sách chọn bên dưới, không gọi
                máy chủ, nên gõ tới đâu thấy tới đó. */}
            <div className="relative flex-1 lg:w-64">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={clientQuery}
                onChange={(e) => setClientQuery(e.target.value)}
                disabled={isLoadingList || clients.length === 0}
                placeholder="Tìm tên hoặc mã khách…"
                aria-label="Tìm khách hàng"
                className="w-full pl-9 pr-3 py-2 text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 dark:text-slate-100 rounded-xl focus:ring-2 focus:ring-hds-blue focus:outline-none disabled:opacity-60 transition-colors"
              />
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <ArrowDownUp className="w-4 h-4 text-slate-400 shrink-0" />
              <select
                value={sortMode}
                onChange={(e) => setSortMode(e.target.value as SortMode)}
                disabled={isLoadingList || clients.length === 0}
                aria-label="Sắp xếp danh sách khách hàng"
                className={`${selectClass} flex-1 sm:flex-none`}
              >
                {SORT_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Building2 className="w-4 h-4 text-slate-400 shrink-0" />
            <select
              value={selectedClientId}
              onChange={(e) => setSelectedClientId(e.target.value)}
              disabled={isLoadingList || clients.length === 0}
              aria-label="Chọn khách hàng"
              className={`${selectClass} flex-1 lg:w-80`}
            >
              {clients.length === 0 && <option value="">Không có khách hàng nào</option>}
              {clients.length > 0 && optionClients.length === 0 && (
                <option value={selectedClientId}>Không có khách nào khớp từ khoá</option>
              )}
              {optionClients.map(({ client: c, ghim }) => (
                <option key={c.id} value={String(c.id)}>
                  [{c.code}] {c.name}
                  {ghim ? ' — đang xem' : ''}
                </option>
              ))}
            </select>
            <button
              onClick={() => fetch360Detail(selectedClientId)}
              disabled={!selectedClientId}
              className="p-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-xl transition-colors shrink-0 disabled:opacity-50"
              title="Tải lại hồ sơ"
              aria-label="Tải lại hồ sơ"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading360 ? 'animate-spin' : ''}`} />
            </button>
          </div>

          <p className="text-xs text-slate-500 dark:text-slate-400 text-right">
            {clientQuery.trim()
              ? `${matchedClients.length}/${clients.length} khách khớp từ khoá`
              : `${clients.length} khách hàng`}
          </p>
        </div>
        )}
      </div>

      {cheDo === 'han' ? (
        <MasterHanPanel
          onMoHoSo={(id) => {
            setSelectedClientId(String(id));
            setCheDo('ho_so');
          }}
        />
      ) : cheDo === 'thu_muc' ? (
        <ThuMucKhachPanel
          onMoHoSo={(id) => {
            setSelectedClientId(String(id));
            setCheDo('ho_so');
          }}
        />
      ) : isLoadingList && !data360 ? null : clients.length === 0 ? (
        <div className="bg-white dark:bg-slate-900 rounded-2xl p-12 text-center border border-slate-200 dark:border-slate-800 space-y-2">
          <Users2 className="w-10 h-10 text-slate-300 dark:text-slate-600 mx-auto" />
          <p className="font-semibold text-slate-700 dark:text-slate-300">
            Chưa có khách hàng nào bạn được phép xem
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
            Ngoài Ban Quản trị, mỗi người chỉ thấy khách hàng thuộc phòng ban của mình.
          </p>
        </div>
      ) : isLoading360 ? (
        <div className="bg-white dark:bg-slate-900 rounded-2xl p-12 text-center text-slate-500 dark:text-slate-400 gap-2 text-sm flex items-center justify-center border border-slate-200 dark:border-slate-800">
          <RefreshCw className="w-5 h-5 animate-spin text-hds-navy dark:text-blue-400" />
          <span>Đang truy xuất hồ sơ 360°…</span>
        </div>
      ) : detailError ? (
        <div className="bg-white dark:bg-slate-900 rounded-2xl p-10 text-center border border-slate-200 dark:border-slate-800 space-y-3">
          <ShieldAlert className="w-10 h-10 text-hds-red mx-auto" />
          <h3 className="font-bold text-slate-800 dark:text-slate-100">Không mở được hồ sơ này</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">{detailError}</p>
        </div>
      ) : data360 ? (
        <div className="space-y-6">
          {/* Thẻ thông tin khách hàng */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1.5 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="bg-hds-navy text-white dark:bg-blue-900 font-bold px-2 py-0.5 rounded text-xs">
                    {data360.client.code}
                  </span>
                  <span className="text-xs text-slate-500 dark:text-slate-400 font-mono">ID: {data360.client.id}</span>
                </div>
                <h3 className="text-xl font-bold break-words text-slate-900 dark:text-white">{data360.client.name}</h3>
                {/* Phòng phụ trách — quyết định AI mở hồ sơ khách cho ai. */}
                <div className="space-y-1 pt-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                    <Building2 className="w-3.5 h-3.5 shrink-0" />
                    <span className="font-semibold">Phòng phụ trách:</span>
                    {canEditDept ? (
                      <>
                        <select
                          value={deptDraft}
                          onChange={(e) => setDeptDraft(e.target.value)}
                          disabled={savingDept}
                          aria-label="Phòng phụ trách khách hàng"
                          className="max-w-full sm:max-w-xs h-8 px-2 rounded-lg bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-100 text-xs font-semibold disabled:opacity-60"
                        >
                          <option value="">— Chưa gán (mọi phòng nội bộ xem được) —</option>
                          {departments.map((d) => (
                            <option key={d.id} value={String(d.id)}>
                              {d.name}
                            </option>
                          ))}
                          {/* Phòng đang gán mà danh sách phòng chưa tải được /
                              không có — vẫn giữ một dòng để ô chọn không nói sai. */}
                          {currentDeptId != null &&
                            !departments.some((d) => d.id === currentDeptId) && (
                              <option value={String(currentDeptId)}>
                                {currentDeptName || `Phòng #${currentDeptId}`}
                              </option>
                            )}
                        </select>
                        <button
                          type="button"
                          onClick={() => void handleSaveDept()}
                          disabled={!deptChanged || savingDept}
                          className="nut nut-chinh"
                        >
                          {savingDept ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : (
                            <Save className="w-3 h-3" />
                          )}
                          Lưu
                        </button>
                      </>
                    ) : (
                      <span>{currentDeptName || 'Chưa gán (mọi phòng nội bộ xem được)'}</span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 leading-snug max-w-xl">
                    Khách đã gán phòng: chỉ trưởng bộ phận / chuyên viên của phòng đó (và Ban QT)
                    mở được hồ sơ. Chưa gán: mọi trưởng bộ phận và chuyên viên nội bộ mở được.
                  </p>
                </div>
              </div>

              <div className="flex gap-3 text-xs text-slate-900 dark:text-white shrink-0">
                <div className="text-center px-3">
                  <div className="text-2xl font-bold">{data360.matters.length}</div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Vụ việc</div>
                </div>
                <div className="w-px bg-slate-200 dark:bg-slate-700" />
                <div className="text-center px-3">
                  <div className="text-2xl font-bold">{data360.documents.length}</div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Tài liệu</div>
                </div>
              </div>
            </div>
          </div>

          {/* Bốn khối trí tuệ hồ sơ */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {blocks.map((block, idx) => {
              const Icon = block.icon;
              return (
                <div
                  key={block.title}
                  className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-3"
                >
                  <div
                    className="flex items-center gap-2 font-bold text-sm text-slate-900 dark:text-slate-100 pb-2 border-b border-slate-100 dark:border-slate-800"
                  >
                    <Icon className={`w-4 h-4 shrink-0 ${block.accent}`} />
                    <h4>
                      {idx + 1}. {block.title}
                    </h4>
                  </div>
                  <p
                    className={`text-xs whitespace-pre-line leading-relaxed min-h-[60px] ${
                      block.text
                        ? 'text-slate-700 dark:text-slate-300'
                        : 'text-slate-500 dark:text-slate-400 italic'
                    }`}
                  >
                    {block.text || block.empty}
                  </p>
                </div>
              );
            })}
          </div>

          {/* Master Data khách (04/12/2026) */}
          <MasterDataPanel clientId={data360.client.id} />

          {/* Danh sách vụ việc */}
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
            <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
              <Briefcase className="w-4 h-4 text-hds-navy dark:text-blue-400" />
              <h4 className="font-bold text-sm text-slate-900 dark:text-slate-100">
                Vụ việc liên quan ({data360.matters.length})
              </h4>
            </div>

            {data360.matters.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400 text-center py-4">
                Chưa có vụ việc nào được ghi nhận cho khách hàng này.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs min-w-[720px]">
                  <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-bold">
                    <tr>
                      <th scope="col" className="p-3">Mã và tên vụ việc</th>
                      <th scope="col" className="p-3">Loại</th>
                      <th scope="col" className="p-3">Trạng thái</th>
                      <th scope="col" className="p-3">Hạn xử lý</th>
                      <th scope="col" className="p-3">Ngày mở</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {data360.matters.map((m) => {
                      const status = MATTER_STATUS_BADGES[m.status];
                      // Cảnh báo khi hạn xử lý đã qua mà vụ việc chưa hoàn thành
                      const isOverdue =
                        m.deadline && m.status !== 'hoan_thanh' && new Date(m.deadline) < new Date();

                      return (
                        <tr
                          key={m.id}
                          className="hover:bg-hds-soft/60 dark:hover:bg-slate-800/50 transition-colors"
                        >
                          <td className="p-3 font-semibold text-slate-900 dark:text-slate-100">
                            <div className="break-words">{m.title}</div>
                            {m.code && (
                              <span className="text-xs text-slate-500 dark:text-slate-400 font-mono">
                                {m.code}
                              </span>
                            )}
                          </td>
                          <td className="p-3 text-slate-600 dark:text-slate-400">
                            {m.type || m.matter_type || '—'}
                          </td>
                          <td className="p-3">
                            <span
                              className={`text-xs font-bold px-2 py-0.5 rounded-full border whitespace-nowrap ${
                                status?.badge ||
                                'bg-slate-100 text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-300'
                              }`}
                            >
                              {status?.label || m.status}
                            </span>
                          </td>
                          <td className="p-3 font-mono whitespace-nowrap">
                            {m.deadline ? (
                              <span
                                className={`inline-flex items-center gap-1 ${
                                  isOverdue
                                    ? 'text-hds-red dark:text-red-400 font-bold'
                                    : 'text-slate-500 dark:text-slate-400'
                                }`}
                                title={isOverdue ? 'Đã quá hạn xử lý' : undefined}
                              >
                                {isOverdue && <CalendarClock className="w-3 h-3" />}
                                {m.deadline}
                              </span>
                            ) : (
                              <span className="text-slate-500 dark:text-slate-400">—</span>
                            )}
                          </td>
                          <td className="p-3 text-slate-500 dark:text-slate-400 font-mono whitespace-nowrap">
                            {m.opened_at || '—'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Tài liệu của khách hàng */}
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
            <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
              <FileText className="w-4 h-4 text-hds-navy dark:text-blue-400" />
              <h4 className="font-bold text-sm text-slate-900 dark:text-slate-100">
                Kho văn bản và giấy tờ ({data360.documents.length})
              </h4>
            </div>

            {data360.documents.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400 text-center py-4">
                Chưa có tài liệu nào trong hồ sơ khách hàng này.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs min-w-[820px]">
                  <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-bold">
                    <tr>
                      <th scope="col" className="p-3">Tên tài liệu</th>
                      <th scope="col" className="p-3">Loại</th>
                      <th scope="col" className="p-3">Tóm tắt</th>
                      <th scope="col" className="p-3">Ngày nạp</th>
                      <th scope="col" className="p-3 text-right">Bản gốc</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {data360.documents.map((doc) => {
                      // Backend đã che tên và tắt has_file cho tài liệu ngoài
                      // quyền; can_open vắng mặt (bản cũ) thì coi như mở được
                      // và để máy chủ tự chặn ở /files/{id}.
                      const canOpen = doc.can_open !== false;
                      const hasFile = canOpen && doc.has_file !== false;
                      const lyDo = !canOpen
                        ? 'Tài khoản chưa có quyền mở tài liệu này'
                        : 'Tài liệu nạp từ hội thoại — không có tệp gốc để mở';

                      return (
                        <tr
                          key={doc.id}
                          className="hover:bg-hds-soft/60 dark:hover:bg-slate-800/50 transition-colors"
                        >
                          <td className="p-3 font-semibold text-slate-900 dark:text-slate-100 break-words max-w-xs">
                            {doc.title}
                          </td>
                          <td className="p-3 text-slate-600 dark:text-slate-400 whitespace-nowrap">
                            {DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type}
                          </td>
                          <td className="p-3 text-slate-600 dark:text-slate-400 max-w-sm leading-relaxed">
                            {doc.summary || '—'}
                          </td>
                          <td className="p-3 text-slate-500 dark:text-slate-400 font-mono whitespace-nowrap">
                            {doc.created_at}
                          </td>
                          <td className="p-3 text-right whitespace-nowrap">
                            {hasFile ? (
                              <>
                                <button
                                  onClick={() => handlePreview(doc.id)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 mr-1.5 bg-hds-soft dark:bg-slate-800 text-hds-navy dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-slate-700 font-bold rounded-lg border border-blue-200 dark:border-slate-700 text-xs transition-colors"
                                  title="Mở bản gốc ngay trong trình duyệt"
                                >
                                  <Eye className="w-3 h-3" />
                                  <span>Xem</span>
                                </button>
                                <button
                                  onClick={() => handleDownload(doc.id, doc.title)}
                                  disabled={downloadingId === doc.id}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 bg-hds-soft dark:bg-slate-800 text-hds-navy dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-slate-700 font-bold rounded-lg border border-blue-200 dark:border-slate-700 text-xs disabled:opacity-50 transition-colors"
                                  title="Tải bản gốc về máy"
                                >
                                  {downloadingId === doc.id ? (
                                    <Loader2 className="w-3 h-3 animate-spin" />
                                  ) : (
                                    <Download className="w-3 h-3" />
                                  )}
                                  <span>Tải về</span>
                                </button>
                              </>
                            ) : (
                              <span
                                className="inline-flex items-center gap-1 text-slate-500 dark:text-slate-400 text-xs font-semibold"
                                title={lyDo}
                              >
                                <Lock className="w-3 h-3" />
                                <span>{canOpen ? 'Không có tệp gốc' : 'Chưa có quyền mở'}</span>
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Cập nhật hồ sơ */}
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
            <div className="flex items-center gap-2 pb-2 border-b border-slate-100 dark:border-slate-800 text-slate-900 dark:text-slate-100 font-bold text-sm">
              <Plus className="w-4 h-4 text-hds-navy dark:text-blue-400" />
              <h4>Cập nhật hồ sơ 360°</h4>
            </div>

            <form onSubmit={handleUpdateProfile} className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="history-note"
                    className="block font-semibold text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Bổ sung lịch sử{' '}
                    <span className="font-normal text-slate-500 dark:text-slate-400">(nối thêm vào nội dung cũ)</span>
                  </label>
                  <input
                    id="history-note"
                    type="text"
                    value={historyNote}
                    onChange={(e) => setHistoryNote(e.target.value)}
                    placeholder="Sự kiện hợp tác mới…"
                    className={inputClass}
                  />
                </div>

                <div>
                  <label
                    htmlFor="issues-note"
                    className="block font-semibold text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Bổ sung vấn đề{' '}
                    <span className="font-normal text-slate-500 dark:text-slate-400">(nối thêm vào nội dung cũ)</span>
                  </label>
                  <input
                    id="issues-note"
                    type="text"
                    value={issuesNote}
                    onChange={(e) => setIssuesNote(e.target.value)}
                    placeholder="Vướng mắc phát sinh mới…"
                    className={inputClass}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="warnings-field"
                    className="block font-semibold text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Cảnh báo rủi ro{' '}
                    <span className="font-normal text-slate-500 dark:text-slate-400">(ghi đè toàn bộ)</span>
                  </label>
                  <textarea
                    id="warnings-field"
                    rows={3}
                    value={warnings}
                    onChange={(e) => setWarnings(e.target.value)}
                    placeholder="Mốc thời hiệu khởi kiện, rủi ro pháp lý…"
                    className={`${inputClass} resize-y`}
                  />
                </div>

                <div>
                  <label
                    htmlFor="suggestions-field"
                    className="block font-semibold text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Gợi ý chiến lược{' '}
                    <span className="font-normal text-slate-500 dark:text-slate-400">(ghi đè toàn bộ)</span>
                  </label>
                  <textarea
                    id="suggestions-field"
                    rows={3}
                    value={suggestions}
                    onChange={(e) => setSuggestions(e.target.value)}
                    placeholder="Lộ trình đàm phán, phương án xử lý…"
                    className={`${inputClass} resize-y`}
                  />
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="px-5 py-2.5 bg-hds-navy hover:bg-hds-navy-light text-white font-bold rounded-xl shadow-sm flex items-center gap-2 transition-colors disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Đang lưu…</span>
                    </>
                  ) : (
                    <>
                      <Save className="w-4 h-4" />
                      <span>Lưu hồ sơ</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
};
