from sqlalchemy import text
from src.database import create_database_engine

from sqlalchemy import inspect
from src.schema import metadata

def test_database_engine_enables_foreign_keys():
    engine = create_database_engine("sqlite:///:memory:")

    with engine.connect() as connection:
        result = connection.execute(text("PRAGMA foreign_keys"))
        foreign_keys_enabled = result.scalar_one()

    assert foreign_keys_enabled == 1

def test_explicit_schema_creates_required_constraints():
    engine = create_database_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        metadata.create_all(connection)
        inspector = inspect(connection)

        # Check that the patients table exists
        assert "patients" in inspector.get_table_names()

        # Check that the encounters table exists
        assert "encounters" in inspector.get_table_names()

        # Check that patients table contains 28 columns
        patients_columns = inspector.get_columns("patients")
        assert len(patients_columns) == 28

        # Check that encounters table contains 20 columns
        assert len(inspector.get_columns("encounters")) == 20

        # Check that patients.Id is the primary key
        patients_pk = inspector.get_pk_constraint("patients")
        assert patients_pk["constrained_columns"] == ["Id"]

        # Check that encounters.Id is the primary key
        encounters_pk = inspector.get_pk_constraint("encounters")
        assert encounters_pk["constrained_columns"] == ["Id"]

        # Check that encounters.PATIENT references patients.Id
        encounter_fks = inspector.get_foreign_keys("encounters")

        assert len(encounter_fks) == 1
        assert encounter_fks[0]["referred_table"] == "patients"
        assert encounter_fks[0]["constrained_columns"] == ["PATIENT"]
        assert encounter_fks[0]["referred_columns"] == ["Id"]