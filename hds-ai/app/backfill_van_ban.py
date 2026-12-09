"""backfill_van_ban.py — Điền danh tính + quan hệ văn bản cho KHO ĐÃ HỌC.

Metadata mới (số hiệu, loại, trích yếu, ngày, quan hệ thay thế/sửa đổi) chỉ tự
được bóc khi file được học MỚI hoặc học LẠI (nội dung đổi). Kho hiện có hàng
trăm văn bản luật nội dung không đổi — bộ quét bỏ qua chúng mãi mãi, nên phải
backfill một lần sau deploy. TUYỆT ĐỐI không "học lại cả kho" để backfill:
decide_approval bắt mọi PDF rơi lại hàng chờ duyệt — làm vậy là gỡ cả kho
luật đang phục vụ trả lời (bài học được ghi ở learn-paths 27/08).

Ba việc, theo thứ tự:

1. **Metadata** (mặc định): tài liệu law/an_le/ban_an chưa có so_hieu → đọc
   lại file gốc (source_path), bóc danh tính, UPDATE documents. File mất trên
   đĩa thì bóc từ chunks ghép lại (kém hơn: phần mở đầu của kho cũ đã bị vứt
   lúc cắt đoạn, nhưng số hiệu vẫn nằm trong header từng đoạn).
   KHÔNG lọc label_verified: tài liệu đang chờ duyệt cũng cần metadata để
   form duyệt điền sẵn.
2. **Quan hệ**: với văn bản law có số hiệu → bóc quan hệ từ toàn văn, ghi
   van_ban_quan_he, rồi hạ trạng thái hiệu lực toàn kho một lượt.
3. **--lam-lai-doan** (tùy chọn, tốn thời gian embed): cắt lại + embed lại
   đoạn cho văn bản law có file gốc — để kho cũ cũng có đoạn "Phần mở đầu"
   và trích dẫn đầy đủ ("Bộ luật Lao động số 45/2019/QH14" thay vì
   "Bộ luật số 45/2019/QH14") trong TỪNG vector. Giữ nguyên bản ghi documents
   (id, trạng thái duyệt KHÔNG đổi) — chỉ DELETE/INSERT chunks, đúng khuôn
   PUT /review/{id}/content.

4. **--sua-nhan** (nhanh, KHÔNG embed): chỉ sửa NHÃN Chương/Mục/Điều ở đầu
   mỗi đoạn và cột ``section_title``. Dùng khi bộ cắt đổi cách tính nhãn
   (18/09/2026: Mục của Chương trước bị dán sang Chương sau — Điều 111–113
   Luật Doanh nghiệp mang nhãn "Mục 2. Công ty TNHH một thành viên").
   Cắt lại trong bộ nhớ, **đối chiếu từng đoạn**: chỉ ghi khi số đoạn và
   THÂN đoạn khớp y nguyên, tức chắc chắn chỉ có nhãn đổi. Vector giữ
   nguyên (nó được tính từ nhãn cũ, nhưng khác biệt chỉ nằm ở một dòng nhãn
   — đổi lại toàn kho tốn hàng chục giờ GPU mà gần như không đổi thứ hạng).
   Ngăn "1. VĂN BẢN PHÁP LUẬT" hiện có 10.221 văn bản / 390.210 đoạn: học
   lại ≈ 30 giờ, sửa nhãn ≈ vài phút.

Chạy:  python -m app.backfill_van_ban            # metadata + quan hệ
       python -m app.backfill_van_ban --dry-run  # chỉ liệt kê, không ghi
       python -m app.backfill_van_ban --lam-lai-doan   # thêm bước 3
       python -m app.backfill_van_ban --doc-id 123 --tat-ca --lam-lai-doan
       python -m app.backfill_van_ban --sua-nhan --dry-run   # đếm đoạn sai nhãn
       python -m app.backfill_van_ban --sua-nhan             # sửa nhãn thật
       python -m app.backfill_van_ban --quan-he-lai --dry-run   # bóc lại quan hệ "đã được sửa đổi"
       python -m app.backfill_van_ban --sua-dieu --het-han --dry-run  # sửa đổi theo Điều + ngày tự hết hạn
                                          # một tài liệu: bóc lại danh tính + cắt lại
                                          # đoạn dù đã có khuôn mới (sửa nhãn sai)
"""
import json
import sys
from datetime import date
from pathlib import Path

