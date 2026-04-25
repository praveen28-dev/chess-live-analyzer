#!/usr/bin/env python3
"""
Chess.com Live Position Analyzer
----------------------------------
Event-driven microservice that receives live FENs from a
Violentmonkey browser script via HTTP webhook, analyzes
positions with Stockfish, and streams an SVG board overlay
with best-move arrows through a local Flask UI.

Requirements:
    pip install requests python-chess flask rich

Stockfish Binary:
    Linux:   sudo apt install stockfish
    Windows: Download from https://stockfishchess.org/download/
    macOS:   brew install stockfish
"""

import time
import sys
import threading
import webbrowser
import logging

import requests
import chess
import chess.engine
import chess.svg
from flask import Flask, Response, request, jsonify
import base64
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.layout import Layout
from rich import box

console = Console()

# ─────────────────────────────────────────────
# CONFIG — Edit these if needed
# ─────────────────────────────────────────────

STOCKFISH_PATH = "C:/Users/Praveen/Downloads/stockfish-windows-x86-64-avx2/stockfish/stockfish-windows-x86-64-avx2.exe"

ANALYSIS_DEPTH = 15          # Blitz mode — sub-second, ~2800 Elo
POLL_INTERVAL  = 3           # Seconds between auto-refresh
TOP_MOVES      = 3           # How many best moves to show
LICHESS_API    = "https://explorer.lichess.ovh/masters"



# ─────────────────────────────────────────────
# LOCAL WEB UI (FLASK MICROSERVICE)
# ─────────────────────────────────────────────
_flask_app = Flask(__name__)

# Shown before any FEN is copied
CURRENT_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 80">'
    '<rect width="480" height="80" fill="#1e1e1e"/>'
    '<text x="240" y="48" fill="#aaa" font-family="Arial" font-size="18"'
    ' text-anchor="middle">👻 Waiting for FEN webhook data...</text>'
    '</svg>'
)

@_flask_app.route('/')
def _index():
    return """
    <!doctype html>
    <html>
    <head>
        <title>Live Chess Assistant</title>
        <meta charset="utf-8">
        <style>
            body {
                margin: 0;
                background: #1a1a2e;
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                height: 100vh;
                font-family: Arial, sans-serif;
            }
            #board {
                max-width: 95vmin;
                max-height: 95vmin;
                border-radius: 10px;
                box-shadow: 0 8px 32px rgba(0,0,0,0.6);
            }
            #status {
                color: #00ff88;
                margin-top: 10px;
                font-size: 13px;
                opacity: 0.7;
            }
        </style>
        <script>
            const evtSource = new EventSource("/stream");
            evtSource.onmessage = function(event) {
                document.getElementById('board').src = "data:image/svg+xml;base64," + event.data;
            };
        </script>
    </head>
    <body>
        <img id="board" src="/board.svg" alt="Chess board">
        <div id="status">&#x1F47B; Ghost Mode — updates every 200ms</div>
    </body>
    </html>
    """

@_flask_app.route('/board.svg')
def _board_svg():
    return Response(CURRENT_SVG, mimetype='image/svg+xml')

@_flask_app.route('/stream')
def _stream():
    def event_stream():
        last_svg = ""
        while True:
            if CURRENT_SVG != last_svg:
                last_svg = CURRENT_SVG
                encoded_svg = base64.b64encode(last_svg.encode('utf-8')).decode('utf-8')
                yield f"data: {encoded_svg}\n\n"
            time.sleep(0.1)
    return Response(event_stream(), mimetype="text/event-stream")

# ── Webhook: receives FEN pushed by the Violentmonkey browser script ──
INCOMING_FEN = ""
IS_FLIPPED = False  # Tells Flask if you are playing Black

@_flask_app.after_request
def _add_cors(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
    return response

@_flask_app.route('/webhook', methods=['POST', 'OPTIONS'])
def _webhook():
    global INCOMING_FEN, IS_FLIPPED
    if request.method == 'OPTIONS':
        return Response(status=200)  # Pre-flight CORS handshake
    data = request.get_json(silent=True)
    if data and 'fen' in data:
        INCOMING_FEN = data['fen']
        IS_FLIPPED = data.get('flipped', False)  # Grab orientation from browser
        return jsonify({"status": "ok"})
    return jsonify({"status": "ignored"}), 400

def _start_ui_server():
    """Run Flask in a daemon thread — suppresses werkzeug access logs."""
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)
    _flask_app.run(port=5050, debug=False, use_reloader=False)


