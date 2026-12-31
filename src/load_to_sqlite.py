
from pathlib import Path
import sqlite3
import pandas as pd
from sqlalchemy import create_engine, text, inspect

from src.database import create_database_engine
from src.schema import metadata

from src.ingestion import (
    read_patients_csv,
    read_processed_encounters_csv
)

from src.normalization import (
    normalize_patients,
    normalize_encounters
)

from sqlalchemy.dialects.sqlite import insert
from src.schema import patients_table, encounters_table

import argparse

PROJECT_ROOT = Path(__file__).parent.parent

# refactoring file to separate validation functions and executable main function
def validate_loaded_row_count(
        df,
        table_name,
        connection,
        severity
):
    df_rows = len(df)

    result = connection.execute(
        text(f"SELECT COUNT(*) FROM {table_name}")
    )

    sql_rows = result.scalar_one()

    if df_rows == sql_rows:
        status = "PASS"
    else:
        status = "FAIL"

    return {
        "check": f"Match {table_name} sql rows to df rows",
        "status": status,
        "severity": severity,
        "count": abs(df_rows - sql_rows)
    }

def validate_encounter_patient_references(
        connection,
        severity
):

    result = connection.execute(
        text("""
        SELECT
            e.Id as encounter_Id,
            e.PATIENT,
            p.Id as patient_Id
        FROM encounters e
        LEFT JOIN patients p ON e.PATIENT = p.Id
        WHERE p.Id IS NULL AND e.PATIENT IS NOT NULL
        """)
    )

    invalid_results = result.fetchall()

    if invalid_results:
        status = "FAIL"
    else:
        status = "PASS"

    return (
        {
            "check": "Encounter patient referential integrity",
            "status": status,
            "severity": severity,
            "count": len(invalid_results)
        }
    )

def load_tables(connection, patients, encounters):

    patients.to_sql(
        "patients",
        connection,
        if_exists="append",
        index=False
    )

    encounters.to_sql(
        "encounters",
        connection,
        if_exists="append",
        index=False
    )

def create_tables(connection):
    connection.execute(text("""
        CREATE TABLE IF NOT EXISTS patients (
            Id INTEGER PRIMARY KEY,
            FIRST TEXT
        )
    """))

    connection.execute(text("""
        CREATE TABLE IF NOT EXISTS encounters (
            Id INTEGER PRIMARY KEY,
            PATIENT INTEGER
        )
    """))

def run_transactional_load(connection, patients, encounters):
    load_tables(connection, patients, encounters)

    validation_results = [
        validate_loaded_row_count(patients, "patients", connection, 'CRITICAL'),
        validate_loaded_row_count(encounters, "encounters", connection, 'CRITICAL'),
        validate_encounter_patient_references(connection, 'CRITICAL')
    ]

    critical_failures = []

    for result in validation_results:
        if result['status'] == 'FAIL' and result['severity'] == 'CRITICAL':
            critical_failures.append(result)

    if critical_failures:
        print('\nPIPELINE FAILED\nCritical validation failures:')

        for failure in critical_failures:
            print(f"-{failure['check']}: {failure['count']} failure(s)")

        raise RuntimeError("Critical data validation failed")

    return validation_results

def clear_tables(connection):
    connection.execute(text("DELETE FROM encounters"))
    connection.execute(text("DELETE FROM patients"))

def run_full_refresh(connection, patients, encounters):
    initialize_tables(connection)
    clear_tables(connection)
    return run_transactional_load(connection, patients, encounters)

def initialize_tables(connection):
    metadata.create_all(connection)

def identify_new_records(incoming_df, existing_df, key_column): # incoming_df LEFT JOIN existing_df ON Id
    merged_records = incoming_df.merge(
        existing_df[[key_column]],
        how='left',
        on=key_column,
        indicator=True
    )

    new_records = merged_records[
        merged_records['_merge'] == 'left_only'
    ]

    new_records = new_records.drop(columns=['_merge'])

    return new_records

