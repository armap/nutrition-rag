"""Shared in-memory DB double and auth helpers for backend tests."""

import copy
from datetime import datetime, timedelta, timezone
from itertools import count

from fastapi.testclient import TestClient
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import Insert as PGInsert
from sqlalchemy.sql import operators
from sqlalchemy.sql.dml import Insert, Update
from sqlalchemy.sql.selectable import Select
from sqlalchemy.sql.elements import BinaryExpression, BindParameter, BooleanClauseList

from app.db.models import Base
from app.main import app


class FakeResult:
    def __init__(self, rowcount: int) -> None:
        self.rowcount = rowcount


class FakeSelectResult:
    """Result adapter for db.execute(select(...)).scalars().all()."""

    def __init__(self, rows: list) -> None:
        self._rows = rows

    def scalars(self) -> "FakeSelectResult":
        return self

    def all(self) -> list:
        return list(self._rows)


class FakeDB:
    """Minimal SQLAlchemy Session double supporting our ORM queries."""

    def __init__(self) -> None:
        self.objects: dict[tuple[type, str], object] = {}
        self._counter = count(1)
        self._time_counter = count(1)
        self._base_time = datetime.now(timezone.utc)
        self._snapshot: dict[tuple[type, str], object] = {}

    def _new_id(self, obj: object) -> str:
        return f"{obj.__class__.__name__.lower()}-{next(self._counter)}"

    def _apply_defaults(self, obj: object) -> None:
        table = getattr(obj.__class__, "__table__", None)
        if table is None:
            return
        for column in table.columns:
            if getattr(obj, column.key, None) is not None:
                continue
            if column.default is not None:
                arg = column.default.arg
                setattr(obj, column.key, arg(obj) if callable(arg) else arg)
            elif column.server_default is not None and column.key in {"created_at", "updated_at"}:
                # Mimic Postgres server_default=now() with monotonic ordering.
                setattr(
                    obj,
                    column.key,
                    self._base_time + timedelta(seconds=next(self._time_counter)),
                )

    def add(self, obj: object) -> None:
        self._apply_defaults(obj)
        if getattr(obj, "id", None) is None:
            obj.id = self._new_id(obj)
        self.objects[(obj.__class__, obj.id)] = obj

    def get(self, model: type, pk: str):
        return self.objects.get((model, pk))

    def flush(self) -> None:
        for key, obj in list(self.objects.items()):
            if getattr(obj, "id", None) is None:
                obj.id = self._new_id(obj)
                self.objects[(obj.__class__, obj.id)] = self.objects.pop(key)

    def commit(self) -> None:
        self.flush()
        self._snapshot = {key: copy.copy(obj) for key, obj in self.objects.items()}

    def rollback(self) -> None:
        self.objects = {key: copy.copy(obj) for key, obj in self._snapshot.items()}

    def close(self) -> None:
        pass

    def _model_for_table(self, table) -> type:
        for mapper in Base.registry.mappers:
            if mapper.class_.__tablename__ == table.name:
                return mapper.class_
        raise NotImplementedError(f"Unknown table in FakeDB: {table.name}")

    @staticmethod
    def _is_column(expr) -> bool:
        return hasattr(expr, "key") and not isinstance(expr, BindParameter)

    def _eval_clause(self, obj: object, clause) -> bool:
        if isinstance(clause, BooleanClauseList) and clause.operator == operators.and_:
            return all(self._eval_clause(obj, part) for part in clause.clauses)
        if isinstance(clause, BinaryExpression) and clause.operator in {
            operators.eq,
            operators.lt,
            operators.le,
            operators.gt,
            operators.ge,
        }:
            left, right = clause.left, clause.right
            compare = clause.operator
            if self._is_column(left) and isinstance(right, BindParameter):
                return compare(getattr(obj, left.key), right.value)
            if self._is_column(right) and isinstance(left, BindParameter):
                return compare(left.value, getattr(obj, right.key))
        raise NotImplementedError(f"Unsupported clause in FakeDB: {clause!r}")

    def _select(self, stmt) -> list:
        entities = stmt.column_descriptions
        model = entities[0]["entity"] if entities else None
        if model is None:
            raise NotImplementedError("Unsupported select in FakeDB")
        criteria = getattr(stmt, "_where_criteria", ())
        rows = [
            obj
            for (cls, _), obj in self.objects.items()
            if cls is model and all(self._eval_clause(obj, clause) for clause in criteria)
        ]
        order_clauses = getattr(stmt, "_order_by_clause", ())
        for clause in reversed(tuple(order_clauses)):
            if getattr(clause, "modifier", None) == operators.desc_op and hasattr(clause.element, "key"):
                key = clause.element.key
                rows.sort(
                    key=lambda obj: (getattr(obj, key, None) is None, getattr(obj, key, None)),
                    reverse=True,
                )
        return rows

    def scalar(self, stmt):
        rows = self._select(stmt)
        return rows[0] if rows else None

    def scalars(self, stmt):
        return self._select(stmt)

    def execute(self, stmt):
        if isinstance(stmt, Select):
            return FakeSelectResult(self._select(stmt))

        if isinstance(stmt, Update):
            model = self._model_for_table(stmt.table)
            criteria = getattr(stmt, "_where_criteria", ())
            matched = [
                obj
                for (cls, _), obj in self.objects.items()
                if cls is model and all(self._eval_clause(obj, clause) for clause in criteria)
            ]
            for obj in matched:
                for column, value in stmt._values.items():
                    if (
                        isinstance(value, BinaryExpression)
                        and value.operator == operators.add
                        and self._is_column(value.left)
                        and value.left.key == column.key
                        and isinstance(value.right, BindParameter)
                    ):
                        setattr(obj, column.key, getattr(obj, column.key) + value.right.value)
                    elif isinstance(value, BindParameter):
                        setattr(obj, column.key, value.value)
                    else:
                        raise NotImplementedError(f"Unsupported update value in FakeDB: {value!r}")
            return FakeResult(len(matched))

        if isinstance(stmt, (Insert, PGInsert)):
            model = self._model_for_table(stmt.table)
            params = {
                col.key: val.value if isinstance(val, BindParameter) else val
                for col, val in stmt._values.items()
            }
            for constraint in model.__table__.constraints:
                if not isinstance(constraint, UniqueConstraint):
                    continue
                keys = [col.key for col in constraint.columns]
                if not all(key in params for key in keys):
                    continue
                if any(
                    cls is model and all(getattr(obj, key) == params[key] for key in keys)
                    for (cls, _), obj in self.objects.items()
                ):
                    return FakeResult(0)  # ON CONFLICT DO NOTHING
            obj = model(**params)
            self.add(obj)
            return FakeResult(1)

        raise NotImplementedError(f"Unsupported execute in FakeDB: {stmt!r}")


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_user(
    client: TestClient,
    *,
    email: str = "user@example.com",
    password: str = "strong-password",
    display_name: str = "Test User",
    workspace_name: str = "Test Workspace",
) -> dict:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "display_name": display_name,
            "workspace_name": workspace_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()
