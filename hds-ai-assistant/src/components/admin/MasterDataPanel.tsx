import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { MasterHanItem, MasterKhachData } from '../../types';
import {
  Table2,
  RefreshCw,
  Download,
  FileSpreadsheet,
  Lock,
  AlertTriangle,
  Loader2,
  CalendarClock,
  Building2,
} from 'lucide-react';

/**
 * Master Data khách (04/12/2026): đọc từ tệp Excel tổng hợp trong thư mục khách
 * (app/master_khach.py). Nguồn gốc vẫn là tệp Excel — ở đây chỉ XEM, đọc lại,
 * xuất; sửa thì sửa tệp rồi bấm "Đọc lại tệp". Trạng thái, hạn kế tiếp, số ngày
 * còn lại do máy chủ tính theo HÔM NAY, không lấy số lưu sẵn trong Excel.
 */

const TRANG_THAI_MAU: Record<string, string> = {
  'Đang hiệu lực': 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
  'Sắp hết hạn': 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300',
  'Đã thay thế': 'bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
  'Hết hiệu lực': 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  'Chờ duyệt': 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',
  'Quá hạn': 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  'Sắp đến hạn': 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300',
  Cao: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  'Cần rà soát': 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300',
  'Không - kiểm tra': 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
};

// Cột phụ ẩn khi xem gọn — vẫn có trong "Hiện mọi cột" và bản xuất.
const COT_PHU = new Set([
  'ma_kh', 'thay_the_cho', 'ghi_tu', 'ghi_den', 'tinh_trang_duyet', 'nguon', 'duong_dan',
  'nguoi_xac_nhan', 'ngay_xac_nhan', 'ghi_chu', 'can_cu_phap_ly', 'ma_hds_ai', 'ten_nn',
  'ten_viet_tat',
]);
const COT_TY_LE = new Set(['ty_le', 'phat', 'do_tin_cay']);

const hienGiaTri = (key: string, v: string | number | null | undefined): string => {
  if (v === null || v === undefined || v === '') return '';
  if (typeof v === 'number') {
    if (COT_TY_LE.has(key)) return `${(v * 100).toLocaleString('vi-VN', { maximumFractionDigits: 2 })}%`;
    return v.toLocaleString('vi-VN');
  }
  return String(v);
};

const TEN_TAB: Record<string, string> = {
  '1_DKKD': 'ĐKKD',
  '2_Co_Dong_Quan_Tri': 'Cổ đông & quản trị',
  '3_Nhan_Su': 'Nhân sự',
  '4_SHTT': 'Sở hữu trí tuệ',
  '5_Giay_Phep': 'Giấy phép',
  '6_Hop_Dong': 'Hợp đồng',
  '7_Vu_Viec': 'Vụ việc',
  '8_Dich_Vu_HDS': 'Dịch vụ HDS',
  '9_Mau_Hop_Dong': 'Mẫu hợp đồng',
  '10_Nghia_Vu_Dinh_Ky': 'Nghĩa vụ định kỳ',
  '11_Rui_Ro': 'Rủi ro',
  '12_Nhat_Ky': 'Nhật ký',
};
const tenTab = (tab: string) => TEN_TAB[tab] || tab.replace(/^\d+_/, '').replace(/_/g, ' ');
// Postgres JSONB không giữ thứ tự khoá → xếp lại theo số đầu tên tab như trong tệp.
const soTab = (t: string) => parseInt(t, 10) || 999;
const xepTab = (ds: string[]) => [...ds].sort((a, b) => soTab(a) - soTab(b) || a.localeCompare(b));

