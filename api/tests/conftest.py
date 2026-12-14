import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import Base, get_db
from app.main import create_app
from app.routers.invoices import get_extractor
from app.services.extraction import ExtractionError, FakeExtractor

PDF_BYTES = b"%PDF-1.4 conteudo de teste"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class FailingExtractor:
    def extract(self, content, content_type):
        raise ExtractionError("modelo indisponível")


@pytest.fixture
def make_client(tmp_path):
    """Cria um cliente de testes com base SQLite em memória e um extrator à escolha."""

    def _make(extractor=None):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine, expire_on_commit=False)

        def override_db():
            with Session() as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_extractor] = lambda: extractor or FakeExtractor()
        app.dependency_overrides[get_settings] = lambda: Settings(upload_dir=str(tmp_path / "uploads"), max_upload_mb=1)
        return TestClient(app)

    return _make


@pytest.fixture
def client(make_client):
    return make_client()


def upload(client, content=PDF_BYTES, name="fatura.pdf", content_type="application/pdf"):
    return client.post("/api/invoices", files={"file": (name, content, content_type)})
