"""
Skibidi Verse v5.0 — точка входа для bothost.ru и локального запуска.

Загружает все модули из папки `app/` в единое пространство имён (`globals()`),
чтобы полностью сохранить совместимость с aiogram 3, dataclass и стектрейсами.
"""

from pathlib import Path
import sys

_SVTD_ROOT_DIR = Path(__file__).resolve().parent
_SVTD_APP_DIR = _SVTD_ROOT_DIR / "app"

if str(_SVTD_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_SVTD_ROOT_DIR))

_SVTD_MODULE_PARTS = [
    "01_config.py",
    "02_database.py",
    "03_combat.py",
    "04_combat_2.py",
    "05_admin.py",
    "06_admin_2.py",
    "07_crafts_plaza.py",
    "08_referrals.py",
]

_svtd_g = globals()
for _svtd_part_name in _SVTD_MODULE_PARTS:
    _svtd_part_path = _SVTD_APP_DIR / _svtd_part_name
    if not _svtd_part_path.is_file():
        raise FileNotFoundError(f"Не найден модуль бота: {_svtd_part_path}")
    _svtd_source = _svtd_part_path.read_text(encoding="utf-8")
    exec(compile(_svtd_source, str(_svtd_part_path), "exec"), _svtd_g, _svtd_g)
