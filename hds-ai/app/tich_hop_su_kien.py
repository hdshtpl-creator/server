"""tich_hop_su_kien.py — Webhook báo về HDS Work (API v2, 04/11/2026).

Trạng thái tài liệu đổi từ nhiều nơi: luồng học nền, bộ quét cron, người duyệt
trên web. Không rải lệnh báo vào từng nơi đó (sót một chỗ là mất sự kiện mà không
ai biết) — một luồng nền định kỳ SO trạng thái suy ra với trạng thái đã báo
(tich_hop_tai_lieu.trang_thai_da_bao), lệch thì xếp một sự kiện vào hàng đợi trong
CSDL. Riêng xoá vĩnh viễn: dòng ánh xạ đã mất nên báo trực tiếp bằng them().

Hàng đợi nằm trong CSDL: khởi động lại không mất sự kiện, và nhiều worker cùng
chạy không gửi trùng (FOR UPDATE SKIP LOCKED; UPDATE … RETURNING lúc so trạng thái).
Bên nhận vẫn phải chịu được trùng: gửi xong mà mất phản hồi thì sẽ gửi lại.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timezone

from app import db, tich_hop

# Gửi lại sau: 1 phút, 5 phút, 30 phút, 2 giờ, 12 giờ — hết lượt thì bỏ cuộc (bên
# nhận vẫn còn đối soát updated_since để bắt kịp).
LICH_GUI_LAI_GIAY = (60, 300, 1800, 7200, 43200)
CHO_PHAN_HOI_GIAY = 10
CHU_KY_VONG_GIAY = 5
CHU_KY_SO_TRANG_THAI_GIAY = 30


# ---------------------------------------------------------------------------
# Phần THUẦN
# ---------------------------------------------------------------------------
def ky(secret: str, t: int, than: bytes) -> str:
    """v1 = HMAC-SHA256 của chuỗi '<t>.<thân yêu cầu>', dạng hex."""
    return hmac.new(secret.encode(), f"{t}.".encode() + than, hashlib.sha256).hexdigest()


def tieu_de_chu_ky(secret: str, t: int, than: bytes) -> str:
    return f"t={t},v1={ky(secret, t, than)}"


def ma_su_kien() -> str:
    return "evt_" + secrets.token_urlsafe(16)


def lan_sau_giay(so_lan_da_gui: int) -> int | None:
    """Số giây tới lần gửi kế tiếp sau `so_lan_da_gui` lần hỏng; None = bỏ cuộc."""
    if so_lan_da_gui < 1 or so_lan_da_gui > len(LICH_GUI_LAI_GIAY):
        return None
    return LICH_GUI_LAI_GIAY[so_lan_da_gui - 1]


def ten_su_kien(trang_thai: str) -> str:
    return "document.removed" if trang_thai == "da_go" else "document.status_changed"


def goi_tin(event_id: str, su_kien: str, xay_ra_luc: str, du_lieu: dict) -> bytes:
    return json.dumps({"event_id": event_id, "event": su_kien, "occurred_at": xay_ra_luc,
                       "data": du_lieu}, ensure_ascii=False, separators=(",", ":")).encode()


# ---------------------------------------------------------------------------
# Cấu hình
# ---------------------------------------------------------------------------
def chuan_hoa_url(url: str) -> str:
    s = (url or "").strip()
    if not s.lower().startswith("https://") or len(s) > 500 or " " in s:
        raise tich_hop.LoiTichHop("Địa chỉ webhook phải là https://… hợp lệ")
    return s


def xem_cau_hinh(nguon: str) -> dict:
    """Không trả khoá bí mật: chỉ hiện đúng một lần lúc tạo."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT url, active, updated_at FROM tich_hop_webhook WHERE nguon=%s", (nguon,))
            r = cur.fetchone()
    if not r:
        return {"nguon": nguon, "url": None, "active": False}
    return {"nguon": nguon, "url": r[0], "active": r[1], "updated_at": tich_hop._iso(r[2])}


