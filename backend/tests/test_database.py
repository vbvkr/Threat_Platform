import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.config import BACKEND_DIR
from app.database.session import get_engine, session_scope
from app.database.temporary import temporary_environment
from app.models import Dataset, Flow, Investigation

CONFIG = Config(BACKEND_DIR / "alembic.ini")


def test_connects_to_isolated_postgresql(environment):
    with get_engine().connect() as connection:
        assert connection.dialect.name == "postgresql"
        assert connection.scalar(text("SELECT current_database()")).startswith("threatplatform_test_")


def test_migrations_match_models_and_reverse():
    with temporary_environment():
        command.check(CONFIG)  # Raises when models and migrations differ.
        command.downgrade(CONFIG, "base")
        assert set(inspect(get_engine()).get_table_names()) == {"alembic_version"}
        command.upgrade(CONFIG, "head")
        assert {"datasets", "jobs", "flows", "feature_schemas"} <= set(inspect(get_engine()).get_table_names())


def test_only_one_primary_dataset_is_allowed(environment):
    with session_scope() as session:
        session.add(Dataset(name="first", kind="primary"))
    with pytest.raises(IntegrityError), session_scope() as session:
        session.add(Dataset(name="second", kind="primary"))


def test_failed_transaction_leaves_nothing_behind(environment):
    with pytest.raises(IntegrityError), session_scope() as session:
        investigation = Investigation(filename="TEST FIXTURE.csv", total_flows=1)
        session.add(investigation)
        session.flush()
        session.add(Flow(investigation_id=investigation.id, row=0, prediction="DoS", confidence=1.5))
    with session_scope() as session:
        assert session.query(Investigation).count() == 0
