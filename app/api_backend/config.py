"""Configuration; secrets stay outside version control."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')
DATABASE_URL = os.getenv('FIREBASE_DATABASE_URL', '').rstrip('/')
DEVICE_ID = os.getenv('AQUAFLOW_DEVICE_ID', 'saluran-01')
OPERATOR_UID = os.getenv('OPERATOR_UID', '')
FIREBASE_API_KEY = os.getenv('FIREBASE_API_KEY', '')
HARDWARE_EMAIL = os.getenv('HARDWARE_EMAIL', '')
HARDWARE_PASSWORD = os.getenv('HARDWARE_PASSWORD', '')
ESP32_URL = os.getenv('ESP32_URL', '').rstrip('/')
SESSION_ID = os.getenv('SESSION_ID', 'uji-awal')
POLL_SECONDS = float(os.getenv('POLL_SECONDS', '5'))
STALE_MS = int(os.getenv('STALE_MS', '30000'))
MODEL_PATH = ROOT / 'artifacts/model.joblib'
METADATA_PATH = ROOT / 'artifacts/metadata.json'
FRONTEND_ORIGIN = os.getenv('FRONTEND_ORIGIN', '')
