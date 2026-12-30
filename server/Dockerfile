FROM node:24-alpine AS web

WORKDIR /web

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web .
RUN npm test && npm run build

FROM python:3.13-slim AS firmware

WORKDIR /firmware

COPY firmware .
RUN python fetch.py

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
COPY --from=firmware /firmware firmware
COPY pytest.ini .

USER tha

CMD ["python", "-m", "app.serve"]
