"""khoa_quet.py — MỘT khoá cho mọi bộ học ghi vào kho.

Hai bộ học cùng đọc/ghi một tệp, cùng bảng documents/chunks là hỏng dữ liệu
(bài học lô 26k bản án: "hai learner không chạy song song"). Trước 11/11/2026
có sáu bản sao hàm khoá ở sáu mô-đun, mỗi bản một kiểu: bản thì tôn trọng biến
HDS_KHOA_QUET_KHO, bản viết cứng /tmp/…; bản mở "w", bản mở "a"; còn nút
"Quét ngay", timer systemd và lượt chạy tay --thu-lai-loi thì không khoá gì —
hệ quả đã thấy là tệp đã học vẫn hiện "lỗi" mãi. Nay mọi nơi đi qua đây.

Đường dẫn VIẾT CỨNG, bỏ biến HDS_KHOA_QUET_KHO: biến môi trường chỉ tới được
tiến trình nào nạp đúng .env (backend thì có, script shell, timer systemd và
lệnh python chạy tay từ SSH thì tuỳ), nên đặt nó là âm thầm tách khoá làm hai —
đúng cái lỗi khoá sinh ra để chặn. Không ai cần đổi tệp này; test thì vá
TEP_KHOA trên mô-đun.

flock gắn với TỆP ĐANG MỞ (open file description), không gắn với tiến trình:
hai lần open() trong cùng tiến trình vẫn chặn nhau. Vì vậy một luồng đã giữ
khoá mà gọi lại giu() (học ngay → hàm học → giu()) thì chỉ đếm sâu, không mở
lại — nếu mở lại là luồng tự chặn chính nó. Cũng vì thế script cha đã flock thì
tiến trình con KHÔNG được flock lại cùng tệp (con sẽ thấy "người khác giữ"):
deploy/hoc-tu-thu-muc.sh chỉ còn THỬ khoá rồi nhả, để run() tự giữ.

Máy dev Windows không có fcntl: không có bộ quét nào để tranh, chạy không khoá.
"""
from __future__ import annotations

import contextlib
import sys
import threading
from pathlib import Path

TEP_KHOA = Path("/tmp/hds-ai-quet-kho.lock")

_rieng = threading.local()


@contextlib.contextmanager
def giu(cho: bool = True):
    """Giữ khoá quét kho trong khối `with`.

    cho=True  — chờ tới khi lấy được (luồng học nền: đợi lượt quét xong).
    cho=False — không đợi; người khác đang giữ thì `yield False` để nơi gọi
                tự thoát (bộ quét, script backfill).
    yield True khi đã giữ khoá — hoặc khi máy không có fcntl / không mở được
    tệp khoá (giữ cách cũ: học không khoá còn hơn không học, có cảnh báo)."""
    if getattr(_rieng, "sau", 0):
        _rieng.sau += 1
        try:
            yield True
        finally:
            _rieng.sau -= 1
        return
    try:
        import fcntl
    except ImportError:
        yield True
        return
    try:
        fh = open(TEP_KHOA, "a")
    except OSError as e:
        print(f"[CẢNH BÁO] Không mở được tệp khoá {TEP_KHOA}: {e} — chạy không khoá.",
              file=sys.stderr)
        yield True
        return
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | (0 if cho else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        except OSError as e:
            print(f"[CẢNH BÁO] Không khoá được {TEP_KHOA}: {e} — chạy không khoá.",
                  file=sys.stderr)
            yield True
            return
        _rieng.sau = 1
        try:
            yield True
        finally:
            _rieng.sau = 0
            try:
                fcntl.flock(fh, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        fh.close()


def dang_bi_giu() -> bool:
    """Có tiến trình/luồng KHÁC đang giữ khoá không — chỉ thử rồi nhả ngay.

    Hỏi "tệp có tồn tại không" là sai: tệp nằm lại /tmp sau mỗi lượt quét,
    trả lời theo nó là từ chối chạy vĩnh viễn (lỗi 15/09/2026)."""
    if getattr(_rieng, "sau", 0) or not TEP_KHOA.exists():
        return False
    try:
        import fcntl
    except ImportError:
        return False
    try:
        with open(TEP_KHOA, "a") as f:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            except OSError:
                return False
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        return False
    return False
