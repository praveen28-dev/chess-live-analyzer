# ============================================================
# Chess.com Live Analyzer — Production Dockerfile
# Stage: Single-stage, lightweight Python + Stockfish on Linux
# Author: Pravz (K.S. Rangasamy College of Technology)
# ============================================================

FROM python:3.10-slim

# --- System dependencies ---
# Install stockfish (Linux ARM/x86 compatible) + build tools
RUN apt-get update && apt-get install -y \
    stockfish \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# --- Working directory ---
WORKDIR /app

# --- Install Python dependencies ---
# Copy requirements first to leverage Docker layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- Copy application source ---
COPY chess_analyzer.py .

# --- Runtime config ---
# Stockfish Linux path (can be overridden via ENV at runtime)
ENV STOCKFISH_PATH=/usr/games/stockfish

# Expose Flask port
EXPOSE 5050

# --- Entrypoint ---
CMD ["python", "chess_analyzer.py"]