def incremental_load_patients(connection, incoming_patients):

    duplicate_count = incoming_patients.duplicated(
        subset=["Id"]
    ).sum()

    if duplicate_count > 0:
        raise ValueError("Incoming records have duplicates")

    missing_id_count = incoming_patients["Id"].isna().sum()

    if missing_id_count > 0:
        raise ValueError("Incoming records have missing patient IDs")

    # 1. Retrieve existing patient IDs from SQLite
    existing_patients = pd.read_sql(
        "SELECT Id FROM patients",
        connection
    )

    # 2. Identify incoming patients not already in SQLite
    new_patients = identify_new_records(
        incoming_patients,
        existing_patients,
        "Id"
    )

    # 3. Insert new_patients into the patients table
    if not new_patients.empty:
        new_patients.to_sql(
            "patients",
            connection,
            if_exists="append",
            index=False
    )

    return len(new_patients)

def incremental_load_encounters(connection, incoming_encounters):

    # 1. Reject duplicate incoming encounter IDs

    duplicate_count = incoming_encounters.duplicated(
        subset=["Id"]
    ).sum()

    if duplicate_count > 0:
        raise ValueError("Incoming records have duplicates")

    # 2. Reject missing incoming encounter IDs

    missing_id_count = incoming_encounters["Id"].isna().sum()

    if missing_id_count > 0:
        raise ValueError("Incoming records have missing encounter IDs")

    # 3. Retrieve existing encounter IDs from SQLite

    existing_encounters = pd.read_sql(
        "SELECT Id FROM encounters",
        connection
    )

    # 4. Identify new encounters using identify_new_records()

    new_encounters = identify_new_records(
        incoming_encounters,
        existing_encounters,
        "Id"
    )

    # 5. Append only new encounters if any exist

    if not new_encounters.empty:
        new_encounters.to_sql(
            "encounters",
            connection,
            if_exists="append",
            index=False
    )

    # 6. Return the number of inserted encounters

    return len(new_encounters)

def upsert_patients(connection, incoming_patients):

    # 1. Reject duplicate patient IDs
    duplicate_count = incoming_patients.duplicated(
        subset=["Id"]
    ).sum()

    if duplicate_count > 0:
        raise ValueError("Incoming records have duplicates")

    # 2. Reject missing patient IDs

    missing_id_count = incoming_patients["Id"].isna().sum()

    if missing_id_count > 0:
        raise ValueError("Incoming records have missing patient IDs")

    # 3. Return 0 if the incoming DataFrame is empty
    if incoming_patients.empty:
        return 0

    # 4. Convert the DataFrame into a list of dictionaries

    records = (
        incoming_patients
        .astype(object)
        .where(incoming_patients.notna(), None)
        .to_dict(orient="records")
    )

    # 5. Construct a SQLite insert statement
    statement = insert(patients_table)

    # 6. Dynamically identify the columns to update
    #    Exclude the primary key
    update_columns = {
        column: statement.excluded[column]
        for column in incoming_patients.columns
        if column != "Id"
    }

    # 7. Apply on_conflict_do_update()

    statement = statement.on_conflict_do_update(
        index_elements=[patients_table.c.Id],
        set_=update_columns
    )

    # 8. Execute the statement with the records

    connection.execute(statement, records)

    # 9. Return the number of processed records

    return len(records)


