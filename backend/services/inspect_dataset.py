from pathlib import Path
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

district_file = DATA_DIR / "District_Level_Data.csv"
tehsil_file = DATA_DIR / "Tehsil_Level_Data.csv"
dictionary_file = DATA_DIR / "Variable_Dictionary.csv"


def inspect_file(file_path, encoding="utf-8-sig"):
    print(f"\n{'=' * 60}")
    print(f"FILE: {file_path.name}")
    print("=" * 60)

    df = pd.read_csv(file_path, encoding=encoding)

    print("Shape:", df.shape)
    print("\nColumns:")
    print(df.columns.tolist())

    print("\nMissing values:")
    print(df.isnull().sum())

    print("\nFirst five records:")
    print(df.head().to_string(index=False))


if __name__ == "__main__":
    inspect_file(district_file)
    inspect_file(tehsil_file)
    inspect_file(dictionary_file, encoding="cp1252")
        # Load district dataset for summary analysis
    df = pd.read_csv(district_file)

    print("\n" + "=" * 60)
    print("HISTORICAL FLOOD DATA SUMMARY")
    print("=" * 60)

    print("\nYears available:")
    print(sorted(df["year"].unique()))

    print("\nProvinces:")
    print(df["province_name"].value_counts())

    print("\nHotspot classifications:")
    print(df["hotspot"].value_counts())

    print("\nFlooded area by year:")
    print(
        df.groupby("year")["flooded_km2"]
        .sum()
        .round(2)
    )

    print("\nTop 10 districts by flooded percentage:")
    print(
        df.sort_values("pct_flooded", ascending=False)[
            ["district_name", "province_name", "year", "pct_flooded"]
        ].head(10).to_string(index=False)
    )