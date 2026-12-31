from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    Float,
    Date,
    DateTime,
    Numeric,
    ForeignKey
)

metadata = MetaData()

patients_table = Table(
    "patients",
    metadata,

    Column("Id", String, primary_key=True, nullable=False),
    Column("BIRTHDATE", Date),
    Column("DEATHDATE", Date),
    Column("SSN", String),
    Column("DRIVERS", String),
    Column("PASSPORT", String),
    Column("PREFIX", String),
    Column("FIRST", String),
    Column("MIDDLE", String),
    Column("LAST", String),
    Column("SUFFIX", String),
    Column("MAIDEN", String),
    Column("MARITAL", String),
    Column("RACE", String),
    Column("ETHNICITY", String),
    Column("GENDER", String),
    Column("BIRTHPLACE", String),
    Column("ADDRESS", String),
    Column("CITY", String),
    Column("STATE", String),
    Column("COUNTY", String),
    Column("FIPS", String),
    Column("ZIP", String),
    Column("LAT", Float),

    Column("LON", Float),
    Column("HEALTHCARE_EXPENSES", Numeric(14, 2)),
    Column("HEALTHCARE_COVERAGE", Numeric(14, 2)),
    Column("INCOME", Integer)
)

encounters_table = Table(
    "encounters",
    metadata,

    Column("Id", String, primary_key=True, nullable=False),
    Column("PATIENT", String, ForeignKey("patients.Id"), nullable=False),
    Column("START", DateTime),
    Column("STOP", DateTime),

    Column("ORGANIZATION", String),
    Column("PROVIDER", String),
    Column("PAYER", String),

    Column("ENCOUNTERCLASS", String),
    Column("CODE", String),
    Column("DESCRIPTION", String),
    Column("BASE_ENCOUNTER_COST", Numeric(14, 2)),
    Column("TOTAL_CLAIM_COST", Numeric(14, 2)),
    Column("PAYER_COVERAGE", Numeric(14, 2)),
    Column("REASONCODE", String),
    Column("REASONDESCRIPTION", String),
    Column("PATIENT_ID", String),
    Column("BIRTHDATE", Date),
    Column("GENDER", String),
    Column("RACE", String),
    Column("ETHNICITY", String)
)