from app import db, khoa_quet, van_ban

# Bước sửa nhãn giữ khoá CHUNG với bộ quét kho (app/khoa_quet.py). Hai bộ cùng
# ghi bảng chunks là hỏng dữ liệu — bài học lô 26k bản án: "hai learner không
# chạy song song".


def _doc_text(doc_id, source_path, da_sua_tay=False):
    """Toàn văn của tài liệu: ưu tiên file gốc, rơi về chunks khi file mất.

    ``da_sua_tay`` (extraction_status='edited'): người duyệt đã chữa chữ OCR
    trong CSDL, file gốc trên đĩa vẫn là bản sai. Đọc lại file là bóc metadata
    từ đúng những con số vừa được sửa — phải lấy chữ từ chunks.
    """
    if source_path and not da_sua_tay:
        path = Path(source_path)
        if path.exists():
            try:
                from app.ingest import clean, extract_text_with_metadata
                return clean(extract_text_with_metadata(path).text), "file"
            except Exception as e:  # noqa: BLE001 - file hỏng thì còn đường chunks
                print(f"     [!] đọc file gốc lỗi ({e}) — dùng chunks")
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT string_agg(content, E'\n\n' ORDER BY chunk_index)
                             FROM chunks WHERE document_id=%s""", (doc_id,))
            row = cur.fetchone()
    return (row[0] or "") if row else "", "chunks"


def buoc_metadata(dry_run=False, doc_id=None, tat_ca=False):
    """Bước 1+2: điền danh tính, ghi quan hệ, hạ trạng thái hiệu lực."""
    sql = """SELECT d.id, d.title, d.doc_type, d.source_path,
                    coalesce(d.extraction_status,'ready')='edited'
               FROM documents d
              WHERE d.doc_type IN ('law','an_le','ban_an')
                AND coalesce(d.active,true)"""
    params = []
    if not tat_ca:
        sql += " AND d.so_hieu IS NULL"
    if doc_id:
        sql += " AND d.id=%s"
        params.append(doc_id)
    sql += " ORDER BY d.id"
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    if not rows:
        print("Không có tài liệu nào cần điền metadata.")
        return
    print(f">> Điền danh tính cho {len(rows)} tài liệu...")
    n_ok = n_qh = 0
    for did, title, dtype, spath, da_sua_tay in rows:
        text, nguon_chu = _doc_text(did, spath, da_sua_tay)
        if not text.strip():
            print(f"  [{did}] {str(title)[:45]:45s} — KHÔNG CÓ CHỮ, bỏ qua")
            continue
        # Tên file gốc là nguồn số hiệu đáng tin nhất (docx tải về không có
        # dòng "Số: …"); file mất trên đĩa thì tiêu đề (= tên file bỏ đuôi).
        meta = van_ban.boc_metadata(text, ten_file=(Path(spath).name if spath else title))
        if not meta.get("so_hieu") and not meta.get("loai_van_ban"):
            print(f"  [{did}] {str(title)[:45]:45s} — không bóc được gì ({nguon_chu})")
            continue
        if dry_run:
            print(f"  [{did}] {str(title)[:45]:45s} → {meta.get('so_hieu')} "
                  f"| {meta.get('loai_van_ban')} | {str(meta.get('trich_yeu'))[:40]}")
            continue
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""UPDATE documents SET so_hieu=%s,loai_van_ban=%s,
                                      trich_yeu=%s,ngay_ban_hanh=%s,ngay_hieu_luc=%s
                                WHERE id=%s""",
                            (meta.get("so_hieu"), meta.get("loai_van_ban"),
                             meta.get("trich_yeu"), meta.get("ngay_ban_hanh"),
                             meta.get("ngay_hieu_luc"), did))
                qh, _ = van_ban.xu_ly_sau_hoc(cur, dtype, text, meta, doc_id=did)
                n_qh += qh
        n_ok += 1
        print(f"  [{did}] {str(title)[:45]:45s} → {meta.get('so_hieu')} "
              f"({nguon_chu}, {qh} quan hệ)")
    if not dry_run:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                n_ha = van_ban.cap_nhat_hieu_luc(cur)
        print(f"\nXong: {n_ok}/{len(rows)} tài liệu, {n_qh} quan hệ, "
              f"{n_ha} văn bản bị hạ trạng thái hiệu lực.")


