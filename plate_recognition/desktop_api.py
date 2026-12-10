"""Serve the exported Expo web app and its scanner API from the same origin."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles
from mobile_api import app

web = Path(__file__).resolve().parents[1] / "frontend" / "mobile" / "dist" / "web-pc"
app.mount("/", StaticFiles(directory=web, html=True), name="scanner-ui")
