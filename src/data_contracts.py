PATIENT_IDENTIFIER_DTYPES = {
    # Include all six patient identifiers
    "Id": "string",
    "SSN": "string",
    "DRIVERS": "string",
    "PASSPORT": "string",
    "ZIP": "string",
    "FIPS": "string"
}

RAW_ENCOUNTER_IDENTIFIER_DTYPES = {
    # Include all seven raw encounter identifiers
    "Id": "string",
    "PATIENT": "string",
    "ORGANIZATION": "string",
    "PROVIDER": "string",
    "PAYER": "string",
    "CODE": "string",
    "REASONCODE": "string"
}

PROCESSED_ENCOUNTER_IDENTIFIER_DTYPES = {
    # Unpack RAW_ENCOUNTER_IDENTIFIER_DTYPES
    **RAW_ENCOUNTER_IDENTIFIER_DTYPES,
    # Add PATIENT_ID
    "PATIENT_ID": "string"
}