"""ban_tin_van_ban.py — Bản tin văn bản pháp luật hằng ngày + nhập hiệu lực từ vbpl.vn.

Yêu cầu chủ dự án 09/12/2026: mỗi ngày biết văn bản nào MỚI vào kho, văn bản
nào SẮP có hiệu lực, văn bản nào HẾT hiệu lực. Ba danh sách đều tính từ chính
CSDL — không gọi mạng:

  · mới       — sổ "đã tải" của bộ quét web (web_watch_seen) đối chiếu bảng
                documents: đã học chưa, đang chờ duyệt hay đã vào kho.
  · sắp có HL — văn bản luật có ngay_hieu_luc (bóc từ câu "có hiệu lực kể từ
                ngày…" lúc học) trong N ngày tới.
  · hết HL    — văn bản là đích của quan hệ thay thế / bãi bỏ mà văn bản nguồn
                sắp hoặc vừa tới ngày có hiệu lực; cộng ngày hết hiệu lực trong
                tệp Excel vbpl nhập gần nhất.

vbpl.vn (nguồn chuẩn về hiệu lực, chủ dự án chốt 17/09/2026) dựng trang bằng
JavaScript sau lớp chống bot + reCAPTCHA (kiểm 09/12/2026) — máy chủ không cào
được một cách đàng hoàng. Đường chính thức: người dùng bấm "Xuất Excel" trên
vbpl.vn rồi tải tệp lên thẻ Văn bản pháp luật mới; `doc_excel_vbpl` +
`doi_chieu_vbpl` xem trước, bấm Áp dụng mới ghi.

Thay cho deploy/cap-nhat-hieu-luc.sh (tệp TSV tải một lần tháng 9, đã cũ):
nhập Excel lần đầu ghi khoá `vbpl_excel_lan_cuoi`, script cũ thấy khoá đó thì
tự dừng để không đè trạng thái mới bằng dữ liệu cũ mỗi giờ.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

from app import van_ban

SETTING_VBPL = "vbpl_excel_lan_cuoi"
TOI_DA_DONG = 100          # mỗi danh sách trong bản tin
TOI_DA_EXCEL = 200_000     # số dòng đọc tối đa của một tệp Excel

# Văn bản người duyệt đã đặt hiệu lực bằng tay — máy không đè (cùng tiêu chí
# với app/backfill_hieu_luc.py).
_DAT_TAY = """
    SELECT DISTINCT entity_id FROM audit_log
     WHERE action IN ('edit_doc_van_ban_meta','approve_label')
       AND entity='documents' AND entity_id IS NOT NULL
       AND detail::text ~ '"trang_thai_hieu_luc":\\s*"'"""


def _iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


# ---------------------------------------------------------------------------
# Bản tin
# ---------------------------------------------------------------------------
def _moi_tu_so(cur, so_da_tai: dict, tu_ngay: datetime) -> list:
    """Văn bản bộ quét web tải về từ `tu_ngay`, kèm trạng thái trong kho."""
    muc = []
    for url, v in (so_da_tai or {}).items():
        try:
            luc = datetime.fromisoformat(str(v.get("luc")))
        except (TypeError, ValueError):
            continue
        if luc.tzinfo is None:
            luc = luc.replace(tzinfo=timezone.utc)
        if luc >= tu_ngay and v.get("key"):
            muc.append((luc, url, v))
    muc.sort(key=lambda x: x[0], reverse=True)
    muc = muc[:TOI_DA_DONG]
    khoa = [v["key"] for _, _, v in muc]
    theo_khoa = {}
    if khoa:
        # Tài liệu đã gỡ đổi khoá thành 'da_go:<id>:<khoá cũ>' — vẫn phải nhận ra.
        cur.execute(
            """SELECT CASE WHEN drive_file_id LIKE 'da_go:%%'
                           THEN regexp_replace(drive_file_id, '^da_go:[0-9]+:', '')
                           ELSE drive_file_id END AS khoa,
                      id, title, approved, coalesce(active,true), so_hieu,
                      ngay_hieu_luc, trang_thai_hieu_luc
                 FROM documents
                WHERE drive_file_id = ANY(%s)
                   OR (drive_file_id LIKE 'da_go:%%'
                       AND regexp_replace(drive_file_id, '^da_go:[0-9]+:', '') = ANY(%s))""",
            (khoa, khoa))
        for r in cur.fetchall():
            theo_khoa[r[0]] = r
    ra = []
    for luc, url, v in muc:
        r = theo_khoa.get(v["key"])
        if r is None:
            trang_thai = "cho_hoc"
        elif not r[4]:
            trang_thai = "da_go"
        elif not r[3]:
            trang_thai = "cho_duyet"
        else:
            trang_thai = "da_vao_kho"
        ra.append({
            "luc": luc.isoformat(), "url": url, "ten_tep": v.get("ten"),
            "so_hieu": (r[5] if r else None) or v.get("so_hieu"),
            "loai": v.get("loai"), "trich_yeu": v.get("trich_yeu") or (r[2] if r else None),
            "ngay_ban_hanh": v.get("ngay_ban_hanh"), "nguon": v.get("nguon"),
            "trang": v.get("trang"), "phu_luc": v.get("phu_luc") or 0,
            "document_id": r[1] if r else None, "title": r[2] if r else None,
            "ngay_hieu_luc": _iso(r[6]) if r else None,
            "trang_thai_hieu_luc": r[7] if r else None,
            "trang_thai": trang_thai,
        })
    return ra


def _sap_hieu_luc(cur, hom_nay: date, so_ngay: int) -> list:
    cur.execute(
        """SELECT DISTINCT ON (lower(so_hieu))
                  id, so_hieu, title, trich_yeu, loai_van_ban, ngay_hieu_luc, approved
             FROM documents
            WHERE doc_type='law' AND coalesce(active,true) AND so_hieu IS NOT NULL
              AND ngay_hieu_luc > %s AND ngay_hieu_luc <= %s
            ORDER BY lower(so_hieu), approved DESC, id DESC""",
        (hom_nay, hom_nay + timedelta(days=so_ngay)))
    ra = [{"document_id": r[0], "so_hieu": r[1], "title": r[2], "trich_yeu": r[3],
           "loai_van_ban": r[4], "ngay": _iso(r[5]), "da_duyet": bool(r[6])}
          for r in cur.fetchall()]
    ra.sort(key=lambda x: (x["ngay"] or "", x["so_hieu"] or ""))
    return ra[:TOI_DA_DONG]


def _het_hieu_luc(cur, hom_nay: date, so_ngay: int, tuong_lai: bool) -> list:
    """Văn bản bị thay thế / bãi bỏ bởi văn bản trong kho có ngày hiệu lực
    trong (hôm nay, +N] (tuong_lai) hoặc [-N, hôm nay] (đã qua)."""
    if tuong_lai:
        dk, a, b = "s.ngay_hieu_luc > %s AND s.ngay_hieu_luc <= %s", hom_nay, hom_nay + timedelta(days=so_ngay)
    else:
        dk, a, b = "s.ngay_hieu_luc >= %s AND s.ngay_hieu_luc <= %s", hom_nay - timedelta(days=so_ngay), hom_nay
    cur.execute(
        f"""SELECT DISTINCT ON (lower(q.so_hieu_dich))
                   q.so_hieu_dich, q.ten_dich, q.loai, s.so_hieu, s.title, s.id,
                   s.ngay_hieu_luc, d.id, d.title, d.trang_thai_hieu_luc
              FROM van_ban_quan_he q
              JOIN documents s ON lower(s.so_hieu)=lower(q.so_hieu_nguon)
                   AND s.doc_type='law' AND coalesce(s.active,true)
              LEFT JOIN LATERAL (
                   SELECT d.id, d.title, d.trang_thai_hieu_luc FROM documents d
                    WHERE d.doc_type='law' AND coalesce(d.active,true)
                      AND lower(d.so_hieu)=lower(q.so_hieu_dich)
                    ORDER BY d.approved DESC, d.id DESC LIMIT 1) d ON true
             WHERE q.loai IN ('thay_the','bai_bo') AND q.so_hieu_dich IS NOT NULL
               AND lower(q.so_hieu_nguon) <> lower(q.so_hieu_dich)
               AND {dk}
             ORDER BY lower(q.so_hieu_dich), s.ngay_hieu_luc""",
        (a, b))
    ra = [{"so_hieu": r[0], "ten": r[8] or r[1], "loai_quan_he": r[2],
           "boi_so_hieu": r[3], "boi_title": r[4], "boi_document_id": r[5],
           "ngay": _iso(r[6]), "document_id": r[7], "trang_thai_hieu_luc": r[9],
           "nguon": "quan_he"}
          for r in cur.fetchall()]
    ra.sort(key=lambda x: (x["ngay"] or "", x["so_hieu"] or ""), reverse=not tuong_lai)
    return ra[:TOI_DA_DONG]


def _het_tu_vbpl(lan_cuoi: dict, hom_nay: date, so_ngay: int, tuong_lai: bool) -> list:
    ra = []
    for m in (lan_cuoi or {}).get("ngay_het") or []:
        try:
            ngay = date.fromisoformat(m.get("ngay"))
        except (TypeError, ValueError):
            continue
        trong = (hom_nay < ngay <= hom_nay + timedelta(days=so_ngay)) if tuong_lai \
            else (hom_nay - timedelta(days=so_ngay) <= ngay <= hom_nay)
        if trong:
            ra.append({"so_hieu": m.get("so_hieu"), "ten": m.get("ten"), "ngay": ngay.isoformat(),
                       "document_id": None, "nguon": "vbpl"})
    return ra


def ban_tin(so_ngay: int = 30, hom_nay: date | None = None) -> dict:
    from app import db, settings, web_watch
    so_ngay = max(1, min(int(so_ngay or 30), 180))
    hom_nay = hom_nay or date.today()
    tu = datetime.now(timezone.utc) - timedelta(days=so_ngay)
    try:
        so_da_tai = json.loads(settings.get(web_watch.SETTING_DA_TAI) or "{}")
    except (TypeError, ValueError):
        so_da_tai = {}
    try:
        trang_thai = json.loads(settings.get(web_watch.SETTING_TRANG_THAI) or "null")
    except (TypeError, ValueError):
        trang_thai = None
    try:
        lan_cuoi = json.loads(settings.get(SETTING_VBPL) or "null") or {}
    except (TypeError, ValueError):
        lan_cuoi = {}
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            moi = _moi_tu_so(cur, so_da_tai, tu)
            sap = _sap_hieu_luc(cur, hom_nay, so_ngay)
            sap_het = _het_hieu_luc(cur, hom_nay, so_ngay, True)
            vua_het = _het_hieu_luc(cur, hom_nay, so_ngay, False)
    # Gộp ngày hết hiệu lực của vbpl (bỏ số hiệu quan hệ đã nêu).
    for ds, tl in ((sap_het, True), (vua_het, False)):
        co = {van_ban.chuan_hoa_so_hieu(x["so_hieu"] or "") for x in ds}
        for x in _het_tu_vbpl(lan_cuoi, hom_nay, so_ngay, tl):
            if van_ban.chuan_hoa_so_hieu(x["so_hieu"] or "") not in co:
                ds.append(x)
        ds.sort(key=lambda x: (x["ngay"] or "", x["so_hieu"] or ""), reverse=not tl)
    return {
        "so_ngay": so_ngay,
        "hom_nay": hom_nay.isoformat(),
        "cai_dat": {"chinhphu_bat": web_watch.chinhphu_bat(),
                    "can_duyet": web_watch.can_duyet()},
        "lan_quet": trang_thai,
        "vbpl": {k: lan_cuoi.get(k) for k in ("luc", "ten_tep", "so_dong", "so_khop", "so_doi", "nguoi")}
                if lan_cuoi else None,
        "moi": moi,
        "sap_hieu_luc": sap,
        "sap_het_hieu_luc": sap_het[:TOI_DA_DONG],
        "vua_het_hieu_luc": vua_het[:TOI_DA_DONG],
    }


# ---------------------------------------------------------------------------
# Excel xuất từ vbpl.vn — phần thuần
# ---------------------------------------------------------------------------
def _gap(s) -> str:
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.replace("đ", "d").replace("Đ", "D").lower()).strip()


def trang_thai_tu_chu(chu) -> str | None:
    """Chữ cột tình trạng của vbpl → giá trị trang_thai_hieu_luc, hoặc:
    'chua_co' (chưa có hiệu lực — không đổi nhãn, chỉ lấy ngày), None (không rõ).
    "Ngưng hiệu lực" là tạm dừng, không phải hết — không ánh xạ."""
    g = _gap(chu)
    if not g:
        return None
    if "ngung" in g or "tam" in g:
        return None
    if "chua co hieu luc" in g or "chua hieu luc" in g:
        return "chua_co"
    if "het hieu luc mot phan" in g:
        return "het_hieu_luc_mot_phan"
    if "het hieu luc" in g:
        return "het_hieu_luc"
    if "con hieu luc" in g or g == "co hieu luc":
        return "con_hieu_luc"
    return None


def _ngay(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = re.search(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", str(v or ""))
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(v or ""))
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def tim_cot(hang) -> dict | None:
    """Một hàng tiêu đề → {so_hieu, tinh_trang, ngay_hieu_luc, ngay_het, ten} (chỉ số cột)."""
    cot = {}
    for i, o in enumerate(hang):
        g = _gap(o)
        if not g:
            continue
        if "so_hieu" not in cot and ("so ky hieu" in g or g in ("so hieu", "so van ban")):
            cot["so_hieu"] = i
        elif "ngay_het" not in cot and "het hieu luc" in g and "ngay" in g:
            cot["ngay_het"] = i
        elif "ngay_hieu_luc" not in cot and "hieu luc" in g and "ngay" in g:
            cot["ngay_hieu_luc"] = i
        elif "tinh_trang" not in cot and ("tinh trang" in g or "trang thai" in g
                                          or g in ("hieu luc", "hieu luc van ban")):
            cot["tinh_trang"] = i
        elif "ten" not in cot and (g in ("ten van ban", "trich yeu", "tieu de") or "trich yeu" in g):
            cot["ten"] = i
    if "so_hieu" in cot and ("tinh_trang" in cot or "ngay_het" in cot or "ngay_hieu_luc" in cot):
        return cot
    return None


def doc_hang(hang_iter) -> list:
    """Các hàng (list giá trị ô) → [{so_hieu, tinh_trang, chu_tinh_trang,
    ngay_hieu_luc, ngay_het, ten}]. Tìm hàng tiêu đề trong 30 hàng đầu.
    Không thấy cột cần thiết → ValueError (câu cho người dùng đọc)."""
    cot, ra, dem = None, [], 0
    for hang in hang_iter:
        dem += 1
        if dem > TOI_DA_EXCEL:
            raise ValueError(f"Tệp quá lớn (hơn {TOI_DA_EXCEL:,} dòng) — lọc bớt trên vbpl.vn rồi xuất lại.")
        hang = list(hang or [])
        if cot is None:
            cot = tim_cot(hang)
            if cot is None and dem >= 30:
                break
            continue

        def o(k):
            i = cot.get(k)
            return hang[i] if i is not None and i < len(hang) else None
        so = van_ban.chuan_hoa_so_hieu(str(o("so_hieu") or ""))
        if not so or "/" not in so:
            continue
        chu = str(o("tinh_trang") or "").strip()
        ra.append({"so_hieu": so, "tinh_trang": trang_thai_tu_chu(chu), "chu_tinh_trang": chu,
                   "ngay_hieu_luc": _ngay(o("ngay_hieu_luc")), "ngay_het": _ngay(o("ngay_het")),
                   "ten": str(o("ten") or "").strip()[:300] or None})
    if cot is None:
        raise ValueError("Không tìm thấy hàng tiêu đề có cột 'Số ký hiệu' và 'Tình trạng hiệu lực' "
                         "(hoặc 'Ngày có hiệu lực'). Hãy tải đúng tệp bấm 'Xuất Excel' trên vbpl.vn.")
    return ra


def doc_excel_vbpl(du_lieu: bytes, ten_tep: str = "") -> list:
    duoi = (ten_tep or "").lower().rsplit(".", 1)[-1] if "." in (ten_tep or "") else ""
    if du_lieu[:4] == b"PK\x03\x04":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(du_lieu), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Không mở được tệp Excel: {type(e).__name__}") from None
        try:
            loi = None
            for ws in wb.worksheets:
                try:
                    return doc_hang(ws.iter_rows(values_only=True))
                except ValueError as e:
                    loi = e
            raise loi or ValueError("Tệp Excel không có trang tính nào.")
        finally:
            wb.close()
    if duoi in ("csv", "tsv", "txt") or du_lieu[:3] == b"\xef\xbb\xbf":
        import csv
        chu = du_lieu.decode("utf-8-sig", errors="replace")
        dau = "\t" if chu.count("\t") > chu.count(",") else ","
        return doc_hang(csv.reader(io.StringIO(chu), delimiter=dau))
    if du_lieu[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("Tệp .xls đời cũ chưa đọc được — mở bằng Excel, lưu thành .xlsx rồi tải lại.")
    raise ValueError("Chỉ nhận tệp .xlsx (hoặc .csv) xuất từ vbpl.vn.")


# Thứ bậc "xấu đi" — máy chỉ ghi theo chiều xấu đi; nâng 'hết' lên 'còn' phải
# do người (vbpl có lúc cập nhật chậm hơn chính văn bản thay thế trong kho).
_BAC = {"chua_ro": 0, "con_hieu_luc": 1, "het_hieu_luc_mot_phan": 2, "het_hieu_luc": 3}


def ke_hoach(dong_excel: list, trong_kho: list, dat_tay: set) -> dict:
    """Thuần: so dòng Excel với văn bản trong kho → việc cần làm.

    trong_kho: [(id, so_hieu, trang_thai, ngay_hieu_luc)]. Trả
    {doi: [...], lech: [...], ngay: [...], so_dong, so_khop, khong_ro}."""
    theo_so = {}
    for d in dong_excel:
        theo_so.setdefault(d["so_hieu"].lower(), d)
    doi, lech, ngay = [], [], []
    khop = set()
    for doc_id, so_hieu, tt, nhl in trong_kho:
        d = theo_so.get(van_ban.chuan_hoa_so_hieu(so_hieu or "").lower())
        if not d:
            continue
        khop.add(d["so_hieu"].lower())
        tt = tt or "chua_ro"
        moi = d["tinh_trang"]
        if moi in _BAC and moi != tt and doc_id not in dat_tay:
            muc = {"document_id": doc_id, "so_hieu": so_hieu, "tu": tt, "thanh": moi,
                   "chu": d["chu_tinh_trang"]}
            (doi if _BAC[moi] > _BAC[tt] else lech).append(muc)
        if d["ngay_hieu_luc"] and not nhl:
            ngay.append({"document_id": doc_id, "so_hieu": so_hieu,
                         "ngay_hieu_luc": d["ngay_hieu_luc"]})
    khong_ro = sum(1 for d in dong_excel if d["tinh_trang"] is None)
    return {"doi": doi, "lech": lech, "ngay": ngay, "so_dong": len(dong_excel),
            "so_khop": len(khop), "khong_ro": khong_ro}


def doi_chieu_vbpl(dong_excel: list, ghi: bool = False, user_id=None, ten_tep: str = "") -> dict:
    """Đối chiếu tệp vbpl với kho; ghi=True mới cập nhật CSDL.

    Chốt: tệp mà quá nửa số dòng không đọc ra tình trạng thì từ chối — đúng
    kiểu sự cố 05/10/2026 (đọc nhầm cột, cả kho bị ghi "còn hiệu lực")."""
    from app import db, khoa_quet, settings
    if not dong_excel:
        raise ValueError("Tệp không có dòng văn bản nào.")
    co_tt = sum(1 for d in dong_excel if d["tinh_trang"] is not None)
    co_ngay = sum(1 for d in dong_excel if d["ngay_hieu_luc"] or d["ngay_het"])
    if co_tt * 2 < len(dong_excel) and co_ngay * 2 < len(dong_excel):
        raise ValueError(f"Chỉ {co_tt}/{len(dong_excel)} dòng đọc ra tình trạng hiệu lực — "
                         "có vẻ đọc nhầm cột, không áp dụng. Gửi tệp cho IT xem.")
    ds = sorted({d["so_hieu"].lower() for d in dong_excel})
    with khoa_quet.giu(cho=True) if ghi else _khong_khoa():
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT id, so_hieu, trang_thai_hieu_luc, ngay_hieu_luc FROM documents
                        WHERE doc_type='law' AND coalesce(active,true) AND so_hieu IS NOT NULL
                          AND lower(so_hieu)=ANY(%s)""", (ds,))
                trong_kho = cur.fetchall()
                cur.execute(_DAT_TAY)
                dat_tay = {r[0] for r in cur.fetchall()}
                kh = ke_hoach(dong_excel, trong_kho, dat_tay)
                if ghi:
                    for m in kh["doi"]:
                        cur.execute("UPDATE documents SET trang_thai_hieu_luc=%s, updated_at=now() "
                                    "WHERE id=%s", (m["thanh"], m["document_id"]))
                    for m in kh["ngay"]:
                        cur.execute("UPDATE documents SET ngay_hieu_luc=%s, updated_at=now() "
                                    "WHERE id=%s AND ngay_hieu_luc IS NULL",
                                    (m["ngay_hieu_luc"], m["document_id"]))
            if ghi:
                db.audit(conn, user_id, "nhap_hieu_luc_vbpl", "documents", None,
                         {"ten_tep": ten_tep, "so_dong": kh["so_dong"], "so_khop": kh["so_khop"],
                          "so_doi": len(kh["doi"]), "so_ngay": len(kh["ngay"]),
                          "so_lech": len(kh["lech"])})
    if ghi:
        hom_nay = date.today()
        ngay_het = sorted(
            ({"so_hieu": d["so_hieu"], "ten": d["ten"], "ngay": d["ngay_het"].isoformat()}
             for d in dong_excel if d["ngay_het"] and d["ngay_het"] >= hom_nay - timedelta(days=180)),
            key=lambda x: x["ngay"])[:2000]
        settings.set_system(SETTING_VBPL, json.dumps({
            "luc": datetime.now(timezone.utc).isoformat(), "ten_tep": ten_tep,
            "so_dong": kh["so_dong"], "so_khop": kh["so_khop"], "so_doi": len(kh["doi"]),
            "nguoi": user_id, "ngay_het": ngay_het}, ensure_ascii=False))

    def _gon(ds_):
        return [{**m, **({"ngay_hieu_luc": _iso(m["ngay_hieu_luc"])} if "ngay_hieu_luc" in m else {})}
                for m in ds_[:50]]
    return {"da_ghi": ghi, "so_dong": kh["so_dong"], "so_khop": kh["so_khop"],
            "khong_ro": kh["khong_ro"], "so_doi": len(kh["doi"]), "so_ngay": len(kh["ngay"]),
            "so_lech": len(kh["lech"]), "doi": _gon(kh["doi"]), "lech": _gon(kh["lech"]),
            "ngay": _gon(kh["ngay"])}


class _khong_khoa:
    def __enter__(self):
        return True

    def __exit__(self, *a):
        return False
