import pandas as pd

from src.data_contracts import (
    PATIENT_IDENTIFIER_DTYPES,
    RAW_ENCOUNTER_IDENTIFIER_DTYPES,
    PROCESSED_ENCOUNTER_IDENTIFIER_DTYPES
)

def read_patients_csv(path):
    patients = pd.read_csv(path,
        dtype=PATIENT_IDENTIFIER_DTYPES
)
    return patients

def read_raw_encounters_csv(path):
    # Your implementation
    encounters = pd.read_csv(path,
        dtype=RAW_ENCOUNTER_IDENTIFIER_DTYPES)

    return encounters

def read_processed_encounters_csv(path):
    encounters = pd.read_csv(path,
        dtype=PROCESSED_ENCOUNTER_IDENTIFIER_DTYPES)

    return encounters