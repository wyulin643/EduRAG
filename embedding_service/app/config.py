"""embedding 服务配置入口：统一从项目根的 common/settings.py 读取。

用法：from app.config import settings
"""

import sys
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.settings import settings  # noqa: E402

__all__ = ["settings"]
