FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir ".[treesitter,mcp]"

EXPOSE 8000

CMD ["contextforge", "serve", "--host", "0.0.0.0", "--port", "8000", "--path", "/repo"]
