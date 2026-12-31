FROM python:3.11-slim

# Dépendances système :
#  - libfreetype6/libjpeg/libpng : rendu PDF (reportlab / PyMuPDF)
#  - tesseract-ocr + packs fra/eng : OCR des CV scannés (extract_text_pdf -> _ocr_pdf)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libfreetype6-dev \
        libjpeg-dev \
        libpng-dev \
        tesseract-ocr \
        tesseract-ocr-fra \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Tous les modules Python de l'app. Le glob copie aussi tout NOUVEAU module (orientation.py…)
# sans avoir à modifier ce fichier : un oubli ici = ModuleNotFoundError au démarrage.
COPY *.py .
COPY polices ./polices
# Le répertoire officiel des métiers français (france.py).
COPY rome.txt .
# Le compte sans droits qui fait tourner l'API (demarrer.py). Il ne peut pas écrire ici : le code se compile maintenant.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin nexmove && python -m compileall -q .

# .env est fourni via env_file dans docker-compose ; le volume ./data:/app/data conserve sessions.db
CMD ["python", "demarrer.py"]
