FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 HF_HOME=/models/hf

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 1000 tha && mkdir /models && chown tha:tha /models

COPY app app
COPY client client
COPY tests tests
COPY web web
COPY pytest.ini .

USER tha

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--ws", "websockets"]
