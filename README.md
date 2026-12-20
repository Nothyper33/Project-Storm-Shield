# Project Storm Shield

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Status](https://img.shields.io/badge/status-heavy%20WIP-orange.svg)]()

Early work-in-progress Fortnite: Save the World (STW) progress tracker in Python. Currently focused on `screen_tracker.py` (1920×1080 screen capture + OCR) posting live dashboard and event embeds to Discord[cite: 2, 4, 5].

## Current Status
- Active: `screen_tracker.py` (menu/HUD/results OCR, weapon learning, Discord webhook updates)
- Shelved / Not included yet: `stw_tracker.py` API notes (kept out of the main flow for now)[cite: 4]

## Quick Start
```bash
git clone [https://github.com/Nothyper33/Project-Storm-Shield.git](https://github.com/Nothyper33/Project-Storm-Shield.git)
cd Project-Storm-Shield
pip install -r requirements.txt
copy .env.example .env
python screen_tracker.py --test
python screen_tracker.py