export const MasterDataPanel: React.FC<{ clientId: number }> = ({ clientId }) => {
  const { showToast } = useApp();
  const [data, setData] = useState<MasterKhachData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loi, setLoi] = useState<string | null>(null);
  const [tab, setTab] = useState<string>('');
  const [moiCot, setMoiCot] = useState(false);
  const [dangDoc, setDangDoc] = useState(false);
  const [dangXuat, setDangXuat] = useState(false);

  const tai = useCallback(async () => {
    setLoading(true);
    setLoi(null);
    try {
      const d = await api.getClientMaster(clientId);
      setData(d);
      const ds = xepTab(Object.keys(d.cot || {}));
      setTab((cu) => (cu && ds.includes(cu) ? cu : ds[0] || ''));
    } catch (e) {
      setLoi(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    tai();
  }, [tai]);

  const docLai = async () => {
    setDangDoc(true);
    try {
      const kq = await api.nhapLaiClientMaster(clientId);
      showToast(
        kq.bo_qua
          ? 'Tệp không đổi so với lần đọc trước'
          : `Đã đọc ${kq.so_dong ?? 0} dòng` +
              (kq.canh_bao?.length ? ` — ${kq.canh_bao.length} cảnh báo` : ''),
        'success'
      );
      await tai();
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setDangDoc(false);
    }
  };

  const xuat = async () => {
    setDangXuat(true);
    try {
      await api.xuatClientMaster(clientId);
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setDangXuat(false);
    }
  };

  const taiMau = async () => {
    try {
      await api.taiMauMaster(true);
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    }
  };

  const cotHien = useMemo(() => {
    if (!data?.cot || !tab) return [];
    const nhap = (data.cot[tab] || [])
      .filter((c) => moiCot || !COT_PHU.has(c.key))
      .map((c) => ({ key: c.key, nhan: c.nhan, mat: c.co === 'Mật' }));
    const dongs = data.tabs?.[tab] || [];
    const tuTinh = Object.entries(data.nhan_tu_tinh || {})
      .filter(([k]) => dongs.some((d) => d[k] !== undefined && d[k] !== null))
      .map(([k, nhan]) => ({ key: k, nhan, mat: false }));
    return [...nhap, ...tuTinh];
  }, [data, tab, moiCot]);

  const dongHien = data?.tabs?.[tab] || [];

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
      <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <h3 className="font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
            <Table2 className="w-4 h-4 text-hds-navy dark:text-blue-400" />
            Master Data khách
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {data?.co_du_lieu && data.nhap
              ? `Tệp "${data.nhap.ten_tep}" · đọc lúc ${(data.nhap.luc || '').slice(0, 16).replace('T', ' ')} · ${data.nhap.so_dong} dòng. Trạng thái và hạn tính theo hôm nay.`
              : 'Bảng Excel tổng hợp đặt trong thư mục khách — AI đọc bản đã lọc để nắm tổng quan.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2 shrink-0">
          <button type="button" className="nut nut-phu" onClick={docLai} disabled={dangDoc}>
            {dangDoc ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            Đọc lại tệp
          </button>
          <button
            type="button"
            className="nut nut-phu"
            onClick={xuat}
            disabled={dangXuat || !data?.co_du_lieu}
          >
            {dangXuat ? <Loader2 className="animate-spin" /> : <Download />}
            Xuất Excel
          </button>
          <button type="button" className="nut nut-nhat" onClick={taiMau}>
            <FileSpreadsheet />
            Tải mẫu
          </button>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin" /> Đang đọc Master Data…
        </div>
      ) : loi ? (
        <p className="text-xs text-hds-red">{loi}</p>
      ) : !data?.co_du_lieu ? (
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Khách này chưa có Master Data. Bấm <b>Tải mẫu</b>, điền theo hướng dẫn trong tệp, đặt tệp vào thư
          mục của khách trong Kho, rồi bấm <b>Đọc lại tệp</b>. Sau đó, mỗi lần sửa tệp, hệ thống tự đọc lại
          trong vòng vài phút.
        </p>
      ) : (
        <>
          {!!data.canh_bao?.length && (
            <details className="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 p-3">
              <summary className="text-xs font-bold text-amber-900 dark:text-amber-300 cursor-pointer flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                {data.canh_bao.length} cảnh báo khi đọc tệp — sửa trong tệp Excel rồi đọc lại
              </summary>
              <ul className="mt-2 space-y-1 text-xs text-amber-900 dark:text-amber-200 list-disc pl-5">
                {data.canh_bao.slice(0, 50).map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </details>
          )}

          {data.tom_tat && Object.keys(data.tom_tat).length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(
                [
                  ['tom_tat', 'Tóm tắt của luật sư'],
                  ['diem_nong', 'Điểm nóng'],
                  ['viec_90', 'Việc trong 90 ngày'],
                  ['ls_chinh', 'Luật sư phụ trách chính'],
                ] as const
              ).map(([k, nhan]) =>
                data.tom_tat?.[k] ? (
                  <div key={k} className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3">
                    <p className="text-xs font-bold text-slate-600 dark:text-slate-300">{nhan}</p>
                    <p className="text-xs text-slate-800 dark:text-slate-100 whitespace-pre-line mt-1">
                      {data.tom_tat[k]}
                    </p>
                  </div>
                ) : null
              )}
            </div>
          )}

          <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Các tab Master Data">
            {xepTab(Object.keys(data.cot || {})).map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                aria-selected={t === tab}
                aria-pressed={t === tab}
                onClick={() => setTab(t)}
                className="nut nut-nhat"
              >
                {tenTab(t)} ({data.tabs?.[t]?.length || 0})
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
              <input type="checkbox" checked={moiCot} onChange={(e) => setMoiCot(e.target.checked)} />
              Hiện mọi cột (nguồn, đường dẫn, người xác nhận…)
            </label>
            {!data.xem_mat && (
              <span className="text-xs text-slate-500 dark:text-slate-400 inline-flex items-center gap-1">
                <Lock className="w-3.5 h-3.5" /> Cột Mật (CCCD, lương…) đang ẩn với tài khoản này
              </span>
            )}
          </div>

          {dongHien.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">Tab này chưa có dòng nào.</p>
          ) : (
            <div className="overflow-x-auto border border-slate-200 dark:border-slate-800 rounded-xl">
              <table className="min-w-full text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  <tr>
                    {cotHien.map((c) => (
                      <th key={c.key} className="px-2 py-2 text-left font-bold whitespace-nowrap">
                        <span className="inline-flex items-center gap-1">
                          {c.mat && <Lock className="w-3 h-3 text-hds-red" />}
                          {c.nhan}
                        </span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {dongHien.map((d) => (
                    <tr key={d.ma_dong} className="align-top text-slate-800 dark:text-slate-100">
                      {cotHien.map((c) => {
                        const v = hienGiaTri(c.key, d[c.key]);
                        const mau = TRANG_THAI_MAU[v];
                        return (
                          <td key={c.key} className="px-2 py-1.5 max-w-xs">
                            {mau ? (
                              <span className={`px-1.5 py-0.5 rounded font-bold whitespace-nowrap ${mau}`}>{v}</span>
                            ) : (
                              <span className="line-clamp-3">{v}</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
};

/** Hạn sắp tới của MỌI khách người dùng được thấy (đã có Master Data). */
export const MasterHanPanel: React.FC<{ onMoHoSo?: (clientId: number) => void }> = ({ onMoHoSo }) => {
  const { showToast } = useApp();
  const [ngay, setNgay] = useState(90);
  const [ds, setDs] = useState<MasterHanItem[] | null>(null);
  const [loading, setLoading] = useState(false);

  const tai = useCallback(async () => {
    setLoading(true);
    try {
      setDs(await api.getMasterHan(ngay));
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e), 'error');
    } finally {
      setLoading(false);
    }
  }, [ngay, showToast]);

  useEffect(() => {
    tai();
  }, [tai]);

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div>
          <h3 className="font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
            <CalendarClock className="w-4 h-4 text-hds-navy dark:text-blue-400" />
            Hạn sắp tới theo Master Data
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Hợp đồng, hạn gửi từ chối gia hạn, giấy phép, văn bằng, HĐLĐ, nghĩa vụ định kỳ, vụ việc, rà soát
            mẫu, rủi ro — chỉ tính khách đã có Master Data. Việc quá hạn còn mở cũng hiện.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <select
            value={ngay}
            onChange={(e) => setNgay(Number(e.target.value))}
            aria-label="Khoảng ngày"
            className="px-3 py-2 border border-slate-300 dark:border-slate-700 rounded-xl bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 text-xs font-bold"
          >
            {[30, 90, 180, 365].map((n) => (
              <option key={n} value={n}>
                {n} ngày tới
              </option>
            ))}
          </select>
          <button type="button" className="nut nut-phu" onClick={tai} disabled={loading}>
            {loading ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            Tải lại
          </button>
        </div>
      </div>
      {ds === null ? null : ds.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">Không có mốc nào trong {ngay} ngày tới.</p>
      ) : (
        <div className="overflow-x-auto border border-slate-200 dark:border-slate-800 rounded-xl">
          <table className="min-w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              <tr>
                {['Khách', 'Loại mốc', 'Nội dung', 'Hạn', 'Còn'].map((h) => (
                  <th key={h} className="px-2 py-2 text-left font-bold whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-800 dark:text-slate-100">
              {ds.map((x, i) => (
                <tr key={`${x.client_id}-${x.ma_dong}-${x.loai}-${i}`} className="align-top">
                  <td className="px-2 py-1.5 whitespace-nowrap">
                    {onMoHoSo ? (
                      <button
                        type="button"
                        className="nut nut-nhat"
                        onClick={() => onMoHoSo(x.client_id)}
                        title="Mở hồ sơ khách"
                      >
                        <Building2 />
                        {x.client_code ? `[${x.client_code}] ` : ''}
                        {x.client_name}
                      </button>
                    ) : (
                      x.client_name
                    )}
                  </td>
                  <td className="px-2 py-1.5 whitespace-nowrap">{x.loai}</td>
                  <td className="px-2 py-1.5">{x.mo_ta || x.ma_dong}</td>
                  <td className="px-2 py-1.5 whitespace-nowrap">{x.han || '—'}</td>
                  <td className="px-2 py-1.5 whitespace-nowrap">
                    {x.con_ngay === null ? (
                      <span className={`px-1.5 py-0.5 rounded font-bold ${TRANG_THAI_MAU['Không - kiểm tra']}`}>
                        Kiểm tra
                      </span>
                    ) : x.con_ngay < 0 ? (
                      <span className={`px-1.5 py-0.5 rounded font-bold ${TRANG_THAI_MAU['Quá hạn']}`}>
                        Quá {-x.con_ngay} ngày
                      </span>
                    ) : (
                      <span
                        className={`px-1.5 py-0.5 rounded font-bold ${
                          x.con_ngay <= 30 ? TRANG_THAI_MAU['Sắp hết hạn'] : TRANG_THAI_MAU['Đang hiệu lực']
                        }`}
                      >
                        {x.con_ngay} ngày
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