def buoc_lam_lai_doan(dry_run=False, doc_id=None, ep=False):
    """Bước 3: cắt + embed lại đoạn cho văn bản luật có file gốc.

    Chỉ chọn tài liệu CHƯA có đoạn 'phan_mo_dau' (dấu hiệu đã cắt theo khuôn
    mới) — chạy lại lần hai không làm lại việc đã làm. Trạng thái duyệt và
    documents.id giữ nguyên tuyệt đối.

    ``ep=True`` (mặc định khi gọi đích danh --doc-id): cắt lại kể cả khi đã có
    khuôn mới — dùng khi danh tính vừa được sửa (11/09/2026: ba bản hợp nhất
    Công báo mang nhãn "Văn bản hợp nhất Văn phòng quốc hội số …" đã có
    'phan_mo_dau' nên bị bỏ qua, nhãn sai không bao giờ được thay).

    Ngoại lệ đã biết: văn bản bắt đầu THẲNG bằng "Điều 1" (không có phần mở
    đầu) không sinh đoạn 'phan_mo_dau' nào, nên mỗi lượt chạy lại đều cắt +
    embed lại nó. Kết quả giống hệt nhau nên không hỏng dữ liệu, chỉ tốn thời
    gian embed — chấp nhận được cho một lệnh chạy tay một lần; dùng --doc-id
    nếu muốn chạy đúng vài tài liệu.

    KHÔNG đụng tài liệu extraction_status='edited': bản người duyệt chữa tay
    nằm trong chunks, còn file gốc trên đĩa vẫn là bản OCR sai.
    """
    sql = """SELECT d.id, d.title, d.doc_type, d.source_path, d.access_level,
                    d.client_id, d.department_id
               FROM documents d
              WHERE d.doc_type='law' AND coalesce(d.active,true)
                AND d.source_path IS NOT NULL
                -- Bản người duyệt đã chữa tay nằm trong chunks, KHÔNG nằm trong
                -- file gốc: cắt lại từ file là xoá sạch công sửa OCR của họ.
                AND coalesce(d.extraction_status,'ready') <> 'edited'"""
    if not ep:
        sql += """
                AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id
                                  AND c.source_locator='phan_mo_dau')"""
    params = []
    if doc_id:
        sql += " AND d.id=%s"
        params.append(doc_id)
    sql += " ORDER BY d.id"
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    if not rows:
        print("Không có văn bản luật nào cần cắt lại đoạn.")
        return
    print(f">> Cắt + embed lại đoạn cho {len(rows)} văn bản luật...")
    from app.ingest import extract_text_with_metadata, split_document_with_metadata
    from app.models import embed
    n_ok = 0
    for did, title, dtype, spath, access_level, client_id, department_id in rows:
        path = Path(spath)
        if not path.exists():
            print(f"  [{did}] {str(title)[:45]:45s} — file gốc mất, bỏ qua")
            continue
        if dry_run:
            print(f"  [{did}] {str(title)[:45]:45s} — sẽ cắt lại")
            continue
        try:
            extraction = extract_text_with_metadata(path)
            pieces = split_document_with_metadata(extraction, dtype, ten_file=path.name)
            if not pieces:
                print(f"  [{did}] {str(title)[:45]:45s} — không chia được đoạn")
                continue
            vecs = embed([p.content for p in pieces])
        except Exception as e:  # noqa: BLE001 - một file hỏng không dừng cả lượt
            print(f"  [{did}] LỖI: {e}")
            continue
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM chunks WHERE document_id=%s", (did,))
                for idx, (piece, vec) in enumerate(zip(pieces, vecs)):
                    cur.execute("""INSERT INTO chunks
                        (document_id,chunk_index,content,page_number,section_title,
                         source_locator,access_level,client_id,department_id,doc_type,embedding)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (did, idx, piece.content, piece.page_number,
                         piece.section_title, piece.source_locator, access_level,
                         client_id, department_id, dtype, json.dumps(vec)))
        n_ok += 1
        print(f"  [{did}] {str(title)[:45]:45s} → {len(pieces)} đoạn")
    print(f"\nXong: {n_ok}/{len(rows)} văn bản đã có đoạn khuôn mới.")


def tach_nhan(content: str):
    """(dòng nhãn, thân đoạn). Đoạn không mở đầu bằng "[…]" thì nhãn rỗng."""
    if content.startswith("["):
        dong, xuong_dong, than = content.partition("\n")
        if xuong_dong and dong.rstrip().endswith("]"):
            return dong, than
    return "", content


def doi_chieu_nhan(pieces, rows):
    """So đoạn CẮT LẠI với đoạn ĐÃ HỌC, trả (danh sách sửa, lý do bỏ qua).

    Thuần, không CSDL — để test được. `rows`: [(chunk_id, chunk_index,
    content, section_title)] đã sắp theo chunk_index.

    Chỉ chấp nhận khi số đoạn bằng nhau VÀ thân từng đoạn giống hệt: lúc đó
    khác biệt duy nhất là nhãn, ghi đè an toàn. Lệch một chút là bộ cắt đã
    đổi cách chia — phải học lại đàng hoàng, không vá nhãn.
    """
    if len(pieces) != len(rows):
        return [], f"lệch số đoạn (kho {len(rows)} ≠ cắt lại {len(pieces)})"
    sua = []
    for piece, (cid, _idx, content, section_title) in zip(pieces, rows):
        nhan_cu, than_cu = tach_nhan(content or "")
        nhan_moi, than_moi = tach_nhan(piece.content)
        if than_cu != than_moi:
            return [], "thân đoạn đã khác — cần học lại, không vá nhãn"
        if nhan_cu != nhan_moi or (section_title or "") != (piece.section_title or ""):
            sua.append((cid, piece.content, piece.section_title))
    return sua, ""


def buoc_sua_nhan(dry_run=False, doc_id=None):
    """Bước 4: sửa nhãn Chương/Mục/Điều, KHÔNG embed lại."""
    from app.ingest import clean, extract_text_with_metadata
    from app.ingest import chunk_law_structured

    sql = """SELECT d.id, d.title, d.source_path
               FROM documents d
              WHERE d.doc_type='law' AND coalesce(d.active,true)
                AND d.source_path IS NOT NULL
                AND coalesce(d.extraction_status,'ready') <> 'edited'"""
    params = []
    if doc_id:
        sql += " AND d.id=%s"
        params.append(doc_id)
    sql += " ORDER BY d.id"
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows_doc = cur.fetchall()
    if not rows_doc:
        print("Không có văn bản luật nào để soát nhãn.")
        return
    print(f">> Soát nhãn {len(rows_doc)} văn bản luật "
          f"({'chỉ xem' if dry_run else 'sẽ ghi'})…")

    n_doc_sua = n_doan_sua = n_bo_qua = n_mat_file = 0
    ly_do = {}
    for i, (did, title, spath) in enumerate(rows_doc, 1):
        path = Path(spath)
        if not path.exists():
            n_mat_file += 1
            continue
        try:
            text = clean(extract_text_with_metadata(path).text)
            pieces = chunk_law_structured(text, ten_file=path.name)
        except Exception as e:  # noqa: BLE001 — một file hỏng không dừng cả lượt
            n_bo_qua += 1
            ly_do[f"đọc lỗi: {type(e).__name__}"] = ly_do.get(
                f"đọc lỗi: {type(e).__name__}", 0) + 1
            continue
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT id, chunk_index, content, section_title
                                 FROM chunks WHERE document_id=%s
                                ORDER BY chunk_index""", (did,))
                rows = cur.fetchall()
            sua, vi_sao = doi_chieu_nhan(pieces, rows)
            if vi_sao:
                n_bo_qua += 1
                ly_do[vi_sao] = ly_do.get(vi_sao, 0) + 1
                continue
            if not sua:
                continue
            n_doc_sua += 1
            n_doan_sua += len(sua)
            print(f"  [{did}] {str(title)[:45]:45s} — {len(sua)} đoạn sai nhãn")
            if dry_run:
                continue
            with conn.cursor() as cur:
                for cid, content, section_title in sua:
                    cur.execute("""UPDATE chunks
                                      SET content=%s, section_title=%s
                                    WHERE id=%s""", (content, section_title, cid))
        if i % 500 == 0:
            print(f"     … đã soát {i}/{len(rows_doc)} văn bản")

    print(f"\n{'Sẽ sửa' if dry_run else 'Đã sửa'}: {n_doan_sua} đoạn của "
          f"{n_doc_sua} văn bản.")
    if n_mat_file:
        print(f"Bỏ qua {n_mat_file} văn bản mất file gốc.")
    for vi_sao, so in sorted(ly_do.items(), key=lambda x: -x[1]):
        print(f"Bỏ qua {so} văn bản — {vi_sao}.")
    if n_bo_qua:
        print("Những văn bản bỏ qua vì lệch cấu trúc cần học lại đàng hoàng "
              "(--lam-lai-doan), không vá nhãn được.")


