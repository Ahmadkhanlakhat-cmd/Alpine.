import os
import stat
import subprocess
from tempfile import NamedTemporaryFile
from pathlib import Path
from urllib.parse import quote

from .fifth_avenue_menu import MENU_IMAGE_DIR

ALLOWED_SUFFIX = {".jpg", ".jpeg", ".png", ".webp"}
DEMO_TEMPLATE_FILES = frozenset({"menu-pizzas.jpg", "menu-deals.jpg", "menu-bar.jpg"})
WINDOWS_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "0123456789¹²³"
}


class UnsafePhotoPath(ValueError):
    pass


def verify_media_root() -> None:
    """Fail startup unless other local accounts cannot change the media tree."""
    root = MENU_IMAGE_DIR.absolute()
    try:
        if os.name == "nt":
            system_root = Path(os.environ["SystemRoot"])
            powershell = system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
            child_env = os.environ.copy()
            # Keep PowerShell 7 modules out of Windows PowerShell 5.1's module search path.
            child_env["PSModulePath"] = str(
                system_root / "System32/WindowsPowerShell/v1.0/Modules"
            )
            subprocess.run(
                [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(Path(__file__).with_name("media_permissions.ps1")),
                 "-MediaRoot", str(root), "-Mode", "Verify"],
                check=True, capture_output=True, timeout=120, env=child_env,
            )
            return

        uid = os.geteuid()
        for parent in root.parents:
            info = parent.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in {0, uid}
                    or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
                raise UnsafePhotoPath("Unsafe media ancestor")
        if not stat.S_ISDIR(root.lstat().st_mode):
            raise UnsafePhotoPath("Invalid media root")
        pending = [root]
        while pending:
            path = pending.pop()
            info = path.lstat()
            if (info.st_uid != uid or info.st_mode & 0o022
                    or not (stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1))):
                raise UnsafePhotoPath("Unsafe media permissions")
            if stat.S_ISDIR(info.st_mode):
                pending.extend(path.iterdir())
    except (KeyError, OSError, subprocess.SubprocessError, UnsafePhotoPath):
        raise RuntimeError("Media startup check failed. Provision storage for the service account before starting.") from None


