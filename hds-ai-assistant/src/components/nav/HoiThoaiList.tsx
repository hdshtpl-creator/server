// Danh sách hội thoại trong menu trái, khu Trợ lý (24/11/2026). Trước đó là cột navy riêng cạnh
// menu (ConversationSidebar): hai cột trái cộng lại 544px và là mảng màu lạc giữa hai mảng trắng.
//   · nút "Cuộc trò chuyện mới" (NutTroChuyenMoi) nằm đầu menu,
//   · kính lúp: tìm trong nội dung mọi hội thoại của mình,
//   · mỗi dòng một hội thoại, nút ⋯ hiện thường trực: đổi tên / xoá.
// Ghi chú cá nhân chuyển sang bảng bên phải khung chat (chat/GhiChuPanel.tsx).
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Ellipsis, Pencil, Plus, Search, Trash2, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import type { ChatSearchHit, ConversationSummary } from '../../types';
import { xacNhan } from '../common/XacNhan';
import { denTinNhan } from '../../utils/chung';
import { HopNoi } from './HopNoi';

const CHO_LUU = 'Hãy chờ câu trả lời hiện tại được lưu xong.';

export const NutTroChuyenMoi: React.FC<{ onXong: () => void }> = ({ onXong }) => {
  const { newConversation, setActiveView, isChatStreaming } = useApp();
  return (
    <button
      type="button"
      className="hsb-moi"
      disabled={isChatStreaming}
      title={isChatStreaming ? CHO_LUU : undefined}
      onClick={() => {
        newConversation();
        setActiveView('chat');
        onXong();
      }}
    >
      <Plus strokeWidth={2.25} aria-hidden="true" />
      Cuộc trò chuyện mới
    </button>
  );
};

/** Gom theo lần dùng gần nhất. Máy chủ đã xếp mới nhất trước nên chỉ cần cắt mốc. */
function chiaMoc(ds: ConversationSummary[]): { moc: string; ds: ConversationSummary[] }[] {
  const dau = new Date();
  dau.setHours(0, 0, 0, 0);
  const homNay = dau.getTime();
  const ngay = 86_400_000;
  const out: { moc: string; ds: ConversationSummary[] }[] = [];
  for (const c of ds) {
    const t = Date.parse((c.updated_at || '').replace(' ', 'T'));
    const moc = Number.isNaN(t)
      ? 'Cũ hơn'
      : t >= homNay
        ? 'Hôm nay'
        : t >= homNay - 7 * ngay
          ? '7 ngày qua'
          : t >= homNay - 30 * ngay
            ? '30 ngày qua'
            : 'Cũ hơn';
    const cu = out.find((x) => x.moc === moc);
    if (cu) cu.ds.push(c);
    else out.push({ moc, ds: [c] });
  }
  return out;
}

