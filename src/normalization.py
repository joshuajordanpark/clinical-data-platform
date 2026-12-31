import pandas as pd


def normalize_date_column(series):
    # 1. Convert the Series using pd.to_datetime()
    #    with errors="coerce"

    converted_series = pd.to_datetime(series, errors="coerce")

    # 2. Identify invalid dates using a boolean mask

    invalid_mask = series.notna() & converted_series.isna()

    # 3. Count the invalid dates

    invalid_count = invalid_mask.sum()

    # 4. If any invalid dates exist, raise a ValueError

    if invalid_count > 0:
        raise ValueError(f"Column {series.name}: "
                         f"Found {invalid_count} invalid dates")

    # 5. Return the converted date-only Series

    return converted_series.dt.date

def normalize_timestamp_column(series):
    # 1. Convert the Series to UTC
    #    using errors="coerce"

    converted_series = pd.to_datetime(series, errors="coerce", utc=True)

    # 2. Identify invalid conversions

    invalid_mask = series.notna() & converted_series.isna()

    # 3. Count invalid timestamps

    invalid_count = invalid_mask.sum()

    # 4. Raise a ValueError if invalid
    #    timestamps are detected

    if invalid_count > 0:
        raise ValueError(f"Column {series.name}: "
                         f"Found {invalid_count} invalid timestamps")

    # 5. Remove timezone information
    #    and return the converted Series

    return converted_series.dt.tz_localize(None)

def normalize_patients(patients):
    normalized_patients = patients.copy()

    date_columns = ["BIRTHDATE", "DEATHDATE"]

    for column in date_columns:
        if column in normalized_patients.columns:
            normalized_patients[column] = normalize_date_column(normalized_patients[column])

    return normalized_patients

def normalize_encounters(encounters):
    normalized_encounters = encounters.copy()

    timestamp_columns = ["START", "STOP"]

    for column in timestamp_columns:
        if column in normalized_encounters.columns:
            normalized_encounters[column] = normalize_timestamp_column(normalized_encounters[column])

    date_columns = ["BIRTHDATE"]

    for column in date_columns:
        if column in normalized_encounters.columns:
            normalized_encounters[column] = normalize_date_column(normalized_encounters[column])

    return normalized_encounters