def luu_cau_hinh(nguon: str, url: str, active: bool = True, doi_khoa: bool = False, by=None) -> dict:
    nguon = tich_hop.chuan_hoa_nguon(nguon)
    url = chuan_hoa_url(url)
    moi = secrets.token_urlsafe(32)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO tich_hop_webhook (nguon, url, secret, active)
                           VALUES (%s,%s,%s,%s)
                           ON CONFLICT (nguon) DO UPDATE
                             SET url=EXCLUDED.url, active=EXCLUDED.active, updated_at=now(),
                                 secret=CASE WHEN %s THEN EXCLUDED.secret ELSE tich_hop_webhook.secret END
                           RETURNING (xmax = 0)""", (nguon, url, moi, bool(active), bool(doi_khoa)))
            tao_moi = cur.fetchone()[0]
        db.audit(conn, by, "tich_hop_webhook", None, None,
                 {"nguon": nguon, "url": url, "active": bool(active), "doi_khoa": bool(doi_khoa)})
    out = xem_cau_hinh(nguon)
    if tao_moi or doi_khoa:
        out["secret"] = moi
        out["note"] = "Lưu lại ngay — khoá bí mật này không hiển thị lại lần nào nữa."
    return out


# ---------------------------------------------------------------------------
# Hàng đợi
# ---------------------------------------------------------------------------
def them(nguon: str, su_kien: str, du_lieu: dict) -> None:
    """Xếp một sự kiện nếu nguồn này có cấu hình webhook. Hỏng cũng không được làm
    hỏng thao tác chính: bên nhận còn đối soát định kỳ."""
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO tich_hop_su_kien (event_id, nguon, su_kien, du_lieu)
                               SELECT %s, %s, %s, %s::jsonb
                                WHERE EXISTS (SELECT 1 FROM tich_hop_webhook WHERE nguon=%s AND active)""",
                            (ma_su_kien(), nguon, su_kien, json.dumps(du_lieu, ensure_ascii=False), nguon))
    except Exception as e:  # noqa: BLE001
        print(f"[webhook] không xếp được sự kiện {su_kien}: {e}")


def so_trang_thai() -> int:
    """Xếp sự kiện cho các tài liệu có trạng thái khác trạng thái đã báo. Dòng cũ
    hơn cấu hình webhook, chưa báo lần nào: chỉ ghi mốc, không báo — nếu không, bật
    webhook là gửi một lúc hàng nghìn sự kiện cho toàn bộ kho."""
    so = 0
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT t.nguon, t.ma_ngoai, t.trang_thai, t.trang_thai_da_bao, t.case_id,
                                  c.code, e.employee_code, d.approved, d.label_verified,
                                  coalesce(d.active,true), d.id, t.updated_at < w.updated_at
                             FROM tich_hop_tai_lieu t
                             JOIN tich_hop_webhook w ON w.nguon=t.nguon AND w.active
                             LEFT JOIN clients c ON c.id=t.client_id
                             LEFT JOIN employees e ON e.id=t.employee_id
                             LEFT JOIN documents d ON d.drive_file_id=t.khoa_kho""")
            hang = cur.fetchall()
    for r in hang:
        nguon, ma, tt_doi, da_bao, case_id, ma_khach, ma_nv = r[:7]
        doc = ({"approved": r[7], "label_verified": r[8], "active": r[9]} if r[10] is not None else None)
        tt = tich_hop.suy_trang_thai(tt_doi, doc)
        if tt == da_bao:
            continue
        im_lang = da_bao is None and r[11]
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""UPDATE tich_hop_tai_lieu SET trang_thai_da_bao=%s
                                WHERE nguon=%s AND ma_ngoai=%s
                                  AND trang_thai_da_bao IS NOT DISTINCT FROM %s
                            RETURNING 1""", (tt, nguon, ma, da_bao))
                if not cur.fetchone() or im_lang:
                    continue
                du_lieu = {"external_id": ma, "case_id": case_id, "client_code": ma_khach,
                           "employee_code": ma_nv, "status": _trang_thai_en(tt),
                           "previous_status": _trang_thai_en(da_bao)}
                cur.execute("""INSERT INTO tich_hop_su_kien (event_id, nguon, su_kien, du_lieu)
                               VALUES (%s,%s,%s,%s::jsonb)""",
                            (ma_su_kien(), nguon, ten_su_kien(tt), json.dumps(du_lieu, ensure_ascii=False)))
                so += 1
    return so


def _trang_thai_en(tt):
    from app.tich_hop_api import STATUS_EN
    return STATUS_EN.get(tt, tt)


def thoi_han_nhan_giay(gioi_han: int) -> int:
    """Một lô nhận về phải gửi xong trước khi hạn nhận hết, nếu không worker khác
    sẽ nhận lại giữa chừng và gửi trùng: mỗi sự kiện tối đa CHO_PHAN_HOI_GIAY,
    cộng một phút dư."""
    return max(1, int(gioi_han)) * CHO_PHAN_HOI_GIAY + 60