def _path_info(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise UnsafePhotoPath("Invalid photo path")
    return info


def restaurant_photo_dir(restaurant_id: int) -> Path:
    if type(restaurant_id) is not int or restaurant_id < 1:
        raise UnsafePhotoPath("Invalid photo path")
    root = MENU_IMAGE_DIR.resolve()
    path = root / str(restaurant_id)
    info = _path_info(path)
    if (info and not stat.S_ISDIR(info.st_mode)) or path.resolve() != path:
        raise UnsafePhotoPath("Invalid photo path")
    return path


def _valid_filename(filename: str) -> bool:
    return (
        isinstance(filename, str)
        and bool(filename)
        and len(filename) <= 255
        and not filename.endswith((" ", "."))
        and not any(c in '/\\:<>"|?*' or ord(c) < 32 for c in filename)
        and filename.split(".", 1)[0].rstrip().upper() not in WINDOWS_DEVICE_NAMES
        and Path(filename).suffix.lower() in ALLOWED_SUFFIX
    )


def _photo_path(directory: Path, filename: str) -> Path:
    if not _valid_filename(filename):
        raise UnsafePhotoPath("Invalid photo filename")
    path = directory / filename
    info = _path_info(path)
    if path.resolve() != path or (info and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        raise UnsafePhotoPath("Invalid photo path")
    return path


def _write_photo(restaurant_id: int, filename: str, data: bytes) -> None:
    directory = restaurant_photo_dir(restaurant_id)
    target = _photo_path(directory, filename)
    directory.mkdir(mode=0o777 if os.name == "nt" else 0o700, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=directory, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        # Replace the directory entry instead of opening an existing file for writing.
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def public_photo_url(restaurant_id: int, filename: str) -> str:
    return f"/media/{restaurant_id}/{quote(filename, safe='')}"


def uses_demo_menu_template(restaurant) -> bool:
    """Only restaurant #1 (demo seed) may copy bundled sample menu images."""
    return restaurant.id == 1 and restaurant.is_demo


def seed_legacy_photos(restaurant) -> None:
    if not uses_demo_menu_template(restaurant):
        return
    legacy = [
        ("menu-pizzas.jpg", "Pizzas, pasta, burgers, wraps"),
        ("menu-deals.jpg", "Deals, fries, platters, drinks"),
        ("menu-bar.jpg", "Shakes, coffee, ice cream, mocktails"),
    ]
    photos = list(restaurant.menu_photos or [])
    if photos:
        return
    try:
        directory = restaurant_photo_dir(restaurant.id)
    except UnsafePhotoPath:
        return
    root = directory.parent
    for name, caption in legacy:
        try:
            src = _photo_path(root, name)
            target = _photo_path(directory, name)
            if not src.is_file():
                continue
            if not target.is_file():
                _write_photo(restaurant.id, name, src.read_bytes())
        except UnsafePhotoPath:
            continue
        photos.append({"file": name, "caption": caption})
    restaurant.menu_photos = photos


def allowed_photo_entry(restaurant, filename: str) -> bool:
    return _valid_filename(filename) and (
        uses_demo_menu_template(restaurant) or filename.lower() not in DEMO_TEMPLATE_FILES
    )


def registered_photo_path(restaurant, filename: str) -> Path:
    if not allowed_photo_entry(restaurant, filename) or not any(
        isinstance(row, dict) and row.get("file") == filename for row in restaurant.menu_photos or []
    ):
        raise FileNotFoundError("Photo not found")
    return _photo_path(restaurant_photo_dir(restaurant.id), filename)


def sanitize_restaurant_menu_photos(restaurant, *, remove_demo_files: bool = True) -> bool:
    """Drop demo-template photos from non-demo shops; optionally delete copied files on disk."""
    if uses_demo_menu_template(restaurant):
        return False
    before = list(restaurant.menu_photos or [])
    kept = [row for row in before if isinstance(row, dict) and allowed_photo_entry(restaurant, row.get("file"))]
    changed = kept != before
    if changed:
        restaurant.menu_photos = kept
    if remove_demo_files:
        try:
            directory = restaurant_photo_dir(restaurant.id)
        except UnsafePhotoPath:
            return changed
        for name in DEMO_TEMPLATE_FILES:
            try:
                path = _photo_path(directory, name)
            except UnsafePhotoPath:
                continue
            if path.is_file():
                path.unlink(missing_ok=True)
                changed = True
    return changed


def list_photo_payload(restaurant) -> list[dict]:
    try:
        directory = restaurant_photo_dir(restaurant.id)
    except UnsafePhotoPath:
        return []
    out = []
    for row in restaurant.menu_photos or []:
        if not isinstance(row, dict):
            continue
        name = row.get("file")
        if not allowed_photo_entry(restaurant, name):
            continue
        try:
            path = _photo_path(directory, name)
        except UnsafePhotoPath:
            continue
        if not path.is_file():
            continue
        out.append({
            "file": name,
            "caption": row.get("caption") or restaurant.name,
            "url": public_photo_url(restaurant.id, name),
            "path": str(path),
        })
    return out


def menu_photos_missing_hint(restaurant) -> str:
    name = getattr(restaurant, "name", None) or "This shop"
    return (
        f"\n\n_{name}: menu photos upload nahi — dashboard → Menu photos. / "
        f"Photo menu not uploaded yet; text list below is from this shop's database._"
    )


def menu_images_for(restaurant, kind: str = "full") -> list[dict]:
    rows = list_photo_payload(restaurant)
    if kind == "deals" and len(rows) >= 2:
        rows = [rows[1]]
    elif kind == "bar" and len(rows) >= 3:
        rows = [rows[2]]
    elif kind == "pizzas" and rows:
        rows = [rows[0]]
    return [{"path": row["path"], "caption": row["caption"]} for row in rows]


def save_upload(restaurant, filename: str, data: bytes, caption: str) -> dict:
    if not _valid_filename(filename):
        raise ValueError("Use a valid JPG, PNG, or WebP filename")
    suffix = Path(filename).suffix.lower()
    stem = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in Path(filename).stem)
    safe = stem[:80 - len(suffix)] + suffix
    if not allowed_photo_entry(restaurant, safe):
        raise ValueError("Invalid photo filename")
    _write_photo(restaurant.id, safe, data)
    photos = [row for row in restaurant.menu_photos or [] if isinstance(row, dict) and row.get("file") != safe]
    photos.append({"file": safe, "caption": caption or restaurant.name})
    restaurant.menu_photos = photos
    return {"file": safe, "caption": caption or restaurant.name, "url": public_photo_url(restaurant.id, safe)}


def remove_photo(restaurant, filename: str) -> None:
    path = registered_photo_path(restaurant, filename)
    path.unlink(missing_ok=True)
    restaurant.menu_photos = [
        row for row in restaurant.menu_photos or [] if not isinstance(row, dict) or row.get("file") != filename
    ]
