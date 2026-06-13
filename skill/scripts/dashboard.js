// ===== Quotex M1 Predictor Dashboard JavaScript =====

let predictionData = null;
let historyData = [];
let countdownInterval = null;

// DOM Elements
const elements = {
    connectionStatus: document.getElementById('connection-status'),
    lastUpdate: document.getElementById('last-update'),
    nextCandleCountdown: document.getElementById('next-candle-countdown'),
    assetSymbol: document.getElementById('asset-symbol'),
    assetPrice: document.getElementById('asset-price'),
    directionBadge: document.getElementById('direction-badge'),
    dirValue: document.getElementById('dir-value'),
    confidenceScore: document.getElementById('confidence-score'),
    confidenceLabel: document.getElementById('confidence-label'),
    mtfScore: document.getElementById('mtf-score'),
    mtfAlignment: document.getElementById('mtf-alignment'),
    htfBias: document.getElementById('htf-bias'),
    ltfAligned: document.getElementById('ltf-aligned'),
    dynamicExpiry: document.getElementById('dynamic-expiry'),
    noTradeZone: document.getElementById('no-trade-zone'),
    adxValue: document.getElementById('adx-value'),
    momentumValue: document.getElementById('momentum-value'),
    volatilityValue: document.getElementById('volatility-value'),
    sessionMult: document.getElementById('session-mult'),
    supportLevel: document.getElementById('support-level'),
    resistanceLevel: document.getElementById('resistance-level'),
    nearLevelBadge: document.getElementById('near-level-badge'),
    candleOpenTime: document.getElementById('candle-open-time'),
    analysisTime: document.getElementById('analysis-time'),
    secInto: document.getElementById('sec-into'),
    secRemain: document.getElementById('sec-remain'),
    historyBody: document.getElementById('history-body'),
    historyCount: document.getElementById('history-count')
};

// Initialize dashboard
function initDashboard() {
    console.log('[Dashboard] Initializing...');
    updateConnectionStatus('connected');
    startCountdownTimer();
    loadPrediction();
    loadHistory();
    setInterval(() => {
        loadPrediction();
        loadHistory();
    }, 2000); // Poll every 2 seconds
}

// Connection status
function updateConnectionStatus(status) {
    elements.connectionStatus.textContent = status === 'connected' ? '● Conectado' : '● Desconectado';
    elements.connectionStatus.className = `status ${status === 'connected' ? 'connected' : 'disconnected'}`;
}

// Countdown to next M1 candle (second 00)
function startCountdownTimer() {
    function updateCountdown() {
        const now = new Date();
        const seconds = now.getSeconds();
        const milliseconds = now.getMilliseconds();
        const secondsToNextMinute = 60 - seconds - (milliseconds / 1000);
        const displaySeconds = Math.max(0, Math.floor(secondsToNextMinute));
        
        elements.nextCandleCountdown.textContent = `Próxima vela: ${displaySeconds}s`;
        
        // Change color when approaching new candle
        if (displaySeconds <= 5) {
            elements.nextCandleCountdown.style.color = '#ffcc00';
        } else {
            elements.nextCandleCountdown.style.color = '';
        }
    }
    
    updateCountdown();
    countdownInterval = setInterval(updateCountdown, 100);
}

// Load current prediction from JSON file
async function loadPrediction() {
    try {
        const response = await fetch('prediction.json?timestamp=' + Date.now());
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        
        if (data && data.asset !== 'UNKNOWN') {
            predictionData = data;
            updatePredictionUI(data);
            updateConnectionStatus('connected');
        }
    } catch (error) {
        console.warn('[Dashboard] Could not load prediction:', error);
        updateConnectionStatus('disconnected');
    }
}

// Update UI with prediction data
function updatePredictionUI(data) {
    // Basic info
    elements.assetSymbol.textContent = data.asset;
    elements.assetPrice.textContent = data.current_price ? data.current_price.toFixed(5) : '--';
    
    // Direction badge
    const direction = data.direction;
    elements.directionBadge.className = `direction-badge ${direction.toLowerCase() === 'call' ? 'call' : direction.toLowerCase() === 'put' ? 'put' : 'unknown'}`;
    elements.dirValue.textContent = direction;
    
    // Confidence
    const confidence = data.confidence_score;
    elements.confidenceScore.textContent = confidence.toFixed(2);
    elements.confidenceLabel.textContent = data.confidence_label;
    
    // Confidence color
    if (confidence >= 7) {
        elements.confidenceScore.className = 'confidence-high';
        elements.confidenceLabel.className = 'confidence-high';
    } else if (confidence >= 5) {
        elements.confidenceScore.className = 'confidence-mid';
        elements.confidenceLabel.className = 'confidence-mid';
    } else {
        elements.confidenceScore.className = 'confidence-low';
        elements.confidenceLabel.className = 'confidence-low';
    }
    
    // MTF
    elements.mtfScore.textContent = data.mtf_score !== undefined ? data.mtf_score.toFixed(2) : '0.00';
    elements.mtfAlignment.textContent = data.mtf_alignment;
    
    // HTF Bias & LTF Aligned
    elements.htfBias.textContent = data.htf_bias;
    elements.ltfAligned.textContent = data.ltf_aligned ? 'Sim' : 'Não';
    elements.ltfAligned.style.color = data.ltf_aligned ? '#3fb950' : '#f85149';
    
    // Dynamic expiry & No-trade zone
    elements.dynamicExpiry.textContent = `${data.dynamic_expiry_sec}s`;
    if (data.no_trade_zone) {
        elements.noTradeZone.textContent = '⚠️ NO-TRADE-ZONE';
        elements.noTradeZone.style.color = '#d29922';
        elements.dynamicExpiry.style.color = '#d29922';
    } else {
        elements.noTradeZone.textContent = '';
        elements.noTradeZone.style.color = '';
        elements.dynamicExpiry.style.color = '';
    }
    
    // Technical indicators
    elements.adxValue.textContent = data.adx !== undefined ? data.adx.toFixed(1) : '--';
    elements.momentumValue.textContent = `${data.momentum_pct !== undefined ? data.momentum_pct.toFixed(4) : '--'}%`;
    elements.volatilityValue.textContent = `${data.volatility_pct !== undefined ? data.volatility_pct.toFixed(4) : '--%'}`;
    elements.sessionMult.textContent = data.session_multiplier !== undefined ? data.session_multiplier.toFixed(2) : '--';
    
    // Key levels
    elements.supportLevel.textContent = data.nearest_support !== undefined ? data.nearest_support.toFixed(5) : '--';
    elements.resistanceLevel.textContent = data.nearest_resistance !== undefined ? data.nearest_resistance.toFixed(5) : '--';
    elements.nearLevelBadge.textContent = data.near_key_level ? 'PERTO DO NÍVEL' : '';
    elements.nearLevelBadge.style.backgroundColor = data.near_key_level ? 'rgba(210,153,34,0.15)' : '';
    elements.nearLevelBadge.style.borderColor = data.near_key_level ? '#d29922' : '';
    elements.nearLevelBadge.style.color = data.near_key_level ? '#d29922' : '';
    
    // Timing
    elements.candleOpenTime.textContent = data.candle_open_utc;
    elements.analysisTime.textContent = data.analysis_utc;
    elements.secInto.textContent = data.seconds_into_candle;
    elements.secRemain.textContent = data.seconds_remaining;
    
    // Last update time
    elements.lastUpdate.textContent = new Date().toLocaleTimeString('pt-BR', {hour12:false});
}