export const HoiThoaiList: React.FC<{ onXong: () => void }> = ({ onXong }) => {
  const {
    activeView,
    setActiveView,
    conversations,
    activeConversation,
    selectConversation,
    renameConversation,
    deleteConversation,
    showToast,
    isChatStreaming,
  } = useApp();
  const dangMo = activeView === 'chat' ? activeConversation?.server_id : undefined;

  /* ---------- Tìm trong nội dung hội thoại ---------- */
  const [tim, setTim] = useState(false);
  const [q, setQ] = useState('');
  const [kq, setKq] = useState<ChatSearchHit[]>([]);
  const [dangTim, setDangTim] = useState(false);
  useEffect(() => {
    const tu = q.trim();
    if (tu.length < 2) {
      setKq([]);
      setDangTim(false);
      return;
    }
    // Giãn cách để không gọi máy chủ mỗi phím. Kết quả của từ khoá cũ về muộn không được
    // đè lên kết quả của từ khoá mới.
    let huy = false;
    setDangTim(true);
    const hen = setTimeout(async () => {
      try {
        const r = await api.searchChat(tu);
        if (!huy) setKq(r);
      } catch (err: any) {
        if (!huy) showToast(err?.message || 'Không tìm được.', 'error');
      } finally {
        if (!huy) setDangTim(false);
      }
    }, 350);
    return () => {
      huy = true;
      clearTimeout(hen);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const mo = (id: number, tin?: number) => {
    const dungCuoc = id === activeConversation?.server_id;
    if (isChatStreaming && !dungCuoc) {
      showToast(CHO_LUU, 'info');
      return;
    }
    const dangOChat = activeView === 'chat';
    setActiveView('chat');
    onXong();
    // Hội thoại đang mở sẵn: không nạp lại. Nạp lại giữa lúc đang trả lời là mất phần chữ đang chảy về.
    if (dungCuoc && !tin) return;
    if (dungCuoc && tin && dangOChat && denTinNhan(tin)) return;
    if (dungCuoc && isChatStreaming) return;
    selectConversation(id, tin).catch(() => showToast('Không mở được hội thoại.', 'error'));
  };

  /* ---------- Đổi tên / xoá ---------- */
  const [suaId, setSuaId] = useState<number | null>(null);
  const [tenMoi, setTenMoi] = useState('');
  const huySua = useRef(false);
  const luuTen = async () => {
    if (suaId == null) return;
    const id = suaId;
    const ten = tenMoi.trim();
    const boQua = huySua.current || !ten;
    huySua.current = false;
    setSuaId(null);
    if (boQua) return;
    try {
      await renameConversation(id, ten);
    } catch (err: any) {
      showToast(err?.message || 'Không đổi được tên.', 'error');
    }
  };
  const xoa = async (c: ConversationSummary) => {
    if (isChatStreaming) {
      showToast(CHO_LUU, 'info');
      return;
    }
    const dongY = await xacNhan(`Xoá hội thoại "${c.title}"?\n\nToàn bộ tin nhắn trong đó sẽ mất.`, {
      nutXacNhan: 'Xoá',
      nguyHiem: true,
    });
    if (!dongY) return;
    try {
      await deleteConversation(c.id);
    } catch (err: any) {
      showToast(err?.message || 'Không xoá được.', 'error');
    }
  };

  const [menu, setMenu] = useState<{ c: ConversationSummary; nut: HTMLElement } | null>(null);
  const dongMenu = useCallback(() => setMenu(null), []);

  const nhom = useMemo(() => chiaMoc(conversations), [conversations]);
  const dangLoc = tim && q.trim().length >= 2;

  return (
    <section className="hsb-ht" aria-label="Hội thoại của tôi">
      <div className="hsb-ht-dau">
        <p className="hsb-head">Cuộc trò chuyện</p>
        <button
          type="button"
          className="hsb-ib"
          aria-expanded={tim}
          aria-label={tim ? 'Đóng ô tìm hội thoại' : 'Tìm trong mọi hội thoại'}
          title={tim ? 'Đóng ô tìm' : 'Tìm trong mọi hội thoại'}
          onClick={() => {
            setTim((v) => !v);
            setQ('');
          }}
        >
          {tim ? <X aria-hidden="true" /> : <Search aria-hidden="true" />}
        </button>
      </div>
      {tim && (
        <input
          type="search"
          autoFocus
          className="hsb-o"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Escape') return;
            e.stopPropagation();
            setTim(false);
            setQ('');
          }}
          placeholder="Tìm trong mọi hội thoại…"
          aria-label="Tìm trong lịch sử trò chuyện"
        />
      )}

      <div className="hsb-ht-cuon">
        {dangLoc ? (
          dangTim ? (
            <p className="hsb-ht-trong" role="status">
              Đang tìm…
            </p>
          ) : kq.length === 0 ? (
            <p className="hsb-ht-trong" role="status">
              Không thấy đoạn nào khớp.
            </p>
          ) : (
            kq.map((r) => (
              <button
                key={r.id}
                type="button"
                className="hsb-kq"
                onClick={() => (r.conversation_id ? mo(r.conversation_id, r.id) : denTinNhan(r.id))}
              >
                <small>
                  <span>{r.role === 'user' ? 'Bạn hỏi' : 'Trợ lý'}</span>
                  <span>{r.conversation_title}</span>
                </small>
                <p>{r.content}</p>
              </button>
            ))
          )
        ) : conversations.length === 0 ? (
          <p className="hsb-ht-trong">Chưa có hội thoại nào. Đặt câu hỏi đầu tiên để bắt đầu.</p>
        ) : (
          nhom.map((g) => (
            <div key={g.moc}>
              <p className="hsb-ht-moc">{g.moc}</p>
              {g.ds.map((c) =>
                suaId === c.id ? (
                  <div key={c.id} className="hsb-ht-i is-active">
                    <input
                      autoFocus
                      className="hsb-o"
                      value={tenMoi}
                      onChange={(e) => setTenMoi(e.target.value)}
                      onBlur={() => void luuTen()}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') e.currentTarget.blur();
                        if (e.key === 'Escape') {
                          e.stopPropagation();
                          huySua.current = true;
                          e.currentTarget.blur();
                        }
                      }}
                      aria-label="Tên mới của hội thoại"
                    />
                    <button
                      type="button"
                      className="hsb-ib"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => void luuTen()}
                      title="Lưu tên"
                      aria-label="Lưu tên"
                    >
                      <Check aria-hidden="true" />
                    </button>
                  </div>
                ) : (
                  <div key={c.id} className={`hsb-ht-i${c.id === dangMo ? ' is-active' : ''}`}>
                    <button
                      type="button"
                      data-hoi-thoai={c.id}
                      className="hsb-ht-ten"
                      title={`${c.title} — ${c.message_count} tin nhắn`}
                      aria-current={c.id === dangMo ? 'true' : undefined}
                      onClick={() => mo(c.id)}
                    >
                      {c.title}
                    </button>
                    <button
                      type="button"
                      className="hsb-ib"
                      aria-haspopup="menu"
                      aria-expanded={menu?.c.id === c.id}
                      aria-label={`Đổi tên hoặc xoá hội thoại ${c.title}`}
                      title="Đổi tên, xoá"
                      onClick={(e) => {
                        const nut = e.currentTarget;
                        setMenu((m) => (m?.c.id === c.id ? null : { c, nut }));
                      }}
                    >
                      <Ellipsis aria-hidden="true" />
                    </button>
                  </div>
                )
              )}
            </div>
          ))
        )}
      </div>

      {menu && (
        <HopNoi nut={menu.nut} nhan={`Hội thoại ${menu.c.title}`} onClose={dongMenu}>
          <button
            type="button"
            role="menuitem"
            className="hsb-pop-i"
            onClick={() => {
              setTenMoi(menu.c.title);
              setSuaId(menu.c.id);
              setMenu(null);
            }}
          >
            <Pencil className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
            <span className="hsb-label">Đổi tên</span>
          </button>
          <button
            type="button"
            role="menuitem"
            className="hsb-pop-i is-nguy"
            onClick={() => {
              const c = menu.c;
              setMenu(null);
              void xoa(c);
            }}
          >
            <Trash2 className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
            <span className="hsb-label">Xoá hội thoại</span>
          </button>
        </HopNoi>
      )}
    </section>
  );
};