def gui_mot_luot(gioi_han: int = 20, post=None) -> int:
    """Gửi các sự kiện đến hạn.

    11/11/2026: trước đây giữ FOR UPDATE suốt cả lô — 20 lần POST, mỗi lần chờ
    tới 10 giây, chiếm một trong 4 kết nối pool admin hơn ba phút khi bên nhận
    treo. Nay NHẬN lô bằng một lệnh UPDATE đẩy lan_sau ra sau thời hạn nhận rồi
    commit ngay: worker khác không thấy các dòng này đến hạn nên không gửi trùng,
    và tiến trình chết giữa chừng thì hết hạn nhận sự kiện tự quay lại hàng đợi.
    Kết quả từng lần gửi ghi trong phiên ngắn riêng. Nguồn đã tắt webhook bị lọc
    ngay trong truy vấn — trước đây chúng chiếm chỗ LIMIT và chặn nguồn khác."""
    if post is None:
        import requests
        post = requests.post
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE tich_hop_su_kien s
                              SET lan_sau = now() + make_interval(secs => %s::float8)
                             FROM (SELECT s2.id FROM tich_hop_su_kien s2
                                     JOIN tich_hop_webhook w2 ON w2.nguon=s2.nguon AND w2.active
                                    WHERE s2.gui_xong IS NULL AND NOT s2.bo_cuoc AND s2.lan_sau <= now()
                                    ORDER BY s2.id LIMIT %s FOR UPDATE OF s2 SKIP LOCKED) k,
                                  tich_hop_webhook w
                            WHERE s.id = k.id AND w.nguon = s.nguon
                        RETURNING s.id, s.event_id, s.su_kien, s.du_lieu, s.xay_ra_luc, s.so_lan,
                                  w.url, w.secret""",
                        (thoi_han_nhan_giay(gioi_han), gioi_han))
            lo = sorted(cur.fetchall(), key=lambda r: r[0])
    so = 0
    for sid, event_id, su_kien, du_lieu, luc, so_lan, url, secret in lo:
        than = goi_tin(event_id, su_kien, tich_hop._iso(luc), du_lieu)
        t = int(time.time())
        loi = None
        try:
            r = post(url, data=than, timeout=CHO_PHAN_HOI_GIAY,
                     headers={"Content-Type": "application/json",
                              "X-HDS-Event": su_kien,
                              "X-HDS-Signature": tieu_de_chu_ky(secret, t, than)})
            if not 200 <= r.status_code < 300:
                loi = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001 — mạng hỏng là chuyện thường, gửi lại sau
            loi = f"{type(e).__name__}: {e}"[:300]
        # so_lan trong WHERE: hạn nhận đã hết và worker khác đã ghi kết quả thì
        # không ghi đè lùi số lần gửi của họ.
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                if loi is None:
                    cur.execute("""UPDATE tich_hop_su_kien SET gui_xong=now(), so_lan=%s, loi=NULL
                                    WHERE id=%s AND so_lan=%s""", (so_lan + 1, sid, so_lan))
                    so += 1
                    continue
                cho = lan_sau_giay(so_lan + 1)
                cur.execute("""UPDATE tich_hop_su_kien
                                  SET so_lan=%s, loi=%s, bo_cuoc=%s,
                                      lan_sau=now() + make_interval(secs => %s::float8)
                                WHERE id=%s AND so_lan=%s""",
                            (so_lan + 1, loi, cho is None, cho or 0, sid, so_lan))
    return so


# ---------------------------------------------------------------------------
# Luồng nền
# ---------------------------------------------------------------------------
_LUONG: threading.Thread | None = None
_KHOA_LUONG = threading.Lock()


def _vong():
    lan_so_cuoi = 0.0
    while True:
        time.sleep(CHU_KY_VONG_GIAY)
        try:
            if time.monotonic() - lan_so_cuoi >= CHU_KY_SO_TRANG_THAI_GIAY:
                lan_so_cuoi = time.monotonic()
                so_trang_thai()
            gui_mot_luot()
        except Exception as e:  # noqa: BLE001 — luồng nền không được chết
            print(f"[webhook] lỗi vòng gửi {datetime.now(timezone.utc).isoformat()}: {e}")


def bao_dam_chay():
    """Bật ở lời gọi API đầu tiên, không bật lúc import: test và bộ quét cron nạp
    mô-đun này mà không được phép có luồng nền chạm CSDL. Router chỉ gọi hàm này
    khi api.py truyền chay_nen=True."""
    global _LUONG
    with _KHOA_LUONG:
        if _LUONG is None or not _LUONG.is_alive():
            _LUONG = threading.Thread(target=_vong, name="tich-hop-webhook", daemon=True)
            _LUONG.start()