// Load history from JSONL file
async function loadHistory() {
    try {
        const response = await fetch('prediction_history.jsonl?timestamp=' + Date.now());
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const text = await response.text();
        const lines = text.trim().split('\n').filter(line => line.trim().length > 0);
        
        // Parse last 20 entries
        historyData = lines.slice(-20)
            .map(line => {
                try {
                    return JSON.parse(line);
                } catch (e) {
                    return null;
                }
            })
            .filter(item => item !== null);
        
        updateHistoryTable();
    } catch (error) {
        console.warn('[Dashboard] Could not load history:', error);
    }
}

// Update history table
function updateHistoryTable() {
    if (!elements.historyBody) return;
    
    elements.historyBody.innerHTML = '';
    elements.historyCount.textContent = historyData.length;
    
    historyData.forEach((data, index) => {
        const row = document.createElement('tr');
        
        // Time
        const timeCell = document.createElement('td');
        timeCell.textContent = data.candle_open_utc ? data.candle_open_utc.split(' ')[0] : '--';
        row.appendChild(timeCell);
        
        // Asset
        const assetCell = document.createElement('td');
        assetCell.textContent = data.asset;
        row.appendChild(assetCell);
        
        // Direction
        const dirCell = document.createElement('td');
        dirCell.textContent = data.direction;
        dirCell.className = `dir-${data.direction.toLowerCase()}`;
        row.appendChild(dirCell);
        
        // Confidence
        const confCell = document.createElement('td');
        confCell.textContent = data.confidence_score ? data.confidence_score.toFixed(2) : '0.00';
        const confScore = data.confidence_score || 0;
        if (confScore >= 7) confCell.className = 'conf-high';
        else if (confScore >= 5) confCell.className = 'conf-mid';
        else confCell.className = 'conf-low';
        row.appendChild(confCell);
        
        // MTF
        const mtfCell = document.createElement('td');
        mtfCell.textContent = data.mtf_score ? data.mtf_score.toFixed(2) : '0.00';
        const mtfAlign = data.mtf_alignment;
        if (mtfAlign === 'full') mtfCell.className = 'mtf-full';
        else if (mtfAlign === 'partial') mtfCell.className = 'mtf-partial';
        else if (mtfAlign === 'conflicted') mtfCell.className = 'mtf-conflicted';
        else mtfCell.className = 'mtf-sideways';
        row.appendChild(mtfCell);
        
        // HTF
        const htfCell = document.createElement('td');
        htfCell.textContent = data.htf_bias;
        row.appendChild(htfCell);
        
        // Expiry
        const expiryCell = document.createElement('td');
        expiryCell.textContent = data.dynamic_expiry_sec ? `${data.dynamic_expiry_sec}s` : '60s';
        row.appendChild(expiryCell);
        
        // Status (SKIP/WIN/LOSS if available, otherwise based on confidence)
        const statusCell = document.createElement('td');
        if (data.status === 'skipped') {
            statusCell.textContent = 'SKIP';
            statusCell.className = 'conf-skip';
        } else {
            // For simplicity, show confidence-based status
            const confScore = data.confidence_score || 0;
            if (confScore >= 7) {
                statusCell.textContent = 'TRADE';
                statusCell.className = 'conf-high';
            } else if (confScore >= 5) {
                statusCell.textContent = 'REDUCE';
                statusCell.className = 'conf-mid';
            } else {
                statusCell.textContent = 'SKIP';
                statusCell.className = 'conf-skip';
            }
        }
        row.appendChild(statusCell);
        
        elements.historyBody.appendChild(row);
    });
}

// Handle page visibility (pause updates when tab is hidden)
document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
        console.log('[Dashboard] Page hidden - pausing updates');
    } else {
        console.log('[Dashboard] Page visible - resuming updates');
        loadPrediction();
        loadHistory();
    }
});

// Initialize when DOM is loaded
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initDashboard);
} else {
    initDashboard();
}