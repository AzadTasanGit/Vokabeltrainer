'use strict';

// ===== Audio (Web Speech API TTS) =====
let ttsVoice = null;

function initTTS() {
  const load = () => {
    const voices = speechSynthesis.getVoices();
    // Prefer zh-CN voices, then any zh voice
    ttsVoice = voices.find(v => v.lang === 'zh-CN')
            || voices.find(v => v.lang.startsWith('zh'))
            || null;
  };
  load();
  speechSynthesis.addEventListener('voiceschanged', load);
}

function speak(text, lang = 'zh-CN') {
  if (!('speechSynthesis' in window)) return;
  speechSynthesis.cancel();
  const utt = new SpeechSynthesisUtterance(text);
  utt.lang = lang;
  utt.rate = 0.85;
  if (ttsVoice) utt.voice = ttsVoice;
  speechSynthesis.speak(utt);
}

// ===== API Client =====
async function api(path, options = {}) {
  const res = await fetch('/api' + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json();
}

// ===== Router =====
const routes = {
  '/search':   renderSearch,
  '/vocab':    renderVocab,
  '/quiz':     renderQuiz,
  '/radicals': renderRadicals,
};

function navigate(path) {
  window.location.hash = '#' + path;
}

function getRoute() {
  const hash = window.location.hash.slice(1) || '/search';
  // strip query params
  return hash.split('?')[0] || '/search';
}

window.addEventListener('hashchange', () => {
  renderRoute();
});

function renderRoute() {
  const path = getRoute();
  const render = routes[path] || renderSearch;

  // Update nav
  document.querySelectorAll('.nav-link').forEach(a => {
    a.classList.toggle('active', a.dataset.route === path);
  });

  render();
  updateHeaderStats();
}

// ===== Header Stats =====
async function updateHeaderStats() {
  try {
    const stats = await api('/quiz/stats');
    const el = document.getElementById('header-stats');
    el.innerHTML = `
      <span class="stat-badge streak">🔥 ${stats.streak_days}</span>
      <span class="stat-badge due">📅 ${stats.due_today} fällig</span>
      <span class="stat-badge">📚 ${stats.total_words}</span>
    `;
  } catch(e) {
    // silently ignore if backend not ready
  }
}

// ===== Modal =====
function showModal(html) {
  const overlay = document.getElementById('modal-overlay');
  const content = document.getElementById('modal-content');
  content.innerHTML = html;
  overlay.classList.remove('hidden');

  // Close on overlay click
  overlay.onclick = (e) => {
    if (e.target === overlay) closeModal();
  };
}

function closeModal() {
  document.getElementById('modal-overlay').classList.add('hidden');
}

function h(strings, ...vals) {
  return strings.reduce((acc, s, i) => acc + s + (vals[i] !== undefined ? escHtml(String(vals[i])) : ''), '');
}

function escHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// ===== SEARCH VIEW =====
let searchTimeout = null;
let lastQuery = '';

function renderSearch() {
  const app = document.getElementById('app');
  app.innerHTML = `
    <div class="search-bar-wrap">
      <input class="search-input" id="search-input" type="text"
        placeholder="Auf Deutsch, Pinyin oder 汉字 suchen..."
        autocomplete="off" value="${escHtml(lastQuery)}">
      <button class="search-clear" id="search-clear">✕</button>
    </div>
    <p class="search-hint">Tippe auf Deutsch (z.B. "Wasser"), in Pinyin (z.B. "shui") oder Chinesisch (z.B. 水)</p>
    <div id="search-results"></div>
  `;

  const input = document.getElementById('search-input');
  const clearBtn = document.getElementById('search-clear');
  const resultsDiv = document.getElementById('search-results');

  if (lastQuery) {
    clearBtn.style.display = 'block';
    doSearch(lastQuery, resultsDiv);
  }

  input.addEventListener('input', () => {
    const q = input.value.trim();
    lastQuery = q;
    clearBtn.style.display = q ? 'block' : 'none';
    clearTimeout(searchTimeout);
    if (!q) { resultsDiv.innerHTML = ''; return; }
    searchTimeout = setTimeout(() => doSearch(q, resultsDiv), 300);
  });

  clearBtn.addEventListener('click', () => {
    input.value = '';
    lastQuery = '';
    clearBtn.style.display = 'none';
    resultsDiv.innerHTML = '';
    input.focus();
  });

  input.focus();
  if (lastQuery) input.select();
}

async function doSearch(q, container) {
  container.innerHTML = '<div class="loading">Suche läuft…</div>';
  try {
    const data = await api(`/dictionary/search?q=${encodeURIComponent(q)}&limit=30`);
    renderSearchResults(data.results, container);
  } catch(e) {
    container.innerHTML = `<div class="empty-state"><p style="color:var(--red)">Fehler: ${escHtml(e.message)}</p></div>`;
  }
}

function hskBadge(rank) {
  if (!rank || rank >= 99) return '';
  return `<span class="hsk-badge" title="HSK ${rank}">HSK${rank}</span>`;
}

// Remove grammatical annotations and example sentences, return clean display text
function cleanDef(raw) {
  if (!raw) return '';
  // Cut at first "Bsp.:" (example sentences)
  let s = raw.replace(/;?\s*Bsp\.[\s\S]*/i, '');
  // Remove grammatical/domain tags like (S), (V), (Adj), (S, Anat), (Pron), (Num), etc.
  s = s.replace(/\s*\([A-ZÄÖÜ][^)]{0,40}\)\s*/g, ' ');
  // Clean up spacing and trailing punctuation
  s = s.replace(/\s+/g, ' ').replace(/[;,]\s*$/, '').trim();
  return s || raw;
}

