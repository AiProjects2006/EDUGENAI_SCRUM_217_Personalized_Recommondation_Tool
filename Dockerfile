FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py models.py student_data_collection.py student_learning_profile.py learning_profile_analysis.py recommendation_generation.py recommendation_ranking.py pipeline.py recommendation_db.py redis_cache.py notification_client.py recommendation_processing.py main.py README.md ./

RUN mkdir -p /app/data

EXPOSE 8089

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8089"]