# ─────────────────────────────────────────────
# FEN VALIDATION
# ─────────────────────────────────────────────
def _is_valid_fen(fen: str) -> bool:
    """Returns True if python-chess can parse the FEN without error."""
    try:
        chess.Board(fen)
        return True
    except Exception:
        return False


# ─────────────────────────────────────────────
# STOCKFISH ANALYZER
# ─────────────────────────────────────────────
class StockfishAnalyzer:
    def __init__(self):
        self.engine = None
        self._connect()

    def _connect(self):
        try:
            self.engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)

            # ── Hardware allocation ──────────────────────────────────────────
            # Threads: parallel search across 4 CPU cores
            # Hash: 2 GB transposition table — avoids recalculating seen positions
            self.engine.configure({"Threads": 4, "Hash": 2048})

            console.print(f"[bold green]✓ Stockfish connected — depth {ANALYSIS_DEPTH} | 4 threads | 2 GB hash[/bold green]")
        except FileNotFoundError:
            console.print(f"[red]✗ Stockfish not found at: {STOCKFISH_PATH}[/red]")
            console.print("[yellow]Ensure path is correct or install engine.[/yellow]")
            self.engine = None

    def analyze(self, fen: str, depth: int = ANALYSIS_DEPTH) -> list[dict]:
        if not self.engine:
            self._connect()  # Attempt recovery if engine dropped
            if not self.engine:
                return []

        try:
            board = chess.Board(fen)
            info = self.engine.analyse(
                board,
                chess.engine.Limit(depth=depth),
                multipv=TOP_MOVES
            )
            results = []
            for pv in info:
                move = pv["pv"][0] if pv.get("pv") else None
                score = pv.get("score")
                if not move:
                    continue

                if score:
                    if score.is_mate():
                        cp = None
                        mate_in = score.white().mate()
                    else:
                        cp = score.white().score()
                        mate_in = None
                else:
                    cp = None
                    mate_in = None

                san = board.san(move)
                uci = move.uci()

                continuation = []
                temp_board = board.copy()
                for m in pv.get("pv", [])[:5]:
                    try:
                        continuation.append(temp_board.san(m))
                        temp_board.push(m)
                    except Exception:
                        break

                results.append({
                    "san": san,
                    "uci": uci,
                    "cp": cp,
                    "mate_in": mate_in,
                    "depth": pv.get("depth", depth),
                    "line": " ".join(continuation)
                })
            return results

        except chess.engine.EngineTerminatedError:
            console.print("[red]Engine process crashed. Reconnecting next cycle...[/red]")
            self.engine = None
            return []
        except Exception as e:
            console.print(f"[red]Analysis error: {e}[/red]")
            return []

    def close(self):
        if self.engine:
            try:
                self.engine.quit()
            except chess.engine.EngineTerminatedError:
                pass # Engine was already killed by Ctrl+C, just ignore
            except Exception:
                pass


# ─────────────────────────────────────────────
# LICHESS OPENING DATABASE
# ─────────────────────────────────────────────
class OpeningDB:
    def __init__(self):
        self.cache = {}

    def lookup(self, fen: str) -> dict | None:
        if fen in self.cache:
            return self.cache[fen]
        try:
            resp = requests.get(
                LICHESS_API,
                params={"fen": fen, "moves": 5, "topGames": 0},
                headers={"User-Agent": "praveen28-dev-Chess-Analyzer"},
                timeout=5
            )
            resp.raise_for_status()  # Catch 404s, 429s, 500s explicitly
            data = resp.json()
            self.cache[fen] = data
            return data
        except Exception as e:
            console.print(f"[dim]Lichess API Error (Falling back): {e}[/dim]")
        return None

    def get_opening_name(self, fen: str) -> str:
        data = self.lookup(fen)
        if data and data.get("opening"):
            return data["opening"].get("name", "Unknown Opening")
        return "Custom Position"

    def get_move_stats(self, fen: str) -> list[dict]:
        data = self.lookup(fen)
        if not data:
            return []
        moves = []
        total_games = sum(
            m.get("white", 0) + m.get("draws", 0) + m.get("black", 0)
            for m in data.get("moves", [])
        )
        for m in data.get("moves", []):
            w = m.get("white", 0)
            d = m.get("draws", 0)
            b = m.get("black", 0)
            total = w + d + b
            if total == 0:
                continue
            moves.append({
                "san": m.get("san", "?"),
                "total": total,
                "white_pct": round(w / total * 100),
                "draw_pct": round(d / total * 100),
                "black_pct": round(b / total * 100),
                "popularity": round(total / total_games * 100) if total_games else 0
            })
        return moves[:5]


