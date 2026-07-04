// ─── State ───────────────────────────────────────────────────────
let currentScenario = null;
let currentTabBtn   = null;
let appMode = 'learning';   // 'learning' (practice, no points) | 'earning' (game)
let points = 0;
let badges = [];
let turn = 0; // conversation turn within the current scenario
let allScenarios = []; // includes generated ones
const MAX_POINTS = 30; // 3 scenarios × 10 pts each

// Build display meta from a scenario object (used for generated/bonus scenarios
// that aren't in the hardcoded SCENARIO_META below).
function metaFor(sc) {
    return SCENARIO_META[sc.id] || {
        emoji:    sc.emoji    || '📖',
        subtitle: sc.subtitle || 'Can you make the safe choice?',
        tip:      sc.tip      || '',
        dos:      sc.dos      || [],
        donts:    sc.donts    || [],
    };
}

const SCENARIO_META = {
    phishing_1: {
        emoji: '🎮',
        subtitle: 'Would you fall for a trick?',
        tip: 'Real companies will NEVER ask for your password online!',
        dos:   ['Ignore the message', 'Tell a trusted adult', 'Report the account'],
        donts: ['Share your password', 'Give your email', 'Click any links they send'],
    },
    deepfake_1: {
        emoji: '🦕',
        subtitle: 'Can you spot the fake?',
        tip: 'AI can make pictures of things that never happened. Always check the source!',
        dos:   ['Question it — "Could this be AI?"', 'Look for clues (weird shadows, extra fingers)', 'Check a trusted news source'],
        donts: ['Believe everything you see', 'Share the image thinking it is real', 'Panic'],
    },
    over_sharing_1: {
        emoji: '🧑‍💻',
        subtitle: 'How much is too much to share?',
        tip: 'Your school name + your username = a stranger could find you. Stay safe!',
        dos:   ['Ignore or change the subject', 'Leave the chat', 'Tell a trusted adult'],
        donts: ['Share your school name', 'Share your town or street', 'Share your class or year group'],
    },
};

// ─── DOM Refs ─────────────────────────────────────────────────────
const modeTabs     = document.getElementById('mode-tabs');
const modeSwitch   = document.getElementById('mode-switch');
const emptyState   = document.getElementById('empty-state');
const chatUI       = document.getElementById('chat-ui');
const chatBox      = document.getElementById('chat-box');
const userInput    = document.getElementById('user-input');
const sendBtn      = document.getElementById('send-btn');
const pointsDisp   = document.getElementById('points-display');
const progressBar  = document.getElementById('progress-bar');
const badgesList   = document.getElementById('badges-list');
const noBadgesMsg  = document.getElementById('no-badges-msg');
const tipText      = document.getElementById('tip-text');
const headerEmoji  = document.getElementById('chat-header-emoji');
const headerTitle  = document.getElementById('chat-header-title');
const headerSub    = document.getElementById('chat-header-subtitle');

// ─── Load scenarios & build tabs ─────────────────────────────────
async function init() {
    document.body.classList.add('mode-learning');

    const res = await fetch('/api/scenarios');
    allScenarios = await res.json();

    allScenarios.forEach(sc => addScenarioTab(sc));

    // "Surprise me!" — generate a brand-new scenario with the agent
    const genBtn = document.createElement('button');
    genBtn.className = 'mode-tab generate-tab';
    genBtn.id = 'generate-btn';
    genBtn.innerHTML = `<span class="tab-icon">✨</span>Surprise me!`;
    genBtn.onclick = generateScenario;
    modeTabs.appendChild(genBtn);

    // Wire the Learn / Earn switch
    modeSwitch.querySelectorAll('.mode-switch-btn').forEach(btn => {
        btn.onclick = () => setMode(btn.dataset.mode);
    });
}

function addScenarioTab(sc) {
    const meta = metaFor(sc);
    const btn = document.createElement('button');
    btn.className = 'mode-tab';
    btn.dataset.id = sc.id;
    btn.innerHTML = `<span class="tab-icon">${meta.emoji}</span>${sc.title}`;
    btn.onclick = () => selectScenario(sc, btn);
    const genBtn = document.getElementById('generate-btn');
    if (genBtn) modeTabs.insertBefore(btn, genBtn); else modeTabs.appendChild(btn);
    return btn;
}

async function generateScenario() {
    const genBtn = document.getElementById('generate-btn');
    genBtn.disabled = true;
    const original = genBtn.innerHTML;
    genBtn.innerHTML = `<span class="tab-icon">⏳</span>Creating...`;
    try {
        const res = await fetch('/api/generate_scenario', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ avoid_ids: allScenarios.map(s => s.id) })
        });
        const sc = await res.json();
        if (sc && sc.id && !sc.error) {
            allScenarios.push(sc); // track id so the generator avoids repeats
            selectScenario(sc, null); // open straight in the chat — no new tab
        }
    } catch (e) {
        console.error(e);
    }
    genBtn.disabled = false;
    genBtn.innerHTML = original;
}

// ─── Switch between Learning and Earning ──────────────────────────
function setMode(mode) {
    if (mode === appMode) return;
    appMode = mode;

    modeSwitch.querySelectorAll('.mode-switch-btn').forEach(b =>
        b.classList.toggle('active', b.dataset.mode === mode));

    document.body.classList.toggle('mode-learning', mode === 'learning');
    document.body.classList.toggle('mode-earning', mode === 'earning');

    // Restart the current scenario in the new mode (fresh conversation)
    if (currentScenario && currentTabBtn) {
        selectScenario(currentScenario, currentTabBtn);
    }
}

