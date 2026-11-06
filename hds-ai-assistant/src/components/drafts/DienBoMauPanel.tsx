import { xacNhan } from '../common/XacNhan';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as api from '../../api';
import { useApp } from '../../context/AppContext';
import type { BoMau, BoMauChoTrong, BoMauDienResult, BoMauFileDaDien } from '../../types';
import {
  AlertTriangle,
  Check,
  CheckSquare,
  Download,
  Eye,
  FileDown,
  FileText,
  Loader2,
  Package,
  Save,
  Search,
  Sparkles,
  Square,
  Upload,
  X,
} from 'lucide-react';

/**
 * Điền CẢ BỘ HỒ SƠ từ một tờ khai (18/09/2026).
 *
 * Ba bước đúng như nhân viên làm tay: tải tờ khai → điền → tải lên. Máy đối
 * chiếu mã chỗ trống {{…}} rồi điền vào từng file .docx của bộ, giữ nguyên
 * định dạng gốc, và cho XEM NHANH ngay tại chỗ trước khi tải về.
 *
 * Nhận cả file "tổng hợp thông tin" có sẵn trong bộ (nhân viên gõ đè lên chỗ
 * trống) và hồ sơ rời (CCCD, giấy phép) — hồ sơ rời chỉ dùng cho bước AI đoán
 * các ô còn trống, và giá trị AI đoán luôn mang cờ ⚠.
 */
interface Props {
  bo: BoMau;
  /** Đóng panel (nút Huỷ của modal cha). */
  onClose?: () => void;
  /** Vừa lưu xong — cột "Bộ hồ sơ đã điền" bên trái nạp lại. */
  onSaved?: () => void;
}

const DINH_DANG = '.docx,.pdf,.doc,.txt,.md,.jpg,.jpeg,.png,.webp,.tif,.tiff,.bmp';

const CACH_DOC: Record<string, string> = {
  to_khai: 'đọc như TỜ KHAI (bảng mã chỗ trống → giá trị)',
  ban_da_dien: 'đọc như BẢN SAO FILE MẪU đã gõ đè',
  van_ban: 'chỉ lấy nội dung làm ngữ cảnh cho AI',
  loi: 'không đọc được',
};

