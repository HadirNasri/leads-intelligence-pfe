import re
import pandas as pd
from pathlib import Path

RAW_DIR   = Path(__file__).parent.parent / "data" / "raw"
CLEAN_DIR = Path(__file__).parent.parent / "data" / "clean"
CLEAN_DIR.mkdir(parents=True, exist_ok=True)


def normalize_phone(phone):
    if not phone or not isinstance(phone, str):
        return None
    digits = re.sub(r'\D', '', phone)
    if len(digits) == 8:
        return f"+216{digits}"
    if len(digits) >= 10:
        return f"+{digits}"
    return digits or None


def clean_name(name):
    if not name:
        return None
    return name.strip().title()


def clean_leads(df):
    print(f"📥 Leads bruts reçus : {len(df)}")

    expected = ["nom", "telephone", "adresse", "ville", "latitude", "longitude",
                "note_moyenne", "nb_avis", "site_web", "secteur", "horaires", "source"]
    for col in expected:
        if col not in df.columns:
            df[col] = None

    df["nom"]       = df["nom"].apply(clean_name)
    df["telephone"] = df["telephone"].apply(normalize_phone)
    df["adresse"] = df["adresse"].astype("string").str.strip()

    df["site_web"] = (
        df["site_web"].astype("string").str.strip()
        .replace({"": pd.NA, "None": pd.NA})
    )

    before = len(df)
    df.drop_duplicates(subset=["nom", "adresse"], keep="first", inplace=True)
    print(f"🗑️  Doublons supprimés : {before - len(df)}")

    df.dropna(subset=["nom"], inplace=True)

    for col in ["note_moyenne", "nb_avis", "latitude", "longitude"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Limiter nb_avis à des valeurs raisonnables (max 100 000 avis)
    df["nb_avis"] = df["nb_avis"].clip(upper=100000)
    df["note_moyenne"] = df["note_moyenne"].clip(upper=5.0)

    numeric_cols = ["note_moyenne", "nb_avis", "latitude", "longitude"]

    for col in numeric_cols:
        if df[col].notna().any():
            med = df[col].median()
        else:
            med = float("nan")

        if pd.isna(med):
            # Si la colonne est 100% NaN :
            if col == "nb_avis":
                df[col] = df[col].fillna(0)  # OK de mettre 0 avis
            elif col == "note_moyenne":
                df[col] = df[col].fillna(0)  # ou 0 si inconnue
            else:
                # latitude/longitude : on ne remplit pas (on laisse NaN)
                pass
        else:
            df[col] = df[col].fillna(med)

    for col in ["secteur", "ville", "source"]:
        mode = df[col].mode()
        fill_value = mode.iloc[0] if not mode.empty else "inconnu"
        df[col] = df[col].fillna(fill_value)

    df["has_website"] = df["site_web"].notna() & (df["site_web"] != "")

    max_avis = df["nb_avis"].max() if df["nb_avis"].max() > 0 else 1
    df["popularity_score"]      = (df["nb_avis"] / max_avis * 100).round(2)
    df["review_quality_score"]  = (df["note_moyenne"] / 5 * 100).round(2)
    df["digital_presence_score"] = (
        df["has_website"].astype(int) * 50
        + (df["note_moyenne"].fillna(0) / 5 * 30)
        + (df["nb_avis"].clip(upper=100) / 100 * 20)
    ).round(2)

    key_fields = ["nom", "telephone", "adresse", "site_web",
                  "note_moyenne", "nb_avis", "latitude", "longitude"]
    df["completeness_score"] = df[key_fields].notna().sum(axis=1) / len(key_fields) * 100
    df["secteur_clean"] = df["secteur"].str.lower().str.strip()

    print(f"✅ Leads propres : {len(df)}")
    # Diagnostic temporaire
    import numpy as np
    for col in df.select_dtypes(include=[np.number]).columns:
        print(f"  {col}: min={df[col].min()}, max={df[col].max()}")
    return df.reset_index(drop=True)


def save_clean_csv(df, filename="leads_clean.csv"):
    path = CLEAN_DIR / filename
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"💾 Fichier sauvegardé : {path}")
    return path


def quality_report(df):
    print("\n" + "═" * 55)
    print("  📊  RAPPORT DE QUALITÉ DES DONNÉES")
    print("═" * 55)
    print(f"  Total leads         : {len(df)}")
    print(f"  Avec site web       : {df['has_website'].sum()} ({df['has_website'].mean()*100:.1f}%)")
    print(f"  Avec téléphone      : {df['telephone'].notna().sum()}")
    print(f"  Avec GPS            : {df['latitude'].notna().sum()}")
    print(f"  Note moyenne        : {df['note_moyenne'].mean():.2f} / 5")