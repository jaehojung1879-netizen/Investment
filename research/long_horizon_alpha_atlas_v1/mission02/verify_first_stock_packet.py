"""Validate the Mission 02 proposal without opening any economic outcome data."""
import csv
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = "b5f1f783c4e589e46eff0b770b05832fe5df1b4d"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify() -> None:
    packet = json.loads((HERE / "execution-approval-packet.json").read_text())
    if packet["base_atlas_commit"] != BASE or packet["historical_execution_authorized"]:
        raise ValueError("Expected the unsigned source-only proposal at the Mission 01 base.")
    for name, expected in packet["mission02_files"].items():
        path = HERE / name
        if path.parent != HERE or digest(path) != expected:
            raise ValueError(f"Mission 02 file hash mismatch: {name}")
    for name, expected in packet["protected_mission01_files"].items():
        path = HERE.parent / name
        if path.parent != HERE.parent or digest(path) != expected:
            raise ValueError(f"Mission 01 census file hash mismatch: {name}")

    with (HERE / "first-4factor-h504-cohorts.csv").open(newline="") as file:
        cohorts = list(csv.DictReader(file))
    primary = [row for row in cohorts if row["primary_era_2020_onward"] == "1"]
    expected = [row for row in cohorts if row["entry"] and row["decision"] >= "2020-01-01"]
    if len({row["decision"] for row in cohorts}) != 454 or primary != expected or len(primary) != 241:
        raise ValueError("Frozen decision universe or primary date filter differs.")
    max_disjoint = 0
    last_exit = ""
    for row in primary:
        if not (
            row["source_screen"] == "SOURCE_PATH_SCREEN_PASS"
            and row["cash_etf"] == "069500.KS"
            and float(row["stock_weight"]) == 0.2
            and float(row["etf_weight"]) == 0.8
            and row["decision"] < row["entry"] < row["exit_H504"] <= "2026-09-14"
        ):
            raise ValueError(f"Unexpected row or source status on {row['decision']}.")
        if row["entry"] >= last_exit:
            max_disjoint += 1
            last_exit = row["exit_H504"]
    if max_disjoint != 3:
        raise ValueError("Nonoverlapping cohort count differs.")
    print("Verified the proposal hashes, the 454 original decisions and all 241 primary cohorts.")


if __name__ == "__main__":
    verify()
