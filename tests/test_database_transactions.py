import pandas as pd
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import IntegrityError
from src.load_to_sqlite import (
    load_tables,
    validate_encounter_patient_references,
    create_tables,
    validate_loaded_row_count,
    run_transactional_load,
    clear_tables,
    run_full_refresh,
    initialize_tables,
    incremental_load_patients,
    incremental_load_encounters,
    upsert_patients,
    upsert_encounters,
    run_incremental_load
)
from src.database import create_database_engine
import src.load_to_sqlite as pipeline
import pytest
import shutil
from pathlib import Path

patients = pd.DataFrame({
    "Id": [1, 2],
    "FIRST": ["John", "Jane"]
})

encounters = pd.DataFrame({
    "Id": [101, 102],
    "PATIENT": [1, 2]
})

def test_load_tables_rolls_back_on_failure():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE patients (
                Id INTEGER PRIMARY KEY,
                FIRST TEXT
            )
        """))

        connection.execute(text("""
            CREATE TABLE encounters(
                Id INTEGER PRIMARY KEY,
                PATIENT INTEGER
            )
        """))

    with pytest.raises(RuntimeError, match="Simulated failure after loading tables"):
        with engine.begin() as connection:
            load_tables(connection, patients, encounters)
            raise RuntimeError("Simulated failure after loading tables")

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 0, "Patients table should be empty after rollback"
        assert encounter_count == 0, "Encounters table should be empty after rollback"

def test_load_tables_commits_on_success():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE patients (
                Id INTEGER PRIMARY KEY,
                FIRST TEXT
            )
        """))

        connection.execute(text("""
            CREATE TABLE encounters (
                Id INTEGER PRIMARY KEY,
                PATIENT INTEGER
            )
        """))

    with engine.begin() as connection:
        load_tables(connection, patients, encounters)

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        patient_count = result.scalar_one()
        assert patient_count == 2, "Patients table should have 2 records after successful load"

        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        encounter_count = encounter_result.scalar_one()
        assert encounter_count == 2, "Encounters table should have 2 records after successful load"

def test_load_tables_rolls_back_on_validation_failure():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE patients (
                Id INTEGER PRIMARY KEY,
                FIRST TEXT
            )
        """))

        connection.execute(text("""
            CREATE TABLE encounters (
                Id INTEGER PRIMARY KEY,
                PATIENT INTEGER
            )
        """))


    invalid_encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 999]
        })

    with pytest.raises(RuntimeError, match="Critical data validation failed"):
        with engine.begin() as connection:
            load_tables(connection, patients, invalid_encounters)
            validation_result = validate_encounter_patient_references(connection, 'CRITICAL')
            if validation_result['status'] == 'FAIL' and validation_result['severity'] == 'CRITICAL':
                raise RuntimeError("Critical data validation failed")

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 0, "Patients table should be empty after rollback due to validation failure"
        assert encounter_count == 0, "Encounters table should be empty after rollback due to validation failure"

def test_create_tables_is_safe_to_repeat():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        create_tables(connection)
        create_tables(connection)

    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """))
        table_names = result.scalars().all()
        assert "patients" in table_names
        assert "encounters" in table_names

def test_transactional_load_rolls_back_on_validation_failure():
    engine = create_engine("sqlite:///:memory:")

    invalid_encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 999]
    })

    with engine.begin() as connection:
        create_tables(connection)

    with pytest.raises(RuntimeError, match="Critical data validation failed"):
        with engine.begin() as connection:
            run_transactional_load(connection, patients, invalid_encounters)

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 0, "Patients table should be empty after rollback due to validation failure"
        assert encounter_count == 0, "Encounters table should be empty after rollback due to validation failure"

def test_transactional_load_commits_on_success():

    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        create_tables(connection)

    with engine.begin() as connection:
        validation_results = run_transactional_load(connection, patients, encounters)

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        patient_count = result.scalar_one()
        assert patient_count == 2, "Patients table should have 2 records after successful load"

        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        encounter_count = encounter_result.scalar_one()
        assert encounter_count == 2, "Encounters table should have 2 records after successful load"

    assert all( #all() returns True only when every condition is true
        result["status"] == "PASS"
        for result in validation_results
    )