def buoc_quan_he_lai(dry_run=False, doc_id=None):
    """--quan-he-lai (09/12/2026): bóc LẠI quan hệ cho văn bản luật có câu "đã
    được sửa đổi …" ở phần mở đầu — bộ bóc cũ nhặt nhầm danh sách luật TỪNG sửa
    văn bản đích (Luật 85/2025/QH15 thành "sửa Bộ luật Lao động"). Chỉ ghi văn bản
    có quan hệ đổi; quan hệ tay (nguon='manual') giữ nguyên. KHÔNG đụng chunks,
    documents. Nhãn hiệu lực đã bị hạ nhầm thì không tự nâng lại (máy chỉ hạ) —
    lượt cuối in danh sách văn bản đích mất quan hệ để người xem lại."""
    sql = """SELECT d.id, d.title, d.source_path, d.so_hieu,
                    coalesce(d.extraction_status,'ready')='edited'
               FROM documents d
              WHERE d.doc_type='law' AND coalesce(d.active,true) AND d.so_hieu IS NOT NULL
                AND EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id
                              AND c.chunk_index < 3 AND c.content ILIKE %s)"""
    params = ["%được sửa đổi%"]
    if doc_id:
        sql += " AND d.id=%s"
        params.append(doc_id)
    sql += " ORDER BY d.id"
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    print(f">> Soát lại quan hệ của {len(rows)} văn bản có câu 'đã được sửa đổi'...")
    n_doi, mat_ca = 0, set()
    for did, title, spath, so_hieu, da_sua_tay in rows:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT loai, lower(coalesce(so_hieu_dich,'')) FROM van_ban_quan_he
                                WHERE lower(so_hieu_nguon)=lower(%s) AND nguon='auto'""",
                            (so_hieu,))
                cu = set(cur.fetchall())
        text, _nguon = _doc_text(did, spath, da_sua_tay)
        if not text.strip():
            continue
        meta = van_ban.boc_metadata(text, ten_file=(Path(spath).name if spath else title))
        meta["so_hieu"] = so_hieu          # số hiệu đã duyệt trong CSDL thắng
        moi = {(q["loai"], (q.get("so_hieu_dich") or "").lower())
               for q in van_ban.boc_quan_he(text, so_hieu_minh=so_hieu)}
        goc = meta.get("so_hieu_trong_van_ban")
        if goc and goc != so_hieu:
            moi.add(("hop_nhat", goc.lower()))
        bo = {x for x in cu - moi if x[0] in ("sua_doi_bo_sung", "thay_the", "bai_bo") and x[1]}
        if not bo and not (moi - cu):
            continue
        n_doi += 1
        mat_ca |= {x[1] for x in bo}
        print(f"  [{did}] {so_hieu}: bỏ {sorted(x[1] for x in bo)}"
              f" | thêm {sorted(x[1] for x in moi - cu if x[1])}")
        if dry_run:
            continue
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                van_ban.xu_ly_sau_hoc(cur, "law", text, meta, doc_id=did)
    print(f"\nXong: {n_doi} văn bản đổi quan hệ{' (CHƯA GHI — dry-run)' if dry_run else ''}.")
    if mat_ca:
        print("Văn bản đích mất quan hệ sửa/thay (xem lại nhãn hiệu lực, máy không tự nâng):")
        print("  " + ", ".join(sorted(mat_ca)))


# Văn bản SỬA ĐỔI: lọc thô bằng SQL trước khi đọc toàn văn. Kho 09/12/2026 có
# ~60.000 văn bản luật; lọc theo NỘI DUNG khớp 15.000 (câu "Bãi bỏ Thông tư …"
# ở điều hiệu lực có ở khắp nơi) — mặc định chỉ lấy văn bản mà TÊN/trích yếu nói
# sửa đổi, bổ sung, bãi bỏ (~1.200); --tat-ca mới quét theo nội dung.
_MAU_TEN_SUA = ["%sửa đổi%", "%bổ sung%", "%bãi bỏ%", "%đính chính%"]
_MAU_SUA_DIEU = ["%sửa đổi, bổ sung%như sau%", "%sửa đổi%như sau%", "%bổ sung%như sau%",
                 "%thay thế cụm từ%", "%bỏ cụm từ%", "%bãi bỏ%điều%", "%thay thế từ%"]
# Văn bản tự ghi ngày hết hiệu lực: câu có chủ ngữ "<loại> này".
_MAU_HET_HAN = ["%này có hiệu lực%đến hết ngày%", "%này có hiệu lực%đến ngày%",
                "%này hết hiệu lực%", "%này có hiệu lực%trong thời hạn%",
                "%thời gian thực hiện%đến hết ngày%", "%thời gian áp dụng%đến hết ngày%"]


def _ds_luat(mau, doc_id=None, bo_vbhn=False, theo_ten=None):
    sql = """SELECT d.id, d.so_hieu, d.title, d.ngay_hieu_luc, d.trich_yeu, d.loai_van_ban
               FROM documents d
              WHERE d.doc_type='law' AND coalesce(d.active,true) AND d.so_hieu IS NOT NULL"""
    params = []
    if theo_ten:
        sql += """ AND (coalesce(d.trich_yeu,'') ILIKE ANY(%s) OR coalesce(d.title,'') ILIKE ANY(%s))"""
        params += [theo_ten, theo_ten]
    else:
        sql += """ AND EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id
                                  AND c.content ILIKE ANY(%s))"""
        params.append(mau)
    if bo_vbhn:
        sql += " AND d.so_hieu NOT ILIKE %s"
        params.append("%VBHN%")
    if doc_id:
        sql += " AND d.id=%s"
        params.append(doc_id)
    sql += " ORDER BY d.id"
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def buoc_sua_dieu(dry_run=False, doc_id=None, tat_ca=False):
    """--sua-dieu (09/12/2026): bóc bảng sửa đổi THEO ĐIỀU (van_ban_sua_dieu)
    cho văn bản sửa đổi ĐÃ CÓ trong kho — văn bản học mới tự bóc lúc học
    (van_ban.xu_ly_sau_hoc). Đọc chữ từ chunks (không parse lại PDF). Chỉ ghi
    bảng van_ban_sua_dieu + ngày hết hạn của văn bản gốc bị sửa khoản hiệu lực;
    KHÔNG đụng chunks/vector. Bản hợp nhất bỏ qua: chú thích "được sửa đổi theo
    …" của nó không phải lệnh sửa."""
    from collections import Counter

    from app import sua_dieu
    rows = _ds_luat(_MAU_SUA_DIEU, doc_id, bo_vbhn=True,
                    theo_ten=None if (tat_ca or doc_id) else _MAU_TEN_SUA)
    print(f">> Soát {len(rows)} văn bản luật có lời văn sửa đổi/bãi bỏ...")
    n_vb, n_dong, theo_loai = 0, 0, Counter()
    for did, so_hieu, title, _hl, trich_yeu, loai_vb in rows:
        text, _ = _doc_text(did, None)
        if not text.strip():
            continue
        try:
            dong = sua_dieu.boc_sua_dieu(text, so_hieu_minh=so_hieu)
        except Exception as e:  # noqa: BLE001 — một văn bản lạ không dừng cả lượt
            print(f"  [{did}] {so_hieu}: LỖI bóc {type(e).__name__}: {e}")
            continue
        if not dong:
            continue
        n_vb += 1
        n_dong += len(dong)
        theo_loai.update(d["loai"] for d in dong)
        goc = Counter(d["so_hieu_goc"] for d in dong)
        print(f"  [{did}] {so_hieu}: {len(dong)} dòng → "
              + ", ".join(f"{g} ×{n}" for g, n in goc.most_common(6)))
        if dry_run:
            continue
        ten = van_ban.ten_day_du({"loai_van_ban": loai_vb, "trich_yeu": trich_yeu,
                                  "so_hieu": so_hieu}) or title
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                sua_dieu.ghi_sua_dieu(cur, so_hieu, ten, dong)
                sua_dieu.cap_nhat_het_han_theo_sua(cur, set(goc))
    print(f"\nXong: {n_vb} văn bản sửa đổi, {n_dong} dòng "
          f"({', '.join(f'{k} {v}' for k, v in theo_loai.most_common())})"
          f"{' (CHƯA GHI — dry-run)' if dry_run else ''}.")


