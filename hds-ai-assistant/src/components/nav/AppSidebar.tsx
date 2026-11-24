// Menu trái kiểu dashboard sidebar (24/11/2026), dựng lại theo bản mẫu menu quản trị HDS:
//  · đầu menu là khối thương hiệu; có từ 2 khu (Trợ lý / Quản trị) thì đó là nút chọn khu,
//    kèm số việc chờ của khu đang không mở;
//  · nhóm đầu không tên có "Tìm nhanh" (Ctrl/⌘ + K), sau đó các nhóm có tên, mục cha gập được;
//  · khu Trợ lý: nút trò chuyện mới và danh sách hội thoại (HoiThoaiList);
//  · "Cài đặt" + tài khoản ghim dưới cùng, dùng chung mọi khu.
// Danh sách mục: navData.ts (một nguồn). CSS: app-sidebar.css (lớp .hsb-*).
// Màn hẹp (< 1280px): ngăn kéo trượt từ trái, mở bằng nút ☰ trên thanh trên cùng.
import React, { useEffect, useId, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Check, ChevronRight, ChevronsUpDown, Search, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { ChangePasswordModal } from '../auth/ChangePasswordModal';
import { canAccessAdmin } from '../../constants';
import { BUILD_ID } from '../../banMoi';
import * as api from '../../api';
import type { Stats } from '../../types';
import { HoiThoaiList, NutTroChuyenMoi } from './HoiThoaiList';
import { QuickFind } from './QuickFind';
import { TaiKhoan } from './TaiKhoan';
import { areaOf, dungMenu, leafSum, maTrang, tipsOf, trail, type NavArea, type NavItem } from './navData';
import './app-sidebar.css';

/** Dưới mức này menu là ngăn kéo — khớp @media trong app-sidebar.css và xl:hidden ở Header. */
const MAN_HEP = '(max-width: 1279.98px)';

const KHOA_MO = 'hds_nav_mo'; // mục cha người dùng đã bấm mở
const KHOA_GAP = 'hds_nav_gap'; // mục cha chứa trang đang xem mà người dùng đã gập
const KHOA_KHU = 'hds_nav_khu'; // khu xem gần nhất — trang trong Cài đặt giữ khu này

const docDs = (k: string): string[] => {
  try {
    const v = JSON.parse(localStorage.getItem(k) || '[]');
    return Array.isArray(v) ? v.filter((s) => typeof s === 'string') : [];
  } catch {
    return [];
  }
};
const ghi = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* chỉ là không nhớ được */
  }
};

function Badge({ n, tip }: { n: number; tip?: string }) {
  return (
    <>
      {/* Quá 99 thì rút gọn, con số đủ ở tooltip: "1103" cạnh tên công ty chỉ làm rối. */}
      <span className="hsb-badge" aria-hidden="true" title={tip}>
        {n > 99 ? '99+' : n}
      </span>
      <span className="hsb-sr">{tip || `${n} việc chờ`}</span>
    </>
  );
}

const Ico = ({ it }: { it: Pick<NavItem, 'icon'> }) => {
  const I = it.icon;
  return <I className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />;
};

type Toggle = (id: string, expand: boolean, branch: boolean, ups: string[]) => void;
type RowCtx = { activeId: string; open: string[]; shut: string[]; toggle: Toggle; go: (id: string) => void };
const hasIn = (it: NavItem, id: string) => (it.children ? trail(it.children, id).length > 0 : it.id === id);