def test_full_refresh_rollback_preserves_existing_data():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        create_tables(connection)
        load_tables(connection, patients, encounters)

    with pytest.raises(RuntimeError):
        with engine.begin() as connection:
            clear_tables(connection)

            load_tables(connection, patients, encounters)

            raise RuntimeError("Simulated refresh failure")

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 2, "Patients table should still have 2 records after rollback"
        assert encounter_count == 2, "Encounters table should still have 2 records after rollback"

        name = connection.execute(text("SELECT FIRST FROM patients WHERE Id = 1")).scalar_one()
        assert name == "John", "Patient data should remain unchanged after rollback"

def test_full_refresh_validation_failure_preserves_existing_data():
    engine = create_engine("sqlite:///:memory:")

    invalid_encounters = pd.DataFrame({
        "Id": [201, 202],
        "PATIENT": [1, 999]
    })

    with engine.begin() as connection:
        create_tables(connection)
        load_tables(connection, patients, encounters)

    with pytest.raises(RuntimeError, match="Critical data validation failed"):
        with engine.begin() as connection:
            run_full_refresh(connection, patients, invalid_encounters)

    with engine.connect() as connection:
        result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 2, "Patients table should still have 2 records after rollback"
        assert encounter_count == 2, "Encounters table should still have 2 records after rollback"

        name = connection.execute(text("SELECT FIRST FROM patients WHERE Id = 1")).scalar_one()
        assert name == "John", "Patient data should remain unchanged after rollback"

        encounter_101 = connection.execute(text("SELECT Id FROM encounters where Id = 101")).scalar_one()
        assert encounter_101 == 101, "Encounter data should remain unchanged after rollback"
        encounter_201 = connection.execute(text("SELECT COUNT(*) FROM encounters where Id = 201")).scalar_one()
        assert encounter_201 == 0, "Encounter 201 should not exist after rollback"

def test_full_refresh_replaces_existing_data_on_success():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        create_tables(connection)
        load_tables(connection, patients, encounters)

    new_patients = pd.DataFrame({
        "Id": [3, 4],
        "FIRST": ["Alice", "Bob"]
    })

    new_encounters = pd.DataFrame({
        "Id": [201, 202],
        "PATIENT": [3, 4]
    })

    with engine.begin() as connection:
        validation_results = run_full_refresh(connection, new_patients, new_encounters)

    with engine.connect() as connection:
        patient_count = connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one()
        encounter_count = connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one()
        assert patient_count == 2, "Patients table should have 2 records after full refresh"
        assert encounter_count == 2, "Encounters table should have 2 records after full refresh"

        patient_names = connection.execute(text("SELECT FIRST FROM patients")).scalars().all()
        assert "Alice" in patient_names and "Bob" in patient_names, "Patients table should contain new patient names after full refresh"
        assert "John" not in patient_names and "Jane" not in patient_names, "Patients table should not contain old patient names after full refresh"

        encounter_Ids = connection.execute(text("SELECT Id FROM encounters")).scalars().all()
        assert 201 in encounter_Ids and 202 in encounter_Ids, "Encounters table should contain new encounter IDs after full refresh"
        assert 101 not in encounter_Ids and 102 not in encounter_Ids, "Encounters table should not contain old encounter IDs after full refresh"

        assert all(
            result["status"] == "PASS"
            for result in validation_results
        )

def test_initialize_tables_creates_missing_tables():
    engine = create_engine("sqlite:///:memory:")

    patients = pd.DataFrame({
        "Id": [1, 2],
        "FIRST": ["John", "Jane"]
    })

    encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 2]
    })

    with engine.begin() as connection:
        initialize_tables(connection)

    with engine.connect() as connection:
        inspector = inspect(connection)
        assert inspector.has_table("patients"), "Patients table should be created"
        assert inspector.has_table("encounters"), "Encounters table should be created"
        assert connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one() == 0, "Patients table should be empty after initialization"
        assert connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one() == 0, "Encounters table should be empty after initialization"

def test_initialize_tables_preserves_existing_data():
    engine = create_engine("sqlite:///:memory:")

    patients = pd.DataFrame({
        "Id": [1, 2],
        "FIRST": ["John", "Jane"]
    })

    encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 2]
    })

    with engine.begin() as connection:
        initialize_tables(connection)
        load_tables(connection, patients, encounters)

    with engine.begin() as connection:
        initialize_tables(connection)

    with engine.connect() as connection:
        patient_count = connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one()
        encounter_count = connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one()
        assert patient_count == 2, "Patients table should still have 2 records after initialization"
        assert encounter_count == 2, "Encounters table should still have 2 records after initialization"
        assert connection.execute(text("SELECT FIRST FROM patients WHERE Id = 1")).scalar_one() == "John", "Patient data should remain unchanged after initialization"

