// ==UserScript==
// @name         Chess.com FEN Streamer (Pravz)
// @namespace    http://tampermonkey.net/
// @version      1.0
// @description  Silently streams live game FENs to local Python backend
// @match        *://*.chess.com/*
// @grant        none
// ==/UserScript==

(function() {
    'use strict';
    let lastFen = "";

    function extractFEN() {
        try {
            let el = document.querySelector('chess-board');
            if (!el) return null;
            // Hack into React's internal fiber nodes to steal the FEN
            let keys = Object.keys(el).filter(k => k.startsWith('__react'));
            for (let k of keys) {
                let fiber = el[k];
                if (fiber && fiber.memoizedProps && fiber.memoizedProps.fen) {
                    return fiber.memoizedProps.fen;
                }
            }
            return null;
        } catch(e) { return null; }
    }

    // Check the board every 200ms
    setInterval(() => {
        let currentFen = extractFEN();
        if (currentFen && currentFen !== lastFen) {
            lastFen = currentFen;
            console.log("Move detected! Streaming to Python:", currentFen);
            
            // Send the data to your Flask webhook
            fetch("http://127.0.0.1:5050/webhook", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ fen: currentFen })
            }).catch(e => console.error("Flask server is offline"));
        }
    }, 200);
})();
