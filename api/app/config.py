"""Configuração lida de variáveis de ambiente (12-factor app).

CONCEITO: pydantic-settings valida e converte tipos no arranque. Se faltar uma
variável obrigatória ou o tipo estiver errado, a app nem sobe, em vez de falhar
a meio de um pedido.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SQLite por omissão para correr sem Docker; em produção usa PostgreSQL:
    # postgresql+psycopg://user:pass@host:5432/invoices
    database_url: str = "sqlite:///./invoice_extractor.db"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 10
    cors_origins: list[str] = ["http://localhost:5173"]

    # "claude" chama a API real; "fake" devolve dados fixos (demo sem chave/custo).
    llm_provider: str = "claude"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-5"


@lru_cache
def get_settings() -> Settings:
    return Settings()