def test_full_refresh_initializes_missing_tables():
    engine = create_engine("sqlite:///:memory:")

    patients = pd.DataFrame({
        "Id": [1, 2],
        "FIRST": ["John", "Jane"]
    })

    encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 2]
    })

    with engine.begin() as connection:
        run_full_refresh(connection, patients, encounters)

    with engine.connect() as connection:
        inspector = inspect(connection)
        assert inspector.has_table("patients"), "Patients table should be created during full refresh"
        assert inspector.has_table("encounters"), "Encounters table should be created during full refresh"
        assert connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one() == 2, "Patients table should have 2 records after full refresh"
        assert connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one() == 2, "Encounters table should have 2 records after full refresh"

def test_full_refresh_initialization_rolls_back_invalid_data():
    engine = create_engine("sqlite:///:memory:")

    patients = pd.DataFrame({
        "Id": [1, 2],
        "FIRST": ["John", "Jane"]
    })

    encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 999]
    })

    with pytest.raises(RuntimeError, match="Critical data validation failed"):
        with engine.begin() as connection:
            run_full_refresh(connection, patients, encounters)

    with engine.connect() as connection:
        inspector = inspect(connection)

        if inspector.has_table("patients"):
            patient_count = connection.execute(
                text("SELECT COUNT(*) FROM patients")
            ).scalar_one()

            assert patient_count == 0

        if inspector.has_table("encounters"):
            encounter_count = connection.execute(
                text("SELECT COUNT(*) FROM encounters")
            ).scalar_one()

            assert encounter_count == 0

def test_transactional_load_reports_critical_failure(capsys):
    engine = create_engine("sqlite:///:memory:")

    patients = pd.DataFrame({
    "Id": [1, 2],
    "FIRST": ["John", "Jane"]
    })

    encounters = pd.DataFrame({
        "Id": [101, 102],
        "PATIENT": [1, 999]
    })

    with engine.begin() as connection:
        initialize_tables(connection)

    with pytest.raises(RuntimeError, match="Critical data validation failed"):
        with engine.begin() as connection:
            run_transactional_load(connection, patients, encounters)

    captured = capsys.readouterr() # move this and the following assertions outside as these won't be run due to exception from run_transactional_load

    assert "PIPELINE FAILED" in captured.out
    assert "Encounter patient referential integrity" in captured.out
    assert "1 failure(s)" in captured.out

    with engine.connect() as connection:

        assert connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one() == 0
        assert connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one() == 0

def test_pipeline_with_realistic_data(tmp_path, monkeypatch):
    source_root = Path(__file__).resolve().parent.parent

    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)

    warehouse_dir = tmp_path / "data" / "warehouse"
    warehouse_dir.mkdir(parents=True)

    source_patients = source_root / "data" / "processed" / "patients_clean.csv"
    source_encounters = source_root / "data" / "processed" / "encounters_enriched.csv"

    database_path = tmp_path / "data" / "warehouse" / "clinical.db"

    shutil.copy2(
        source_patients,
        processed_dir / "patients_clean.csv"
    )

    shutil.copy2(
        source_encounters,
        processed_dir / "encounters_enriched.csv"
    )

    monkeypatch.setattr(pipeline, "PROJECT_ROOT", tmp_path)

    pipeline.main()

    engine = create_engine(f"sqlite:///{database_path}")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one() == 108
        assert connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one() == 5571

    pipeline.main()

    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one() == 108
        assert connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one() == 5571

def test_incremental_load_patients_is_idempotent():
    engine = create_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002", "P003"],
        "FIRST": ["John", "Jane", "Alice"]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P002", "P003", "P004", "P005"],
        "FIRST": ["Jane", "Alice", "Michael", "Sarah"]
    })

    with engine.begin() as connection:
        existing_patients.to_sql(
            "patients",
            connection,
            if_exists="replace",
            index=False
        )

        first_insert_count = incremental_load_patients(
            connection,
            incoming_patients
        )

        second_insert_count = incremental_load_patients(
            connection,
            incoming_patients
        )

        final_count = connection.execute(
            text("SELECT COUNT(*) FROM patients")
        ).scalar_one()

    assert first_insert_count == 2
    assert second_insert_count == 0
    assert final_count == 5

