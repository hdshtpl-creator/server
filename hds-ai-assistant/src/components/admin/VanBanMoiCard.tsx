import { xacNhan } from '../common/XacNhan';
import React, { useEffect, useRef, useState } from 'react';
import * as api from '../../api';
import { useApp } from '../../context/AppContext';
import type { BanTinVanBan, KetQuaVbpl, TrangThaiVanBanMoi, VanBanHieuLuc } from '../../types';
import {
  AlertTriangle,
  ArrowRight,
  CalendarCheck2,
  CalendarClock,
  CalendarX2,
  ExternalLink,
  FileSpreadsheet,
  Landmark,
  Loader2,
  Newspaper,
  Play,
  RefreshCw,
} from 'lucide-react';

/**
 * Thẻ "Văn bản pháp luật mới" trên Tổng quan (09/12/2026, yêu cầu chủ dự án:
 * "hằng ngày ai tự vào xem và lấy văn bản mới nhất mà trong kho chưa có, sắp
 * hiệu lực, hết hiệu lực … giai đoạn đầu cần duyệt nhưng sau này có nút tắt
 * duyệt sẽ học thẳng").
 *
 * Máy chủ mỗi sáng 06:30 vào chinhphu.vn lấy văn bản quy phạm mới về đúng ngăn
 * kho (cron "Lấy văn bản pháp luật mới"). Thẻ này cho xem kết quả, bật/tắt
 * nguồn và công tắc duyệt, và nhập tệp "Xuất Excel" của vbpl.vn — vbpl chặn
 * máy tự cào nên trạng thái hiệu lực chính thức đi đường tệp.
 */

type Tab = 'moi' | 'sap_hieu_luc' | 'sap_het_hieu_luc' | 'vua_het_hieu_luc';

