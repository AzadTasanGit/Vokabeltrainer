#!/usr/bin/env python3
"""
Vokabeltrainer – Mandarin-Chinesisch Vokabeltrainer
Verwendung: python run.py [--port 8000] [--reset]
"""
import sys
import argparse
import pathlib

BASE_DIR = pathlib.Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DB_PATH  = DATA_DIR / "vokabel.db"
DICT_PATH = DATA_DIR / "handedict.u8"


def setup():
    DATA_DIR.mkdir(exist_ok=True)

    if not DICT_PATH.exists():
        print("Wörterbuch (HanDeDict) wird heruntergeladen (~58 MB)...")
        from backend.importer import download_handedict
        try:
            download_handedict(DICT_PATH)
        except Exception as e:
            print(f"\nFehler beim Herunterladen: {e}")
            print(f"Bitte manuell herunterladen von:")
            print(f"  https://raw.githubusercontent.com/gugray/HanDeDict/master/handedict.u8")
            print(f"und als '{DICT_PATH}' speichern.")
            sys.exit(1)
    else:
        print(f"Wörterbuchdatei gefunden: {DICT_PATH.name}")

    print("Datenbankschema wird erstellt...")
    from backend.database import create_schema
    create_schema(DB_PATH)

    print("Wörterbuch wird importiert (dauert ca. 30 Sekunden)...")
    from backend.importer import import_handedict, import_hsk, import_radicals
    import_handedict(DB_PATH, DICT_PATH)

    print("HSK-Vokabeln werden importiert...")
    import_hsk(DB_PATH)

    print("Radikale werden importiert...")
    import_radicals(DB_PATH)

    print("\nEinrichtung abgeschlossen!")


def main():
    parser = argparse.ArgumentParser(description="Vokabeltrainer für Mandarin-Chinesisch")
    parser.add_argument("--port", type=int, default=8000, help="Server-Port (Standard: 8000)")
    parser.add_argument("--reset", action="store_true", help="Datenbank zurücksetzen und neu importieren")
    args = parser.parse_args()

    if args.reset and DB_PATH.exists():
        print("Datenbank wird zurückgesetzt...")
        DB_PATH.unlink()

    if not DB_PATH.exists():
        print("=== Ersteinrichtung ===")
        setup()
    else:
        print(f"Datenbank gefunden: {DB_PATH.name}")

    # Set the DB path in database module
    import backend.database as db_module
    db_module.DB_PATH = DB_PATH

    import uvicorn
    from backend.app import create_app
    app = create_app(DB_PATH)

    print(f"\nVokabeltrainer läuft auf http://localhost:{args.port}")
    print("Drücke Strg+C zum Beenden.\n")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