def test_incremental_load_rolls_back_on_failure():
    engine = create_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P002", "P003", "P004"],
        "FIRST": ["Jane", "Michael", "Sarah"]
    })

    # Create initial database state
    with engine.begin() as connection:
        existing_patients.to_sql(
            "patients",
            connection,
            if_exists="replace",
            index=False
        )

    # Simulate a failure during incremental loading
    with pytest.raises(RuntimeError):
        with engine.begin() as connection:
            incremental_load_patients(
                connection,
                incoming_patients
            )

            raise RuntimeError("Simulated pipeline failure")

    # Verify the transaction was rolled back
    with engine.connect() as connection:
        final_count = connection.execute(
            text("SELECT COUNT(*) FROM patients")
        ).scalar_one()

    assert final_count == 2

def test_incremental_load_rejects_duplicate_patient_ids():
    engine = create_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P002", "P003", "P003", "P004"],
        "FIRST": ["Jane", "Michael", "Michelle", "Sarah"]
    })

    # Create initial database state
    with engine.begin() as connection:
        existing_patients.to_sql(
            "patients",
            connection,
            if_exists="replace",
            index=False
        )

    with pytest.raises(ValueError, match="Incoming records have duplicates"):
        with engine.begin() as connection:
            incremental_load_patients(connection, incoming_patients)

    with engine.connect() as connection:
        final_count = connection.execute(
            text("SELECT COUNT(*) FROM patients")
        ).scalar_one()

        assert final_count == 2

def test_incremental_load_rejects_missing_patient_ids():
    engine = create_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P003", None, "P004"],
        "FIRST": ["Michael", "Sarah", "Sarah"]
    })

    # Create initial database state
    with engine.begin() as connection:
        existing_patients.to_sql(
            "patients",
            connection,
            if_exists="replace",
            index=False
        )

    with pytest.raises(ValueError, match="Incoming records have missing patient IDs"):
        with engine.begin() as connection:
            incremental_load_patients(connection, incoming_patients)

    with engine.connect() as connection:
        final_count = connection.execute(
            text("SELECT COUNT(*) FROM patients")
        ).scalar_one()

        assert final_count == 2

def test_database_rejects_duplicate_patient_ids():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE patients (
                Id TEXT PRIMARY KEY NOT NULL,
                FIRST TEXT
            )
        """))

        connection.execute(text("""
            INSERT INTO patients (Id, FIRST)
            VALUES ('P001', 'John')
        """))


    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO patients (Id, FIRST)
                VALUES ('P001', 'Michael')
            """))

    with engine.connect() as connection:
        final_count = connection.execute(
            text("SELECT COUNT(*) FROM patients")
        ).scalar_one()

        assert final_count == 1

def test_incremental_load_encounters_is_idempotent():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001"],
        "PATIENT": ["P001"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E002", "E003"],
        "PATIENT": ["P001", "P001", "P002"]
    })

    # 1. Initialize the tables using initialize_tables()

    with engine.begin() as connection:
        initialize_tables(connection)

    # 2. Load existing patients and encounters

        load_tables(connection, existing_patients, existing_encounters)

    # verify initial database state (initial encounter count from the db)

    with engine.connect() as connection:
        initial_encounter_count = connection.execute(
            text("SELECT COUNT(*) FROM encounters")
        ).scalar_one()

    # 3. Execute the first incremental load

    with engine.begin() as connection:

        first_insert_count = incremental_load_encounters(
            connection,
            incoming_encounters
        )

    # 4. Execute the second incremental load

    with engine.begin() as connection:

        second_insert_count = incremental_load_encounters(
            connection,
            incoming_encounters
        )

    # 5. Verify the final encounter count and IDs

    with engine.connect() as connection:

        final_encounters = connection.execute(
            text("SELECT Id FROM encounters ORDER BY Id")
        ).scalars().all()

    incoming_encounter_count = len(incoming_encounters)
    final_count = len(final_encounters)

    assert initial_encounter_count == 1
    assert incoming_encounter_count == 3
    assert first_insert_count == 2
    assert second_insert_count == 0
    assert final_count == 3
    assert final_encounters == ['E001', 'E002', 'E003']

