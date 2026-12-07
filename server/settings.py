import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    public_url: str
    encryption_key: bytes = field(repr=False)
    cookie_secure: bool = True
    interval: int = 3600
    job_timeout: int = 180
    session_ttl: int = 86400 * 7
    max_subscriptions: int = 1000
    proxy_hops: int = 0
    # None is reserved for the legacy/offline test harness, never from_env().
    database_url: str | None = field(default=None, repr=False)
    database_sslmode: str = "verify-full"
    database_ca_file: str | None = None
    database_cert_file: str | None = None
    database_key_file: str | None = None
    allow_insecure_database: bool = False
    mtls_enabled: bool = False
    tls_cert_file: str | None = None
    tls_key_file: str | None = None
    tls_ca_file: str | None = None
    peer_uri: str | None = None
    bind_host: str = "0.0.0.0"
    bind_port: int = 5273

    def __post_init__(self):
        parsed = urlsplit(self.public_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("PUBLIC_URL 必须是无路径、无凭据的 HTTP(S) 地址")
        if not self.cookie_secure and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("仅本机开发可关闭 Secure Cookie")
        if self.cookie_secure and parsed.scheme != "https":
            raise ValueError("公网服务必须使用 HTTPS PUBLIC_URL")
        if self.interval < 900 or not 30 <= self.job_timeout <= 600:
            raise ValueError("刷新间隔至少 900 秒，任务超时须为 30–600 秒")
        if not 0 <= self.proxy_hops <= 3 or not 1 <= self.max_subscriptions <= 100000:
            raise ValueError("受信代理跳数或订阅数量上限无效")
        Fernet(self.encryption_key)
        if self.database_url is not None:
            if self.database_sslmode != "verify-full" and not self.allow_insecure_database:
                raise ValueError("PostgreSQL 必须启用 verify-full；本机开发需显式允许不安全数据库连接")
            if self.database_sslmode not in {"verify-full", "disable"}:
                raise ValueError("PostgreSQL 仅支持 verify-full 或显式开发模式 disable")
            if bool(self.database_cert_file) != bool(self.database_key_file):
                raise ValueError("PostgreSQL 客户端证书与私钥路径必须同时配置")
        tls_files = (self.tls_cert_file, self.tls_key_file, self.tls_ca_file)
        if self.mtls_enabled:
            if not all(tls_files) or not self.peer_uri or any(c.isspace() for c in self.peer_uri):
                raise ValueError("mTLS 需要服务证书、私钥、客户端 CA 文件路径及 Peer URI")
        elif any(tls_files) or self.peer_uri:
            raise ValueError("配置了 TLS/Peer 输入时必须显式启用 ZJUICAL_MTLS_ENABLED")
        if not 1 <= self.bind_port <= 65535:
            raise ValueError("监听端口无效")

    @classmethod
    def from_env(cls):
        key_file = os.environ.get("ZJUICAL_KEY_FILE", "/run/secrets/zjuical_key")
        url, url_file = os.environ.get("DATABASE_URL"), os.environ.get("DATABASE_URL_FILE")
        if url is not None and url_file:
            raise ValueError("DATABASE_URL 与 DATABASE_URL_FILE 只能配置一个")
        if url_file:
            url = Path(url_file).read_text(encoding="utf-8").strip()
        if url is None and os.environ.get("PGHOST") and os.environ.get("PGDATABASE"):
            url = ""  # libpq reads the standard PG* environment variables.
        if url is None or url_file and not url:
            raise ValueError("需要 PostgreSQL 配置：DATABASE_URL_FILE、DATABASE_URL 或 PGHOST/PGDATABASE")
        return cls(
            data_dir=Path(os.environ.get("ZJUICAL_DATA_DIR", "/data")),
            public_url=os.environ.get("PUBLIC_URL", "https://calendar.example.com").rstrip("/"),
            encryption_key=Path(key_file).read_bytes().strip(),
            cookie_secure=os.environ.get("COOKIE_SECURE", "true").lower() != "false",
            interval=int(os.environ.get("SYNC_INTERVAL", "3600")),
            job_timeout=int(os.environ.get("SYNC_TIMEOUT", "180")),
            max_subscriptions=int(os.environ.get("MAX_SUBSCRIPTIONS", "1000")),
            proxy_hops=int(os.environ.get("TRUSTED_PROXY_HOPS", "0")),
            database_url=url,
            database_sslmode=os.environ.get("PGSSLMODE", "verify-full"),
            database_ca_file=os.environ.get("PGSSLROOTCERT"),
            database_cert_file=os.environ.get("PGSSLCERT"),
            database_key_file=os.environ.get("PGSSLKEY"),
            allow_insecure_database=os.environ.get("ZJUICAL_ALLOW_INSECURE_DATABASE", "false").lower() == "true",
            mtls_enabled=os.environ.get("ZJUICAL_MTLS_ENABLED", "false").lower() == "true",
            tls_cert_file=os.environ.get("ZJUICAL_TLS_CERT_FILE"),
            tls_key_file=os.environ.get("ZJUICAL_TLS_KEY_FILE"),
            tls_ca_file=os.environ.get("ZJUICAL_TLS_CA_FILE"),
            peer_uri=os.environ.get("ZJUICAL_PEER_URI"),
            bind_host=os.environ.get("ZJUICAL_BIND_HOST", "0.0.0.0"),
            bind_port=int(os.environ.get("PORT", "5273")),
        )
