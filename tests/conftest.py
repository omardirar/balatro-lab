import os
import tempfile

import pytest
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ["LAB_HOME"] = tmp.name
os.environ.pop("DATABASE_URL", None)


@pytest.fixture
def client():
    from backend.app import app

    with TestClient(app) as c:
        yield c
