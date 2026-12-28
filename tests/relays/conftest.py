import pytest
from fastapi.testclient import TestClient

from app.container import Container, set_container
from app.main import app
from tests_support import MemoryStore


@pytest.fixture
def store():
    store = MemoryStore()
    set_container(Container(db=None, relay_store=store))
    yield store
    set_container(None)


@pytest.fixture
def client(store):
    # sans `with` : le lifespan (connexion Prisma) n'est pas lancé
    return TestClient(app)