def buoc_het_han(dry_run=False, doc_id=None):
    """--het-han (09/12/2026): ghi ngày TỰ hết hiệu lực (documents.ngay_het_hieu_luc)
    cho văn bản ĐÃ CÓ trong kho mà nội dung tự ghi ("Nghị quyết này có hiệu lực
    … đến hết ngày 31/12/2025"); ngày đã qua thì hạ nhãn het_hieu_luc. Tính cả
    văn bản sửa chính khoản hiệu lực (gia hạn)."""
    from app import sua_dieu
    rows = _ds_luat(_MAU_HET_HAN, doc_id)
    print(f">> Soát {len(rows)} văn bản luật có câu về thời hạn hiệu lực...")
    n, n_qua = 0, 0
    for did, so_hieu, _title, ngay_hl, _ty, _lvb in rows:
        text, _ = _doc_text(did, None)
        ngay = sua_dieu.boc_ngay_het_hieu_luc(text, ngay_hl)
        if not ngay:
            continue
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                ngay = sua_dieu.ngay_het_sau_sua(ngay, sua_dieu.doc_sua_dieu(cur, [so_hieu]))
                if not dry_run:
                    sua_dieu.ghi_ngay_het_hieu_luc(cur, did, ngay)
        n += 1
        qua = ngay <= date.today()
        n_qua += qua
        print(f"  [{did}] {so_hieu}: hết hiệu lực từ {ngay:%d/%m/%Y}"
              + (" — ĐÃ QUA, hạ nhãn" if qua else ""))
    print(f"\nXong: {n} văn bản tự ghi ngày hết, {n_qua} đã quá hạn"
          f"{' (CHƯA GHI — dry-run)' if dry_run else ''}.")