const CHIP_MOI: Record<TrangThaiVanBanMoi, { text: string; cls: string }> = {
  cho_hoc: { text: 'Đang chờ học', cls: 'bg-slate-100 text-slate-600 border-slate-300 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700' },
  cho_duyet: { text: 'Chờ duyệt', cls: 'bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800' },
  da_vao_kho: { text: 'Đã vào kho', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-900' },
  da_go: { text: 'Đã gỡ', cls: 'bg-slate-100 text-slate-500 border-slate-300 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700' },
};

const NHAN_HL: Record<string, string> = {
  chua_ro: 'chưa rõ',
  con_hieu_luc: 'còn hiệu lực',
  het_hieu_luc_mot_phan: 'hết hiệu lực một phần',
  het_hieu_luc: 'hết hiệu lực',
};

function ngayVN(iso?: string | null): string {
  if (!iso) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

function conBaoNgay(iso: string | null | undefined, homNay: string): string {
  if (!iso) return '';
  const n = Math.round((new Date(iso).getTime() - new Date(homNay).getTime()) / 86_400_000);
  if (n === 0) return 'hôm nay';
  return n > 0 ? `còn ${n} ngày` : `${-n} ngày trước`;
}

function truoc(iso?: string | null): string {
  if (!iso) return '';
  const phut = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (phut < 1) return 'vừa xong';
  if (phut < 60) return `${phut} phút trước`;
  const gio = Math.floor(phut / 60);
  if (gio < 24) return `${gio} giờ trước`;
  return `${Math.floor(gio / 24)} ngày trước`;
}

const CongTac: React.FC<{
  bat: boolean;
  ban: boolean;
  nhan: string;
  onClick: () => void;
}> = ({ bat, ban, nhan, onClick }) => (
  <button
    role="switch"
    aria-checked={bat}
    aria-label={nhan}
    onClick={onClick}
    disabled={ban}
    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-hds-blue disabled:opacity-60 ${
      bat ? 'bg-emerald-500' : 'bg-slate-300 dark:bg-slate-600'
    }`}
  >
    <span
      className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
        bat ? 'translate-x-5' : 'translate-x-0.5'
      }`}
    />
  </button>
);

export const VanBanMoiCard: React.FC = () => {
  const { showToast, setAdminTab } = useApp();
  const [data, setData] = useState<BanTinVanBan | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [dangNap, setDangNap] = useState(true);
  const [soNgay, setSoNgay] = useState(30);
  const [tab, setTab] = useState<Tab>('moi');
  const [ban, setBan] = useState<string | null>(null);
  const [vbpl, setVbpl] = useState<{ file: File; kq: KetQuaVbpl } | null>(null);
  const oTep = useRef<HTMLInputElement>(null);

  const nap = async (n = soNgay) => {
    setDangNap(true);
    try {
      setData(await api.getBanTinVanBan(n));
      setLoi(null);
    } catch (err: any) {
      setLoi(err?.message || 'Không tải được bản tin văn bản');
    } finally {
      setDangNap(false);
    }
  };

  useEffect(() => {
    nap(soNgay);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [soNgay]);

  const doiCaiDat = async (key: 'nguon_chinhphu_bat' | 'web_watch_can_duyet', bat: boolean) => {
    if (key === 'web_watch_can_duyet' && !bat) {
      const ok = await xacNhan(
        'Tắt duyệt văn bản tải từ mạng?\n\nTừ lượt tới, văn bản lấy từ chinhphu.vn vào kho và trợ lý dùng ngay, không qua người duyệt. Tệp đọc lỗi nhiều (quá ngưỡng tự duyệt) vẫn vào hàng chờ duyệt. Văn bản đang chờ duyệt hiện giờ không tự được duyệt.',
        { nutXacNhan: 'Tắt duyệt', nguyHiem: true },
      );
      if (!ok) return;
    }
    if (key === 'nguon_chinhphu_bat' && !bat) {
      const ok = await xacNhan('Ngừng tự lấy văn bản mới từ chinhphu.vn?\n\nVăn bản mới ban hành sẽ không tự vào kho cho tới khi bật lại.', {
        nutXacNhan: 'Ngừng lấy',
      });
      if (!ok) return;
    }
    setBan(key);
    try {
      await api.updateSetting(key, bat ? 'true' : 'false');
      showToast(
        key === 'web_watch_can_duyet'
          ? bat ? 'Văn bản từ mạng sẽ chờ duyệt trước khi vào kho.' : 'Đã tắt duyệt: văn bản từ mạng học thẳng vào kho.'
          : bat ? 'Đã bật tự lấy văn bản từ chinhphu.vn.' : 'Đã ngừng tự lấy văn bản từ chinhphu.vn.',
        'success',
      );
      await nap();
    } catch (err: any) {
      showToast(err?.message || 'Không lưu được cài đặt', 'error');
    } finally {
      setBan(null);
    }
  };

  const layNgay = async () => {
    setBan('lay');
    try {
      await api.layVanBanNgay();
      showToast('Đã bắt đầu lấy văn bản mới — vài phút sau bấm Tải lại để xem kết quả.', 'success');
    } catch (err: any) {
      showToast(err?.message || 'Không chạy được', 'error');
    } finally {
      setBan(null);
    }
  };

  const chonTep = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setBan('vbpl');
    try {
      const kq = await api.napExcelVbpl(file, false);
      setVbpl({ file, kq });
    } catch (err: any) {
      showToast(err?.message || 'Không đọc được tệp', 'error');
    } finally {
      setBan(null);
    }
  };

  const apDungVbpl = async () => {
    if (!vbpl) return;
    const ok = await xacNhan(
      `Áp dụng hiệu lực từ vbpl.vn?\n\nĐổi nhãn ${vbpl.kq.so_doi} văn bản và điền ngày có hiệu lực cho ${vbpl.kq.so_ngay} văn bản. ${vbpl.kq.so_lech} văn bản lệch (vbpl nói còn hiệu lực, kho đang ghi hết) KHÔNG bị đổi — cần người xem.`,
      { nutXacNhan: 'Áp dụng' },
    );
    if (!ok) return;
    setBan('vbpl');
    try {
      const kq = await api.napExcelVbpl(vbpl.file, true);
      showToast(`Đã cập nhật ${kq.so_doi} nhãn hiệu lực, ${kq.so_ngay} ngày có hiệu lực.`, 'success');
      setVbpl(null);
      await nap();
    } catch (err: any) {
      showToast(err?.message || 'Không áp dụng được', 'error');
    } finally {
      setBan(null);
    }
  };

  const lanQuet = data?.lan_quet;
  const ngChinhPhu = lanQuet?.nguon?.find((n) => n.ten?.startsWith('chinhphu'));
  const loiQuet = lanQuet?.nguon?.filter((n) => n.loi) || [];
  const soChoDuyet = data?.moi.filter((m) => m.trang_thai === 'cho_duyet').length || 0;

  const TABS: Array<{ id: Tab; nhan: string; icon: React.ComponentType<{ className?: string }>; so: number }> = [
    { id: 'moi', nhan: 'Mới lấy về', icon: Newspaper, so: data?.moi.length || 0 },
    { id: 'sap_hieu_luc', nhan: 'Sắp có hiệu lực', icon: CalendarCheck2, so: data?.sap_hieu_luc.length || 0 },
    { id: 'sap_het_hieu_luc', nhan: 'Sắp hết hiệu lực', icon: CalendarClock, so: data?.sap_het_hieu_luc.length || 0 },
    { id: 'vua_het_hieu_luc', nhan: 'Vừa hết hiệu lực', icon: CalendarX2, so: data?.vua_het_hieu_luc.length || 0 },
  ];

  const dongHieuLuc = (x: VanBanHieuLuc, i: number, homNay: string) => (
    <li key={`${x.so_hieu}-${i}`} className="py-2.5 flex flex-wrap items-start gap-x-3 gap-y-1">
      <div className="min-w-0 flex-1">
        <p className="text-sm text-slate-900 dark:text-slate-100">
          <span className="font-mono text-xs font-semibold text-hds-navy dark:text-blue-300 mr-2">{x.so_hieu}</span>
          {x.title || x.ten || x.trich_yeu || ''}
        </p>
        {x.boi_so_hieu && (
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {x.loai_quan_he === 'bai_bo' ? 'Bị bãi bỏ bởi' : 'Bị thay thế bởi'}{' '}
            <span className="font-mono">{x.boi_so_hieu}</span>
            {x.boi_title ? ` — ${x.boi_title}` : ''}
          </p>
        )}
        {x.nguon === 'vbpl' && <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Theo tệp vbpl.vn đã nhập</p>}
        {x.trang_thai_hieu_luc && (
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Nhãn trong kho: {NHAN_HL[x.trang_thai_hieu_luc] || x.trang_thai_hieu_luc}
          </p>
        )}
        {x.document_id == null && x.nguon !== 'vbpl' && tab !== 'sap_hieu_luc' && (
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Kho chưa có văn bản này</p>
        )}
      </div>
      <div className="text-right shrink-0">
        <p className="text-xs font-semibold text-slate-700 dark:text-slate-200">{ngayVN(x.ngay)}</p>
        <p className="text-xs text-slate-500 dark:text-slate-400">{conBaoNgay(x.ngay, homNay)}</p>
      </div>
    </li>
  );

  return (
    <section className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-2 border-b border-slate-100 dark:border-slate-800">
        <div className="min-w-0">
          <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Landmark className="w-4 h-4 text-hds-blue dark:text-blue-300" />
            Văn bản pháp luật mới
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-3xl leading-relaxed">
            Mỗi sáng 06:30 máy vào <strong>chinhphu.vn</strong> lấy văn bản quy phạm mới (luật, nghị định, thông tư,
            quyết định, văn bản hợp nhất) mà kho chưa có, đặt vào đúng ngăn. Công điện, văn bản cá biệt, văn bản
            địa phương bỏ qua.
          </p>
          {lanQuet && (
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Lần lấy gần nhất {truoc(lanQuet.finished_at)}: {lanQuet.counts.moi} văn bản mới
              {ngChinhPhu?.da_co != null ? ` · ${ngChinhPhu.da_co} kho đã có` : ''}
              {ngChinhPhu?.khong_phai_qppl != null ? ` · ${ngChinhPhu.khong_phai_qppl} không phải văn bản quy phạm` : ''}
            </p>
          )}
          {!lanQuet && data && (
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Chưa chạy lần nào — bật lịch "Lấy văn bản pháp luật mới" ở Cài đặt → Lịch chạy, hoặc bấm Lấy ngay.
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button onClick={layNgay} disabled={ban === 'lay'} className="nut nut-phu">
            {ban === 'lay' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            <span>Lấy ngay</span>
          </button>
          <button onClick={() => nap()} disabled={dangNap} className="nut nut-phu">
            <RefreshCw className={`w-3.5 h-3.5 ${dangNap ? 'animate-spin' : ''}`} />
            <span>Tải lại</span>
          </button>
        </div>
      </div>

      {loi && (
        <p className="text-xs text-hds-red dark:text-red-400 flex items-center gap-1.5">
          <AlertTriangle className="w-4 h-4" /> {loi}
        </p>
      )}
      {loiQuet.map((n) => (
        <p key={n.ten} className="text-xs text-hds-red dark:text-red-400 flex items-start gap-1.5 break-all">
          <AlertTriangle className="w-4 h-4 shrink-0" /> {n.ten}: {n.loi}
        </p>
      ))}

      {data && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="flex items-start gap-3 rounded-xl border border-slate-200 dark:border-slate-700 p-3">
            <CongTac
              bat={data.cai_dat.chinhphu_bat}
              ban={ban === 'nguon_chinhphu_bat'}
              nhan="Tự lấy văn bản từ chinhphu.vn"
              onClick={() => doiCaiDat('nguon_chinhphu_bat', !data.cai_dat.chinhphu_bat)}
            />
            <div>
              <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">Tự lấy văn bản từ chinhphu.vn</p>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-snug">
                {data.cai_dat.chinhphu_bat ? 'Đang bật — mỗi lượt lấy tối đa 40 văn bản.' : 'Đang tắt.'}
              </p>
            </div>
          </div>
          <div
            className={`flex items-start gap-3 rounded-xl border p-3 ${
              data.cai_dat.can_duyet
                ? 'border-slate-200 dark:border-slate-700'
                : 'border-amber-300 bg-amber-50/60 dark:border-amber-800 dark:bg-amber-950/30'
            }`}
          >
            <CongTac
              bat={data.cai_dat.can_duyet}
              ban={ban === 'web_watch_can_duyet'}
              nhan="Duyệt trước khi vào kho"
              onClick={() => doiCaiDat('web_watch_can_duyet', !data.cai_dat.can_duyet)}
            />
            <div>
              <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">Duyệt trước khi vào kho</p>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-snug">
                {data.cai_dat.can_duyet
                  ? 'Đang bật — văn bản lấy về nằm ở hàng chờ duyệt, trợ lý chưa dùng tới khi có người duyệt.'
                  : 'Đang tắt — văn bản lấy về học thẳng vào kho (tệp đọc lỗi nhiều vẫn chờ duyệt).'}
              </p>
            </div>
          </div>
        </div>
      )}

      {data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1" role="tablist">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  onClick={() => setTab(t.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                    tab === t.id
                      ? 'bg-hds-navy text-white'
                      : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                  }`}
                >
                  <t.icon className="w-3.5 h-3.5" />
                  {t.nhan}
                  <span className={`px-1.5 rounded ${tab === t.id ? 'bg-white/20' : 'bg-slate-100 dark:bg-slate-800'}`}>{t.so}</span>
                </button>
              ))}
            </div>
            <label className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
              Trong
              <select
                value={soNgay}
                onChange={(e) => setSoNgay(Number(e.target.value))}
                className="text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 py-1"
              >
                <option value={7}>7 ngày</option>
                <option value={30}>30 ngày</option>
                <option value={90}>90 ngày</option>
              </select>
            </label>
          </div>

          {tab === 'moi' && (
            <div>
              {soChoDuyet > 0 && (
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900 px-3 py-2">
                  <p className="text-xs text-amber-900 dark:text-amber-200">
                    {soChoDuyet} văn bản đang chờ duyệt — trợ lý chưa dùng tới khi được duyệt.
                  </p>
                  <button onClick={() => setAdminTab('review')} className="nut nut-phu">
                    <span>Mở hàng chờ duyệt</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
              {data.moi.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-3">Chưa có văn bản nào được lấy về trong {data.so_ngay} ngày qua.</p>
              ) : (
                <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.moi.map((m) => {
                    const chip = CHIP_MOI[m.trang_thai];
                    return (
                      <li key={m.url} className="py-2.5 flex flex-wrap items-start gap-x-3 gap-y-1">
                        <div className="min-w-0 flex-1">
                          <p className="text-sm text-slate-900 dark:text-slate-100">
                            <span className="font-mono text-xs font-semibold text-hds-navy dark:text-blue-300 mr-2">{m.so_hieu}</span>
                            {m.loai ? `${m.loai}: ` : ''}
                            {m.trich_yeu || m.title || m.ten_tep}
                          </p>
                          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 flex flex-wrap items-center gap-x-2">
                            <span>Ban hành {ngayVN(m.ngay_ban_hanh)}</span>
                            {m.ngay_hieu_luc && <span>· hiệu lực {ngayVN(m.ngay_hieu_luc)}</span>}
                            {(m.phu_luc || 0) > 0 && <span>· {m.phu_luc} tệp phụ lục chưa lấy</span>}
                            {m.trang && (
                              <a href={m.trang} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-0.5 text-hds-blue dark:text-blue-300 hover:underline">
                                xem trên nguồn <ExternalLink className="w-3 h-3" />
                              </a>
                            )}
                          </p>
                        </div>
                        <span className={`shrink-0 px-2 py-0.5 rounded-lg text-xs font-semibold border ${chip.cls}`}>{chip.text}</span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          )}
          {tab !== 'moi' && (
            <div>
              {tab === 'sap_hieu_luc' && (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Văn bản trong kho có ngày có hiệu lực (đọc từ điều khoản thi hành) trong {data.so_ngay} ngày tới.
                </p>
              )}
              {tab === 'sap_het_hieu_luc' && (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Văn bản bị một văn bản trong kho thay thế / bãi bỏ, kể từ ngày văn bản đó có hiệu lực. Tới ngày, nhãn
                  trong kho tự chuyển sang hết hiệu lực.
                </p>
              )}
              {tab === 'vua_het_hieu_luc' && (
                <p className="text-xs text-slate-500 dark:text-slate-400">Hết hiệu lực trong {data.so_ngay} ngày qua.</p>
              )}
              {data[tab].length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-3">Không có văn bản nào.</p>
              ) : (
                <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data[tab].map((x, i) => dongHieuLuc(x, i, data.hom_nay))}
                </ul>
              )}
            </div>
          )}

          <div className="rounded-xl border border-slate-200 dark:border-slate-700 p-3 space-y-2">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                  <FileSpreadsheet className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                  Đối chiếu hiệu lực với vbpl.vn
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-snug mt-0.5 max-w-2xl">
                  vbpl.vn chặn máy tự truy cập. Mỗi tuần vào{' '}
                  <a href="https://vbpl.vn/van-ban/trung-uong" target="_blank" rel="noopener noreferrer" className="text-hds-blue dark:text-blue-300 hover:underline">
                    vbpl.vn
                  </a>
                  , lọc theo Ngày có hiệu lực / Ngày hết hiệu lực, bấm <strong>Xuất Excel</strong> rồi tải tệp lên đây. Máy
                  cho xem trước, bấm Áp dụng mới ghi; chỉ đổi theo chiều hết hiệu lực, không đè nhãn người đã đặt tay.
                </p>
                {data.vbpl?.luc && (
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Lần nhập gần nhất {truoc(data.vbpl.luc)} · {data.vbpl.ten_tep} · khớp {data.vbpl.so_khop}/{data.vbpl.so_dong} dòng · đổi{' '}
                    {data.vbpl.so_doi} nhãn
                  </p>
                )}
              </div>
              <input ref={oTep} type="file" accept=".xlsx,.csv" className="hidden" onChange={chonTep} />
              <button onClick={() => oTep.current?.click()} disabled={ban === 'vbpl'} className="nut nut-phu shrink-0">
                {ban === 'vbpl' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                <span>Tải tệp Excel vbpl</span>
              </button>
            </div>
            {vbpl && (
              <div className="rounded-lg bg-slate-50 dark:bg-slate-800/60 p-3 space-y-2">
                <p className="text-xs text-slate-700 dark:text-slate-200">
                  <strong>{vbpl.file.name}</strong>: {vbpl.kq.so_dong} dòng, khớp {vbpl.kq.so_khop} văn bản trong kho. Sẽ đổi{' '}
                  <strong>{vbpl.kq.so_doi}</strong> nhãn, điền <strong>{vbpl.kq.so_ngay}</strong> ngày có hiệu lực.
                  {vbpl.kq.so_lech > 0 && ` ${vbpl.kq.so_lech} văn bản lệch (không tự đổi).`}
                  {vbpl.kq.khong_ro > 0 && ` ${vbpl.kq.khong_ro} dòng không đọc ra tình trạng.`}
                </p>
                {vbpl.kq.doi.length > 0 && (
                  <ul className="text-xs text-slate-600 dark:text-slate-300 space-y-0.5 max-h-40 overflow-y-auto">
                    {vbpl.kq.doi.map((m) => (
                      <li key={`d${m.document_id}`}>
                        <span className="font-mono">{m.so_hieu}</span>: {NHAN_HL[m.tu || ''] || m.tu} → <strong>{NHAN_HL[m.thanh || ''] || m.thanh}</strong>
                      </li>
                    ))}
                  </ul>
                )}
                {vbpl.kq.lech.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-amber-800 dark:text-amber-300">Lệch — cần người xem:</p>
                    <ul className="text-xs text-slate-600 dark:text-slate-300 space-y-0.5 max-h-32 overflow-y-auto">
                      {vbpl.kq.lech.map((m) => (
                        <li key={`l${m.document_id}`}>
                          <span className="font-mono">{m.so_hieu}</span>: kho ghi {NHAN_HL[m.tu || ''] || m.tu}, vbpl ghi "{m.chu}"
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={apDungVbpl}
                    disabled={ban === 'vbpl' || (vbpl.kq.so_doi === 0 && vbpl.kq.so_ngay === 0)}
                    className="nut nut-chinh"
                  >
                    Áp dụng
                  </button>
                  <button onClick={() => setVbpl(null)} className="nut nut-phu">
                    Bỏ
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {dangNap && !data && !loi && (
        <p className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Đang tải bản tin…
        </p>
      )}
    </section>
  );
};
