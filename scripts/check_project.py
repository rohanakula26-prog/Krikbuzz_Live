from pathlib import Path
required=["frontend/src/App.tsx","backend/app/main.py","docker-compose.yml","README.md"]
root=Path(__file__).resolve().parents[1]
missing=[p for p in required if not (root/p).exists()]
print("Project structure OK" if not missing else f"Missing: {missing}")
raise SystemExit(bool(missing))
