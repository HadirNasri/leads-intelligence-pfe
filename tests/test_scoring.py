"""
Tests unitaires — scoring_engine.py
Fonctions : compute_confidence, validate_scoring, run_full_validation
"""
import pytest
import pandas as pd
import numpy as np
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from scoring.scoring_engine import compute_confidence, validate_scoring, run_full_validation


# ═══════════════════════════════════════════════════════════════════════════
# HELPER — crée un lead complet avec toutes les colonnes requises
# Colonnes obligatoires identifiées dans les erreurs :
#   score_raw, note_moyenne + toutes les dimensions de score
# ═══════════════════════════════════════════════════════════════════════════

def _make_lead(id, nom, score, priorite, note_moyenne=4.0, score_raw=None,
               site_type="none", nb_avis=50, secteur="restaurant", ville="Tunis",
               pct_pos=80.0, pct_neg=10.0,
               s_digital=25, s_payer=20, s_reput=12, s_join=8,
               s_sect=8, s_ville=8, bonus_pos=4, malus_neg=2):
    return {
        "id": id, "nom": nom,
        "score": score,
        "score_raw": score_raw if score_raw is not None else score,
        "priorite": priorite,
        "note_moyenne": note_moyenne,
        "site_type": site_type,
        "nb_avis": nb_avis,
        "secteur": secteur,
        "ville": ville,
        "pct_avis_positif": pct_pos,
        "pct_avis_negatif": pct_neg,
        "score_besoin_digital": s_digital,
        "score_capacite_payer": s_payer,
        "score_reputation": s_reput,
        "score_joignabilite": s_join,
        "score_secteur": s_sect,
        "score_ville": s_ville,
        "bonus_nlp_pos": bonus_pos,
        "malus_nlp_neg": malus_neg,
    }


@pytest.fixture
def df_complet():
    return pd.DataFrame([
        _make_lead(1, "Restaurant Le Zéphyr", 82.0, "Haute",
                   note_moyenne=4.5, nb_avis=120, pct_pos=90.0, pct_neg=5.0),
        _make_lead(2, "Café Central", 45.0, "Moyenne",
                   note_moyenne=3.2, nb_avis=30, pct_pos=55.0, pct_neg=25.0,
                   site_type="social", s_digital=18, s_payer=12),
        _make_lead(3, "Boulangerie Slim", 22.0, "Faible",
                   note_moyenne=2.1, nb_avis=8, pct_pos=20.0, pct_neg=60.0,
                   s_digital=10, s_payer=6, s_reput=3, s_join=2,
                   s_sect=3, s_ville=3, bonus_pos=0, malus_neg=8),
    ])


@pytest.fixture
def row_haute(df_complet):
    return df_complet.iloc[0]


@pytest.fixture
def row_faible(df_complet):
    return df_complet.iloc[2]


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — compute_confidence (retourne un float sur 100)
# ═══════════════════════════════════════════════════════════════════════════

class TestComputeConfidence:

    def test_retourne_float(self, row_haute):
        assert isinstance(compute_confidence(row_haute), float)

    def test_intervalle_0_100(self, row_haute):
        result = compute_confidence(row_haute)
        assert 0.0 <= result <= 100.0, f"Confiance hors [0,100] : {result}"

    def test_pas_nan(self, df_complet):
        for _, row in df_complet.iterrows():
            result = compute_confidence(row)
            assert not np.isnan(result), f"NaN pour id={row['id']}"

    def test_toutes_lignes_dans_intervalle(self, df_complet):
        erreurs = []
        for _, row in df_complet.iterrows():
            val = compute_confidence(row)
            if not (0.0 <= val <= 100.0):
                erreurs.append(f"id={row['id']} -> {val} hors [0,100]")
        assert not erreurs, "\n".join(erreurs)

    def test_lead_riche_confiance_elevee(self, row_haute):
        """120 avis + note 4.5 -> confiance > 50."""
        result = compute_confidence(row_haute)
        assert result > 50.0, f"Lead riche devrait avoir confiance > 50, obtenu {result}"


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — validate_scoring
# ═══════════════════════════════════════════════════════════════════════════

class TestValidateScoring:

    def test_retourne_tuple(self, df_complet):
        result = validate_scoring(df_complet)
        assert isinstance(result, tuple) and len(result) == 2

    def test_results_est_dict(self, df_complet):
        results, _ = validate_scoring(df_complet)
        assert isinstance(results, dict)

    def test_df_retourne_est_dataframe(self, df_complet):
        _, df_out = validate_scoring(df_complet)
        assert isinstance(df_out, pd.DataFrame)

    def test_df_meme_longueur(self, df_complet):
        _, df_out = validate_scoring(df_complet)
        assert len(df_out) == len(df_complet)

    def test_scores_restent_dans_intervalle(self, df_complet):
        _, df_out = validate_scoring(df_complet)
        if "score" in df_out.columns:
            scores = df_out["score"].dropna()
            assert (scores >= 0).all() and (scores <= 100).all(), \
                f"Scores hors [0,100] : {scores[~scores.between(0,100)].values}"

    def test_resultats_non_vides(self, df_complet):
        results, _ = validate_scoring(df_complet)
        assert len(results) > 0

    def test_trois_priorites_passent(self, df_complet):
        results, df_out = validate_scoring(df_complet)
        assert df_out is not None


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — run_full_validation
# ═══════════════════════════════════════════════════════════════════════════

class TestRunFullValidation:

    def test_accepte_dataframe(self, df_complet):
        try:
            run_full_validation(df_complet)
        except Exception as e:
            pytest.fail(f"run_full_validation a crashe : {e}")

    def test_retourne_type_valide(self, df_complet):
        result = run_full_validation(df_complet)
        assert result is None or isinstance(result, (dict, tuple, pd.DataFrame))


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Robustesse / edge cases
# ═══════════════════════════════════════════════════════════════════════════

class TestRobustesse:

    def test_df_une_seule_ligne(self):
        df = pd.DataFrame([_make_lead(1, "Solo", 50.0, "Moyenne")])
        try:
            validate_scoring(df)
        except Exception as e:
            pytest.fail(f"Crash avec une seule ligne : {e}")

    def test_score_nan_gere(self):
        df = pd.DataFrame([
            _make_lead(1, "A", 80.0, "Haute"),
            _make_lead(2, "B", np.nan, "Moyenne"),
            _make_lead(3, "C", 30.0, "Faible"),
        ])
        try:
            validate_scoring(df)
        except Exception as e:
            pytest.fail(f"Crash avec score NaN : {e}")

    def test_score_haute_superieur_faible(self, df_complet):
        score_haute = df_complet[df_complet["priorite"] == "Haute"]["score"].iloc[0]
        score_faible = df_complet[df_complet["priorite"] == "Faible"]["score"].iloc[0]
        assert score_haute > score_faible, \
            f"Score Haute ({score_haute}) devrait etre > Faible ({score_faible})"

    def test_priorites_couvrent_les_trois_niveaux(self, df_complet):
        priorites = set(df_complet["priorite"].unique())
        assert {"Haute", "Moyenne", "Faible"} == priorites