if __name__ == "__main__":
    args = sys.argv[1:]
    dry = "--dry-run" in args
    mot_id = None
    if "--doc-id" in args:
        mot_id = int(args[args.index("--doc-id") + 1])
    if "--sua-nhan" in args:
        # Sửa nhãn là việc riêng, KHÔNG kéo theo bước metadata/quan hệ.
        from app import kho
        try:
            dang_quet = kho.trang_thai_quet().get("dang_chay")
        except Exception:  # noqa: BLE001 — không đọc được trạng thái thì cứ thử khoá
            dang_quet = False
        if dang_quet:
            print("Bộ quét kho ĐANG CHẠY — dừng lại để hai bộ không cùng ghi "
                  "bảng chunks. Đợi quét xong rồi chạy lại.")
            sys.exit(1)
        with khoa_quet.giu(cho=False) as co_khoa:
            if not co_khoa:
                print("Không lấy được khoá quét kho (lượt quét khác đang giữ). "
                      "Đợi rồi chạy lại.")
                sys.exit(1)
            buoc_sua_nhan(dry_run=dry, doc_id=mot_id)
        sys.exit(0)
    if "--quan-he-lai" in args:
        buoc_quan_he_lai(dry_run=dry, doc_id=mot_id)
        sys.exit(0)
    if "--sua-dieu" in args or "--het-han" in args:
        # Chỉ ghi bảng van_ban_sua_dieu + cột ngày hết hạn; không đụng chunks.
        if "--sua-dieu" in args:
            buoc_sua_dieu(dry_run=dry, doc_id=mot_id, tat_ca="--tat-ca" in args)
        if "--het-han" in args:
            buoc_het_han(dry_run=dry, doc_id=mot_id)
        sys.exit(0)
    buoc_metadata(dry_run=dry, doc_id=mot_id, tat_ca="--tat-ca" in args)
    if "--lam-lai-doan" in args:
        buoc_lam_lai_doan(dry_run=dry, doc_id=mot_id, ep=("--ep" in args) or bool(mot_id))
