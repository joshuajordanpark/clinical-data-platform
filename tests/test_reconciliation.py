import pandas as pd
import pytest
from src.reconciliation import (
    reconcile_records,
    validate_matching_columns
)

def test_reconcile_records_passes_identical_data():

    source = pd.DataFrame({
        "Id": ["P001", "P002", "P003"],
        "ZIP": ["01535", "00601", None],
        "FIRST": ["John", "Jane", "Michael"]
    })

    target = pd.DataFrame({
        "Id": ["P003", "P001", "P002"],
        "ZIP": [None, "01535", "00601"],
        "FIRST": ["Michael", "John", "Jane"]
    })

    result = reconcile_records(
        source,
        target,
        "Id",
        ["ZIP", "FIRST"]
    )

    assert result["source_count"] == 3
    assert result["target_count"] == 3
    assert result["matched_count"] == 3
    assert result["missing_count"] == 0
    assert result["unexpected_count"] == 0
    assert result["column_mismatches"] == {"ZIP": 0, "FIRST": 0}
    assert result["status"] == "PASS"

def test_reconcile_records_detects_differences():

    source = pd.DataFrame({
        "Id": ["P001", "P002", "P003"],
        "ZIP": ["01535", "00601", "25027"],
        "FIRST": ["John", "Jane", "Michael"]
    })

    target = pd.DataFrame({
        "Id": ["P001", "P002", "P004"],
        "ZIP": ["1535", "00601", "12345"],
        "FIRST": ["John", "Jane", "Sarah"]
    })

    result = reconcile_records(source, target, "Id", ["ZIP", "FIRST"])

    assert result["source_count"] == 3
    assert result["target_count"] == 3
    assert result["matched_count"] == 2
    assert result["missing_count"] == 1
    assert result["unexpected_count"] == 1
    assert result["column_mismatches"] == {"ZIP": 1, "FIRST": 0}
    assert result["status"] == "FAIL"

def test_reconcile_records_handles_missing_values():

    source = pd.DataFrame({
        "Id": ["P001", "P002", "P003", "P004"],
        "ZIP": pd.Series(
            [None, "01535", None, "00601"],
            dtype="string"
        )
    })

    target = pd.DataFrame({
        "Id": ["P001", "P002", "P003", "P004"],
        "ZIP": pd.Series(
            [None, None, "25027", "00601"],
            dtype="string"
        )
    })

    result = reconcile_records(source, target, "Id", ["ZIP"])

    assert result["source_count"] == 4
    assert result["target_count"] == 4
    assert result["matched_count"] == 4
    assert result["missing_count"] == 0
    assert result["unexpected_count"] == 0
    assert result["column_mismatches"] == {"ZIP": 2}
    assert result["status"] == "FAIL"

def test_reconcile_records_rejects_duplicate_keys():

    source = pd.DataFrame({
        "Id": ["P001", "P001"],
        "ZIP": ["01535", "00601"]
    })

    target = pd.DataFrame({
        "Id": ["P001"],
        "ZIP": ["01535"]
    })

    # Use pytest.raises(pd.errors.MergeError)

    with pytest.raises(pd.errors.MergeError):
        result = reconcile_records(source, target, "Id", ["ZIP"])

def test_reconcile_records_rejects_missing_source_keys():

    source = pd.DataFrame({
        "Id": ["P001", None],
        "ZIP": ["01535", "00601"]
    })

    target = pd.DataFrame({
        "Id": ["P001", "P002"],
        "ZIP": ["01535", "00601"]
    })

    with pytest.raises(ValueError, match="Source records contain missing keys"):
        result = reconcile_records(source, target, "Id", ["ZIP"])

def test_reconcile_records_rejects_missing_target_keys():
    source = pd.DataFrame({
        "Id": ["P001", "P002"],
        "ZIP": ["01535", "00601"]
    })

    target = pd.DataFrame({
        "Id": ["P001", None],
        "ZIP": ["01535", "00601"]
    })

    with pytest.raises(ValueError, match="Target records contain missing keys"):
        result = reconcile_records(source, target, "Id", ["ZIP"])

def test_validate_matching_columns_accepts_different_order():

    source = pd.DataFrame({
        "Id": ["P001"],
        "ZIP": ["01535"],
        "FIRST": ["John"]
    })

    target = pd.DataFrame({
        "FIRST": ["John"],
        "Id": ["P001"],
        "ZIP": ["01535"]
    })

    validate_matching_columns(source, target)

def test_validate_matching_columns_rejects_missing_columns():

    source = pd.DataFrame({
        "Id": ["P001"],
        "ZIP": ["01535"],
        "FIRST": ["John"]
    })

    target = pd.DataFrame({
        "FIRST": ["John"],
        "Id": ["P001"]
    })

    with pytest.raises(ValueError, match="Source and target columns are not the same"):
        validate_matching_columns(source, target)

def test_validate_matching_columns_rejects_unexpected_columns():

    source = pd.DataFrame({
        "Id": ["P001"],
        "FIRST": ["John"]
    })

    target = pd.DataFrame({
        "FIRST": ["John"],
        "Id": ["P001"],
        "ZIP": ["01535"]
    })

    with pytest.raises(ValueError, match="Source and target columns are not the same"):
        validate_matching_columns(source, target)