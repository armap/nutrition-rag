from app.db import init_db as init_db_module


def test_init_db_executes_extension_and_ddl(monkeypatch):
    statements: list[str] = []

    class FakeConn:
        def execute(self, sql, *_args, **_kwargs):
            statements.append(str(sql))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeEngine:
        def begin(self):
            return FakeConn()

    captured = {}

    def fake_create_all(engine):
        captured["engine"] = engine

    monkeypatch.setattr(init_db_module.Base.metadata, "create_all", fake_create_all)

    engine = FakeEngine()
    init_db_module.init_db(engine=engine)  # type: ignore[arg-type]

    assert "CREATE EXTENSION IF NOT EXISTS vector" in statements
    assert captured["engine"] is engine
