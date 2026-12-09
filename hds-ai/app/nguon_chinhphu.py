"""nguon_chinhphu.py — Lấy văn bản quy phạm MỚI từ chinhphu.vn mỗi ngày (09/12/2026).

Yêu cầu chủ dự án 09/12/2026: "hằng ngày tự vào xem và lấy văn bản mới nhất mà
trong kho chưa có" — nguồn là dòng đầu tài liệu "Nguồn tài liệu pháp luật" của
HDS (chinhphu.vn/he-thong-van-ban + vbpl.vn). vbpl.vn bản mới dựng bằng
JavaScript sau lớp chống bot, không cào được một cách đàng hoàng → trạng thái
hiệu lực của vbpl đi đường tệp "Xuất Excel" (app/ban_tin_van_ban.py). Mô-đun
này chỉ lo chinhphu.vn.

Vì sao có bộ đọc riêng mà không dùng nguồn kiểu "html" chung của web_watch:
  · Phải biết SỐ HIỆU của từng dòng để bỏ văn bản kho đã có — link PDF không
    mang số hiệu đủ ("118-vbhn-bnnmt.signed.pdf" thiếu năm). Kho có văn bản đó
    dưới tên khác thì bộ chung vẫn tải, thành bản trùng.
  · Tên tệp quyết định danh tính trong kho (van_ban.danh_tinh_tu_ten_file):
    phải đặt lại thành "<Loại>-<số>-<năm>-<ký hiệu>_ddmmyyyy.pdf".
  · Danh sách trộn công điện, quyết định cá biệt (thành lập tổ công tác, phê
    duyệt quy hoạch), công văn VPCP, báo cáo, văn bản UBND tỉnh. Văn bản quy
    phạm có NĂM trong số hiệu ("436/2026/NĐ-CP"); văn bản cá biệt/hành chính
    thì không ("2389/QĐ-TTg", "12449/VPCP-KGVX") — đó là chốt lọc chính.
  · Mỗi loại vào đúng ngăn 1.1–1.5 như deploy/nap-van-ban.sh.

Đường còn lại giữ nguyên của web_watch: chỉ miền chinhphu.vn, kiểm chữ ký tệp,
trần dung lượng, ghi tạm rồi đổi tên, sổ "đã tải" chung (web_watch_seen) — nhờ
sổ đó local_learn biết tệp này từ mạng (cổng duyệt, xem web_watch.can_duyet).

Phạm vi loại văn bản lấy về là mặc định kỹ thuật — chờ luật sư HDS xác nhận.
"""
from __future__ import annotations

import html as _html
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from app import van_ban

TEN_NGUON = "chinhphu.vn — văn bản mới"
MIEN = ["chinhphu.vn"]                 # gồm datafiles.chinhphu.vn (miền con)
GOC = "https://chinhphu.vn/he-thong-van-ban"

# Trang chung chỉ hiện ~50 văn bản mới nhất (≈ 1–2 tuần). Luật thường được
# đăng muộn so với ngày ban hành nên bị đẩy khỏi trang chung — đọc thêm trang
# theo nhóm loại (tham số typegroupid của chính trang) để không sót.
TRANG = [
    GOC,
    GOC + "?classid=1&mode=1&typegroupid=3",   # Luật - Pháp lệnh
    GOC + "?classid=1&mode=1&typegroupid=4",   # Nghị định
    GOC + "?classid=1&mode=1&typegroupid=5",   # Quyết định
    GOC + "?classid=1&mode=1&typegroupid=6",   # Thông tư
]
THU_MUC_LUAT = "1. VĂN BẢN PHÁP LUẬT"
TOI_DA_MOI_LAN = 40

# Loại văn bản → ngăn, khớp deploy/nap-van-ban.sh (nganh_cho_loai).
NGAN_THEO_LOAI = {
    "Hiến pháp": "1.1", "Bộ luật": "1.1", "Luật": "1.1", "Pháp lệnh": "1.1",
    "Nghị định": "1.2",
    "Thông tư": "1.3", "Thông tư liên tịch": "1.3",
    "Nghị quyết": "1.4", "Quyết định": "1.4", "Chỉ thị": "1.4",
    "Văn bản hợp nhất": "1.5",
}
# Ký hiệu → loại, khi trang chi tiết không nói. Thứ tự quan trọng: TTLT trước TT.
_LOAI_TU_KY_HIEU = (
    ("VBHN", "Văn bản hợp nhất"), ("TTLT", "Thông tư liên tịch"), ("TT", "Thông tư"),
    ("NĐ", "Nghị định"), ("NQ", "Nghị quyết"), ("QĐ", "Quyết định"),
    ("CT", "Chỉ thị"), ("UBTVQH", "Pháp lệnh"), ("QH", "Luật"),
)


