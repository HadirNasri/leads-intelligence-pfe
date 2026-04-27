"""
Crée ou met à jour un utilisateur admin dans la DB.
Usage : python scripts/create_admin.py
"""
import bcrypt
import psycopg2
import os
from dotenv import load_dotenv
from getpass import getpass

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

def create_user(username: str, password: str, role: str = "admin"):
    # Hachage bcrypt (12 rounds = bon équilibre sécurité/vitesse)
    password_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(rounds=12)
    ).decode("utf-8")

    conn = psycopg2.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO utilisateurs (username, password_hash, role)
                VALUES (%s, %s, %s)
                ON CONFLICT (username) DO UPDATE
                    SET password_hash = EXCLUDED.password_hash,
                        role          = EXCLUDED.role,
                        actif         = TRUE;
            """, (username, password_hash, role))
        conn.commit()
        print(f"✅ Utilisateur '{username}' ({role}) créé/mis à jour.")
    finally:
        conn.close()

if __name__ == "__main__":
    print("=== Création d'un utilisateur ===")
    username = input("Username : ").strip()
    password = getpass("Mot de passe : ")
    confirm  = getpass("Confirmer  : ")

    if password != confirm:
        print("❌ Les mots de passe ne correspondent pas.")
        exit(1)
    if len(password) < 8:
        print("❌ Mot de passe trop court (min 8 caractères).")
        exit(1)

    role = input("Rôle (admin/manager/lecteur) [lecteur] : ").strip() or "lecteur"
    create_user(username, password, role)