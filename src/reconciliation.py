import pandas as pd


def reconcile_records(
    source_df,
    target_df,
    key_column,
    comparison_columns
    ):

    columns = [key_column] + comparison_columns

    if source_df[key_column].isna().any():
        raise ValueError("Source records contain missing keys")

    if target_df[key_column].isna().any():
        raise ValueError("Target records contain missing keys")

    comparison = source_df[columns].merge(
        target_df[columns],
        on=key_column,
        how="outer",
        suffixes=("_source", "_target"),
        indicator=True,
        validate="one_to_one"
    )

    missing_count = int((comparison["_merge"] == "left_only").sum())
    unexpected_count = int((comparison["_merge"] == "right_only").sum())
    matched_records = comparison[comparison["_merge"] == "both"]

    matched_count = len(matched_records)

    source_count = len(source_df)
    target_count = len(target_df)

    column_mismatches = {}

    for col in comparison_columns:
        s_val = matched_records[f"{col}_source"]
        t_val = matched_records[f"{col}_target"]

        # Calculate the number of mismatched values
        equal_values = s_val.eq(t_val).fillna(False)

        both_missing = s_val.isna() & t_val.isna()

        matching_values = equal_values | both_missing

        column_mismatches[col] = int((~matching_values).sum())

    if (sum(column_mismatches.values()) == 0) and (missing_count == 0) and (unexpected_count == 0):
        status = "PASS"
    else:
        status = "FAIL"

    return {
        "source_count": source_count,
        "target_count": target_count,
        "matched_count": matched_count,
        "missing_count": missing_count,
        "unexpected_count": unexpected_count,
        "column_mismatches": column_mismatches,
        "status": status
    }

def validate_matching_columns(source_df, target_df):

    # 1. Convert both sets of column names into sets

    source_columns = set(source_df.columns)
    target_columns = set(target_df.columns)

    # 2. Identify missing columns

    missing_columns = source_columns - target_columns

    # 3. Identify unexpected columns

    unexpected_columns = target_columns - source_columns

    # 4. Raise a ValueError if either set is nonempty

    if missing_columns or unexpected_columns:
        raise ValueError(
            f"Source and target columns are not the same."
            f"Missing: {sorted(missing_columns)}. "
            f"Unexpected: {sorted(unexpected_columns)}")