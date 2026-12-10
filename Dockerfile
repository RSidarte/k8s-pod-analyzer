FROM python:3.12-slim
WORKDIR /app
# 1. copier requirements.txt et installer les dépendances
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# 2. copier les fichiers .py
COPY *.py ./
# 3. créer un utilisateur non root et l'utiliser
RUN useradd --create-home --uid 10001 appuser
USER 10001
# 4. lancer llm.py
ENTRYPOINT ["python", "llm.py"]
