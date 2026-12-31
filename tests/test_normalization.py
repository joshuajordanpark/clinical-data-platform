import pandas as pd
import pytest

from datetime import date

from src.normalization import (
    normalize_date_column,
    normalize_timestamp_column,
    normalize_patients,
    normalize_encounters
)

def test_normalize_date_column_converts_valid_dates():

    incoming_dates = pd.Series([
        "1985-06-15",
        "1990-03-20"
    ], name="BIRTHDATE")

    result = normalize_date_column(incoming_dates)

    assert result.iloc[0] == date(1985, 6, 15)
    assert result.iloc[1] == date(1990, 3, 20)

    assert isinstance(result.iloc[0], date)

def test_normalize_date_column_preserves_missing_values():

    incoming_dates = pd.Series([
        "1985-06-15",
        None,
        "1990-03-20"
    ], name="DEATHDATE")

    # Your task:
    # 1. Call normalize_date_column()

    result = normalize_date_column(incoming_dates)

    # 2. Assert the first date is correct

    assert result.iloc[0] == date(1985, 6, 15)

    # 3. Assert the second value is missing

    assert pd.isna(result.iloc[1])

    # 4. Assert the third date is correct

    assert result.iloc[2] == date(1990, 3, 20)

    # 5. Assert that the result contains three records

    assert len(result) == 3

def test_normalize_date_column_rejects_invalid_dates():

    incoming_dates = pd.Series([
        "1985-06-15",
        "invalid_date",
        "2026-02-30",
        None
    ], name="BIRTHDATE")

    # Your task:
    # 1. Use pytest.raises()
    # 2. Expect a ValueError
    # 3. Verify the exception message
    # 4. Call normalize_date_column()

    with pytest.raises(ValueError) as exc_info:
        normalize_date_column(incoming_dates)

    assert str(exc_info.value) == "Column BIRTHDATE: Found 2 invalid dates"

def test_normalize_timestamp_column_converts_to_utc():

    incoming_timestamps = pd.Series([
        "2026-01-15T09:00:00-08:00",
        "2026-01-15T17:00:00Z",
        "2026-01-15T19:00:00+02:00"
    ], name="START")

    # 1. Call normalize_timestamp_column()

    result = normalize_timestamp_column(incoming_timestamps)
    # 2. Create an expected timestamp using pd.Timestamp()

    expected_timestamp = pd.Timestamp("2026-01-15 17:00:00")
    # 3. Assert that all three converted values
    #    equal the expected timestamp

    assert all(result == expected_timestamp)

    # 4. Assert that the resulting Series
    #    has no timezone information

    assert result.dt.tz is None

    # 5. Assert that the result contains three records

    assert len(result) == 3

def test_normalize_timestamp_column_preserves_missing_values():

    incoming_timestamps = pd.Series([
        "2026-01-15T09:00:00-08:00",
        None,
        "2026-01-15T20:00:00+02:00"
    ], name="STOP")

    # 1. Call normalize_timestamp_column()

    result = normalize_timestamp_column(incoming_timestamps)

    # 2. Assert that the first timestamp is correct

    assert result.iloc[0] == pd.Timestamp("2026-01-15 17:00:00")

    # 3. Assert that the second value is missing

    assert pd.isna(result.iloc[1])

    # 4. Assert that the third timestamp is correct

    assert result.iloc[2] == pd.Timestamp("2026-01-15 18:00:00")

    # 5. Assert that the result contains three records

    assert len(result) == 3

    # 6. Assert that timezone information is absent

    assert result.dt.tz is None

def test_normalize_timestamp_column_rejects_invalid_timestamps():

    incoming_timestamps = pd.Series([
        "2026-01-15T09:00:00-08:00",
        "invalid_timestamp",
        "2026-02-30T12:00:00Z",
        None
    ], name="START")

    # 1. Expect a ValueError

    with pytest.raises(ValueError, match="Column START: Found 2 invalid timestamps"):

    # 2. Call normalize_timestamp_column()
        normalize_timestamp_column(incoming_timestamps)

    # 3. Verify the exception message

def test_normalize_patients_converts_dates():

    patients = pd.DataFrame({
    "Id": ["P001", "P002"],
    "BIRTHDATE": ["1985-06-15", "1990-03-20"],
    "DEATHDATE": [None, "2020-08-10"]
    })

    original_patients = patients.copy()

    normalized_patients = normalize_patients(patients)

    assert normalized_patients["BIRTHDATE"].iloc[0] == date(1985, 6, 15)
    assert normalized_patients["BIRTHDATE"].iloc[1] == date(1990, 3, 20)
    assert pd.isna(normalized_patients["DEATHDATE"].iloc[0])
    assert normalized_patients["DEATHDATE"].iloc[1] == date(2020, 8, 10)
    assert normalized_patients["Id"].iloc[0] == "P001"
    assert normalized_patients["Id"].iloc[1] == "P002"
    assert len(normalized_patients) == 2

    assert patients["BIRTHDATE"].iloc[0] == "1985-06-15"
    assert patients["BIRTHDATE"].iloc[1] == "1990-03-20"

    pd.testing.assert_frame_equal(patients, original_patients)

def test_normalize_encounters_converts_dates_and_timestamps():

    encounters = pd.DataFrame({
    "Id": ["E001", "E002"],
    "PATIENT": ["P001", "P002"],
    "BIRTHDATE": ["1985-06-15", "1990-03-20"],
    "START": [
        "2026-01-15T09:00:00-08:00",
        "2026-01-15T19:00:00+02:00"
    ],
    "STOP": [
        "2026-01-15T10:00:00-08:00",
        "2026-01-15T20:00:00+02:00"
    ]
    })

    original_encounters = encounters.copy()

    normalized_encounters = normalize_encounters(encounters)

    assert normalized_encounters["BIRTHDATE"].iloc[0] == date(1985, 6, 15)
    assert normalized_encounters["BIRTHDATE"].iloc[1] == date(1990, 3, 20)
    assert normalized_encounters["START"].iloc[0] == pd.Timestamp("2026-01-15 17:00:00")
    assert normalized_encounters["START"].iloc[1] == pd.Timestamp("2026-01-15 17:00:00")
    assert normalized_encounters["STOP"].iloc[0] == pd.Timestamp("2026-01-15 18:00:00")
    assert normalized_encounters["STOP"].iloc[1] == pd.Timestamp("2026-01-15 18:00:00")
    assert normalized_encounters["START"].dt.tz is None
    assert normalized_encounters["STOP"].dt.tz is None
    assert normalized_encounters["PATIENT"].tolist() == ["P001", "P002"]

    assert normalized_encounters["Id"].iloc[0] == "E001"
    assert normalized_encounters["Id"].iloc[1] == "E002"
    assert len(normalized_encounters) == 2

    pd.testing.assert_frame_equal(encounters, original_encounters)