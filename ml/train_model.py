"""
Trains a simple outbreak-risk prediction model.

WHY THESE FEATURES:
- cases_3days      -> how many sick people reported in the last 3 days
- case_growth_rate -> how fast cases are increasing (sudden spikes are dangerous)
- turbidity        -> dirty water (high turbidity) spreads disease
- ph               -> very acidic/alkaline water is unsafe
- rainfall_mm      -> heavy rain often contaminates water sources

NOTE: This uses SYNTHETIC (fake but logical) data since real hospital
data (like IDSP) is not easily available for a student project.
Swap load_real_data() in for real data later - the rest of the
pipeline does not need to change.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report
import joblib
import os

np.random.seed(42)


def generate_synthetic_data(n=3000):
    cases_3days = np.random.randint(0, 40, n)
    case_growth_rate = np.random.uniform(0, 5, n)       # multiplier vs last week
    turbidity = np.random.uniform(0.5, 15, n)            # NTU
    ph = np.random.uniform(5.5, 9.5, n)
    rainfall_mm = np.random.uniform(0, 250, n)

    df = pd.DataFrame({
        "cases_3days": cases_3days,
        "case_growth_rate": case_growth_rate,
        "turbidity": turbidity,
        "ph": ph,
        "rainfall_mm": rainfall_mm,
    })

    # Logical rule used ONLY to label the synthetic training data.
    # The model learns a smoother, generalised version of this pattern.
    risk_score = (
        0.35 * (df.cases_3days / 40) +
        0.25 * (df.case_growth_rate / 5) +
        0.20 * (df.turbidity / 15) +
        0.10 * ((df.ph < 6.5) | (df.ph > 8.5)).astype(int) +
        0.10 * (df.rainfall_mm / 250)
    )
    df["outbreak"] = (risk_score > 0.45).astype(int)
    return df


def train_and_save(model_path="ml/outbreak_model.pkl"):
    df = generate_synthetic_data()
    feature_cols = ["cases_3days", "case_growth_rate", "turbidity", "ph", "rainfall_mm"]
    X = df[feature_cols]
    y = df["outbreak"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    model = RandomForestClassifier(n_estimators=150, max_depth=6, random_state=42)
    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    print("Accuracy:", accuracy_score(y_test, preds))
    print(classification_report(y_test, preds))

    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    joblib.dump({"model": model, "features": feature_cols}, model_path)
    print(f"Model saved to {model_path}")


if __name__ == "__main__":
    train_and_save()