def test_incremental_load_encounters_rejects_duplicate_ids():
    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001"],
        "PATIENT": ["P001"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E002", "E003", "E003"],
        "PATIENT": ["P001", "P001", "P002"]
    })

    # Create initial database state

    with engine.begin() as connection:
        initialize_tables(connection)

    # 2. Load existing patients and encounters

        load_tables(connection, existing_patients, existing_encounters)

    with pytest.raises(ValueError, match="Incoming records have duplicates"):
        with engine.begin() as connection:
            incremental_load_encounters(connection, incoming_encounters)

    with engine.connect() as connection:
        final_encounters = connection.execute(
            text("SELECT Id FROM encounters")
        ).scalars().all()

        assert final_encounters == ["E001"]

def test_incremental_load_encounters_rejects_missing_ids():
    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001"],
        "PATIENT": ["P001"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E002", None, "E003"],
        "PATIENT": ["P001", "P002", "P001"]
    })

    # Create initial database state

    with engine.begin() as connection:
        initialize_tables(connection)

    # Load existing patients and encounters

        load_tables(connection, existing_patients, existing_encounters)

    with pytest.raises(
        ValueError,
        match="Incoming records have missing encounter IDs"
    ):
        with engine.begin() as connection:
            incremental_load_encounters(connection, incoming_encounters)

    with engine.connect() as connection:
        final_encounters = connection.execute(
            text("SELECT Id FROM encounters")
        ).scalars().all()

        assert final_encounters == ["E001"]

def test_incremental_load_encounters_rolls_back_on_foreign_key_failure():
    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001"],
        "PATIENT": ["P001"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E002", "E003"],
        "PATIENT": ["P001", "P999"]
    })

    # Create initial database state

    with engine.begin() as connection:
        initialize_tables(connection)

    # Load existing patients and encounters

        load_tables(connection, existing_patients, existing_encounters)

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed"
    ):
        with engine.begin() as connection:
            incremental_load_encounters(
                connection,
                incoming_encounters
            )

    with engine.connect() as connection:
        final_encounters = connection.execute(
            text("SELECT Id FROM encounters")
        ).scalars().all()

        assert final_encounters == ["E001"]

def test_upsert_patients_inserts_and_updates_records():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"],
        "CITY": ["Boston", "Cambridge"]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P001", "P003"],
        "FIRST": ["John", "Sarah"],
        "CITY": ["Springfield", "Worcester"]
    })

    # 1. Initialize the database tables

    with engine.begin() as connection:
        initialize_tables(connection)

    # 2. Insert the existing patients

        existing_patients.to_sql(
            "patients",
            connection,
            if_exists="append",
            index=False
        )

    # 3. Execute upsert_patients()

    with engine.begin() as connection:
        upserted_patients = upsert_patients(connection, incoming_patients)

    # 4. Retrieve the final patient records

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT Id, FIRST, CITY FROM patients ORDER BY Id")
        ).mappings().all()

        final_patients = {
            row["Id"]: dict(row)
            for row in rows
        }

    # 5. Verify the results

        assert len(final_patients) == 3
        assert final_patients["P001"]["CITY"] == "Springfield"
        assert final_patients["P002"] == {"Id": "P002", "FIRST": "Jane", "CITY": "Cambridge"}
        assert final_patients["P003"] == {"Id": "P003", "FIRST": "Sarah", "CITY": "Worcester"}
        assert upserted_patients == 2

def test_upsert_encounters_is_idempotent():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001", "E002"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [100.00, 200.00]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E003"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [150.25, 300.50]
    })

    # 1. Initialize and populate the database

    with engine.begin() as connection:
        initialize_tables(connection)

        load_tables(connection, existing_patients, existing_encounters)

    # 2. Execute the first upsert transaction

    with engine.begin() as connection:
        first_upsert_encounter_count = upsert_encounters(connection, incoming_encounters)

    # 3. Retrieve the committed encounter records
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        first_upsert_encounters = {
            row["Id"]: dict(row)
            for row in rows
        }
    # 4. Execute the second upsert transaction

    with engine.begin() as connection:
        second_upsert_encounter_count = upsert_encounters(connection, incoming_encounters)

    # 5. Retrieve the committed encounter records again
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        final_encounters = {
            row["Id"]: dict(row)
            for row in rows
        }

    # 6. Verify the results

    assert first_upsert_encounter_count == 2
    assert second_upsert_encounter_count == 2
    assert len(final_encounters) == 3
    assert final_encounters["E001"]["TOTAL_CLAIM_COST"] == 150.25
    assert final_encounters["E002"]["TOTAL_CLAIM_COST"] == 200.00
    assert final_encounters["E003"]["TOTAL_CLAIM_COST"] == 300.50
    assert first_upsert_encounters == final_encounters

