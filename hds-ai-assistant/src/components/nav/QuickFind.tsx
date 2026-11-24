// Tìm nhanh (Ctrl/⌘ + K): gõ tên trang ở mọi khu và Cài đặt, không cần gõ dấu;
// ↑↓ chọn, Enter mở, Esc đóng. Dựng qua portal ở <body>: ngăn kéo menu trên màn
// hẹp có transform, đặt hộp bên trong thì position:fixed bám theo ngăn kéo.
import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CornerDownLeft, Search, X } from 'lucide-react';
import { boDau, VIEC_TAI_KHOAN, type NavArea, type NavItem } from './navData';

type Hit = { it: NavItem; path: string; key: string };

export function QuickFind({
  areas,
  settings,
  onClose,
  onGo,
}: {
  areas: NavArea[];
  settings: NavItem | null;
  onClose: () => void;
  onGo: (id: string) => void;
}) {
  const all = useMemo(() => {
    const out: Hit[] = [];
    const walk = (list: NavItem[], trail: string[]) =>
      list.forEach((it) => {
        if (it.children) return walk(it.children, [...trail, it.label]);
        const p = trail.filter(Boolean).join(' › ');
        out.push({ it, path: p, key: boDau(`${it.label} ${p}`) });
      });
    areas.forEach((a) => a.groups.forEach((g) => walk(g.items, [areas.length > 1 ? a.label : '', g.label])));
    if (settings) walk([settings], []);
    walk(VIEC_TAI_KHOAN, ['Tài khoản']);
    return out;
  }, [areas, settings]);

  const [q, setQ] = useState('');
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const listId = useId();

  const hits = useMemo(() => {
    const words = boDau(q).split(/\s+/).filter(Boolean);
    if (!words.length) return all;
    // Tên bắt đầu bằng từ đầu tiên thì xếp lên trước
    return all
      .filter((h) => words.every((w) => h.key.includes(w)))
      .sort((a, b) => Number(!boDau(a.it.label).startsWith(words[0])) - Number(!boDau(b.it.label).startsWith(words[0])));
  }, [all, q]);

  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    input.current?.focus();
    return () => back?.focus?.();
  }, []);
  useEffect(() => setIdx(0), [q]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [idx]);

  const go = (h?: Hit) => {
    if (!h) return;
    onClose();
    onGo(h.it.id);
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (hits.length) setIdx((i) => (i + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      go(hits[idx]);
    } else if (e.key === 'Tab') {
      // Giữ con trỏ trong ô tìm khi hộp đang mở
      e.preventDefault();
    }
  };

  return createPortal(
    <div className="hqf" onKeyDown={onKey}>
      <div className="hqf-scrim" onClick={onClose} aria-hidden="true" />
      <div className="hqf-box" role="dialog" aria-modal="true" aria-label="Tìm nhanh">
        <div className="hqf-bar">
          <Search strokeWidth={1.75} aria-hidden="true" />
          <input
            ref={input}
            className="hqf-input"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Gõ tên trang cần mở…"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={hits[idx] ? `${listId}-${idx}` : undefined}
            aria-autocomplete="list"
            aria-label="Tên trang cần mở"
            autoComplete="off"
            spellCheck={false}
          />
          <button type="button" className="hqf-x" onClick={onClose} aria-label="Đóng tìm nhanh">
            <X strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
        <div className="hqf-list" id={listId} role="listbox" aria-label="Kết quả" ref={list}>
          {hits.length ? (
            hits.map((h, i) => {
              const Icon = h.it.icon;
              return (
                <div
                  key={h.it.id}
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === idx}
                  className="hqf-i"
                  onPointerMove={() => i !== idx && setIdx(i)}
                  onClick={() => go(h)}
                >
                  <Icon className="hsb-ic" strokeWidth={1.75} aria-hidden="true" />
                  <span className="hqf-t">
                    <b>{h.it.label}</b>
                    {h.path && <small>{h.path}</small>}
                  </span>
                  {!!h.it.badge && (
                    <span className="hsb-badge" title={h.it.tip}>
                      {h.it.badge}
                    </span>
                  )}
                  {i === idx && <CornerDownLeft className="hqf-enter" strokeWidth={1.75} aria-hidden="true" />}
                </div>
              );
            })
          ) : (
            <p className="hqf-none">Không có trang nào khớp “{q}”.</p>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