# ─────────────────────────────────────────────
# DISPLAY ENGINE
# ─────────────────────────────────────────────
class Display:
    def render(self, fen: str, analysis: list[dict], opening: str,
               db_moves: list[dict], board: chess.Board):

        console.clear()

        turn = "⬜ WHITE" if board.turn == chess.WHITE else "⬛ BLACK"
        move_num = board.fullmove_number
        console.print(Panel(
            f"[bold cyan]♟  Chess.com Live Analyzer[/bold cyan]  |  "
            f"Move [yellow]{move_num}[/yellow]  |  "
            f"Turn: [bold]{turn}[/bold]  |  "
            f"Opening: [green]{opening}[/green]",
            border_style="cyan"
        ))

        if analysis:
            sf_table = Table(
                title="🤖 Stockfish Analysis",
                box=box.ROUNDED,
                border_style="bright_blue",
                show_header=True,
                header_style="bold bright_blue"
            )
            sf_table.add_column("Rank", style="dim", width=5)
            sf_table.add_column("Move", style="bold white", width=8)
            sf_table.add_column("Eval", width=28)
            sf_table.add_column("Depth", width=7)
            sf_table.add_column("Best Line", style="dim cyan")

            medals = ["🥇", "🥈", "🥉"]
            for i, move in enumerate(analysis[:3]):
                medal = medals[i] if i < 3 else f"  {i+1}."

                if move["mate_in"] is not None:
                    mate_n = move["mate_in"]
                    if mate_n > 0:
                        eval_str = f"[bold green]MATE IN {mate_n}[/bold green]"
                    else:
                        eval_str = f"[bold red]MATED IN {abs(mate_n)}[/bold red]"
                else:
                    # FIX: use 'is not None' check — 'or 0' was masking cp=0 (equal position)
                    cp = move["cp"] if move["cp"] is not None else 0
                    bar = self._mini_bar(cp)
                    sign = "+" if cp >= 0 else ""
                    color = "green" if cp > 30 else ("red" if cp < -30 else "yellow")
                    eval_str = f"[{color}]{sign}{cp/100:.2f}[/{color}]  {bar}"

                sf_table.add_row(
                    medal,
                    f"[bold white]{move['san']}[/bold white]",
                    eval_str,
                    f"d{move['depth']}",
                    move["line"]
                )
            console.print(sf_table)

        if db_moves:
            db_table = Table(
                title="📚 Master Database — Top Responses",
                box=box.SIMPLE_HEAVY,
                border_style="yellow",
                header_style="bold yellow"
            )
            db_table.add_column("Move", style="bold", width=8)
            db_table.add_column("Popularity", width=12)
            db_table.add_column("White %", style="white", width=10)
            db_table.add_column("Draw %", style="yellow", width=10)
            db_table.add_column("Black %", style="bright_black", width=10)
            db_table.add_column("Games", width=10)

            for m in db_moves:
                pop_bar = "█" * int(m["popularity"] / 5) + "░" * (20 - int(m["popularity"] / 5))
                db_table.add_row(
                    m["san"],
                    f"[cyan]{pop_bar[:10]}[/cyan] {m['popularity']}%",
                    f"{m['white_pct']}%",
                    f"{m['draw_pct']}%",
                    f"{m['black_pct']}%",
                    f"{m['total']:,}"
                )
            console.print(db_table)
        else:
            console.print("[dim]📚 No master game data for this position (out of opening book)[/dim]")

        info_parts = []
        if board.is_check():
            info_parts.append("[bold red]⚠  CHECK![/bold red]")
        if board.is_checkmate():
            info_parts.append("[bold red]♚  CHECKMATE[/bold red]")
        if board.is_stalemate():
            info_parts.append("[yellow]🤝 STALEMATE[/yellow]")
        if board.can_claim_draw():
            info_parts.append("[yellow]🤝 Draw claimable[/yellow]")

        legal_moves = board.legal_moves.count()
        info_parts.append(f"[dim]Legal moves: {legal_moves}[/dim]")
        console.print("  " + "  |  ".join(info_parts))

        console.print(f"\n[dim]FEN: {fen}[/dim]")
        console.print("[dim]Press Ctrl+C to stop  |  Webhook: http://127.0.0.1:5050/webhook[/dim]")

    def _mini_bar(self, cp: int) -> str:
        clamped = max(-500, min(500, cp))
        pos = int((clamped + 500) / 1000 * 12)
        white = "█" * pos
        black = "░" * (12 - pos)
        return f"[white]{white}[/white][bright_black]{black}[/bright_black]"