def test_upsert_encounters_rolls_back_on_foreign_key_failure():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001", "E002"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [100.00, 200.00]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E003"],
        "PATIENT": ["P001", "P999"],
        "TOTAL_CLAIM_COST": [150.25, 300.50]
    })

    # 1. Initialize and populate the database

    with engine.begin() as connection:
        initialize_tables(connection)

        load_tables(connection, existing_patients, existing_encounters)

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed"
    ):
        with engine.begin() as connection:
            upsert_encounters(connection, incoming_encounters)

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        final_encounters = {
            row["Id"]: dict(row)
            for row in rows
        }

    assert len(final_encounters) == 2
    assert final_encounters["E001"]["TOTAL_CLAIM_COST"] == 100.00
    assert final_encounters["E002"]["TOTAL_CLAIM_COST"] == 200.00
    assert "E003" not in final_encounters


def test_run_incremental_load_commits_on_success():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"],
        "CITY": ["Boston", "Cambridge"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001", "E002"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [100.00, 200.00]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P001", "P003"],
        "FIRST": ["John", "Sarah"],
        "CITY": ["Springfield", "Worcester"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E003"],
        "PATIENT": ["P001", "P003"],
        "TOTAL_CLAIM_COST": [150.25, 300.50]
    })

    with engine.begin() as connection:
        initialize_tables(connection)

        load_tables(connection, existing_patients, existing_encounters)

    with engine.begin() as connection:

        result = run_incremental_load(
            connection,
            incoming_patients,
            incoming_encounters
        )

    assert result["patients_processed"] == 2
    assert result["encounters_processed"] == 2

    assert all(
        validation["status"] == "PASS"
        for validation in result["validation_results"]
    )

    with engine.connect() as connection:
        p_rows = connection.execute(
            text("SELECT Id, FIRST, CITY FROM patients ORDER BY Id")
        ).mappings().all()

        final_patients = {
            row["Id"]: dict(row)
            for row in p_rows
        }

        e_rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        final_encounters = {
            row["Id"]: dict(row)
            for row in e_rows
        }

    assert final_patients["P001"] == {"Id": "P001", "FIRST": "John", "CITY": "Springfield"}
    assert final_patients["P002"] == {"Id": "P002", "FIRST": "Jane", "CITY": "Cambridge"}
    assert final_patients["P003"] == {"Id": "P003", "FIRST": "Sarah", "CITY": "Worcester"}

    assert final_encounters["E001"] == {"Id": "E001", "PATIENT": "P001", "TOTAL_CLAIM_COST": 150.25}
    assert final_encounters["E002"] == {"Id": "E002", "PATIENT": "P002", "TOTAL_CLAIM_COST": 200.00}
    assert final_encounters["E003"] == {"Id": "E003", "PATIENT": "P003", "TOTAL_CLAIM_COST": 300.50}

    assert len(result["validation_results"]) == 1
    assert len(final_patients) == 3
    assert len(final_encounters) == 3

def test_run_incremental_load_rolls_back_on_failure():

    engine = create_database_engine("sqlite:///:memory:")

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"],
        "CITY": ["Boston", "Cambridge"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001", "E002"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [100.00, 200.00]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P001", "P003"],
        "FIRST": ["John", "Sarah"],
        "CITY": ["Springfield", "Worcester"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E003"],
        "PATIENT": ["P001", "P999"],
        "TOTAL_CLAIM_COST": [150.25, 300.50]
    })


    with engine.begin() as connection:
        initialize_tables(connection)

        load_tables(connection, existing_patients, existing_encounters)

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed"
    ):
        with engine.begin() as connection:
            run_incremental_load(
                connection,
                incoming_patients,
                incoming_encounters
            )

    with engine.connect() as connection:
        p_rows = connection.execute(
            text("SELECT Id, FIRST, CITY FROM patients ORDER BY Id")
        ).mappings().all()

        final_patients = {
            row["Id"]: dict(row)
            for row in p_rows
        }

        e_rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        final_encounters = {
            row["Id"]: dict(row)
            for row in e_rows
        }

    assert final_patients["P001"]["CITY"] == "Boston"
    assert final_patients["P002"] == {"Id": "P002", "FIRST": "Jane", "CITY": "Cambridge"}
    assert "P003" not in final_patients

    assert final_encounters["E001"]["TOTAL_CLAIM_COST"] == 100.00
    assert final_encounters["E002"] == {"Id": "E002", "PATIENT": "P002", "TOTAL_CLAIM_COST": 200.00}
    assert "E003" not in final_encounters

    assert len(final_patients) == 2
    assert len(final_encounters) == 2

