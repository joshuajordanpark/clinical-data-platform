import sqlite3
import pandas as pd
import pytest
import src.load_to_sqlite as pipeline
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from src.database import create_database_engine

from src.load_to_sqlite import load_tables, validate_encounter_patient_references, identify_new_records

@pytest.fixture
def db_connection():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        yield connection
    engine.dispose()

def test_load_tables(db_connection):

    # Create a sample DataFrame
    patients = pd.DataFrame({
        'Id': ['P001', 'P002'],
        'FIRST': ['Alice', 'Bob']
    })

    encounters = pd.DataFrame({
        'Id': ['E001', 'E002', 'E003'],
        'PATIENT': ['P001', 'P001', 'P002']
    })

    # Load the tables into the SQLite database
    load_tables(db_connection, patients, encounters)

    # Verify the tables were loaded correctly

    patients_count = db_connection.execute(
        text("SELECT COUNT(*) FROM patients")
    ).scalar_one()

    encounters_count = db_connection.execute(
        text("SELECT COUNT(*) FROM encounters")
    ).scalar_one()
    
    assert patients_count == len(patients)
    assert encounters_count == len(encounters)

    patients_data = db_connection.execute(text("SELECT Id, FIRST FROM patients ORDER BY Id")).fetchall()
    assert patients_data == [('P001', 'Alice'), ('P002', 'Bob')]

    encounters_data = db_connection.execute(text("SELECT Id, PATIENT FROM encounters ORDER BY Id")).fetchall()
    assert encounters_data == [('E001', 'P001'), ('E002', 'P001'), ('E003', 'P002')]

def test_invalid_encounter_patient_reference(db_connection):
    patients = pd.DataFrame({
        'Id': ['P001', 'P002'],
        'FIRST': ['Alice', 'Bob']
    })

    encounters = pd.DataFrame({
        'Id': ['E001', 'E002', 'E003'],
        'PATIENT': ['P001', 'P999', 'P002']  # 'P999' is an invalid patient reference
    })

    load_tables(db_connection, patients, encounters)

    result = validate_encounter_patient_references(db_connection, 'CRITICAL')

    assert result['status'] == 'FAIL'
    assert result['count'] == 1
    assert result['severity'] == 'CRITICAL'

@pytest.mark.parametrize(
        "patient_references, expected_status, expected_count",
        [
            (['P001', 'P002', 'P001'], 'PASS', 0),
            (['P001', 'P999', 'P002'], 'FAIL', 1),
            (['P999', 'P888', 'P002'], 'FAIL', 2)
        ]
)

def test_encounter_reference_validation(db_connection, patient_references, expected_status, expected_count):
    patients = pd.DataFrame({
        'Id': ['P001', 'P002'],
        'FIRST': ['Alice', 'Bob']
    })

    encounters = pd.DataFrame({
        'Id': ['E001', 'E002', 'E003'],
        'PATIENT': patient_references
    })

    load_tables(db_connection, patients, encounters)

    result = validate_encounter_patient_references(db_connection, 'CRITICAL')

    assert result['status'] == expected_status
    assert result['count'] == expected_count
    assert result['severity'] == 'CRITICAL'

def test_pipeline_critical_failure(tmp_path, monkeypatch):
    # Create temporary directories
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)
    warehouse_dir = tmp_path / "data" / "warehouse"
    warehouse_dir.mkdir(parents=True, exist_ok=True)

    assert processed_dir.exists()
    assert warehouse_dir.exists()

    patients = pd.DataFrame({
        'Id': ['P001', 'P002'],
        'FIRST': ['Alice', 'Bob']
    })

    encounters = pd.DataFrame({
        'Id': ['E001', 'E002', 'E003'],
        'PATIENT': ['P001', 'P999', 'P002']  # 'P999' is an invalid patient reference
    })

    patients_path = processed_dir / "patients_clean.csv"
    encounters_path = processed_dir / "encounters_enriched.csv"

    patients.to_csv(patients_path, index=False)
    encounters.to_csv(encounters_path, index=False)

    assert patients_path.exists() 
    assert encounters_path.exists()

    monkeypatch.setattr(pipeline, "PROJECT_ROOT", tmp_path)

    with pytest.raises(IntegrityError, match="FOREIGN KEY constraint failed"):
        pipeline.main()

    database_path = warehouse_dir / "clinical.db"

    assert database_path.exists()

    engine = create_database_engine(
        f"sqlite:///{database_path}"
    )

    with engine.connect() as connection:
        patient_result = connection.execute(text("SELECT COUNT(*) FROM patients"))
        encounter_result = connection.execute(text("SELECT COUNT(*) FROM encounters"))
        patient_count = patient_result.scalar_one()
        encounter_count = encounter_result.scalar_one()
        assert patient_count == 0, "Patients table should be empty"
        assert encounter_count == 0, "Encounters table should be empty"

def test_identify_new_records():

    existing_df = pd.DataFrame({
        "Id": ["P001", "P002", "P003"],
        "FIRST": ["John", "Jane", "Alice"]
    })

    incoming_df = pd.DataFrame({
        "Id": ["P002", "P003", "P004", "P005"],
        "FIRST": ["Jane", "Alice", "Michael", "Sarah"]
    })

    new_records = identify_new_records(
        incoming_df,
        existing_df,
        "Id"
    )

    assert len(new_records) == 2
    assert set(new_records["Id"]) == {"P004", "P005"}