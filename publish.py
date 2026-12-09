"""Đẩy web/index.html lên GitHub Pages.

Thư mục web/ là một kho Git riêng, chỉ chứa trang web. Kho luôn giữ đúng một commit
(ghi đè) để không phình to sau mỗi lần cập nhật.
"""
import os
import subprocess
from pathlib import Path

FOLDER = Path(__file__).parent / "web"


def _git(folder, *args, check=True):
    result = subprocess.run(
        ["git", "-C", str(folder), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=120,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},  # không treo chờ nhập mật khẩu
    )
    if check and result.returncode:
        raise RuntimeError(f"git {args[0]}: {result.stderr.strip()[:300]}")
    return result.returncode


def publish(folder=FOLDER):
    """Trả về False nếu không bật đẩy từ máy, chưa cài đặt kho hoặc trang không đổi."""
    if os.environ.get("PUBLISH_FROM_PC") != "1" or not (Path(folder) / ".git").is_dir():
        return False
    _git(folder, "add", "index.html")
    if (Path(folder) / "anh").is_dir():
        _git(folder, "add", "anh")
    if _git(folder, "diff", "--cached", "--quiet", check=False):
        _git(folder, "commit", "--amend", "-m", "Cap nhat trang")
    elif _git(folder, "diff", "--quiet", "origin/main", "HEAD", check=False) == 0:
        return False  # không đổi và đã đẩy rồi
    _git(folder, "push", "--force", "origin", "main")
    return True