// Return a single concise definition suitable for a quiz prompt
function quizPromptDef(defs_list) {
  const first = cleanDef(defs_list[0] || '');
  // Take only the part before the first semicolon (e.g. "Auge" not "Auge; Augenlid")
  return first.split(';')[0].trim() || first;
}

function renderSearchResults(results, container) {
  if (!results.length) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="big-char">🔍</div>
        <h3>Keine Ergebnisse</h3>
        <p>Versuche eine andere Schreibweise oder ein anderes Wort.</p>
      </div>`;
    return;
  }

  container.innerHTML = `<div class="result-list" id="result-list"></div>`;
  const list = document.getElementById('result-list');
  let dividerInserted = false;

  results.forEach(entry => {
    const inVocab = !!entry.vocab_id;
    // Show clean definitions (no grammar tags, no examples)
    const defs = (entry.definitions_list || [])
      .slice(0, 2)
      .map(d => cleanDef(d))
      .filter(Boolean)
      .join('; ');
    const trad = entry.traditional !== entry.simplified
      ? `<span style="font-size:12px;color:var(--text-muted);margin-left:6px">(${escHtml(entry.traditional)})</span>` : '';

    // Insert "weitere Ergebnisse" divider before first secondary result
    if (entry.is_secondary && !dividerInserted) {
      dividerInserted = true;
      const div = document.createElement('div');
      div.className = 'results-divider';
      div.textContent = 'Weitere Ergebnisse';
      list.appendChild(div);
    }

    const item = document.createElement('div');
    item.className = `result-item${inVocab ? ' in-vocab' : ''}`;
    item.dataset.id = entry.id;
    item.innerHTML = `
      <div class="result-chars">${escHtml(entry.simplified)}</div>
      <div class="result-body">
        <div class="result-pinyin">
          ${escHtml(entry.pinyin_marks)}${trad}
          ${hskBadge(entry.hsk_rank)}
        </div>
        <div class="result-defs">${escHtml(defs)}</div>
      </div>
      <div class="result-actions">
        <button class="btn-speak" title="Aussprechen" data-text="${escHtml(entry.simplified)}">🔊</button>
        <button class="btn-add ${inVocab ? 'added' : ''}" data-entry-id="${entry.id}">
          ${inVocab ? '✓' : '+'}
        </button>
      </div>
    `;

    // Toggle detail panel
    item.querySelector('.result-body').addEventListener('click', () => {
      toggleDetailPanel(entry.id, item);
    });
    item.querySelector('.result-chars').addEventListener('click', () => {
      toggleDetailPanel(entry.id, item);
    });

    // Audio button
    item.querySelector('.btn-speak').addEventListener('click', (e) => {
      e.stopPropagation();
      speak(entry.simplified);
    });

    // Add to vocab
    const addBtn = item.querySelector('.btn-add');
    addBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      await toggleVocab(entry.id, addBtn, item);
    });

    list.appendChild(item);
  });
}

// Cached radicals list for inline display
let _radicalsCache = null;
async function getCachedRadicals() {
  if (!_radicalsCache) {
    try {
      const data = await api('/radicals/');
      _radicalsCache = data.radicals;
    } catch(e) {
      _radicalsCache = [];
    }
  }
  return _radicalsCache;
}

let openDetailId = null;
let detailPanelEl = null;

async function toggleDetailPanel(entryId, itemEl) {
  // Close if same
  if (openDetailId === entryId && detailPanelEl) {
    detailPanelEl.remove();
    detailPanelEl = null;
    openDetailId = null;
    return;
  }
  if (detailPanelEl) { detailPanelEl.remove(); detailPanelEl = null; }

  openDetailId = entryId;
  const panel = document.createElement('div');
  panel.className = 'detail-panel';
  panel.innerHTML = '<div class="loading">Lade…</div>';
  itemEl.after(panel);
  detailPanelEl = panel;

  try {
    const entry = await api(`/dictionary/entry/${entryId}`);
    const trad = entry.traditional !== entry.simplified
      ? `<div style="font-size:13px;color:var(--text-muted);margin-top:2px">traditionell: ${escHtml(entry.traditional)}</div>` : '';
    const defs = (entry.definitions_list || [])
      .map(d => `<li>${escHtml(d)}</li>`).join('');

    // Find radicals present in this word
    const allRadicals = await getCachedRadicals();
    const foundRadicals = allRadicals.filter(r => entry.simplified.includes(r.character));
    const radicalBadges = foundRadicals.map(r =>
      `<span class="radical-inline-badge" title="${escHtml(r.meaning_de)}"
        onclick="showRadicalModal(${r.id}); event.stopPropagation()">
        ${escHtml(r.character)} <span class="radical-inline-meaning">${escHtml(r.meaning_de)}</span>
      </span>`
    ).join('');

    panel.innerHTML = `
      <div class="detail-header">
        <div class="detail-chars">
          ${escHtml(entry.simplified)}
          ${trad}
        </div>
        <div class="detail-info">
          <div class="detail-pinyin">
            ${escHtml(entry.pinyin_marks)}
            ${hskBadge(entry.hsk_rank)}
            <button class="btn-speak" style="margin-left:6px" title="Aussprechen"
              onclick="speak('${escHtml(entry.simplified)}')">🔊</button>
          </div>
          <ul class="detail-defs">${defs}</ul>
          ${foundRadicals.length ? `
            <div class="detail-radicals-row">
              <span class="detail-radicals-label">Radikale:</span>
              ${radicalBadges}
            </div>` : ''}
        </div>
      </div>
    `;
  } catch(e) {
    panel.innerHTML = `<p style="color:var(--red)">Fehler beim Laden</p>`;
  }
}

async function toggleVocab(entryId, btn, itemEl) {
  const wasAdded = btn.classList.contains('added');
  try {
    if (wasAdded) {
      // Find vocab_id and delete
      const vocabData = await api('/vocab/');
      const vocabEntry = vocabData.vocab.find(v => v.entry_id === entryId);
      if (vocabEntry) {
        await api(`/vocab/${vocabEntry.id}`, { method: 'DELETE' });
        btn.textContent = '+ Hinzufügen';
        btn.classList.remove('added');
        itemEl.classList.remove('in-vocab');
      }
    } else {
      await api('/vocab/', {
        method: 'POST',
        body: JSON.stringify({ entry_id: entryId })
      });
      btn.textContent = '✓ Gespeichert';
      btn.classList.add('added');
      itemEl.classList.add('in-vocab');
    }
    updateHeaderStats();
  } catch(e) {
    alert('Fehler: ' + e.message);
  }
}

// ===== VOCAB VIEW =====
function renderVocab() {
  const app = document.getElementById('app');
  app.innerHTML = `
    <div class="view-header">
      <h2>Meine Vokabeln</h2>
      <select class="sort-select" id="vocab-sort">
        <option value="added_at">Neueste zuerst</option>
        <option value="simplified">Alphabetisch</option>
        <option value="due_date">Fälligkeitsdatum</option>
      </select>
      <button class="btn-primary" onclick="navigate('/quiz')">🎯 Jetzt üben</button>
    </div>
    <div id="vocab-list"><div class="loading">Lade…</div></div>
  `;

  loadVocab('added_at');

  document.getElementById('vocab-sort').addEventListener('change', (e) => {
    loadVocab(e.target.value);
  });
}

async function loadVocab(sort) {
  const container = document.getElementById('vocab-list');
  if (!container) return;
  try {
    const data = await api(`/vocab/?sort=${sort}`);
    if (!data.vocab.length) {
      container.innerHTML = `
        <div class="empty-state">
          <div class="big-char">📚</div>
          <h3>Noch keine Vokabeln</h3>
          <p>Suche im <a href="#/search" style="color:var(--accent)">Wörterbuch</a> und füge Vokabeln hinzu.</p>
        </div>`;
      return;
    }

    container.innerHTML = `<div class="vocab-list" id="vocab-items"></div>`;
    const list = document.getElementById('vocab-items');

    data.vocab.forEach(v => {
      const defs = (v.definitions_list || []).slice(0, 2).join('; ');
      const statusLabels = { new: 'Neu', due: 'Fällig', learning: 'Lernend', mastered: 'Gelernt' };
      const item = document.createElement('div');
      item.className = 'vocab-item';
      item.innerHTML = `
        <div class="vocab-chars" style="cursor:pointer" title="Aussprechen" data-speak="${escHtml(v.simplified)}">${escHtml(v.simplified)}</div>
        <div class="vocab-body">
          <div class="vocab-pinyin">${escHtml(v.pinyin_marks)}</div>
          <div class="vocab-def">${escHtml(defs)}</div>
          <div class="vocab-meta">
            <span class="srs-chip ${v.srs_status}">${statusLabels[v.srs_status] || v.srs_status}</span>
            ${v.next_due ? `<span style="font-size:12px;color:var(--text-light)">fällig: ${v.next_due}</span>` : ''}
          </div>
          ${v.notes ? `<div style="font-size:12px;color:var(--text-muted);margin-top:4px">📝 ${escHtml(v.notes)}</div>` : ''}
        </div>
        <div class="vocab-actions">
          <button class="btn-icon btn-speak" title="Aussprechen" data-text="${escHtml(v.simplified)}">🔊</button>
          <button class="btn-icon" title="Notiz bearbeiten" data-vocab-id="${v.id}" data-notes="${escHtml(v.notes||'')}">✏️</button>
          <button class="btn-icon" title="Löschen" data-delete-id="${v.id}">🗑️</button>
        </div>
      `;

      item.querySelector('[data-speak]')?.addEventListener('click', () => speak(v.simplified));
      item.querySelector('.btn-speak')?.addEventListener('click', () => speak(v.simplified));

      item.querySelector('[data-delete-id]').addEventListener('click', async () => {
        if (confirm(`"${v.simplified}" wirklich löschen?`)) {
          await api(`/vocab/${v.id}`, { method: 'DELETE' });
          loadVocab(document.getElementById('vocab-sort')?.value || 'added_at');
          updateHeaderStats();
        }
      });

      item.querySelector('[data-vocab-id]').addEventListener('click', () => {
        showNotesModal(v.id, v.notes || '', v.simplified, sort);
      });

      list.appendChild(item);
    });
  } catch(e) {
    container.innerHTML = `<p style="color:var(--red)">Fehler: ${escHtml(e.message)}</p>`;
  }
}

function showNotesModal(vocabId, currentNotes, simplified, sort) {
  showModal(`
    <button class="modal-close" onclick="closeModal()">✕</button>
    <h3 style="margin-bottom:16px">Notiz für <span style="font-family:var(--font-cn)">${escHtml(simplified)}</span></h3>
    <textarea class="notes-input" id="notes-textarea" placeholder="Eselsbrücke, Kontext, Beispielsätze…">${escHtml(currentNotes)}</textarea>
    <div style="display:flex;gap:8px;margin-top:12px">
      <button class="btn-primary" onclick="saveNotes(${vocabId},'${sort}')">Speichern</button>
      <button class="btn-icon" onclick="closeModal()">Abbrechen</button>
    </div>
  `);
}

async function saveNotes(vocabId, sort) {
  const notes = document.getElementById('notes-textarea')?.value || '';
  try {
    await api(`/vocab/${vocabId}`, {
      method: 'PATCH',
      body: JSON.stringify({ notes })
    });
    closeModal();
    loadVocab(sort || 'added_at');
  } catch(e) {
    alert('Fehler: ' + e.message);
  }
}

// ===== QUIZ VIEW =====
let quizState = {
  cards: [],
  index: 0,
  correct: 0,
  total: 0,
  direction: 'both',
  showingAnswer: false,
  showPinyin: false,
};

function renderQuiz() {
  const app = document.getElementById('app');
  app.innerHTML = `
    <div class="quiz-controls">
      <strong style="font-size:15px">Richtung:</strong>
      <button class="dir-btn ${quizState.direction==='de_zh'?'active':''}" onclick="setQuizDir('de_zh')">🇩🇪 → 🇨🇳</button>
      <button class="dir-btn ${quizState.direction==='zh_de'?'active':''}" onclick="setQuizDir('zh_de')">🇨🇳 → 🇩🇪</button>
      <button class="dir-btn ${quizState.direction==='both'?'active':''}" onclick="setQuizDir('both')">Beide</button>
      <span class="quiz-counter" id="quiz-counter"></span>
    </div>
    <div class="quiz-progress"><div class="quiz-progress-bar" id="progress-bar" style="width:0%"></div></div>
    <div id="quiz-area"><div class="loading">Karten werden geladen…</div></div>
  `;

  loadQuizCards();
}

function setQuizDir(dir) {
  quizState.direction = dir;
  quizState.cards = [];
  quizState.index = 0;
  renderQuiz();
}

async function loadQuizCards() {
  const dir = quizState.direction === 'both' ? '' : `&direction=${quizState.direction}`;
  try {
    const data = await api(`/quiz/due?limit=20${dir}`);
    quizState.cards = data.cards;
    quizState.index = 0;
    quizState.correct = 0;
    quizState.total = data.cards.length;
    quizState.showingAnswer = false;
    quizState.showPinyin = false;
    showQuizCard();
  } catch(e) {
    document.getElementById('quiz-area').innerHTML =
      `<p style="color:var(--red)">Fehler: ${escHtml(e.message)}</p>`;
  }
}

function showQuizCard() {
  const area = document.getElementById('quiz-area');
  const counter = document.getElementById('quiz-counter');
  const progressBar = document.getElementById('progress-bar');

  if (!quizState.cards.length) {
    area.innerHTML = `
      <div class="quiz-empty">
        <div class="big-char">🎉</div>
        <h3>Keine Karten fällig!</h3>
        <p style="color:var(--text-muted);margin:12px 0">Alle Vokabeln sind auf dem neuesten Stand.</p>
        <button class="btn-primary" onclick="navigate('/vocab')">📚 Vokabeln ansehen</button>
      </div>`;
    return;
  }

  if (quizState.index >= quizState.cards.length) {
    showQuizSummary();
    return;
  }

  const card = quizState.cards[quizState.index];
  const pct = Math.round(quizState.index / quizState.cards.length * 100);
  if (progressBar) progressBar.style.width = pct + '%';
  if (counter) counter.textContent = `${quizState.index + 1} / ${quizState.cards.length}`;

  const isCnFirst = card.direction === 'zh_de';
  const defs = (card.definitions_list || []).slice(0, 4);

  if (isCnFirst) {
    area.innerHTML = `
      <div class="quiz-card">
        <div class="quiz-prompt-label">Chinesisch → Deutsch</div>
        <div class="quiz-prompt-cn" style="cursor:pointer" title="Aussprechen"
          onclick="speak('${escHtml(card.simplified)}')">${escHtml(card.simplified)}</div>
        <button class="btn-speak quiz-speak-btn" onclick="speak('${escHtml(card.simplified)}')">🔊 Aussprechen</button>
        ${quizState.showPinyin
          ? `<div class="quiz-pinyin">${escHtml(card.pinyin_marks)}</div>`
          : `<button class="quiz-pinyin-toggle" onclick="togglePinyin()">Pinyin anzeigen</button>`
        }
        <button class="quiz-btn-show" onclick="showQuizAnswer()">Antwort zeigen</button>
      </div>`;
  } else {
    const prompt = quizPromptDef(defs);
    area.innerHTML = `
      <div class="quiz-card">
        <div class="quiz-prompt-label">Deutsch → Chinesisch</div>
        <div class="quiz-prompt-de">${escHtml(prompt)}</div>
        <button class="quiz-btn-show" onclick="showQuizAnswer()">Antwort zeigen</button>
      </div>`;
  }
}

function togglePinyin() {
  quizState.showPinyin = !quizState.showPinyin;
  showQuizCard();
}

function showQuizAnswer() {
  const area = document.getElementById('quiz-area');
  const card = quizState.cards[quizState.index];
  const isCnFirst = card.direction === 'zh_de';
  const defs = (card.definitions_list || []).slice(0, 4);

  let answerHtml = '';
  if (isCnFirst) {
    answerHtml = `
      <div class="quiz-answer">
        <ul class="quiz-answer-defs">${defs.map(d => `<li>${escHtml(d)}</li>`).join('')}</ul>
        ${card.notes ? `<p style="font-size:12px;color:var(--text-muted);margin-top:8px">📝 ${escHtml(card.notes)}</p>` : ''}
      </div>`;
  } else {
    // Auto-speak the answer when it's revealed in DE→ZH mode
    setTimeout(() => speak(card.simplified), 100);
    answerHtml = `
      <div class="quiz-answer">
        <div class="quiz-answer-cn" style="cursor:pointer" title="Aussprechen"
          onclick="speak('${escHtml(card.simplified)}')">${escHtml(card.simplified)}</div>
        <div class="quiz-answer-pinyin">
          ${escHtml(card.pinyin_marks)}
          <button class="btn-speak" style="margin-left:8px" onclick="speak('${escHtml(card.simplified)}')">🔊</button>
        </div>
        <ul class="quiz-answer-defs">${defs.slice(1).map(d => `<li>${escHtml(d)}</li>`).join('')}</ul>
        ${card.notes ? `<p style="font-size:12px;color:var(--text-muted);margin-top:8px">📝 ${escHtml(card.notes)}</p>` : ''}
      </div>`;
  }

  const ratingHtml = `
    <div class="quiz-rating">
      <button class="rating-btn again" onclick="submitRating(0)">🔁 Nochmal<br><small>< 1 Tag</small></button>
      <button class="rating-btn hard" onclick="submitRating(2)">😓 Schwer<br><small>kurze Zeit</small></button>
      <button class="rating-btn good" onclick="submitRating(4)">👍 Gut<br><small>normal</small></button>
      <button class="rating-btn easy" onclick="submitRating(5)">⚡ Einfach<br><small>langer Abstand</small></button>
    </div>`;

  const qc = area.querySelector('.quiz-card');
  if (qc) {
    qc.querySelector('.quiz-btn-show')?.remove();
    qc.querySelector('.quiz-pinyin-toggle')?.remove();
    qc.insertAdjacentHTML('beforeend', answerHtml + ratingHtml);
  }

  quizState.showingAnswer = true;
}

async function submitRating(quality) {
  const card = quizState.cards[quizState.index];
  try {
    await api('/quiz/review', {
      method: 'POST',
      body: JSON.stringify({ card_id: card.id, quality })
    });
    if (quality >= 3) quizState.correct++;
  } catch(e) {
    console.error('Review error:', e);
  }

  quizState.index++;
  quizState.showingAnswer = false;
  quizState.showPinyin = false;
  showQuizCard();
  updateHeaderStats();
}

function showQuizSummary() {
  const area = document.getElementById('quiz-area');
  const acc = quizState.total > 0
    ? Math.round(quizState.correct / quizState.total * 100) : 0;
  const pb = document.getElementById('progress-bar');
  if (pb) pb.style.width = '100%';

  area.innerHTML = `
    <div class="quiz-summary">
      <div class="big-num">${acc}%</div>
      <h3>Sitzung abgeschlossen!</h3>
      <p>${quizState.correct} von ${quizState.total} richtig beantwortet.</p>
      <div style="display:flex;gap:12px;justify-content:center;flex-wrap:wrap">
        <button class="btn-primary" onclick="loadQuizCards()">🔄 Weitere üben</button>
        <button class="btn-primary" style="background:var(--green)" onclick="navigate('/vocab')">📚 Vokabeln</button>
      </div>
    </div>`;
}

// ===== RADICALS VIEW =====
function renderRadicals() {
  const app = document.getElementById('app');
  app.innerHTML = `
    <div class="radicals-header">
      <h2>Radikale-Kurs</h2>
    </div>
    <div class="radical-stats-bar" id="radical-stats"></div>
    <div id="radicals-grid"><div class="loading">Lade…</div></div>
  `;

  loadRadicals();
}

async function loadRadicals() {
  try {
    const [data, stats] = await Promise.all([
      api('/radicals/'),
      api('/radicals/stats')
    ]);

    // Stats bar
    const statsBar = document.getElementById('radical-stats');
    statsBar.innerHTML = `
      <span class="radical-stat known">✅ ${stats.known} gelernt</span>
      <span class="radical-stat learning">📖 ${stats.learning} lernend</span>
      <span class="radical-stat unseen">⬜ ${stats.unseen} ungesehen</span>
    `;

    const grid = document.getElementById('radicals-grid');
    grid.innerHTML = `<div class="radicals-grid" id="rad-grid"></div>`;
    const gridEl = document.getElementById('rad-grid');

    data.radicals.forEach(r => {
      const card = document.createElement('div');
      card.className = `radical-card ${r.status}`;
      card.title = `${r.meaning_de} (${r.pinyin_marks})`;
      card.innerHTML = `
        <div class="radical-char">${escHtml(r.character)}</div>
        <div class="radical-pinyin">${escHtml(r.pinyin_marks)}</div>
        <div class="radical-meaning">${escHtml(r.meaning_de)}</div>
      `;
      card.addEventListener('click', () => showRadicalModal(r.id));
      gridEl.appendChild(card);
    });
  } catch(e) {
    document.getElementById('radicals-grid').innerHTML =
      `<p style="color:var(--red)">Fehler: ${escHtml(e.message)}</p>`;
  }
}

async function showRadicalModal(radicalId) {
  showModal('<div class="loading">Lade…</div>');
  try {
    const r = await api(`/radicals/${radicalId}`);
    const exChars = (r.example_chars || [])
      .map(c => `<span class="example-char-item">${escHtml(c)}</span>`).join('');

    const vocabWords = (r.vocab_words || []).map(w => `
      <li>
        <span class="wl-char">${escHtml(w.simplified)}</span>
        <span class="wl-pin">${escHtml(w.pinyin_marks)}</span>
        <span class="wl-def">${escHtml((w.definitions_list||[])[0]||'')}</span>
      </li>`).join('');

    const hskWords = (r.hsk_words || []).map(w => `
      <li>
        <span class="wl-char">${escHtml(w.simplified)}</span>
        <span class="wl-pin">${escHtml(w.pinyin_marks)}</span>
        <span class="wl-def">${escHtml(w.meaning_de)}</span>
        <span class="hsk-badge">HSK${w.hsk_level}</span>
      </li>`).join('');

    const statusButtons = ['unseen', 'learning', 'known'].map(s => {
      const labels = { unseen: '⬜ Ungesehen', learning: '📖 Lernend', known: '✅ Gelernt' };
      return `<button class="prog-btn ${s} ${r.status===s?'active':''}"
        onclick="setRadicalProgress(${r.id},'${s}')">${labels[s]}</button>`;
    }).join('');

    document.getElementById('modal-content').innerHTML = `
      <button class="modal-close" onclick="closeModal()">✕</button>
      <div class="radical-modal-header">
        <div class="radical-modal-char">${escHtml(r.character)}</div>
        <div class="radical-modal-pinyin">${escHtml(r.pinyin_marks)}</div>
        <div class="radical-modal-meaning">${escHtml(r.meaning_de)}</div>
        <div class="radical-modal-meta">Kangxi-Nr. ${r.kangxi_number} · ${r.stroke_count} Strich${r.stroke_count!==1?'e':''}</div>
      </div>

      ${exChars ? `
        <div class="section-title">Beispielzeichen</div>
        <div class="example-chars-list">${exChars}</div>
      ` : ''}

      ${hskWords ? `
        <div class="section-title">HSK-Vokabeln mit diesem Radikal</div>
        <ul class="word-list-sm">${hskWords}</ul>
      ` : ''}

      ${vocabWords ? `
        <div class="section-title">In meinen Vokabeln</div>
        <ul class="word-list-sm">${vocabWords}</ul>
      ` : '<div class="section-title" style="margin-top:16px">Noch keine eigenen Vokabeln mit diesem Radikal</div>'}

      <div class="progress-buttons">${statusButtons}</div>
    `;
  } catch(e) {
    document.getElementById('modal-content').innerHTML =
      `<button class="modal-close" onclick="closeModal()">✕</button>
       <p style="color:var(--red)">Fehler: ${escHtml(e.message)}</p>`;
  }
}

async function setRadicalProgress(radicalId, status) {
  try {
    await api(`/radicals/${radicalId}/progress`, {
      method: 'POST',
      body: JSON.stringify({ status })
    });
    // Refresh modal
    await showRadicalModal(radicalId);
    // Refresh grid in background
    loadRadicals();
  } catch(e) {
    alert('Fehler: ' + e.message);
  }
}

// ===== Boot =====
document.addEventListener('DOMContentLoaded', () => {
  initTTS();
  renderRoute();
  // Poll stats every 60s
  setInterval(updateHeaderStats, 60000);
});
