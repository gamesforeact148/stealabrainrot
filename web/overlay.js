const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${token}`);

const timerEl = document.getElementById('timer');
const delayPill = document.getElementById('delay-pill');
const testBanner = document.getElementById('test-banner');
const leaderNames = [
    document.getElementById('name-1'),
    document.getElementById('name-2'),
    document.getElementById('name-3'),
];
const leaderCoins = [
    document.getElementById('coins-1'),
    document.getElementById('coins-2'),
    document.getElementById('coins-3'),
];
const winnerCard = document.getElementById('winner-card');
const winnerName = document.getElementById('winner-name');
const winnerCoins = document.getElementById('winner-coins');
const leaderboardEl = document.getElementById('leaderboard');

let lastTimer = 120;
let lastDelay = 0;
let timerInterval = null;
let delayInterval = null;

function formatSeconds(sec) {
    const m = Math.floor(sec / 60).toString().padStart(2, '0');
    const s = Math.floor(sec % 60).toString().padStart(2, '0');
    return `${m}:${s}`;
}

function setTimer(sec) {
    lastTimer = sec;
    timerEl.textContent = formatSeconds(Math.max(sec, 0));
}

function setDelay(sec, running, roundRunning) {
    lastDelay = sec;
    if (roundRunning) {
        delayPill.textContent = '30 SECOND LIVE DELAY';
    } else if (running) {
        delayPill.textContent = `Time for live delay ${Math.max(sec, 0)}s`;
    } else {
        delayPill.textContent = '30 SECOND LIVE DELAY';
    }
}

function updateLeaderboard(entries) {
    for (let i = 0; i < 3; i++) {
        const entry = entries[i];
        if (entry) {
            leaderNames[i].textContent = entry.name;
            leaderCoins[i].textContent = `${entry.coins} 💎`;
        } else {
            leaderNames[i].textContent = i === 0 ? 'Waiting...' : '--';
            leaderCoins[i].textContent = '0';
        }
    }
}

function startLocalTimer(sec) {
    if (timerInterval) clearInterval(timerInterval);
    setTimer(sec);
    timerInterval = setInterval(() => {
        if (lastTimer <= 0) return clearInterval(timerInterval);
        lastTimer -= 1;
        setTimer(lastTimer);
    }, 1000);
}

function startLocalDelay(sec, roundRunning) {
    if (delayInterval) clearInterval(delayInterval);
    setDelay(sec, true, roundRunning);
    delayInterval = setInterval(() => {
        if (lastDelay <= 0) return clearInterval(delayInterval);
        lastDelay -= 1;
        setDelay(lastDelay, true, roundRunning);
    }, 1000);
}

ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'state') {
        const { roundRunning, delayRunning, timerRemaining, delayRemaining, leaderboard, testMode, winner } = data;
        testBanner.classList.toggle('hidden', !testMode);
        if (roundRunning) {
            startLocalTimer(timerRemaining || 0);
        } else {
            setTimer(timerRemaining || 0);
            if (timerInterval) clearInterval(timerInterval);
        }
        if (delayRunning) {
            startLocalDelay(delayRemaining || 0, roundRunning);
        } else {
            setDelay(delayRemaining || 0, false, roundRunning);
            if (delayInterval) clearInterval(delayInterval);
        }
        updateLeaderboard(leaderboard || []);
        const showWinner = !roundRunning && !delayRunning && winner && winner.name;
        leaderboardEl.classList.toggle('winner-card-dim', !!showWinner);
        winnerCard.classList.toggle('hidden', !showWinner);
        if (showWinner) {
            winnerName.textContent = winner.name;
            winnerCoins.textContent = `${winner.coins} 💎`;
        }
    }
    if (data.type === 'winner') {
        winnerName.textContent = data.winner;
        winnerCoins.textContent = `${data.coins} 💎`;
        leaderboardEl.classList.add('winner-card-dim');
        winnerCard.classList.remove('hidden');
    }
};

ws.onclose = () => {
    delayPill.textContent = 'Connection lost. Reconnecting...';
    setTimeout(() => location.reload(), 3000);
};
