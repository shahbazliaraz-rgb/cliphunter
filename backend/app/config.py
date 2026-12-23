from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://cliphunter:cliphunter@localhost:5432/cliphunter"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = Path("./data")
    public_api_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    anthropic_api_key: str | None = None
    claude_model: str = "claude-sonnet-5-5"
    claude_effort: str = "medium"
    claude_concurrency: int = 4

    whisper_model: str = "small"  # tiny | base | small | medium | large-v3 | distil-large-v3
    whisper_device: str = "auto"  # auto | cuda | cpu
    whisper_compute_type: str = "auto"
    whisper_chunk_s: int = 600

    ffmpeg_hwaccel: str = "auto"  # auto | none | nvenc | qsv | videotoolbox
    upload_chunk_size: int = 16 * 1024 * 1024
    job_timeout_s: int = 24 * 3600
    models_dir: Path = Path(__file__).resolve().parent.parent / "models"
    demo_on_start: bool = False

    ytdlp_proxy: str | None = None  # e.g. socks5://user:pass@host:1080, for region-locked videos
    ytdlp_auto_update: bool = True  # fetch the newest yt-dlp when every route to a link failed
    import_allow_private: bool = False  # allow links to the local network

    @property
    def claude_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def assets_dir(self) -> Path:
        return self.data_dir / "assets"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir = s.data_dir.resolve()
    for d in (s.projects_dir, s.uploads_dir, s.exports_dir, s.assets_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s
