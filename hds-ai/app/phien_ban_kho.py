"""phien_ban_kho.py — Tải TRÙNG TÊN vào kho từ web thành PHIÊN BẢN MỚI.

Yêu cầu chủ dự án 15/11/2026: "các tài liệu hoặc hồ sơ khách khi up lên có ver
nếu trùng tên" và "luôn đảm bảo bot chỉ dùng ver lớn nhất". Trước đó tải tệp
trùng tên vào cùng thư mục bị từ chối ("gỡ bản cũ trước nếu muốn thay"), người
dùng phải gỡ rồi tải lại và bản cũ chỉ còn trong thùng đã gỡ, không ai tra được.

Cách làm — giữ nguyên ĐƯỜNG DẪN của tệp (danh tính 'local:<đường dẫn>' của bộ
quét), chỉ đổi nội dung:
  1. Chép bản đang dùng sang data/_phien_ban_kho/<đường dẫn>/<số>__<tên> và ghi
     một dòng kho_phien_ban (số tăng dần theo tệp, khoá tư vấn chống hai lượt
     tải cùng lúc ra trùng số).
  2. Đổi tệp tạm thành tên thật trong một bước (os.replace).
  3. XOÁ NGAY phần bot đã học từ bản cũ (kho.bo_doan_ban_cu) — không chờ tới
     lượt học bản mới. Học bản mới đi đúng đường bộ quét (learn_one với
     replace_id) nên kế thừa trạng thái duyệt như mọi lượt học lại.

Tệp do HDS Work quản lý (có mã ngoài còn hiệu lực trong tich_hop_tai_lieu)
KHÔNG thay từ web: lịch sử phiên bản của nó nằm ở tich_hop_phien_ban theo mã
ngoài, HDS Work đọc lịch sử đó qua API. Hai nơi cùng ghi một tệp là hai lịch
sử lệch nhau — chặn theo hướng đóng, bảo người dùng gửi từ HDS Work.
"""
import os
import shutil
import time
from pathlib import Path

from app import db, kho
from app.local_learn import LOCAL_PREFIX, file_md5

LoiKho = kho.LoiKho


def thu_muc_luu() -> Path:
    """data/_phien_ban_kho cạnh kho (ngoài kho để bộ quét không học lại bản cũ).
    Tách khỏi data/_phien_ban của API tích hợp (thư mục con theo tên nguồn) để
    không bao giờ đụng nhau. Đặt DATA_PHIEN_BAN_KHO trong .env nếu muốn khác."""
    raw = os.getenv("DATA_PHIEN_BAN_KHO")
    if raw:
        p = Path(raw)
        return (p if p.is_absolute() else Path.cwd() / p).resolve()
    return kho.library_root().parent / "_phien_ban_kho"


def khoa_cua(p: Path) -> str:
    return LOCAL_PREFIX + kho.rel_cua(p)


def _dich_luu(key: str, so: int, ten: str) -> Path:
    rel = kho.rel_tu_khoa(key) or ten
    return thu_muc_luu() / rel / f"{so:03d}__{ten}"


def ma_hds_work_dang_giu(key: str) -> list:
    """Mã ngoài (HDS Work) còn hiệu lực đang trỏ tệp này."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT ma_ngoai FROM tich_hop_tai_lieu
                            WHERE khoa_kho=%s AND trang_thai <> 'da_go'
                            ORDER BY created_at""", (key,))
            return [r[0] for r in cur.fetchall()]


