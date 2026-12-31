from unittest import result

import pandas as pd

from src.ingestion import (
    read_patients_csv,
    read_raw_encounters_csv,
    read_processed_encounters_csv
)

def test_read_patients_csv_preserves_identifiers(tmp_path):

    patients = pd.DataFrame({
    "Id": ["P001", "P002", "P003"],
    "ZIP": ["01535", "00601", None],
    "FIPS": ["01001", "25027", None]
    })

    patients_path = tmp_path / "patients.csv"
    patients.to_csv(patients_path, index=False)

    result = read_patients_csv(patients_path)
    assert result["ZIP"][0] == "01535"
    assert result["FIPS"][0] == "01001"
    assert result["ZIP"][1] == "00601"
    assert result["FIPS"][1] == "25027"
    assert pd.isna(result["ZIP"][2])
    assert pd.isna(result["FIPS"][2])
    assert result["ZIP"].dtype == pd.StringDtype()
    assert result["FIPS"].dtype == pd.StringDtype()

    assert len(result) == 3

def test_read_raw_encounters_csv_preserves_identifiers(tmp_path):

    encounters = pd.DataFrame({
    "Id": ["E001", "E002", "E003"],
    "PATIENT": ["P001", "P002", "P003"],
    "CODE": ["001234", "162673000", "000789"],
    "REASONCODE": ["0010509002", None, "444814009"]
    })

    encounters_path = tmp_path / "raw_encounters.csv"
    encounters.to_csv(encounters_path, index=False)

    result = read_raw_encounters_csv(encounters_path)
    assert result["CODE"].iloc[0] == "001234"
    assert result["REASONCODE"].iloc[0] == "0010509002"
    assert result["CODE"].iloc[1] == "162673000"
    assert pd.isna(result["REASONCODE"].iloc[1])
    assert result["CODE"].iloc[2] == "000789"
    assert result["REASONCODE"].iloc[2] == "444814009"
    assert result["CODE"].dtype == pd.StringDtype()
    assert result["REASONCODE"].dtype == pd.StringDtype()
    assert len(result) == 3

def test_read_processed_encounters_csv_preserves_identifiers(tmp_path):

    encounters = pd.DataFrame({
    "Id": ["E001", "E002", "E003"],
    "PATIENT": ["0001", "0002", "0003"],
    "PATIENT_ID": ["0001", "0002", "0003"],
    "CODE": ["001234", "162673000", "000789"],
    "REASONCODE": ["0010509002", None, "444814009"]
    })

    encounters_path = tmp_path / "processed_encounters.csv"
    encounters.to_csv(encounters_path, index=False)

    result = read_processed_encounters_csv(encounters_path)
    assert result["CODE"].iloc[0] == "001234"
    assert result["CODE"].iloc[1] == "162673000"
    assert result["CODE"].iloc[2] == "000789"
    assert result["REASONCODE"].iloc[0] == "0010509002"
    assert pd.isna(result["REASONCODE"].iloc[1])
    assert result["REASONCODE"].iloc[2] == "444814009"
    assert result["CODE"].dtype == pd.StringDtype()
    assert result["REASONCODE"].dtype == pd.StringDtype()
    assert len(result) == 3

    expected_ids = ["0001", "0002", "0003"]

    assert result["PATIENT"].tolist() == expected_ids
    assert result["PATIENT_ID"].tolist() == expected_ids

    assert result["PATIENT"].dtype == pd.StringDtype()
    assert result["PATIENT_ID"].dtype == pd.StringDtype()
