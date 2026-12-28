import pytest

from src.graph import db


@pytest.fixture(autouse=True)
def without_neo4j(request, monkeypatch):
    """.env 에 Neo4j를 설정한 컴퓨터에서도 test_db.py 말고는 Neo4j를 건드리지 않는다."""
    if request.module.__name__ != "test_db":
        monkeypatch.setattr(db, "configured", lambda: False)