def luu(p: Path, ly_do: str, user_id, md5: str | None = None) -> dict:
    """CHÉP bản hiện tại của tệp `p` sang kho phiên bản; trả {"so", "duong_dan_luu"}.
    Khoá tư vấn theo tệp giữ tới hết giao dịch: tính số, chép tệp, ghi dòng là
    một khối (bài học 11/11/2026 ở tich_hop.luu_phien_ban: hai lượt cùng lúc ra
    trùng số → vỡ khoá duy nhất thành lỗi 500)."""
    key = khoa_cua(p)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"kho_phien_ban:{key}",))
            cur.execute("SELECT coalesce(max(so),0)+1 FROM kho_phien_ban WHERE khoa_kho=%s",
                        (key,))
            so = cur.fetchone()[0]
            dest = _dich_luu(key, so, p.name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            cur.execute("""INSERT INTO kho_phien_ban
                               (khoa_kho, so, ten_file, checksum, kich_thuoc,
                                duong_dan_luu, ly_do, user_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (key, so, p.name, md5 or file_md5(p), dest.stat().st_size,
                         str(dest), ly_do, user_id))
    return {"so": so, "duong_dan_luu": str(dest)}


def thay_ban(tam: Path, dest: Path, user_id, ly_do: str = "thay_ban") -> dict:
    """`tam` (tệp mới đã ghi xong, cùng thư mục) thay `dest` (tệp đang dùng).

    Trả {"ket_qua": "khong_doi"} khi nội dung y hệt (không học lại, không thêm
    phiên bản); ngược lại {"ket_qua": "phien_ban_moi", "phien_ban_luu": số của
    bản cũ vừa lưu}. Lỗi thì tệp tạm được dọn và tệp đang dùng còn nguyên."""
    key = khoa_cua(dest)
    try:
        ma = ma_hds_work_dang_giu(key)
        if ma:
            raise LoiKho(f"Tệp '{dest.name}' do HDS Work quản lý (mã {ma[0]}) — gửi bản mới "
                         "từ HDS Work để lịch sử phiên bản không bị tách làm hai")
        md5_moi, md5_cu = file_md5(tam), file_md5(dest)
        if md5_moi == md5_cu:
            tam.unlink(missing_ok=True)
            return {"ket_qua": "khong_doi", "phien_ban_luu": None, "so_doan_ban_cu_da_bo": 0,
                    "note": "Nội dung giống hệt bản đang dùng — không đổi, không học lại."}
        pb = luu(dest, ly_do, user_id, md5=md5_cu)
        os.replace(tam, dest)
    except BaseException:
        tam.unlink(missing_ok=True)
        raise
    so_doan = kho.bo_doan_ban_cu(key, md5_moi, user_id, ly_do)
    kho.quen_dem()
    with db.session(role="internal", admin=True) as conn:
        db.audit(conn, user_id, "kho_phien_ban_moi", None, None,
                 {"key": key, "ly_do": ly_do, "phien_ban_luu": pb["so"],
                  "md5_cu": md5_cu, "md5_moi": md5_moi, "so_doan_ban_cu_da_bo": so_doan})
    return {"ket_qua": "phien_ban_moi", "phien_ban_luu": pb["so"],
            "phien_ban_hien_tai": pb["so"] + 1, "so_doan_ban_cu_da_bo": so_doan}


def _tep_trong_kho(rel: str) -> Path:
    p = kho.duong_dan_kho(rel)
    if not p.is_file():
        raise LoiKho("Không thấy file này trong kho")
    return p


def _iso(t) -> str | None:
    return t.isoformat() if t is not None and hasattr(t, "isoformat") else None


def danh_sach(rel: str) -> dict:
    """Các bản đã lưu của một tệp + bản đang dùng (phần tử cuối, hien_tai=True)."""
    p = _tep_trong_kho(rel)
    key = khoa_cua(p)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT k.so, k.ten_file, k.checksum, k.kich_thuoc, k.ly_do,
                                  k.created_at, u.full_name
                             FROM kho_phien_ban k LEFT JOIN users u ON u.id=k.user_id
                            WHERE k.khoa_kho=%s ORDER BY k.so""", (key,))
            items = [{"so": r[0], "ten_file": r[1], "checksum": r[2], "kich_thuoc": r[3],
                      "ly_do": r[4], "luu_luc": _iso(r[5]), "nguoi_luu": r[6],
                      "hien_tai": False} for r in cur.fetchall()]
    st = p.stat()
    items.append({"so": (items[-1]["so"] + 1) if items else 1, "ten_file": p.name,
                  "checksum": file_md5(p), "kich_thuoc": st.st_size, "ly_do": None,
                  "luu_luc": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime)),
                  "nguoi_luu": None, "hien_tai": True})
    return {"path": kho.rel_cua(p), "ten": p.name, "items": items}


def tep(rel: str, so: int) -> tuple:
    """(Path, tên tệp) của một phiên bản; số của bản đang dùng trả chính tệp đó."""
    p = kho.duong_dan_kho(rel)
    key = khoa_cua(p)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT duong_dan_luu, ten_file FROM kho_phien_ban
                            WHERE khoa_kho=%s AND so=%s""", (key, so))
            r = cur.fetchone()
            cur.execute("SELECT coalesce(max(so),0) FROM kho_phien_ban WHERE khoa_kho=%s",
                        (key,))
            lon_nhat = cur.fetchone()[0]
    if r:
        q = Path(r[0])
        try:
            q.resolve().relative_to(thu_muc_luu().resolve())
        except ValueError:
            raise LoiKho("Bản lưu nằm ngoài thư mục phiên bản")
        if not q.is_file():
            raise LoiKho("Tệp của phiên bản này không còn trên máy chủ")
        return q, r[1]
    if so == lon_nhat + 1 and p.is_file():
        return p, p.name
    raise LoiKho(f"Không có phiên bản số {so}")


def so_phien_ban_theo_khoa(keys: list) -> dict:
    """{khoá: số bản cũ đã lưu} cho cây kho. Bảng chưa có (CSDL chưa nâng cấp)
    thì coi như chưa có phiên bản nào — không làm sập cây."""
    if not keys:
        return {}
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT khoa_kho, count(*) FROM kho_phien_ban
                                WHERE khoa_kho = ANY(%s) GROUP BY khoa_kho""", (list(keys),))
                return {r[0]: int(r[1]) for r in cur.fetchall()}
    except Exception:  # noqa: BLE001 — thiếu số phiên bản không được làm sập cây kho
        return {}


def khoi_phuc(rel: str, so: int, user_id) -> dict:
    """Đưa một bản cũ thành bản đang dùng: bản hiện tại được lưu thành phiên
    bản trước (không mất gì), bản cũ chép vào đúng chỗ rồi học lại."""
    dest = _tep_trong_kho(rel)
    kho._chan_ghi_ngan_khach(dest.parent, kho.library_root())
    nguon, _ten = tep(rel, so)
    if nguon.resolve() == dest.resolve():
        return {"ket_qua": "khong_doi", "phien_ban_luu": None, "khoi_phuc_tu": so,
                "note": "Đây đã là bản đang dùng."}
    tam = kho.tep_tam_cho(dest)
    shutil.copy2(nguon, tam)
    r = thay_ban(tam, dest, user_id, ly_do="khoi_phuc")
    if r["ket_qua"] == "phien_ban_moi":
        r["ket_qua"] = "da_khoi_phuc"
    return r | {"khoi_phuc_tu": so}
