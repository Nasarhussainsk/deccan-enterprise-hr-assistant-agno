FROM ghcr.io/astral-sh/uv:0.13.9 AS uv-bin

FROM python:3.12-slim
WORKDIR /app
COPY --from=uv-bin /uv /uvx /bin/
COPY pyproject.toml uv.lock README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
COPY scripts ./scripts
RUN uv sync --frozen --no-dev --no-cache
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src
EXPOSE 8000
CMD ["uvicorn","hr_assistant.api:app","--host","0.0.0.0","--port","8000"]
