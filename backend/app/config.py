# 환경변수를 로드해 애플리케이션 설정을 제공하는 모듈
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str = ""
    nbu_api_key: str = ""
    nbu_masters: list[str] = []
    admin_user: str = "admin"
    admin_password: str = "changeme"

    @field_validator("nbu_masters", mode="before")
    @classmethod
    def split_masters(cls, v):
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v


settings = Settings()