export const DienBoMauPanel: React.FC<Props> = ({ bo, onClose, onSaved }) => {
  const { showToast } = useApp();
  const [choTrong, setChoTrong] = useState<BoMauChoTrong[]>([]);
  const [loiMau, setLoiMau] = useState<Array<{ ten_file: string; loi: string }>>([]);
  const [dangNap, setDangNap] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [fileIds, setFileIds] = useState<number[]>([]);        // rỗng = cả bộ
  const [giaTri, setGiaTri] = useState<Record<string, string>>({});
  const [dungAi, setDungAi] = useState(true);
  const [timO, setTimO] = useState('');
  const [moGoTay, setMoGoTay] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tienTrinh, setTienTrinh] = useState(0);
  const [ketQua, setKetQua] = useState<BoMauDienResult | null>(null);
  const [xem, setXem] = useState<{ ten: string; doan: string[]; cat_bot: boolean } | null>(null);
  const [xemBusy, setXemBusy] = useState<string | null>(null);
  const [tenLuu, setTenLuu] = useState('');
  const [luuBusy, setLuuBusy] = useState(false);
  const [daLuu, setDaLuu] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let alive = true;
    setDangNap(true);
    api
      .getBoMauChoTrong(bo.id)
      .then((res) => {
        if (!alive) return;
        setChoTrong(Array.isArray(res.items) ? res.items : []);
        setLoiMau(Array.isArray(res.loi_mau) ? res.loi_mau : []);
      })
      .catch((err: any) => {
        if (alive) showToast(err?.message || 'Không đọc được chỗ trống của bộ.', 'error');
      })
      .finally(() => {
        if (alive) setDangNap(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bo.id]);

  const caBo = fileIds.length === 0;
  const daChon = (id: number) => caBo || fileIds.includes(id);
  const toggleFile = (id: number) => {
    const tatCa = bo.files.map((f) => f.id);
    const hienTai = caBo ? tatCa : fileIds;
    const tiep = hienTai.includes(id) ? hienTai.filter((x) => x !== id) : [...hienTai, id];
    setFileIds(tiep.length === tatCa.length ? [] : tiep);
  };
  const soFileChon = caBo ? bo.files.length : fileIds.length;

  const oLoc = useMemo(() => {
    const q = timO.trim().toLowerCase();
    if (!q) return choTrong;
    return choTrong.filter(
      (o) => o.literal.toLowerCase().includes(q) || (o.goi_y || '').toLowerCase().includes(q)
    );
  }, [choTrong, timO]);

  const soOGoTay = Object.values(giaTri).filter((v) => (v || '').trim()).length;

  /** Giá trị máy bóc được ở lượt vừa rồi — hiện sẵn trong ô để soát và sửa.
   *  Giữ riêng với `giaTri` (phần người dùng tự gõ) để lần chạy sau máy vẫn
   *  bóc lại từ file và báo đúng nguồn của từng ô. */
  const tuMay = useMemo(() => {
    const m: Record<string, string> = {};
    (ketQua?.da_dien || []).forEach((o) => {
      m[o.khoa] = o.gia_tri;
    });
    return m;
  }, [ketQua]);
  const nguonCua = useMemo(() => {
    const m: Record<string, string> = {};
    (ketQua?.da_dien || []).forEach((o) => {
      m[o.khoa] = o.nguon;
    });
    return m;
  }, [ketQua]);
  const giaTriHienTai = (khoa: string) => giaTri[khoa] ?? tuMay[khoa] ?? '';

  /** Ô gom theo MỤC của phiếu để nhân viên đọc theo khối, không phải một
   *  danh sách 124 dòng phẳng. */
  const theoMuc = (ds: BoMauChoTrong[]) => {
    const nhom = new Map<string, BoMauChoTrong[]>();
    ds.forEach((o) => {
      const key = (o.muc || '').trim() || 'Khác';
      if (!nhom.has(key)) nhom.set(key, []);
      nhom.get(key)!.push(o);
    });
    return Array.from(nhom.entries());
  };

  const oTheoKhoa = useMemo(() => {
    const m: Record<string, BoMauChoTrong> = {};
    choTrong.forEach((o) => {
      m[o.khoa] = o;
    });
    return m;
  }, [choTrong]);

  /** Thêm tệp vừa chọn vào danh sách.
   *
   *  Nhận MẢNG File chứ không nhận FileList: FileList là vật sống của ô
   *  input, `input.value = ''` (đặt ngay sau handler để chọn lại đúng tệp đó
   *  vẫn nổ change) làm rỗng nó, mà React đọc tham số này bên trong updater —
   *  chạy sau handler. Đó là lỗi "chọn file xong không thấy gì" (18/09/2026).
   */
  const themFile = (ds: File[]) => {
    if (!ds.length) return;
    setFiles((truoc) => {
      const gop = [...truoc];
      ds.forEach((f) => {
        if (!gop.some((x) => x.name === f.name && x.size === f.size)) gop.push(f);
      });
      return gop.slice(0, 10);
    });
  };

  /** Ba file mẫu có nhiều chỗ trống nhất — thường là phiếu thông tin của bộ. */
  const fileNhieuO = useMemo(
    () => [...bo.files].filter((f) => f.so_placeholder >= 3)
      .sort((a, b) => b.so_placeholder - a.so_placeholder).slice(0, 3),
    [bo.files]
  );

  const taiFileMau = async (fileId: number, ten: string) => {
    try {
      await api.downloadBoMauFile(bo.id, fileId, ten);
    } catch (err: any) {
      showToast(err?.message || 'Không tải được file mẫu.', 'error');
    }
  };

  const taiToKhai = async () => {
    try {
      await api.downloadBoMauToKhai(bo.id, `To khai - ${bo.ten}.docx`);
    } catch (err: any) {
      showToast(err?.message || 'Không tải được tờ khai.', 'error');
    }
  };

  const chay = async () => {
    if (busy) return;
    setBusy(true);
    setTienTrinh(0);
    try {
      const res = await api.dienBoMau({
        boId: bo.id,
        files,
        fileIds,
        giaTri: Object.fromEntries(
          Object.entries(giaTri).filter(([, v]) => (v || '').trim())
        ),
        dungAi,
        onProgress: setTienTrinh,
      });
      setKetQua(res);
      // Lượt điền mới ra file mới: bản đã lưu trước đó không còn ứng với màn
      // hình này nữa, phải bấm Lưu lại.
      setDaLuu(false);
      setTenLuu((truoc) => truoc || `${bo.ten} — ${new Date().toLocaleDateString('vi-VN')}`);
      const xong = (res.files || []).filter((f) => f.token).length;
      showToast(`Đã điền ${xong}/${(res.files || []).length} file.`, xong ? 'success' : 'error');
    } catch (err: any) {
      showToast(err?.message || 'Không điền được bộ hồ sơ.', 'error');
    } finally {
      setBusy(false);
      setTienTrinh(0);
    }
  };

  const xemNhanh = async (f: BoMauFileDaDien) => {
    if (!f.token) return;
    setXemBusy(f.token);
    try {
      const res = await api.xemTemplateFill(f.token);
      setXem({ ten: res.ten_file || f.ten_file, doan: res.doan || [], cat_bot: !!res.cat_bot });
    } catch (err: any) {
      showToast(err?.message || 'Không xem nhanh được file này.', 'error');
    } finally {
      setXemBusy(null);
    }
  };

  const taiFile = async (token: string | null, ten: string, soTrong = 0) => {
    if (!token) return;
    if (
      soTrong > 0 &&
      !(await xacNhan(
        `«${ten}» còn ${soTrong} chỗ trống chưa có dữ liệu — file tải về sẽ hiện nguyên ` +
          'các ô {{…}} ở những chỗ đó.\n\nVẫn tải về?',
        { nutXacNhan: 'Vẫn tải về' }
      ))
    ) {
      return;
    }
    try {
      await api.downloadTemplateFill(token, ten);
    } catch (err: any) {
      showToast(err?.message || 'Không tải được file.', 'error');
    }
  };

  const xemPdf = async (token: string | null) => {
    if (!token) return;
    try {
      await api.previewTemplateFill(token);
    } catch (err: any) {
      // 409 = máy chủ chưa có LibreOffice; xem nhanh dạng chữ vẫn dùng được.
      showToast(err?.message || 'Không mở được bản PDF.', 'error');
    }
  };

  const soDaDien = ketQua?.da_dien?.length || 0;
  const soThieu = ketQua?.con_thieu?.length || 0;

  /** Lưu kết quả để mở lại trong 7 ngày (không nhân bản file, chỉ ghi con
   *  trỏ tới các token vừa tạo). */
  const luuLai = async () => {
    if (!ketQua || luuBusy) return;
    const files = (ketQua.files || [])
      .filter((f) => f.token)
      .map((f) => ({
        token: f.token as string,
        ten_file: f.ten_file,
        ten_ket_qua: f.ten_ket_qua || f.ten_file,
        so_trong: f.con_trong.length,
      }));
    if (!files.length) {
      showToast('Chưa có file nào điền xong để lưu.', 'error');
      return;
    }
    // Thiếu dữ liệu vẫn được lưu — nhưng phải biết mình đang lưu bản dở.
    if (
      soThieu > 0 &&
      !(await xacNhan(
        `Bộ này còn ${soThieu} ô chưa có dữ liệu — file lưu lại vẫn hiện nguyên ` +
          'các ô {{…}} ở những chỗ đó.\n\nVẫn lưu bản dở này?',
        { nutXacNhan: 'Vẫn lưu' }
      ))
    ) {
      return;
    }
    setLuuBusy(true);
    try {
      await api.luuHoSoDaDien({
        ten: tenLuu.trim() || bo.ten,
        kieu: 'bo_mau',
        bo_id: bo.id,
        bo_ten: bo.ten,
        files,
        zip_token: ketQua.zip_token,
        so_o: ketQua.so_o,
        da_dien: ketQua.da_dien || [],
        con_thieu: ketQua.con_thieu || [],
      });
      setDaLuu(true);
      showToast('Đã lưu — mở lại ở cột «Bộ hồ sơ đã điền» bên trái (giữ 7 ngày).',
                'success');
      onSaved?.();
    } catch (err: any) {
      showToast(err?.message || 'Không lưu được bộ hồ sơ.', 'error');
    } finally {
      setLuuBusy(false);
    }
  };

  const oNhap = (o: BoMauChoTrong, vien: 'thuong' | 'thieu' = 'thuong') => (
    <label key={o.khoa} className="space-y-1" title={`Mã ô: ${o.literal}`}>
      <span className="block text-xs font-semibold text-slate-700 dark:text-slate-200 truncate">
        {o.goi_y || o.literal}
      </span>
      <input
        value={giaTriHienTai(o.khoa)}
        placeholder={`Ví dụ: điền ${(o.goi_y || '').toLowerCase() || 'thông tin'}…`}
        onChange={(e) => setGiaTri((truoc) => ({ ...truoc, [o.khoa]: e.target.value }))}
        className={`w-full px-2 py-1.5 rounded-lg border text-xs outline-none focus:ring-2 focus:ring-hds-blue dark:bg-slate-900 ${
          vien === 'thieu'
            ? 'border-amber-200 dark:border-amber-800'
            : 'border-slate-200 dark:border-slate-700'
        }`}
      />
      {nguonCua[o.khoa] && !(o.khoa in giaTri) && (
        <span className="block text-xs text-slate-500 dark:text-slate-400 truncate">
          nguồn: {nguonCua[o.khoa]}
        </span>
      )}
    </label>
  );

  return (
    <div className="space-y-4">
      <div className="p-3 rounded-xl border border-hds-navy/30 dark:border-blue-900 bg-hds-soft dark:bg-slate-800/60">
        <p className="text-xs font-bold text-hds-navy dark:text-blue-200 flex items-center gap-1.5">
          <Package className="w-4 h-4 text-hds-gold" /> Điền bộ hồ sơ «{bo.ten}» — {bo.files.length} file .docx
        </p>
        <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
          Tải <b>tờ khai thông tin</b> về, điền một lần rồi tải lên — máy chép giá trị vào
          đúng chỗ trống của <b>từng file</b> trong bộ và giữ nguyên định dạng Word. Tải
          lên chính file “tổng hợp thông tin” của bộ (đã gõ đè lên các ô) cũng được.
        </p>
      </div>

      {/* BƯỚC 1 — tờ khai */}
      <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-700">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-bold text-slate-700 dark:text-slate-300">
              Bước 1 · Tờ khai thông tin
            </p>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
              {dangNap
                ? 'Đang đọc các ô thông tin của bộ…'
                : choTrong.length
                ? `Bộ này có ${choTrong.length} ô thông tin (các chỗ trống trùng nhau đã gộp làm một).`
                : 'Các file mẫu trong bộ chưa có chỗ trống dạng {{TÊN_Ô}} — hãy mở file Word, đặt chỗ trống rồi tải lại vào bộ.'}
            </p>
          </div>
          <button
            type="button"
            onClick={taiToKhai}
            disabled={dangNap || !choTrong.length}
            className="shrink-0 px-3 py-2 rounded-xl border border-hds-navy text-hds-navy dark:text-blue-300 dark:border-blue-700 text-xs font-bold flex items-center gap-1.5 hover:bg-hds-soft dark:hover:bg-slate-800 disabled:opacity-40"
          >
            <FileDown className="w-3.5 h-3.5" /> Tải tờ khai (.docx)
          </button>
        </div>
        {loiMau.length > 0 && (
          <p className="mt-2 text-xs text-hds-red">
            Không mở được: {loiMau.map((l) => `«${l.ten_file}» (${l.loi})`).join('; ')}
          </p>
        )}
        {fileNhieuO.length > 0 && (
          <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Hoặc dùng luôn <b>phiếu sẵn có của bộ</b>: tải file mẫu về, gõ đè lên các
              chỗ trống rồi tải lên ở bước 2 — máy so với bản gốc để lấy giá trị.
            </p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {fileNhieuO.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => taiFileMau(f.id, f.ten_file)}
                  className="px-2 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center gap-1 hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <FileDown className="w-3 h-3" /> {f.ten_file}
                  <span className="text-slate-500 dark:text-slate-400">({f.so_placeholder} ô)</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* BƯỚC 2 — tải lên */}
      <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-700">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-bold text-slate-700 dark:text-slate-300">
              Bước 2 · Tải tờ khai đã điền lên
            </p>
            <p className="mt-0.5 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
              Nhận tối đa 10 file: tờ khai đã điền, bản sao file mẫu đã gõ đè, hoặc hồ sơ rời
              (CCCD, giấy phép, CV) để AI đoán nốt các ô còn trống.
            </p>
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={DINH_DANG}
            className="sr-only"
            onChange={(e) => {
              const chon = Array.from(e.target.files || []);   // chụp TRƯỚC khi reset
              e.target.value = '';
              if (!chon.length) return;
              const cu = files.length;
              themFile(chon);
              if (cu + chon.length > 10) {
                showToast('Mỗi lượt tối đa 10 file — các file dư đã bị bỏ.', 'info');
              }
            }}
          />
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            disabled={busy}
            className="shrink-0 px-3 py-2 rounded-xl bg-hds-navy text-hds-gold text-xs font-bold flex items-center gap-1.5 hover:bg-hds-navy-light disabled:opacity-40"
          >
            <Upload className="w-3.5 h-3.5" /> Chọn file
          </button>
        </div>
        {files.length > 0 && (
          <ul className="mt-2 space-y-1">
            {files.map((f) => (
              <li
                key={`${f.name}-${f.size}`}
                className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-50 dark:bg-slate-800 text-xs"
              >
                <FileText className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                <span className="flex-1 truncate">{f.name}</span>
                <span className="text-slate-500 dark:text-slate-400">{Math.max(1, Math.round(f.size / 1024))} KB</span>
                <button
                  type="button"
                  aria-label={`Bỏ ${f.name}`}
                  onClick={() => setFiles((truoc) => truoc.filter((x) => x !== f))}
                  className="text-slate-500 dark:text-slate-400 hover:text-hds-red"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <label className="mt-2 flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={dungAi}
            onChange={(e) => setDungAi(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            <b>Cho AI đoán các ô còn trống</b> từ hồ sơ rời đã tải lên. Giá trị AI đoán được
            đánh dấu ⚠ trong bảng đối chiếu — vẫn phải soát lại. Bỏ chọn nếu muốn hoàn toàn
            tất định (chỉ lấy đúng những gì đã gõ trong tờ khai).
          </span>
        </label>
      </div>

      {/* Chọn file trong bộ + gõ tay */}
      <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-700">
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs font-bold text-slate-700 dark:text-slate-300">
            File cần điền ({soFileChon}/{bo.files.length})
          </p>
          <button
            type="button"
            onClick={() => setFileIds([])}
            className="text-xs text-hds-navy dark:text-blue-300 hover:underline"
          >
            Chọn cả bộ
          </button>
        </div>
        <ul className="mt-1.5 max-h-40 overflow-y-auto space-y-0.5">
          {bo.files.map((f) => (
            <li key={f.id}>
              <button
                type="button"
                onClick={() => toggleFile(f.id)}
                className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-800 text-left"
              >
                {daChon(f.id) ? (
                  <CheckSquare className="w-3.5 h-3.5 text-hds-navy dark:text-blue-300 shrink-0" />
                ) : (
                  <Square className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                )}
                <span className="flex-1 truncate">{f.ten_file}</span>
                <span className="text-xs text-slate-500 dark:text-slate-400 shrink-0">
                  {f.so_placeholder > 0 ? `${f.so_placeholder} chỗ trống` : 'không có {{…}}'}
                </span>
              </button>
            </li>
          ))}
        </ul>

        <button
          type="button"
          onClick={() => setMoGoTay((v) => !v)}
          className="mt-2 text-xs font-semibold text-hds-navy dark:text-blue-300 hover:underline"
        >
          {moGoTay ? 'Ẩn phần gõ tay' : `Gõ tay từng ô (${choTrong.length} ô${soOGoTay ? `, đã gõ ${soOGoTay}` : ''})`}
        </button>
        {moGoTay && (
          <div className="mt-2">
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-50 dark:bg-slate-800">
              <Search className="w-3.5 h-3.5 text-slate-400" />
              <input
                value={timO}
                onChange={(e) => setTimO(e.target.value)}
                placeholder="Tìm ô theo mã hoặc nội dung…"
                className="flex-1 bg-transparent text-xs outline-none"
              />
            </div>
            <div className="mt-2 max-h-72 overflow-y-auto space-y-3">
              {theoMuc(oLoc).map(([muc, ds]) => (
                <div key={muc}>
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-1">
                    {muc}
                  </p>
                  <div className="grid sm:grid-cols-2 gap-2">{ds.map((o) => oNhap(o))}</div>
                </div>
              ))}
              {!oLoc.length && (
                <p className="text-xs text-slate-500 dark:text-slate-400">Không có ô nào khớp.</p>
              )}
            </div>
          </div>
        )}
      </div>

      <button
        type="button"
        onClick={chay}
        disabled={busy || !bo.files.length || soFileChon === 0}
        className="w-full px-4 py-2.5 rounded-xl bg-hds-navy text-hds-gold text-xs font-bold flex items-center justify-center gap-2 disabled:opacity-50"
      >
        {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
        {busy
          ? tienTrinh > 0 && tienTrinh < 100
            ? `Đang tải lên ${tienTrinh}%…`
            : 'Đang điền từng file…'
          : `Điền ${soFileChon} file của bộ`}
      </button>

      {/* KẾT QUẢ */}
      {ketQua && (
        <div className="space-y-3">
          <div className="p-3 rounded-xl border border-emerald-200 dark:border-emerald-900 bg-emerald-50/60 dark:bg-emerald-950/30">
            <p className="text-xs font-bold text-emerald-900 dark:text-emerald-200">
              Đã điền {(ketQua.files || []).filter((f) => f.token).length}/{(ketQua.files || []).length} file
              · {soDaDien}/{ketQua.so_o} ô có dữ liệu
            </p>
            {soThieu > 0 && (
              <p className="mt-1 text-xs font-bold text-amber-800 dark:text-amber-300">
                ⚠ Còn {soThieu} ô chưa có dữ liệu — những chỗ đó trong file vẫn là ô trống
                <span className="font-mono"> {'{{…}}'}</span>. Điền nốt ở khung màu vàng bên dưới
                rồi bấm <b>Điền lại</b> trước khi gửi ra ngoài.
              </p>
            )}
            {(ketQua.doc_file || []).length > 0 && (
              <ul className="mt-1.5 space-y-0.5">
                {ketQua.doc_file.map((d, i) => (
                  <li key={`${d.ten_file}-${i}`} className="text-xs text-emerald-900/80 dark:text-emerald-200/80">
                    «{d.ten_file}»: {CACH_DOC[d.cach] || d.cach}
                    {d.cach === 'ban_da_dien' && d.mau ? ` — khớp mẫu «${d.mau}»` : ''}
                    {d.so_o ? ` → lấy được ${d.so_o} ô` : ''}
                    {d.loi ? ` — ${d.loi}` : ''}
                  </li>
                ))}
              </ul>
            )}
            {ketQua.gia_tri_thua > 0 && (
              <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">
                Bỏ qua {ketQua.gia_tri_thua} ô không thuộc bộ này (có thể là tờ khai của bộ khác).
              </p>
            )}
            {ketQua.ghi_chu_ai && (
              <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">
                Ghi chú của AI: {ketQua.ghi_chu_ai}
              </p>
            )}
            {(ketQua.loi_tai_len || []).map((l) => (
              <p key={l.ten_file} className="mt-1 text-xs text-hds-red">
                «{l.ten_file}»: {l.loi}
              </p>
            ))}
          </div>

          <ul className="space-y-1.5">
            {(ketQua.files || []).map((f) => (
              <li
                key={f.file_id}
                className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-700"
              >
                <div className="flex items-center gap-2">
                  <FileText className="w-4 h-4 text-slate-400 shrink-0" />
                  <span className="flex-1 text-xs font-semibold truncate">{f.ten_file}</span>
                  {f.token ? (
                    <>
                      <button
                        type="button"
                        onClick={() => xemNhanh(f)}
                        className="px-2 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-bold flex items-center gap-1 hover:bg-slate-100 dark:hover:bg-slate-800"
                        title="Xem nhanh nội dung ngay tại đây"
                      >
                        {xemBusy === f.token ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : (
                          <Eye className="w-3 h-3" />
                        )}
                        Xem nhanh
                      </button>
                      <button
                        type="button"
                        onClick={() => xemPdf(f.token)}
                        className="px-2 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-bold hover:bg-slate-100 dark:hover:bg-slate-800"
                        title="Mở bản PDF giữ nguyên định dạng Word (cần LibreOffice trên máy chủ)"
                      >
                        PDF
                      </button>
                      <button
                        type="button"
                        onClick={() => taiFile(f.token, f.ten_ket_qua || f.ten_file, f.con_trong.length)}
                        className="px-2 py-1 rounded-lg bg-hds-navy text-hds-gold text-xs font-bold flex items-center gap-1"
                      >
                        <Download className="w-3 h-3" /> Tải
                      </button>
                    </>
                  ) : (
                    <span className="text-xs text-hds-red">{f.loi || 'không tạo được'}</span>
                  )}
                </div>
                {f.token && (
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Đã thay {f.so_thay} chỗ
                    {f.con_trong.length > 0 && (
                      <>
                        {' · '}
                        <span className="text-amber-700 dark:text-amber-300">
                          còn trống: {f.con_trong.slice(0, 6).join(', ')}
                          {f.con_trong.length > 6 ? ` … (+${f.con_trong.length - 6})` : ''}
                        </span>
                      </>
                    )}
                  </p>
                )}
              </li>
            ))}
          </ul>

          {soDaDien > 0 && (
            <details className="p-3 rounded-xl border border-slate-200 dark:border-slate-700">
              <summary className="text-xs font-bold text-slate-700 dark:text-slate-300 cursor-pointer">
                Bảng đối chiếu {soDaDien} ô đã điền — soát và sửa tại đây
              </summary>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Sửa ô nào thì bấm <b>Điền lại</b> ở dưới; giá trị bạn gõ luôn thắng giá trị
                máy bóc được.
              </p>
              <div className="mt-2 max-h-64 overflow-y-auto space-y-3">
                {theoMuc(
                  ketQua.da_dien
                    .map((o) => oTheoKhoa[o.khoa])
                    .filter(Boolean) as BoMauChoTrong[]
                ).map(([muc, ds]) => (
                  <div key={muc}>
                    <p className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-1">
                      {muc}
                    </p>
                    <div className="grid sm:grid-cols-2 gap-2">{ds.map((o) => oNhap(o))}</div>
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={chay}
                disabled={busy}
                className="mt-2 px-3 py-2 rounded-xl border border-hds-navy text-hds-navy dark:text-blue-300 dark:border-blue-700 text-xs font-bold flex items-center gap-1.5 disabled:opacity-40"
              >
                {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Điền lại với giá trị vừa sửa
              </button>
            </details>
          )}

          {soThieu > 0 && (
            <div className="p-3 rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50/60 dark:bg-amber-950/30">
              <p className="text-xs font-bold text-amber-900 dark:text-amber-200 flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" /> {soThieu} ô chưa có dữ liệu — điền tại đây rồi
                bấm lại
              </p>
              <div className="mt-2 max-h-64 overflow-y-auto space-y-3">
                {theoMuc(ketQua.con_thieu).map(([muc, ds]) => (
                  <div key={muc}>
                    <p className="text-xs font-bold uppercase tracking-wide text-amber-800/70 dark:text-amber-300/70 mb-1">
                      {muc}
                    </p>
                    <div className="grid sm:grid-cols-2 gap-2">
                      {ds.map((o) => oNhap(o, 'thieu'))}
                    </div>
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={chay}
                disabled={busy || soOGoTay === 0}
                className="mt-2 px-3 py-2 rounded-xl bg-hds-navy text-hds-gold text-xs font-bold flex items-center gap-1.5 disabled:opacity-40"
              >
                {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Điền lại với thông tin vừa bổ sung
              </button>
            </div>
          )}

          {/* THANH LƯU — dính đáy: kết quả dài, cuộn mãi mới thấy nút thì
              coi như không có nút. */}
          <div className="sticky bottom-0 -mx-1 px-1 pt-2 pb-2 bg-white/95 dark:bg-slate-900/95 backdrop-blur border-t border-slate-200 dark:border-slate-800">
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={tenLuu}
                onChange={(e) => {
                  setTenLuu(e.target.value);
                  setDaLuu(false);
                }}
                placeholder="Tên hồ sơ để tìm lại (ví dụ: ĐKKD — Công ty An Phát)"
                className="flex-1 min-w-[180px] px-2.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 dark:bg-slate-900 text-xs outline-none focus:ring-2 focus:ring-hds-blue"
              />
              <button
                type="button"
                onClick={luuLai}
                disabled={luuBusy}
                className="px-3 py-2 rounded-xl bg-hds-navy text-hds-gold text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                title="Giữ bộ này lại để mở ở cột trái trong 7 ngày"
              >
                {luuBusy ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : daLuu ? (
                  <Check className="w-3.5 h-3.5" />
                ) : (
                  <Save className="w-3.5 h-3.5" />
                )}
                {daLuu ? 'Đã lưu · lưu lại' : 'Lưu bộ hồ sơ'}
              </button>
              {ketQua.zip_token && (
                <button
                  type="button"
                  onClick={() =>
                    taiFile(
                      ketQua.zip_token,
                      `${bo.ten} - da dien.zip`,
                      (ketQua.files || []).reduce((n, f) => n + f.con_trong.length, 0)
                    )
                  }
                  className="px-3 py-2 rounded-xl border border-hds-navy text-hds-navy dark:text-blue-300 dark:border-blue-700 text-xs font-bold flex items-center gap-1.5 hover:bg-hds-soft dark:hover:bg-slate-800"
                >
                  <Package className="w-3.5 h-3.5" /> Tải cả bộ (.zip)
                </button>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {daLuu
                ? 'Đã lưu. Mở lại ở cột «Bộ hồ sơ đã điền» bên trái — không phải điền lại từ đầu.'
                : 'Lưu để mở lại ở cột trái trong 7 ngày; đóng cửa sổ mà chưa lưu là mất dấu bộ này.'}
            </p>
          </div>

          <p className="text-xs text-slate-500 dark:text-slate-400">
            Văn bản sẽ gửi ra ngoài — hãy <b>rà toàn văn</b> từng file (tên bên, con số, ngày
            tháng, điều khoản) trước khi dùng. File kết quả là <b>của riêng bạn</b> (người khác
            không mở được) và <b>tự xoá sau 7 ngày</b>, không vào kho tri thức.
          </p>
        </div>
      )}

      {onClose && (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            Đóng
          </button>
        </div>
      )}

      {/* XEM NHANH */}
      {xem && (
        <div
          className="fixed inset-0 z-[60] bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setXem(null)}
          role="presentation"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-3xl max-h-[85vh] flex flex-col bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl"
          >
            <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3">
              <h4 className="text-sm font-bold truncate">Xem nhanh · {xem.ten}</h4>
              <button type="button" onClick={() => setXem(null)} aria-label="Đóng">
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <div className="p-5 overflow-y-auto space-y-1.5 font-serif text-[13px] leading-relaxed">
              {xem.doan.map((d, i) => (
                <p
                  key={i}
                  className={
                    d.includes('{{')
                      ? 'text-amber-700 dark:text-amber-300'
                      : 'text-slate-800 dark:text-slate-200'
                  }
                >
                  {d}
                </p>
              ))}
              {xem.cat_bot && (
                <p className="pt-2 text-xs italic text-slate-500 dark:text-slate-400">
                  … (bản xem nhanh chỉ hiển thị phần đầu — tải file về để xem trọn vẹn)
                </p>
              )}
            </div>
            <div className="p-3 border-t border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400">
              Dòng màu vàng là chỗ trống <span className="font-mono">{'{{…}}'}</span> chưa có dữ liệu.
              Bản xem nhanh chỉ hiển thị chữ — bấm <b>PDF</b> để xem đúng định dạng Word.
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
