# -*- coding: utf-8 -*-
"""Một chỗ duy nhất chỉ nơi để kết quả chạy THẬT của bộ kiểm thử.

Từ 11/11/2026 kết quả chạy thật (JSON câu trả lời, do_nguon, run.log, xlsx sinh từ
JSON) ra khỏi git: chúng lẫn tên hồ sơ khách dù đã che (rà soát 10/11/2026, mục B3/I6)
và chiếm gần hết dung lượng thư mục kiểm thử. Thư mục data/ ở gốc repo đã gitignore.
Đặt HDS_KIEM_THU_KET_QUA để trỏ nơi khác (ví dụ thư mục chép từ máy chủ về).
"""
import os

_GOC_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
KET_QUA_DIR = os.environ.get("HDS_KIEM_THU_KET_QUA") or os.path.join(_GOC_REPO, "data", "kiem-thu-ket-qua")


def ket_qua(*phan):
    return os.path.join(KET_QUA_DIR, *phan)
