FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=10000

# System libraries for FFmpeg, Node.js (Three.js), and headless Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    nodejs \
    npm \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Three.js frontend dependency for Mode B Cinematic 3D
COPY web_cinematic/package.json web_cinematic/package-lock.json* ./web_cinematic/
RUN cd web_cinematic && npm install --no-audit --no-fund

# Copy project source and install Python package + Playwright Chromium
COPY pyproject.toml README.md ./
COPY src ./src
COPY web_dashboard ./web_dashboard
COPY web_scenes ./web_scenes
COPY web_cinematic ./web_cinematic
COPY reference_analysis ./reference_analysis
COPY docs ./docs

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e . \
    && playwright install chromium --with-deps

EXPOSE 10000

CMD ["sh", "-c", "python -m studio.cli dashboard --host 0.0.0.0 --port ${PORT:-10000}"]
