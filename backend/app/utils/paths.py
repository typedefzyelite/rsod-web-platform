from __future__ import annotations

import inspect
from pathlib import Path


def find_project_root(
    start_path: str | Path | None = None,
    marker_file: str = ".land_platform",
) -> Path:
    """
    通过 marker file 向上查找仓库根目录。

    默认从调用者文件所在目录开始查找，避免依赖当前工作目录。
    """
    if start_path is None:
        frame = inspect.stack()[1]
        start_path = Path(frame.filename).parent

    current = Path(start_path).resolve()
    search_start = current if current.is_dir() else current.parent

    for parent in [search_start] + list(search_start.parents):
        marker_path = parent / marker_file
        if marker_path.exists():
            return parent

    raise FileNotFoundError(
        f"Could not find marker file '{marker_file}' from '{search_start}' or its parent directories."
    )


class Paths:
    """统一管理仓库根目录与 backend 项目路径。"""

    _project_root: Path | None = None
    _root: Path | None = None

    @classmethod
    def project_root(cls) -> Path:
        if cls._project_root is None:
            cls._project_root = find_project_root()
        return cls._project_root

    @classmethod
    def root(cls) -> Path:
        if cls._root is None:
            cls._root = cls.project_root() / "backend"
        return cls._root

    @classmethod
    def app(cls) -> Path:
        return cls.root() / "app"

    @classmethod
    def api(cls) -> Path:
        return cls.app() / "api"

    @classmethod
    def ai(cls) -> Path:
        return cls.app() / "ai"

    @classmethod
    def utils(cls) -> Path:
        return cls.app() / "utils"

    @classmethod
    def scripts(cls) -> Path:
        return cls.root() / "scripts"

    @classmethod
    def train_scripts(cls) -> Path:
        return cls.scripts() / "train"

    @classmethod
    def data(cls) -> Path:
        return cls.root() / "data"

    @classmethod
    def raw_data(cls) -> Path:
        return cls.data() / "raw"

    @classmethod
    def processed_data(cls) -> Path:
        return cls.data() / "processed"

    @classmethod
    def staging_data(cls) -> Path:
        return cls.data() / "staging"

    @classmethod
    def ucmerced_processed_data(cls) -> Path:
        return cls.processed_data() / "ucmerced_seg"

    @classmethod
    def ucmerced_metadata(cls) -> Path:
        return cls.ucmerced_processed_data() / "metadata"

    @classmethod
    def models(cls) -> Path:
        return cls.root() / "models"

    @classmethod
    def segformer_models(cls) -> Path:
        return cls.models() / "segformer"

    @classmethod
    def segformer_finetuned(cls) -> Path:
        return cls.segformer_models() / "finetuned"

    @classmethod
    def static(cls) -> Path:
        return cls.root() / "static"

    @classmethod
    def uploads(cls) -> Path:
        return cls.static() / "uploads"

    @classmethod
    def results(cls) -> Path:
        return cls.static() / "results"

    @classmethod
    def heatmaps(cls) -> Path:
        return cls.static() / "heatmaps"

    @classmethod
    def resolve_under_root(cls, path_value: str | Path) -> Path:
        """
        将路径统一解析为基于 backend 根目录的绝对路径。

        兼容：
        - "backend"
        - "backend/static"
        - "static/uploads"
        - "models/segformer"
        - 绝对路径
        """
        path = Path(path_value)
        if path.is_absolute():
            return path

        normalized = path.as_posix().strip("/")
        if not normalized or normalized == ".":
            return cls.root()

        if normalized == "backend":
            return cls.root()

        if normalized.startswith("backend/"):
            normalized = normalized[len("backend/") :]

        return cls.root() / Path(normalized)

    @classmethod
    def ensure_dir(cls, path: str | Path) -> Path:
        directory = Path(path)
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    @classmethod
    def init_runtime_dirs(cls) -> None:
        for directory in [
            cls.static(),
            cls.uploads(),
            cls.results(),
            cls.heatmaps(),
        ]:
            cls.ensure_dir(directory)


root_dir = Paths.root()
app_dir = Paths.app()
data_dir = Paths.data()
models_dir = Paths.models()
static_dir = Paths.static()
