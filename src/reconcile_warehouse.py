from pathlib import Path
from pprint import pprint

import pandas as pd

from sqlalchemy import text

from src.database import create_database_engine
from src.ingestion import (
    read_patients_csv,
    read_processed_encounters_csv
)
from src.reconciliation import reconcile_records, validate_matching_columns

from src.normalization import (
    normalize_patients,
    normalize_encounters
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

def main(database_path=None):

    processed_dir = PROJECT_ROOT / "data" / "processed"

    if database_path is None:
        database_path = (
        PROJECT_ROOT
        / "data"
        / "warehouse"
        / "clinical.db"
    )
    else:
        database_path = Path(database_path)

    if not database_path.is_file():
        raise FileNotFoundError(
            f"Warehouse does not exist: {database_path}"
        )

    # 1. Read the source patient CSV

    source_patients = read_patients_csv(processed_dir / "patients_clean.csv")

    # 2. Read the source encounter CSV

    source_encounters = read_processed_encounters_csv(processed_dir / "encounters_enriched.csv")

    engine = create_database_engine(
        f"sqlite:///{database_path}"
    )

    with engine.connect() as connection:

        # 3. Read patient identifiers from SQLite

        target_patients = pd.read_sql_query(
            text("""
                SELECT *
                FROM patients
            """),
            connection
        )

        # 4. Read encounter identifiers from SQLite

        target_encounters = pd.read_sql_query(
            text("""
                SELECT *
                FROM encounters
            """),
            connection
        )

    # verify source and target contain same column names

    validate_matching_columns(source_patients, target_patients)
    validate_matching_columns(source_encounters, target_encounters)

    # normalize dfs

    source_patients = normalize_patients(source_patients)
    target_patients = normalize_patients(target_patients)

    source_encounters = normalize_encounters(source_encounters)
    target_encounters = normalize_encounters(target_encounters)

    # generate comparison columns

    patient_comparison_columns = [
        col for col in source_patients.columns
        if col != "Id"
    ]

    encounter_comparison_columns = [
        col for col in source_encounters.columns
        if col != "Id"
    ]

    # 5. Reconcile patient records

    patient_result = reconcile_records(source_patients, target_patients, "Id", patient_comparison_columns)

    # 6. Reconcile encounter records

    encounter_result = reconcile_records(source_encounters, target_encounters, "Id", encounter_comparison_columns)

    # 7. Print both reconciliation results

    print("\nPATIENT RECONCILIATION")
    pprint(patient_result)

    print("\nENCOUNTER RECONCILIATION")
    pprint(encounter_result)

    if ((patient_result["status"] == 'FAIL')
         or (encounter_result["status"] == 'FAIL')):
        raise RuntimeError("Warehouse reconciliation failed")

if __name__ == "__main__":
    main()