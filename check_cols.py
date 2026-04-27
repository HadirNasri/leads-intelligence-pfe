import psycopg2, os
from dotenv import load_dotenv
load_dotenv()

conn = psycopg2.connect(
    host=os.getenv('DB_HOST', 'localhost'),
    dbname=os.getenv('DB_NAME', 'leads_db'),
    user=os.getenv('DB_USER', 'postgres'),
    password=os.getenv('DB_PASSWORD', '')
)
cur = conn.cursor()
cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='leads' ORDER BY ordinal_position")
cols = [r[0] for r in cur.fetchall()]
print('Toutes les colonnes :', cols)
print()

# Vérifier spécifiquement latitude/longitude
has_lat = 'latitude' in cols
has_lng = 'longitude' in cols
print(f"latitude  : {'✅ présente' if has_lat else '❌ absente'}")
print(f"longitude : {'✅ présente' if has_lng else '❌ absente'}")

# Voir un exemple de valeurs si présentes
if has_lat and has_lng:
    cur.execute("SELECT nom, latitude, longitude FROM leads WHERE latitude IS NOT NULL LIMIT 3")
    rows = cur.fetchall()
    print()
    print("Exemples de coordonnées :")
    for row in rows:
        print(f"  {row[0]} → lat={row[1]}, lng={row[2]}")