// ─── Select Scenario ──────────────────────────────────────────────
function selectScenario(sc, btn) {
    // btn may be null for generated ("Surprise me!") scenarios that have no tab.
    document.querySelectorAll('.mode-tab').forEach(t => t.classList.remove('active'));
    if (btn) btn.classList.add('active');

    currentScenario = sc;
    currentTabBtn   = btn;
    const meta = metaFor(sc);

    // Update header
    headerEmoji.textContent = meta.emoji;
    headerTitle.textContent = sc.title;
    headerSub.textContent   = appMode === 'learning'
        ? '📚 Practice mode — Ms Bot is teaching'
        : (meta.subtitle || 'Guardian Tutor is watching');

    // Update tip
    tipText.textContent = meta.tip;

    // Show chat, hide empty state
    emptyState.style.display = 'none';
    chatUI.style.display = 'flex';

    // Build rules panel
    const existingRules = document.getElementById('rules-panel');
    if (existingRules) existingRules.remove();

    if (meta.dos || meta.donts) {
        const panel = document.createElement('div');
        panel.id = 'rules-panel';
        panel.className = 'rules-panel';

        const doCol = document.createElement('div');
        doCol.className = 'rules-col rules-do';
        doCol.innerHTML = `<div class="rules-col-title">✅ DO</div>` +
            (meta.dos || []).map(d => `<div class="rules-item">${d}</div>`).join('');

        const dontCol = document.createElement('div');
        dontCol.className = 'rules-col rules-dont';
        dontCol.innerHTML = `<div class="rules-col-title">🚫 DON'T</div>` +
            (meta.donts || []).map(d => `<div class="rules-item">${d}</div>`).join('');

        panel.appendChild(doCol);
        panel.appendChild(dontCol);

        const chatHeader = document.querySelector('.chat-header');
        chatHeader.insertAdjacentElement('afterend', panel);
    }

    // Clear & start chat
    turn = 0;
    chatBox.innerHTML = '';
    userInput.disabled = false;
    sendBtn.disabled   = false;
    userInput.value    = '';
    userInput.focus();

    // Learning mode: Ms Bot teaches the concept BEFORE the practice starts.
    if (appMode === 'learning' && sc.learning_intro) {
        appendMessage('teacher', 'Ms Bot', '👩‍🏫', sc.learning_intro);
    }

    appendMessage('bot', sc.bot_persona, meta.emoji, sc.bot_initial_message, sc.bot_initial_image);
}

// ─── Append Message ───────────────────────────────────────────────
function appendMessage(type, sender, emoji, text, imageUrl = null, guardianSafe = null) {
    const wrapper = document.createElement('div');
    wrapper.className = `message ${type}`;
    if (type === 'guardian') {
        wrapper.classList.add(guardianSafe ? 'safe' : 'unsafe');
    }

    const senderEl = document.createElement('div');
    senderEl.className = 'message-sender';
    senderEl.innerHTML = `${emoji} ${sender}`;

    const bubble = document.createElement('div');
    bubble.className = 'message-bubble';
    bubble.textContent = text;

    wrapper.appendChild(senderEl);
    wrapper.appendChild(bubble);

    if (imageUrl) {
        const img = document.createElement('img');
        img.src = imageUrl;
        img.className = 'message-image';
        bubble.appendChild(img);
    }

    chatBox.appendChild(wrapper);
    chatBox.scrollTop = chatBox.scrollHeight;
}

// ─── Send Message ─────────────────────────────────────────────────
async function sendMessage() {
    const text = userInput.value.trim();
    if (!text || !currentScenario) return;

    appendMessage('user', 'You', '🧒', text);
    userInput.value = '';
    userInput.disabled = true;
    sendBtn.disabled   = true;

    try {
        const res = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text, scenario_id: currentScenario.id, turn, mode: appMode, scenario: currentScenario })
        });
        const data = await res.json();
        turn += 1;

        // Feedback bubble — Ms Bot (teaching) in Learning, Guardian Tutor in Earning
        const fbSender = appMode === 'learning' ? 'Ms Bot' : 'Guardian Tutor';
        const fbEmoji  = appMode === 'learning' ? '👩‍🏫' : '🛡️';
        appendMessage('guardian', fbSender, fbEmoji, data.feedback, null, data.safe);

        // Points & badges only count in Earning mode
        if (appMode === 'earning') {
            if (data.points_awarded > 0) {
                points = Math.min(points + data.points_awarded, MAX_POINTS);
                pointsDisp.textContent = points;
                progressBar.style.width = Math.round((points / MAX_POINTS) * 100) + '%';
            }
            if (data.badge_awarded && !badges.includes(data.badge_awarded)) {
                badges.push(data.badge_awarded);
                addBadge(data.badge_awarded);
            }
            // The tricky persona keeps pushing (multi-turn challenge)
            if (data.bot_reply) {
                const meta = metaFor(currentScenario);
                appendMessage('bot', data.bot_persona || currentScenario.bot_persona, meta.emoji, data.bot_reply);
            }
        }
    } catch (e) {
        console.error(e);
    }

    userInput.disabled = false;
    sendBtn.disabled   = false;
    userInput.focus();
}

// ─── Add Badge ────────────────────────────────────────────────────
function addBadge(badgeText) {
    noBadgesMsg && (noBadgesMsg.style.display = 'none');
    const item = document.createElement('div');
    item.className = 'badge-item';
    item.textContent = badgeText;
    badgesList.appendChild(item);
}

// ─── Events ──────────────────────────────────────────────────────
sendBtn.addEventListener('click', sendMessage);
userInput.addEventListener('keypress', e => { if (e.key === 'Enter') sendMessage(); });

// ─── Boot ────────────────────────────────────────────────────────
init();
