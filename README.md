Warehouse loading strategies
- The clinical data pipeline supports two configurable warehouse loading strategies.

1. Full refresh
Replaces existing warehouse records with the current processed dataset within a transaction

python -m src.load_to_sqlite --mode full_refresh

2. Incremental loading
Inserts new records and updates existing records using primary-key-based upsserts. Records absent from the incoming batch are preserved.

python -m src.load_to_sqlite --mode incremental

- Custom database path

python -m src.load_to_sqlite \
    --mode incremental \
    --database-path data/warehouse/custom.db

Data integrity guarantees
- Primary and foreign key constraints
- Duplicate and missing identifier validation
- Transactional commits and rollbacks
- Idempotent incremental loading
- Explicit data types and identifier preservation
- Source-to-target record reconciliation

Current limitations
Incremental loading processes the supplied batch using primary-key-based upserts. It does not yet implement automatic change detection, timestamp-based watermarks, change data capture (CDC), or source-driven deletions.