def test_main_incremental_preserves_existing_records(
    tmp_path,
    monkeypatch
    ):

    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)

    patients_path = processed_dir / "patients_clean.csv"
    encounters_path = processed_dir / "encounters_enriched.csv"

    database_path = (
        tmp_path / "data" / "warehouse" / "clinical.db"
    )

    monkeypatch.setattr(
        pipeline,
        "PROJECT_ROOT",
        tmp_path
    )

    existing_patients = pd.DataFrame({
        "Id": ["P001", "P002"],
        "FIRST": ["John", "Jane"],
        "CITY": ["Boston", "Cambridge"]
    })

    existing_encounters = pd.DataFrame({
        "Id": ["E001", "E002"],
        "PATIENT": ["P001", "P002"],
        "TOTAL_CLAIM_COST": [100.00, 200.00]
    })

    incoming_patients = pd.DataFrame({
        "Id": ["P001", "P003"],
        "FIRST": ["John", "Sarah"],
        "CITY": ["Springfield", "Worcester"]
    })

    incoming_encounters = pd.DataFrame({
        "Id": ["E001", "E003"],
        "PATIENT": ["P001", "P003"],
        "TOTAL_CLAIM_COST": [150.25, 300.50]
    })

    # 1. Write existing patients and encounters to the
    #    temporary processed CSV files.

    existing_patients.to_csv(patients_path, index=False)
    existing_encounters.to_csv(encounters_path, index=False)

    # 2. Execute pipeline.main() in full_refresh mode.

    pipeline.main(
        database_path=database_path,
        mode="full_refresh"
    )

    # 3. Overwrite the temporary CSV files with the
    #    incoming patients and encounters.
    incoming_patients.to_csv(patients_path, index=False)
    incoming_encounters.to_csv(encounters_path, index=False)

    # 4. Execute pipeline.main() in incremental mode.
    pipeline.main(
        database_path=database_path,
        mode="incremental"
    )

    # 5. Connect to the temporary database and
    #    retrieve the final records.

    engine = create_database_engine(
        f"sqlite:///{database_path}"
    )

    with engine.connect() as connection:
        p_rows = connection.execute(
            text("SELECT Id, FIRST, CITY FROM patients ORDER BY Id")
        ).mappings().all()

        final_patients = {
            row["Id"]: dict(row)
            for row in p_rows
        }

        e_rows = connection.execute(
            text("SELECT Id, PATIENT, TOTAL_CLAIM_COST FROM encounters ORDER BY Id")
        ).mappings().all()

        final_encounters = {
            row["Id"]: dict(row)
            for row in e_rows
        }

    # 6. Verify that existing records were preserved,
    #    changed records were updated, and new records
    #    were inserted.

    assert final_patients["P001"] == {"Id": "P001", "FIRST": "John", "CITY": "Springfield"}
    assert final_patients["P002"] == {"Id": "P002", "FIRST": "Jane", "CITY": "Cambridge"}
    assert final_patients["P003"] == {"Id": "P003", "FIRST": "Sarah", "CITY": "Worcester"}

    assert final_encounters["E001"] == {"Id": "E001", "PATIENT": "P001", "TOTAL_CLAIM_COST": 150.25}
    assert final_encounters["E002"] == {"Id": "E002", "PATIENT": "P002", "TOTAL_CLAIM_COST": 200.00}
    assert final_encounters["E003"] == {"Id": "E003", "PATIENT": "P003", "TOTAL_CLAIM_COST": 300.50}


    assert len(final_patients) == 3
    assert len(final_encounters) == 3

def test_main_rejects_invalid_mode(tmp_path):

    database_path = (
        tmp_path / "data" / "warehouse" / "clinical.db"
    )

    with pytest.raises(
        ValueError,
        match="Invalid load mode: unsupported"
    ):
        pipeline.main(
            database_path=database_path,
            mode="unsupported"
        )

    assert not database_path.exists()
    assert not database_path.parent.exists()