// Một mục menu. Mục cha (có children) là nút gập; mở mượt bằng grid-template-rows, có đường kẻ dọc.
// Gập mục cha đang chứa trang đang xem: vẫn chừa đường tới trang đó (vd. Cài đặt › Developers ›
// Khoá API), các mục khác thu lại; số việc chờ của mục bị thu hiện ở mục cha.
// peek: mục cha bên trên đang gập kiểu đó — chỉ hiện đường tới trang đang xem; bấm vào thì mở
// mục này VÀ các mục cha bên trên (ups).
function Row({ it, lv, x, peek = false, ups = [] }: { it: NavItem; lv: number; x: RowCtx; peek?: boolean; ups?: string[] }) {
  const subId = useId();
  const style = { '--lv': lv } as CSSProperties;

  if (it.children) {
    const branch = trail(it.children, x.activeId).length > 0;
    const shown = !peek && (x.open.includes(it.id) || (branch && !x.shut.includes(it.id)));
    const keep = !shown && branch;
    const hidden = keep ? it.children.filter((c) => !hasIn(c, x.activeId)) : it.children;
    const n = leafSum(hidden);
    const path = [...ups, it.id];
    return (
      <div className="hsb-node">
        <button
          type="button"
          className={`hsb-row${branch ? ' has-active' : ''}`}
          style={style}
          title={it.hint}
          aria-expanded={shown}
          aria-controls={subId}
          onClick={() => x.toggle(it.id, !shown, branch, peek ? ups : [])}
        >
          <Ico it={it} />
          <span className="hsb-label">{it.label}</span>
          <span className="hsb-end">
            {!shown && n > 0 && <Badge n={n} tip={tipsOf(hidden).join(', ')} />}
            <ChevronRight className="hsb-chev" strokeWidth={2} aria-hidden="true" />
          </span>
        </button>
        <div className={`hsb-sub${shown || keep ? ' is-open' : ''}`} id={subId}>
          <div className="hsb-sub-in" style={style} inert={!shown && !keep}>
            {it.children.map((c) => {
              const vis = !keep || hasIn(c, x.activeId);
              return (
                <div key={c.id} className={`hsb-k${vis ? ' is-open' : ''}`}>
                  <div className="hsb-k-in" inert={!vis}>
                    <Row it={c} lv={lv + 1} x={x} peek={keep} ups={path} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  const on = it.id === x.activeId;
  return (
    <button
      type="button"
      id={it.domId || (it.id.startsWith('admin:') ? `admin-tab-${it.id.slice(6)}` : undefined)}
      className={`hsb-row${on ? ' is-active' : ''}`}
      style={style}
      // Tên dài bị cắt "…" ở cột 256px (vd. Duyệt câu trả lời bị báo cáo) — rê chuột thấy đủ.
      title={it.hint ?? (it.label.length > 22 ? it.label : undefined)}
      aria-current={on ? 'page' : undefined}
      onClick={() => x.go(it.id)}
    >
      <Ico it={it} />
      <span className="hsb-label">{it.label}</span>
      {!!it.badge && (
        <span className="hsb-end">
          <Badge n={it.badge} tip={it.tip} />
        </span>
      )}
    </button>
  );
}

// Khối thương hiệu. Từ 2 khu trở lên thì là nút chọn khu (menuitemradio, dấu tích ở khu đang
// chọn, số việc chờ từng khu); khu đang không mở mà có việc chờ thì số hiện ngay trên nút.
function AreaSwitch({ areas, area, onPick }: { areas: NavArea[]; area: NavArea; onPick: (a: NavArea) => void }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    const off = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      setOpen(false);
      btn.current?.focus();
    };
    document.addEventListener('pointerdown', off);
    document.addEventListener('keydown', esc, true);
    wrap.current?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus();
    return () => {
      document.removeEventListener('pointerdown', off);
      document.removeEventListener('keydown', esc, true);
    };
  }, [open]);

  const brand = (
    <>
      <span className="hsb-logo" aria-hidden="true">
        HDS
      </span>
      <span className="hsb-ws-t">
        <b>Công ty Luật HDS</b>
        <small>{area.label}</small>
      </span>
    </>
  );
  // Tooltip dấu bản build giữ như logo cũ trên thanh trên — hỏi "đang chạy bản nào" nhìn ở đây.
  const title = `Bản giao diện ${BUILD_ID}`;
  if (areas.length < 2) {
    return (
      <div className="hsb-ws">
        <div className="hsb-ws-btn" title={title}>
          {brand}
        </div>
      </div>
    );
  }

  const elsewhere = areas.filter((a) => a.key !== area.key).reduce((n, a) => n + leafSum(a.groups.flatMap((g) => g.items)), 0);
  const move = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const list = [...(wrap.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])];
    const i = list.indexOf(document.activeElement as HTMLElement);
    list[(i + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length]?.focus();
  };

  return (
    <div className="hsb-ws" ref={wrap}>
      <button
        ref={btn}
        type="button"
        className="hsb-ws-btn"
        title={title}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((o) => !o)}
      >
        {brand}
        {elsewhere > 0 && <Badge n={elsewhere} tip={`${elsewhere} việc cần xử lý ở khu khác`} />}
        <ChevronsUpDown className="hsb-ws-chev" strokeWidth={1.75} aria-hidden="true" />
      </button>
      {open && (
        <div className="hsb-pop" role="menu" id={menuId} aria-label="Chọn khu" onKeyDown={move}>
          {areas.map((a) => {
            const n = leafSum(a.groups.flatMap((g) => g.items));
            return (
              <button
                key={a.key}
                type="button"
                role="menuitemradio"
                aria-checked={a.key === area.key}
                data-area={a.key}
                className="hsb-pop-i"
                onClick={() => {
                  setOpen(false);
                  onPick(a);
                }}
              >
                <Ico it={{ icon: a.icon }} />
                <span className="hsb-label">{a.label}</span>
                {n > 0 && <Badge n={n} tip={`${n} việc cần xử lý`} />}
                <Check className="hsb-check" strokeWidth={2} aria-hidden="true" />
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export const AppSidebar: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
  const { currentUser, activeView, setActiveView, adminTab, setAdminTab } = useApp();
  const activeId = maTrang(activeView, adminTab);

  // Số việc chờ: GET /stats chỉ mở cho nội bộ; gọi khi vào được Quản trị. Lỗi thì không hiện số —
  // đây là con số tham khảo, không phải chốt quyền (quyền vẫn do máy chủ chặn từng cửa).
  const coQt = canAccessAdmin(currentUser);
  const [dem, setDem] = useState<Partial<Stats> | null>(null);
  // Lời gọi đang bay KHÔNG huỷ khi đổi trang: lần đổi trang kế trong vòng 20 giây không gọi lại,
  // huỷ thì mất luôn kết quả (StrictMode ở bản dev chạy effect hai lần cũng rơi đúng vào đó).
  // Chỉ bỏ kết quả khi đã đổi người đăng nhập.
  const lanNap = useRef({ luc: 0, uid: undefined as number | undefined });
  const uidHienTai = useRef(currentUser?.id);
  uidHienTai.current = currentUser?.id;
  useEffect(() => {
    if (!coQt) {
      setDem(null);
      return;
    }
    const uid = currentUser?.id;
    const nap = () => {
      lanNap.current = { luc: Date.now(), uid };
      api
        .getStats()
        .then((s) => uidHienTai.current === uid && setDem(s))
        .catch(() => {});
    };
    // Đổi trang thì nạp lại (vừa duyệt xong thì số giảm), nhưng không quá 20 giây một lần.
    if (lanNap.current.uid !== uid || Date.now() - lanNap.current.luc > 20_000) nap();
    const t = setInterval(nap, 120_000);
    return () => clearInterval(t);
  }, [coQt, currentUser?.id, activeId]);

  const menu = useMemo(() => dungMenu(currentUser, dem), [currentUser, dem]);

  // Khu: theo trang đang xem; trang trong Cài đặt (chung mọi khu) thì giữ khu xem gần nhất.
  const found = areaOf(menu.areas, activeId);
  const [kept, setKept] = useState<string | null>(() => {
    try {
      return localStorage.getItem(KHOA_KHU);
    } catch {
      return null;
    }
  });
  useEffect(() => {
    if (!found) return;
    setKept(found.key);
    ghi(KHOA_KHU, found.key);
  }, [found?.key]);
  const area = found || menu.areas.find((a) => a.key === kept) || menu.areas[0];
  const laTroLy = area.key === 'tro-ly';

  // Mục gập: mở khi người dùng bấm mở, hoặc đang chứa trang đang xem mà chưa bị gập lại (nhớ cả
  // hai). SPA không dựng trên máy chủ nên đọc localStorage ngay lúc khởi tạo; hiệu ứng chỉ bật sau
  // ~80ms (is-armed) để lúc tải trang không thấy menu tự mở rồi gập.
  const [openL, setOpenL] = useState<string[]>(() => docDs(KHOA_MO));
  const [shut, setShut] = useState<string[]>(() => docDs(KHOA_GAP));
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setArmed(true), 80);
    return () => clearTimeout(t);
  }, []);
  const toggle: Toggle = (k, expand, branch, ups) => {
    const keys = expand ? [...ups, k] : [k];
    setOpenL((o) => {
      const n = expand ? [...o.filter((s) => !keys.includes(s)), ...keys] : o.filter((s) => s !== k);
      ghi(KHOA_MO, JSON.stringify(n));
      return n;
    });
    setShut((o) => {
      const n = expand ? o.filter((s) => !keys.includes(s)) : branch && !o.includes(k) ? [...o, k] : o;
      ghi(KHOA_GAP, JSON.stringify(n));
      return n;
    });
  };

  const [doiMk, setDoiMk] = useState(false);
  const go = (id: string) => {
    if (id === 'act:doi-mat-khau') setDoiMk(true);
    else if (id.startsWith('admin:')) {
      setAdminTab(id.slice(6));
      setActiveView('admin');
    } else setActiveView(id as 'chat' | 'legal' | 'drafts');
    onClose();
  };
  const x: RowCtx = { activeId, open: openL, shut, toggle, go };

  // Tìm nhanh: Ctrl/⌘ + K ở mọi trang, trừ trong ô soạn thảo contentEditable (ở đó Ctrl+K là chèn liên kết).
  const [finding, setFinding] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
      if (e.code !== 'KeyK' && e.key.toLowerCase() !== 'k') return;
      if ((e.target as HTMLElement | null)?.isContentEditable) return;
      e.preventDefault();
      setFinding((f) => !f);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  const mac = useMemo(() => /Mac|iPhone|iPad|iPod/.test(navigator.platform || navigator.userAgent), []);

  // Màn hẹp: menu là ngăn kéo. Đóng thì đặt inert (Tab không lọt vào menu đang ẩn), Esc để đóng,
  // khoá cuộn trang phía sau; mở thì đưa con trỏ vào nút đóng, đóng thì trả về nút ☰.
  const [hep, setHep] = useState(() => window.matchMedia(MAN_HEP).matches);
  useEffect(() => {
    const mq = window.matchMedia(MAN_HEP);
    const on = () => setHep(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  const nutDong = useRef<HTMLButtonElement>(null);
  const vo = useRef<HTMLDivElement>(null);
  const moNgan = hep && open;
  useEffect(() => {
    if (!moNgan) return;
    nutDong.current?.focus();
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', esc);
    const cu = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', esc);
      document.body.style.overflow = cu;
      if (vo.current?.contains(document.activeElement)) document.getElementById('nav-mo-menu')?.focus();
    };
  }, [moNgan, onClose]);

  return (
    <>
      {moNgan && <div className="hsb-scrim" onClick={onClose} aria-hidden="true" />}
      <div ref={vo} className={`hsb-wrap${open ? ' is-open' : ''}`} id="hds-menu-trai" inert={hep && !open}>
        <aside className={`hsb${armed ? ' is-armed' : ''}`} aria-label="Menu chính">
          <AreaSwitch
            areas={menu.areas}
            area={area}
            onPick={(a) => {
              setKept(a.key);
              ghi(KHOA_KHU, a.key);
              go(a.home);
            }}
          />
          <button ref={nutDong} type="button" className="hsb-close" onClick={onClose} aria-label="Đóng menu">
            <X strokeWidth={1.75} aria-hidden="true" />
          </button>

          <nav className={`hsb-scroll${laTroLy ? ' is-gon' : ''}`} aria-label={`Menu ${area.label}`}>
            {area.groups.map((g, i) => (
              <div key={g.label || '_'} className="hsb-group">
                {g.label && <p className="hsb-head">{g.label}</p>}
                {i === 0 && laTroLy && <NutTroChuyenMoi onXong={onClose} />}
                {i === 0 && (
                  <button
                    type="button"
                    className="hsb-row"
                    onClick={() => setFinding(true)}
                    aria-keyshortcuts="Control+K Meta+K"
                    aria-haspopup="dialog"
                  >
                    <Search className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
                    <span className="hsb-label">Tìm nhanh</span>
                    <kbd className="hsb-kbd">{mac ? '⌘K' : 'Ctrl K'}</kbd>
                  </button>
                )}
                {g.items.map((it) => (
                  <Row key={it.id} it={it} lv={0} x={x} />
                ))}
              </div>
            ))}
          </nav>
          {laTroLy && <HoiThoaiList onXong={onClose} />}

          <div className="hsb-foot">
            {menu.settings && <Row it={menu.settings} lv={0} x={x} />}
            <TaiKhoan onDoiMatKhau={() => setDoiMk(true)} />
          </div>
        </aside>
      </div>

      {/* Ngoài ngăn kéo: ngăn kéo có transform, hộp thoại đặt trong đó sẽ trượt đi theo */}
      <ChangePasswordModal isOpen={doiMk} onClose={() => setDoiMk(false)} />
      {finding && <QuickFind areas={menu.areas} settings={menu.settings} onClose={() => setFinding(false)} onGo={go} />}
    </>
  );
};
