# ♟️ Event-Driven Live Chess Analysis Pipeline

An enterprise-grade, event-driven microservice pipeline for live chess position analysis. This system dynamically extracts board states from browser DOM in real-time and streams them to a local analysis engine for high-depth Stockfish evaluation, Lichess database lookups, and visual feedback via an SSE-powered Web UI.

---

## 🏗️ Architecture & Core Components

This project is built around a webhook-based event-driven architecture, eliminating legacy polling and manual copy-paste workflows to deliver near-instantaneous telemetry.

1. **Browser Telemetry Agent (`chesscom_fen_streamer.user.js`)**
   - A Violentmonkey userscript that injects into the chess platform's React virtual DOM.
   - Efficiently extracts FEN strings and dispatches them via asynchronous HTTP POST webhooks to the local microservice.

2. **Analysis Microservice (`chess_analyzer.py`)**
   - **Webhook Receiver**: A lightweight Flask server listening for incoming FEN events.
   - **Stockfish Engine Controller**: Manages a persistent UCI connection to Stockfish, pre-allocated with custom hardware limits (4 threads, 2GB Hash) for deep analysis.
   - **Database Oracle**: Queries the Lichess Masters Database Explorer API with caching to minimize latency on opening book lookups.
   - **Telemetry Dashboard**: Uses `rich` to render a beautiful CLI dashboard showing Best Lines, Engine Evaluations, and Mate-in-N sequences.

3. **Reactive Web Dashboard (Server-Sent Events)**
   - Features an efficient, zero-latency frontend that dynamically updates position SVGs using **Server-Sent Events (SSE)**.
   - Bypasses traditional REST polling strategies, eliminating browser memory-leaks and reducing unnecessary socket opening/closing overhead.

## 🚀 Quick Start

### 1. Requirements

- **Python 3.10+** (or Docker)
- **Stockfish Binary** (downloadable from [StockfishChess.org](https://stockfishchess.org/download/))
- **Violentmonkey** Browser Extension

### 2. Local Setup
```bash
# Clone the repository
git clone https://github.com/praveen28-dev/chess-live-analyzer.git
cd chess-live-analyzer

# Install Python requirements
pip install -r requirements.txt
```

### 3. Usage

Start the local event receiver and analysis engine:
```bash
python chess_analyzer.py
```

1. Install the `chesscom_fen_streamer.user.js` script into your Violentmonkey extension.
2. Open your browser and navigate to your active chess session.
3. The board state will immediately stream via the webhook to your local microservice.
4. View the interactive tactical board at `http://127.0.0.1:5050` and the in-depth breakdown in your CLI.

## 🐳 Docker Deployment

For sandboxed execution, you can run the event receiver using the provided multi-stage Docker build:

```bash
docker build -t chess-analyzer .
docker run -p 5050:5050 chess-analyzer
```
*(Note: Be sure to configure the `STOCKFISH_PATH` environment variable as needed for your specific host architecture).*

## 🛠️ Enterprise Engineering Practices Showcased

- **Event-Driven Design**: Complete abandonment of polling in favor of a push-based Webhook pipeline.
- **Server-Sent Events (SSE)**: Scalable, persistent connection handling for the web frontend to eliminate memory leaks and request exhaustion.
- **Microservice Segregation**: Clean separation of concerns between extraction (UserScript), reception (Flask), analysis (Python-Chess/Stockfish), and presentation (Rich CLI + Web SVG).
- **Graceful Error Handling**: Resilient engine connections capable of dynamic recovery from process crashes or API rate limits.
- **Local Containerization**: Repeatable execution environment utilizing Docker layer caching and lightweight Python distributions.
