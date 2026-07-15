/* ═══════════════════════════════════════════════════════════
   EduSummary — app.js
   ═══════════════════════════════════════════════════════════ */

// ── Background particle canvas ───────────────────────────────
(function initCanvas() {
  const canvas = document.getElementById('bg-canvas');
  const ctx = canvas.getContext('2d');
  let W, H, particles = [];

  function resize() {
    W = canvas.width  = window.innerWidth;
    H = canvas.height = window.innerHeight;
  }

  function randomBetween(a, b) { return a + Math.random() * (b - a); }

  function createParticle() {
    return {
      x: randomBetween(0, W),
      y: randomBetween(0, H),
      r: randomBetween(0.5, 2),
      vx: randomBetween(-0.15, 0.15),
      vy: randomBetween(-0.15, 0.15),
      alpha: randomBetween(0.2, 0.7),
      color: Math.random() > 0.5 ? '79,209,255' : '167,139,250',
    };
  }

  function initParticles() {
    particles = [];
    const count = Math.floor((W * H) / 14000);
    for (let i = 0; i < count; i++) particles.push(createParticle());
  }

  function drawConnections() {
    for (let i = 0; i < particles.length; i++) {
      for (let j = i + 1; j < particles.length; j++) {
        const dx = particles[i].x - particles[j].x;
        const dy = particles[i].y - particles[j].y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < 120) {
          ctx.beginPath();
          ctx.moveTo(particles[i].x, particles[i].y);
          ctx.lineTo(particles[j].x, particles[j].y);
          ctx.strokeStyle = `rgba(79,209,255,${0.06 * (1 - dist / 120)})`;
          ctx.lineWidth = 0.5;
          ctx.stroke();
        }
      }
    }
  }

  function loop() {
    ctx.clearRect(0, 0, W, H);
    drawConnections();
    particles.forEach(p => {
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0 || p.x > W) p.vx *= -1;
      if (p.y < 0 || p.y > H) p.vy *= -1;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${p.color},${p.alpha})`;
      ctx.fill();
    });
    requestAnimationFrame(loop);
  }

  window.addEventListener('resize', () => { resize(); initParticles(); });
  resize();
  initParticles();
  loop();
})();


// ── DOM refs ─────────────────────────────────────────────────
const dropZone       = document.getElementById('drop-zone');
const fileInput      = document.getElementById('file-input');
const btnBrowse      = document.getElementById('btn-browse');
const stateIdle      = document.getElementById('state-idle');
const stateSelected  = document.getElementById('state-selected');
const fileNameDisplay = document.getElementById('file-name-display');
const fileSizeDisplay = document.getElementById('file-size-display');
const btnRemove      = document.getElementById('btn-remove');
const btnSummarize   = document.getElementById('btn-summarize');
const btnLabel       = document.getElementById('btn-label');
const uploadCard     = document.getElementById('upload-card');
const scanOverlay    = document.getElementById('scan-overlay');
const scanLabel      = document.getElementById('scan-label');
const resultSection  = document.getElementById('result-section');
const resultText     = document.getElementById('result-text');
const resultStats    = document.getElementById('result-stats');
const btnCopy        = document.getElementById('btn-copy');
const btnReset       = document.getElementById('btn-reset');
const toast          = document.getElementById('toast');
const toastMsg       = document.getElementById('toast-msg');

const step1 = document.getElementById('step-1');
const step2 = document.getElementById('step-2');
const step3 = document.getElementById('step-3');

let selectedFile = null;


// ── Utility ──────────────────────────────────────────────────
function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function showToast(msg, duration = 4000) {
  toastMsg.textContent = msg;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), duration);
}

function setStepState(el, state) {
  const dot = el.querySelector('.step-dot');
  el.classList.remove('active', 'done');
  dot.classList.remove('active', 'done');
  if (state === 'active') { el.classList.add('active'); dot.classList.add('active'); }
  if (state === 'done')   { el.classList.add('done');   dot.classList.add('done'); }
}

function resetSteps() {
  [step1, step2, step3].forEach(s => setStepState(s, 'idle'));
}


// ── File selection ────────────────────────────────────────────
function selectFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    showToast('Hanya file PDF yang didukung.');
    return;
  }
  if (file.size > 16 * 1024 * 1024) {
    showToast('Ukuran file melebihi batas 16 MB.');
    return;
  }
  selectedFile = file;
  fileNameDisplay.textContent = file.name;
  fileSizeDisplay.textContent = formatBytes(file.size);
  stateIdle.style.display = 'none';
  stateSelected.style.display = 'flex';
}

function clearFile() {
  selectedFile = null;
  fileInput.value = '';
  stateIdle.style.display = 'flex';
  stateSelected.style.display = 'none';
}

btnBrowse.addEventListener('click', (e) => { e.stopPropagation(); fileInput.click(); });
fileInput.addEventListener('change', () => selectFile(fileInput.files[0]));
btnRemove.addEventListener('click', (e) => { e.stopPropagation(); clearFile(); });


// ── Drag & drop ───────────────────────────────────────────────
dropZone.addEventListener('click', () => {
  if (stateIdle.style.display !== 'none') fileInput.click();
});

['dragenter', 'dragover'].forEach(evt => {
  dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    uploadCard.classList.add('drag-over');
  });
});

['dragleave', 'drop'].forEach(evt => {
  dropZone.addEventListener(evt, () => uploadCard.classList.remove('drag-over'));
});

dropZone.addEventListener('drop', (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  selectFile(file);
});


// ── Scan step animation ───────────────────────────────────────
function runScanAnimation() {
  resetSteps();
  scanLabel.textContent = 'Mengekstrak teks dari PDF…';
  setStepState(step1, 'active');

  return new Promise(resolve => {
    setTimeout(() => {
      setStepState(step1, 'done');
      setStepState(step2, 'active');
      scanLabel.textContent = 'Tokenisasi & preprocessing…';
    }, 900);

    setTimeout(() => {
      setStepState(step2, 'done');
      setStepState(step3, 'active');
      scanLabel.textContent = 'Model BART sedang meringkas…';
    }, 2000);

    // resolve saat step 3 selesai (dikontrol oleh response API)
    resolve();
  });
}


// ── Typewriter effect ─────────────────────────────────────────
function typewriter(el, text, speed = 18) {
  el.textContent = '';
  let i = 0;
  return new Promise(resolve => {
    function tick() {
      if (i < text.length) {
        el.textContent += text[i++];
        setTimeout(tick, speed);
      } else {
        resolve();
      }
    }
    tick();
  });
}


// ── Summarize ─────────────────────────────────────────────────
btnSummarize.addEventListener('click', async () => {
  if (!selectedFile) return;

  // show scan overlay
  btnSummarize.disabled = true;
  resultSection.style.display = 'none';
  scanOverlay.style.display = 'flex';
  resetSteps();
  runScanAnimation();

  const formData = new FormData();
  formData.append('file', selectedFile);

  try {
    const res = await fetch('/summarize', {
      method: 'POST',
      body: formData,
    });

    const data = await res.json();

    // step 3 selesai
    setStepState(step3, 'done');
    scanLabel.textContent = 'Selesai!';
    await delay(600);

    if (!res.ok || data.status === 'error') {
      hideScan();
      showToast(data.pesan || 'Terjadi kesalahan pada server.');
      return;
    }

    // populate stats
    resultStats.innerHTML = `
      <span class="stat-chip cyan">${data.jumlah_kata_asli} kata asli</span>
      <span class="stat-chip">${data.jumlah_kata_ringkasan} kata ringkasan</span>
      <span class="stat-chip">${data.rasio_kompresi}% dipadatkan</span>
    `;

    hideScan();
    resultSection.style.display = 'block';
    await typewriter(resultText, data.ringkasan, 20);

  } catch (err) {
    hideScan();
    showToast('Gagal terhubung ke server. Pastikan Flask sudah berjalan.');
    console.error(err);
  } finally {
    btnSummarize.disabled = false;
  }
});

function hideScan() {
  scanOverlay.style.display = 'none';
}

function delay(ms) { return new Promise(r => setTimeout(r, ms)); }


// ── Copy (kompatibel HTTP + IP lokal, tidak butuh HTTPS) ─────
function fallbackCopy(text) {
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  const ok = document.execCommand('copy');
  document.body.removeChild(ta);
  return ok;
}

function showCopySuccess() {
  const orig = btnCopy.innerHTML;
  btnCopy.innerHTML = `
    <svg viewBox="0 0 20 20" fill="none">
      <path d="M5 10l4 4 6-7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    Tersalin!
  `;
  btnCopy.style.color = 'var(--success)';
  btnCopy.style.borderColor = 'rgba(52,211,153,0.3)';
  setTimeout(() => {
    btnCopy.innerHTML = orig;
    btnCopy.style.color = '';
    btnCopy.style.borderColor = '';
  }, 2000);
}

btnCopy.addEventListener('click', async () => {
  const text = resultText.textContent;
  if (!text) return;

  // Coba clipboard API modern dulu (butuh HTTPS atau localhost)
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      showCopySuccess();
      return;
    } catch (_) { /* fallback ke bawah */ }
  }

  // Fallback: execCommand — jalan di HTTP biasa dan akses via IP
  const ok = fallbackCopy(text);
  if (ok) {
    showCopySuccess();
  } else {
    showToast('Tidak bisa menyalin otomatis. Silakan blok teks lalu Ctrl+C.');
  }
});


// ── Reset ─────────────────────────────────────────────────────
btnReset.addEventListener('click', () => {
  resultSection.style.display = 'none';
  resultText.textContent = '';
  resultStats.innerHTML = '';
  clearFile();
  window.scrollTo({ top: 0, behavior: 'smooth' });
});