# ─────────────────────────────────────────────
# MAIN LOOP
# ─────────────────────────────────────────────
def main():
    global CURRENT_SVG

    console.print(Panel.fit(
        "[bold cyan]♟  Chess.com Live Position Analyzer[/bold cyan]\n"
        "[dim]Ghost Mode + Local Web UI on http://127.0.0.1:5050[/dim]",
        border_style="cyan"
    ))

    # ── Launch Flask in a background daemon thread ──
    threading.Thread(target=_start_ui_server, daemon=True).start()
    time.sleep(1)  # Give the server a moment to bind the port
    webbrowser.open('http://127.0.0.1:5050')
    console.print("[dim]  → Web UI opened at [link=http://127.0.0.1:5050]http://127.0.0.1:5050[/link][/dim]")


    analyzer   = StockfishAnalyzer()
    opening_db = OpeningDB()
    display    = Display()

    console.print("\n[bold green]👻 GHOST MODE ACTIVE[/bold green] — Zero-Click Webhook Mode.")
    console.print("[dim]Violentmonkey script streams every move automatically from Zen Browser.[/dim]")
    console.print("[dim]  → No clicking. No clipboard. No mouse hijacking.[/dim]")
    console.print("[dim]Listening on http://127.0.0.1:5050/webhook  |  Ctrl+C to stop.\n[/dim]")

    last_analyzed_fen = ""

    try:
        while True:
            global INCOMING_FEN
            current_fen = INCOMING_FEN  # Set by /webhook whenever browser fires a move

            if current_fen and current_fen != last_analyzed_fen and _is_valid_fen(current_fen):
                last_analyzed_fen = current_fen
                board = chess.Board(current_fen)

                console.print(f"\n[cyan]⚡ Move received via webhook! Analyzing depth {ANALYSIS_DEPTH}...[/cyan]")

                analysis = analyzer.analyze(current_fen)
                opening  = opening_db.get_opening_name(current_fen)
                db_moves = opening_db.get_move_stats(current_fen)

                # ── Update terminal ──
                display.render(current_fen, analysis, opening, db_moves, board)

                # ── Update Web UI: draw board + best-move arrows ──
                arrows = []
                if analysis and analysis[0].get("uci"):
                    best = chess.Move.from_uci(analysis[0]["uci"])
                    arrows.append(chess.svg.Arrow(
                        best.from_square, best.to_square, color="#00ff88"
                    ))
                    if len(analysis) > 1 and analysis[1].get("uci"):
                        second = chess.Move.from_uci(analysis[1]["uci"])
                        arrows.append(chess.svg.Arrow(
                            second.from_square, second.to_square, color="#4488ff"
                        ))

                # ── Update Web UI: draw board + best-move arrows ──
                global IS_FLIPPED
                CURRENT_SVG = chess.svg.board(
                    board=board,
                    arrows=arrows,
                    size=600,
                    flipped=IS_FLIPPED  # Camera is now permanently locked to your POV
                )

            time.sleep(0.1)  # 100ms — snappy without burning CPU

    except KeyboardInterrupt:
        console.print("\n[yellow]Ghost Mode stopped. Goodbye.[/yellow]")
    finally:
        analyzer.close()


if __name__ == "__main__":
    main()