# ---------------------------------------------------------------------------
# Bóc trang — hàm thuần
# ---------------------------------------------------------------------------
def _chu(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


_RE_DONG = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_RE_SO = re.compile(r'class="code"[^>]*>(.*?)</span>', re.S | re.I)
_RE_NGAY = re.compile(r'class="issued-date[^"]*"[^>]*>\s*(\d{1,2})/(\d{1,2})/(\d{4})', re.I)
_RE_TRICH_YEU = re.compile(r'class="substract"[^>]*>(.*?)</span>', re.S | re.I)
_RE_TEP = re.compile(r"""href\s*=\s*["']([^"']+\.(?:pdf|docx?))["']""", re.I)
_RE_CHI_TIET = re.compile(r"""href\s*=\s*["']([^"']*docid=\d+[^"']*)["']""", re.I)


def boc_danh_sach(noi_dung: str, base_url: str = GOC) -> list:
    """Trang danh sách → [{so_hieu, ngay_ban_hanh, trich_yeu, tep, chi_tiet}].

    Một văn bản nằm trên HAI dòng <tr> liền nhau ở một số bố cục (dòng mã +
    dòng tệp) — nên gom theo thứ tự: mỗi số hiệu mở một văn bản mới, các
    trường gặp sau đó thuộc về nó cho tới số hiệu kế tiếp."""
    ra, cur = [], None
    for dong in _RE_DONG.findall(noi_dung or ""):
        m = _RE_SO.search(dong)
        if m:
            so = _chu(m.group(1))
            if cur and cur.get("so_hieu") == so:
                pass                                    # cùng văn bản, dòng sau
            else:
                cur = {"so_hieu": so, "ngay_ban_hanh": None, "trich_yeu": "",
                       "tep": [], "chi_tiet": None}
                ra.append(cur)
        if cur is None:
            continue
        if not cur["ngay_ban_hanh"]:
            d = _RE_NGAY.search(dong)
            if d:
                try:
                    cur["ngay_ban_hanh"] = date(int(d.group(3)), int(d.group(2)), int(d.group(1)))
                except ValueError:
                    pass
        if not cur["trich_yeu"]:
            t = _RE_TRICH_YEU.search(dong)
            if t:
                cur["trich_yeu"] = _chu(t.group(1))
        if not cur["chi_tiet"]:
            c = _RE_CHI_TIET.search(dong)
            if c:
                cur["chi_tiet"] = urljoin(base_url, _html.unescape(c.group(1)))
        for t in _RE_TEP.findall(dong):
            url = urljoin(base_url, _html.unescape(t.strip()))
            if url not in cur["tep"]:
                cur["tep"].append(url)
    return [v for v in ra if v["so_hieu"]]


def loai_tu_trang_chi_tiet(noi_dung: str):
    """'Loại văn bản | Văn bản hợp nhất' trên trang chi tiết → 'Văn bản hợp nhất'."""
    m = re.search(r"Loại\s+văn\s+bản\s*</td>\s*<td[^>]*>(.*?)</td>", noi_dung or "", re.S | re.I)
    return (_chu(m.group(1)) or None) if m else None


def loai_tu_so_hieu(so_hieu: str):
    so = van_ban.chuan_hoa_so_hieu(so_hieu)
    ky = so.split("/")[-1]
    for tien_to, loai in _LOAI_TU_KY_HIEU:
        if ky.startswith(tien_to) or (tien_to in ("QH", "UBTVQH") and re.fullmatch(tien_to + r"\d+", ky)):
            return loai
    return None


def phan_loai(so_hieu: str, loai: str | None = None) -> tuple:
    """→ (loại, ngăn, None) nếu nên lấy; (None, None, lý do) nếu bỏ.

    Chốt chính: văn bản quy phạm mang NĂM trong số hiệu. Văn bản hợp nhất
    luôn lấy (có bản ghi "140/VBHN-TT-BCT" không năm)."""
    so = van_ban.chuan_hoa_so_hieu(so_hieu)
    if not so or "/" not in so:
        return None, None, "không đọc được số hiệu"
    la_vbhn = "VBHN" in so
    if not la_vbhn and not re.match(r"^\d+/\d{4}/", so):
        return None, None, "văn bản cá biệt / hành chính (số hiệu không có năm)"
    ky = so.split("/")[-1]
    if re.search(r"(^|-)(UBND|HĐND|CTUBND)(-|$)", ky):
        return None, None, "văn bản địa phương"
    if ky.endswith("L-CTN") or ky == "L-CTN":
        return None, None, "lệnh công bố"
    loai = (loai or "").strip() or loai_tu_so_hieu(so)
    if la_vbhn:
        loai = "Văn bản hợp nhất"
    ngan = NGAN_THEO_LOAI.get(loai or "")
    if not ngan:
        return None, None, f"loại '{loai or '?'}' không thuộc ngăn văn bản pháp luật"
    return loai, ngan, None


def ten_tep(so_hieu: str, loai: str, ngay_ban_hanh=None, duoi: str = ".pdf") -> str:
    """'436/2026/NĐ-CР' (Р Kirin), 'Nghị định' → 'Nghị-định-436-2026-NĐ-CP_05122026.pdf'.

    Ký hiệu viết HOA hết: bộ đọc tên tệp chỉ nhận chữ hoa ("QĐ-TTg" → "QĐ-T").
    Không có ký tự nào ngoài chữ, số, '-', '_' — không thể trỏ ra ngoài thư mục."""
    so = van_ban.chuan_hoa_so_hieu(so_hieu).replace("/", "-")
    so = re.sub(r"[^0-9A-ZĐ\-]", "", so)
    dau = "-".join((loai or "Văn bản").split())
    ngay = f"_{ngay_ban_hanh:%d%m%Y}" if isinstance(ngay_ban_hanh, date) else ""
    return f"{dau}-{so}{ngay}{duoi.lower()}"


def thu_muc_ngan(root: Path, ngan: str) -> Path | None:
    """Thư mục thật của ngăn '1.2' trong kho ('1.2 Nghị định'), hoặc None."""
    goc = root / THU_MUC_LUAT
    if not goc.is_dir():
        return None
    for con in sorted(goc.iterdir()):
        if con.is_dir() and (con.name == ngan or con.name.startswith(ngan + " ")
                             or con.name.startswith(ngan + ".")):
            return con
    return None


# ---------------------------------------------------------------------------
# Đối chiếu kho
# ---------------------------------------------------------------------------
def so_hieu_trong_kho(ds_so_hieu) -> set:
    """Những số hiệu (chuẩn hoá, chữ thường) kho đã có — kể cả bản đã GỠ:
    người đã gỡ một văn bản thì máy không được lặng lẽ tải nó về lại.

    Lỗi CSDL thì NÉM: không biết kho có gì thì không tải gì (hỏng theo hướng
    đóng — tải bừa là nhân đôi kho)."""
    ds = sorted({van_ban.chuan_hoa_so_hieu(s).lower() for s in ds_so_hieu if s})
    if not ds:
        return set()
    from app import db
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT DISTINCT lower(so_hieu) FROM documents
                    WHERE doc_type='law' AND so_hieu IS NOT NULL
                      AND lower(so_hieu)=ANY(%s)""", (ds,))
            co = {r[0] for r in cur.fetchall()}
    # So lại sau chuẩn hoá: bản ghi cũ có thể mang chữ Kirin/khoảng trắng.
    return {van_ban.chuan_hoa_so_hieu(s).lower() for s in co}


# ---------------------------------------------------------------------------
# Một lượt
# ---------------------------------------------------------------------------
def quet(phien, root: Path, so: dict, dry_run=False, nghi=1.5, tai_tep=None,
         trong_kho=so_hieu_trong_kho) -> dict:
    """Đọc các trang danh sách → tải văn bản mới về đúng ngăn.

    `tai_tep(phien, url, dich, mien)` mặc định là web_watch.tai_mot_file; test
    truyền hàm giả. Trả cùng dạng kết quả với web_watch.quet_mot_nguon."""
    from app import web_watch
    tai_tep = tai_tep or web_watch.tai_mot_file
    ket = {"ten": TEN_NGUON, "url": GOC, "moi": [], "bo_qua": [], "loi": None,
           "so_link": 0, "da_co": 0, "khong_phai_qppl": 0}

    van_ban_tim = {}
    loi_trang = []
    for url in TRANG:
        try:
            r = phien.get(url, timeout=web_watch.TIMEOUT)
            r.raise_for_status()
            for vb in boc_danh_sach(r.text, url):
                van_ban_tim.setdefault(van_ban.chuan_hoa_so_hieu(vb["so_hieu"]).lower(), vb)
        except Exception as e:  # noqa: BLE001 — một trang lỗi, các trang khác vẫn đọc
            loi_trang.append((url, f"{type(e).__name__}: {e}"))
        time.sleep(nghi)
    if not van_ban_tim:
        ket["loi"] = ("; ".join(f"{u}: {l}" for u, l in loi_trang)
                      or "không đọc được văn bản nào trên trang (bố cục đổi?)")
        return ket
    ket["so_link"] = len(van_ban_tim)

    ung_vien = []
    for khoa, vb in van_ban_tim.items():
        _, _, ly_do = phan_loai(vb["so_hieu"])
        if ly_do:
            ket["khong_phai_qppl"] += 1
            continue
        if not vb["tep"]:
            ket["bo_qua"].append({"url": vb.get("chi_tiet") or GOC, "so_hieu": vb["so_hieu"],
                                  "ly_do": "trang không có tệp đính kèm"})
            continue
        ung_vien.append((khoa, vb))

    try:
        co_san = trong_kho([vb["so_hieu"] for _, vb in ung_vien])
    except Exception as e:  # noqa: BLE001
        ket["loi"] = f"không đối chiếu được với kho ({type(e).__name__}: {e}) — không tải gì"
        return ket

    for khoa, vb in ung_vien:
        if khoa in co_san:
            ket["da_co"] += 1
            continue
        if len(ket["moi"]) >= TOI_DA_MOI_LAN:
            ket["bo_qua"].append({"url": vb["tep"][0], "so_hieu": vb["so_hieu"],
                                  "ly_do": f"đã đủ {TOI_DA_MOI_LAN} văn bản lượt này"})
            continue
        url = vb["tep"][0]          # tệp đầu là văn bản chính; phụ lục ghi lại cho người xem
        if url in so:
            continue
        loai = None
        if vb.get("chi_tiet") and web_watch.host_hop_le(vb["chi_tiet"], MIEN):
            try:
                rc = phien.get(vb["chi_tiet"], timeout=web_watch.TIMEOUT)
                if rc.ok:
                    loai = loai_tu_trang_chi_tiet(rc.text)
            except Exception:  # noqa: BLE001 — thiếu loại thì đoán theo ký hiệu
                loai = None
            time.sleep(nghi)
        loai, ngan, ly_do = phan_loai(vb["so_hieu"], loai)
        if ly_do:
            ket["khong_phai_qppl"] += 1
            continue
        dich_dir = thu_muc_ngan(root, ngan)
        if dich_dir is None:
            ket["bo_qua"].append({"url": url, "so_hieu": vb["so_hieu"],
                                  "ly_do": f"kho không có ngăn '{ngan} …' trong '{THU_MUC_LUAT}'"})
            continue
        dich_dir = web_watch.thu_muc_dich(root, str(dich_dir.relative_to(root)))
        duoi = Path(url.split("?", 1)[0]).suffix.lower() or ".pdf"
        dich = dich_dir / ten_tep(vb["so_hieu"], loai, vb.get("ngay_ban_hanh"), duoi)
        meta = {"so_hieu": van_ban.chuan_hoa_so_hieu(vb["so_hieu"]), "loai": loai,
                "trich_yeu": vb.get("trich_yeu") or "",
                "ngay_ban_hanh": vb["ngay_ban_hanh"].isoformat() if vb.get("ngay_ban_hanh") else None,
                "nguon": TEN_NGUON, "trang": vb.get("chi_tiet"),
                "phu_luc": len(vb["tep"]) - 1}
        if dich.exists():
            so[url] = {"key": "local:" + str(dich.relative_to(root)).replace("\\", "/"),
                       "luc": datetime.now(timezone.utc).isoformat(), "ten": dich.name, **meta}
            continue
        if dry_run:
            ket["moi"].append({"url": url, "file": str(dich.relative_to(root)).replace("\\", "/"), **meta})
            continue
        # Sổ ghi TRƯỚC khi tệp vào kho (web_watch.tai_co_so) — xem sự cố 09/12/2026.
        rel = str(dich.relative_to(root)).replace("\\", "/")
        muc = {"key": "local:" + rel, "luc": datetime.now(timezone.utc).isoformat(),
               "ten": dich.name, **meta}
        duong_dan, ly_do = web_watch.tai_co_so(phien, so, url, muc, dich, MIEN, tai_tep)
        if ly_do:
            ket["bo_qua"].append({"url": url, "so_hieu": vb["so_hieu"], "ly_do": ly_do})
        else:
            ket["moi"].append({"url": url, "file": rel, **meta})
        time.sleep(nghi)
    if loi_trang:
        ket["bo_qua"].extend({"url": u, "ly_do": "trang danh sách lỗi: " + l}
                             for u, l in loi_trang)
    return ket
