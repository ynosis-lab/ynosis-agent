"""register / analyze 前のクライアント側画像正規化（サーバー RSS 削減）。"""

from __future__ import annotations

import tempfile
from pathlib import Path

MAX_LONG_EDGE = 1800
JPEG_QUALITY = 85
_HEIC_SUFFIXES = {".heic", ".heif"}


def prepare_source_image_for_upload(path: Path) -> tuple[Path, bool]:
    """アップロード用 JPEG を返す。(path, is_temp)。is_temp なら cleanup_temp_image で削除。"""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"画像が見つかりません: {path}")

    suffix = path.suffix.lower()
    if suffix in _HEIC_SUFFIXES:
        return _convert_heic_to_temp_jpeg(path)

    try:
        from PIL import Image
    except ImportError:
        return path, False

    with Image.open(path) as img:
        img = _apply_exif_orientation(img)
        if _needs_resize(img) or suffix not in {".jpg", ".jpeg"}:
            return _save_temp_jpeg(img), True
    return path, False


def cleanup_temp_image(path: Path) -> None:
    if path.name.startswith("ynosis-agent-upload-"):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _needs_resize(img) -> bool:
    w, h = img.size
    return max(w, h) > MAX_LONG_EDGE


def _apply_exif_orientation(img):
    try:
        from PIL import ImageOps

        return ImageOps.exif_transpose(img)
    except Exception:
        return img


def _save_temp_jpeg(img) -> Path:
    from PIL import Image

    img = img.convert("RGB")
    if _needs_resize(img):
        img.thumbnail((MAX_LONG_EDGE, MAX_LONG_EDGE), Image.Resampling.LANCZOS)
    fd, name = tempfile.mkstemp(prefix="ynosis-agent-upload-", suffix=".jpg")
    import os

    os.close(fd)
    out = Path(name)
    img.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out


def _convert_heic_to_temp_jpeg(path: Path) -> tuple[Path, bool]:
    try:
        import pillow_heif  # type: ignore[import-untyped]

        pillow_heif.register_heif_opener()
    except ImportError as exc:
        raise ValueError(
            "HEIC/HEIF はサーバー負荷軽減のためクライアント側 JPEG 変換が必要です。"
            " pip install 'ynosis-agent[images]' または sips/ffmpeg で事前変換してください。"
        ) from exc
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("pip install 'ynosis-agent[images]'（Pillow）が必要です。") from exc

    with Image.open(path) as img:
        img = _apply_exif_orientation(img)
        return _save_temp_jpeg(img), True
