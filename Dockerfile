FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && python -m playwright install --with-deps chromium
COPY tests ./tests
CMD ["python", "-m", "asset_harvester", "demo"]
