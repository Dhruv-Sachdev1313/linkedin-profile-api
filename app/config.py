from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Tross LinkedIn Profile API"
    app_env: str = "development"
    log_level: str = "INFO"
    api_key: SecretStr | None = None

    linkedin_base_url: str = "https://www.linkedin.com"
    linkedin_li_at: SecretStr | None = None
    linkedin_jsessionid: SecretStr | None = None
    linkedin_user_agent: str = ""
    linkedin_accept_language: str = "en-US,en;q=0.9"
    linkedin_li_lang: str = "en_US"
    linkedin_transport: str = "flagship"
    linkedin_application_instance: str = "VAm5OBSPTuyVE35S5XRCjA=="
    linkedin_application_version: str = "0.2.7003"
    linkedin_web_client_version: str = "1.13.46267"
    linkedin_timezone: str = "Asia/Calcutta"
    linkedin_timezone_offset: float = 5.5
    linkedin_max_profile_components: int = Field(default=9, ge=1, le=12)
    linkedin_profile_endpoint_template: str = (
        "/voyager/api/identity/profiles/{public_identifier}/profileView"
    )
    linkedin_request_timeout_seconds: float = Field(default=20.0, gt=0, le=60)
    linkedin_max_response_bytes: int = Field(default=10_000_000, gt=0)
    linkedin_cache_ttl_seconds: int = Field(default=300, ge=0, le=3600)
    linkedin_max_concurrency: int = Field(default=2, ge=1, le=10)


@lru_cache
def get_settings() -> Settings:
    return Settings()
