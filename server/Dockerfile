FROM node:24-alpine AS web

WORKDIR /web

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web .
RUN npm run build && cp index.html style.css logo.svg dist/

FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 HF_HOME=/models/hf

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 1000 tha && mkdir /models && chown tha:tha /models

COPY app app
COPY client client
COPY tests tests
COPY --from=web /web/dist web
COPY pytest.ini .

USER tha

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--ws", "websockets"]
