"""Local agent settings. The token goes to the OS credential store when `keyring` works, else a 0600 file.
No job-portal passwords are ever stored: you sign in to portals yourself in the agent's browser profile."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path

HOME = Path(os.environ.get("ATS_AGENT_HOME", Path.home() / ".ats-agent"))
CONFIG = HOME / "config.json"
SERVICE = "ats-system-agent"


@dataclass
class Config:
    server: str = "http://localhost:8000"
    browser_channel: str = "chrome"  # chrome | msedge | chromium
    watch_minutes: int = 20  # how long to wait for you after pausing
    poll_seconds: int = 60

    @property
    def browser_dir(self) -> Path:
        return HOME / "browser"

    @property
    def log_dir(self) -> Path:
        return HOME / "logs"

    @property
    def outbox(self) -> Path:
        return HOME / "outbox.json"

    @property
    def pause_file(self) -> Path:
        return HOME / "PAUSE"


def load() -> Config:
    if CONFIG.exists():
        return Config(**{**asdict(Config()), **json.loads(CONFIG.read_text())})
    return Config()


def save(cfg: Config) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(asdict(cfg), indent=2))


def set_token(token: str) -> str:
    try:
        import keyring
        keyring.set_password(SERVICE, "token", token)
        (HOME / "token").unlink(missing_ok=True)
        return "OS credential store"
    except Exception:
        HOME.mkdir(parents=True, exist_ok=True)
        p = HOME / "token"
        p.write_text(token)
        p.chmod(0o600)
        return str(p)


def get_token() -> str | None:
    if os.environ.get("ATS_AGENT_TOKEN"):
        return os.environ["ATS_AGENT_TOKEN"]
    try:
        import keyring
        t = keyring.get_password(SERVICE, "token")
        if t:
            return t
    except Exception:
        pass
    p = HOME / "token"
    return p.read_text().strip() if p.exists() else None