def upsert_encounters(connection, incoming_encounters):

    # 1. Reject duplicate encounters IDs
    duplicate_count = incoming_encounters.duplicated(
        subset=["Id"]
    ).sum()

    if duplicate_count > 0:
        raise ValueError("Incoming records have duplicates")

    # 2. Reject missing encounter IDs

    missing_id_count = incoming_encounters["Id"].isna().sum()

    if missing_id_count > 0:
        raise ValueError("Incoming records have missing encounter IDs")

    # 3. Return 0 if the incoming DataFrame is empty
    if incoming_encounters.empty:
        return 0

    # Reject encounter records that don't have a PATIENT reference

    if "PATIENT" not in incoming_encounters.columns:
        raise ValueError("Incoming encounters must contain a PATIENT column")

    # 4. Convert the DataFrame into a list of dictionaries

    records = (
        incoming_encounters
        .astype(object)
        .where(incoming_encounters.notna(), None)
        .to_dict(orient="records")
    )

    # 5. Construct a SQLite insert statement
    statement = insert(encounters_table)

    # 6. Dynamically identify the columns to update
    #    Exclude the primary key
    update_columns = {
        column: statement.excluded[column]
        for column in incoming_encounters.columns
        if column != "Id"
    }

    # 7. Apply on_conflict_do_update()

    statement = statement.on_conflict_do_update(
        index_elements=[encounters_table.c.Id],
        set_=update_columns
    )

    # 8. Execute the statement with the records

    connection.execute(statement, records)

    # 9. Return the number of processed records

    return len(records)

def run_incremental_load(
    connection,
    incoming_patients,
    incoming_encounters
):

    # 1. Initialize the tables if necessary
    initialize_tables(connection)

    # 2. Upsert patients

    patients_processed = upsert_patients(connection, incoming_patients)

    # 3. Upsert encounters

    encounters_processed = upsert_encounters(connection, incoming_encounters)

    # 4. Validate encounter patient references

    validation_results = [
        validate_encounter_patient_references(connection, "CRITICAL")
    ]

    # 5. Raise a RuntimeError if critical validation fails
    for validation in validation_results:
        if (
            validation["status"] == "FAIL"
            and validation["severity"] == "CRITICAL"
        ):
            raise RuntimeError("Critical data validation failed")

    # 6. Return the processing results
    return {
        "patients_processed": patients_processed,
        "encounters_processed": encounters_processed,
        "validation_results": validation_results
    }

