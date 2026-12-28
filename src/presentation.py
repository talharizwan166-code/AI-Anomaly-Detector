"""Pure table formatting and safe spreadsheet exports."""
import pandas as pd


def display_frame(rows):
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["status"] = frame["anomaly_label"].map({-1: "Anomalous", 1: "Normal"}).fillna("Not trained")
    return frame.drop(columns=["id"], errors="ignore")


def csv_bytes(frame):
    frame = frame.copy()
    for column in frame.select_dtypes(include=["object", "string"]).columns:
        frame[column] = frame[column].map(
            lambda value: "'" + value
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
        )
    return frame.to_csv(index=False).encode("utf-8-sig")
