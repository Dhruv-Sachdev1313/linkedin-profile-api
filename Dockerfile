FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app

COPY pyproject.toml ./
RUN python -m pip install \
    "brotli>=1.1,<2" \
    "fastapi>=0.115,<1" \
    "httpx>=0.27,<1" \
    "pydantic-settings>=2.7,<3" \
    "python-dotenv>=1.0,<2" \
    "uvicorn[standard]>=0.34,<1"

COPY app ./app
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