# Main execution block
def main(database_path=None, mode="full_refresh"):

    if mode not in ("full_refresh", "incremental"):
        raise ValueError(f"Invalid load mode: {mode}")

    patients_path = (
        PROJECT_ROOT / "data" / "processed" / "patients_clean.csv"
    )

    encounters_path = (
        PROJECT_ROOT / "data" / "processed" / "encounters_enriched.csv"
    )

    if database_path is None:
        database_path = (PROJECT_ROOT / "data" / "warehouse" / "clinical.db")
    else:
        database_path = Path(database_path)

    database_path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_database_engine(f"sqlite:///{database_path}")

    patients = read_patients_csv(patients_path)
    encounters = read_processed_encounters_csv(encounters_path)

    patients = normalize_patients(patients)
    encounters = normalize_encounters(encounters)

    try:
        with engine.begin() as connection:

            if mode == "full_refresh":
                load_validation_results = run_full_refresh(
                    connection,
                    patients,
                    encounters)

            elif mode == "incremental":

                incremental_result = run_incremental_load(
                    connection,
                    patients,
                    encounters)

                load_validation_results = incremental_result["validation_results"]

    except Exception as e:
        print(f"An error occurred: {e}")
        raise

    print(f"Load mode: {mode}")

    for validation in load_validation_results:
        print(validation)

    if mode == "incremental":
        print(f"Patients processed: "
              f"{incremental_result['patients_processed']}"
        )

        print(f"Encounters processed: "
              f"{incremental_result['encounters_processed']}"
        )

    with engine.connect() as connection:

        patient_count = connection.execute(text("SELECT COUNT(*) FROM patients")).scalar_one()

        print(f"DataFrame patient rows: {len(patients)}")
        print(f"SQL patient rows: {patient_count}")

        encounters_count = connection.execute(text("SELECT COUNT(*) FROM encounters")).scalar_one()

        print(f"DataFrame encounter rows: {len(encounters)}")
        print(f"SQL encounter rows: {encounters_count}")

        query = """
            WITH patient_encounter_counts AS (
            SELECT
                PATIENT,
                COUNT(*) AS encounter_count
            FROM encounters
            GROUP BY PATIENT
            )

            SELECT
                p.FIRST,
                p.LAST,
                p.GENDER,
                pec.encounter_count
            FROM patient_encounter_counts pec
            INNER JOIN patients p ON pec.PATIENT = p.Id
            ORDER BY pec.encounter_count DESC
            LIMIT 10
        """

        result = pd.read_sql_query(query, connection)

        print("\nTop 10 patients by encounter count:")
        print(result)

        encounter_class_query = """
        SELECT
            e.ENCOUNTERCLASS,
            COUNT(*) AS encounter_class_count
        FROM encounters e
        GROUP BY e.ENCOUNTERCLASS
        ORDER BY encounter_class_count DESC
        """

        encounter_class_query_result = pd.read_sql_query(encounter_class_query, connection)

        print("\nEncounters in each encounter class:")
        print(encounter_class_query_result)

        encounter_class_cost_query = """
        SELECT
            e.ENCOUNTERCLASS,
            SUM(TOTAL_CLAIM_COST) AS total_cost,
            AVG(TOTAL_CLAIM_COST) AS avg_cost
        FROM encounters e
        GROUP BY e.ENCOUNTERCLASS
        ORDER BY avg_cost DESC
        """

        encounter_class_cost_query_result = pd.read_sql_query(encounter_class_cost_query, connection)

        print("\nTotal claim cost and average claim cost by encounter class:")
        print(encounter_class_cost_query_result)

        encounter_class_cost_case_query = """
        WITH encounter_cost_categories AS (
            SELECT
                e.Id,
                e.ENCOUNTERCLASS,
                e.TOTAL_CLAIM_COST,
                CASE
                    WHEN e.TOTAL_CLAIM_COST < 1000 THEN 'LOW'
                    WHEN e.TOTAL_CLAIM_COST BETWEEN 1000 AND 5000 THEN 'MEDIUM'
                    ELSE 'HIGH'
            END AS cost_category
        FROM encounters e
        )

        SELECT c.cost_category,
            COUNT(*) AS encounter_count
            FROM encounter_cost_categories c
            GROUP BY c.cost_category
            ORDER BY encounter_count DESC
        """

        encounter_class_cost_case_query_result = pd.read_sql_query(encounter_class_cost_case_query, connection)

        print("\nEncounter count by cost category:")
        print(encounter_class_cost_case_query_result)

        encounters_ranked = """
        SELECT
            e.PATIENT,
            e.Id as encounter_Id,
            e.TOTAL_CLAIM_COST,
            ROW_NUMBER() OVER (
                PARTITION BY e.PATIENT
                ORDER BY e.TOTAL_CLAIM_COST DESC
            ) AS encounter_rank
        FROM encounters e
        """

        encounters_ranked_result = pd.read_sql_query(encounters_ranked, connection)

        print("\nEncounters ranked by claim cost:")
        print(encounters_ranked_result)

        highest_encounter_per_patient = """
        WITH ranked_encounters AS (
            SELECT
                e.PATIENT,
                e.Id as encounter_Id,
                e.TOTAL_CLAIM_COST,
                ROW_NUMBER() OVER (
                    PARTITION BY e.PATIENT
                    ORDER BY
                        e.TOTAL_CLAIM_COST DESC,
                        e.Id ASC
                ) AS encounter_rank
            FROM encounters e
        )

        SELECT
            PATIENT,
            encounter_Id,
            TOTAL_CLAIM_COST,
            encounter_rank
        FROM ranked_encounters
        WHERE encounter_rank = 1
        ORDER BY TOTAL_CLAIM_COST DESC
        """

        highest_encounter_per_patient_result = pd.read_sql_query(highest_encounter_per_patient, connection)

        print("\nHighest encounter per patient:")
        print(highest_encounter_per_patient_result)


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Clinical warehouse loading pipeline"
    )

    parser.add_argument(
        "--mode",
        choices=["full_refresh", "incremental"],
        required=True,
        help="Warehouse loading strategy"
    )

    parser.add_argument(
        "--database-path",
        default=None,
        help="Optional path to the SQLite warehouse"
    )

    args = parser.parse_args()

    main(
        database_path=args.database_path,
        mode=args.mode
    )