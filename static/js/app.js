/* StockPulse — terminal client: live quotes, order tickets, watchlist, palette, toasts. */
(function () {
  'use strict';
  const SP = window.SP || {};
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const csrf = () => (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  const nf = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmt = (v) => nf.format(Number(v) || 0);
  const inr = (v) => (Number(v) < 0 ? '-₹' : '₹') + fmt(Math.abs(Number(v) || 0));
  const signed = (v, rupee) => { const n = Number(v) || 0; return (n > 0 ? '+' : n < 0 ? '−' : '') + (rupee ? '₹' : '') + fmt(Math.abs(n)); };
  const pct = (v) => { const n = Number(v) || 0; return (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n).toFixed(2) + '%'; };
  const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'flat');
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  SP.fmt = { fmt, inr, signed, pct, tone, esc };

  async function api(url, opts = {}) {
    const headers = Object.assign({ 'X-Requested-With': 'XMLHttpRequest', 'X-CSRF-Token': csrf() }, opts.headers || {});
    const res = await fetch(url, Object.assign({ credentials: 'same-origin' }, opts, { headers }));
    let data = {};
    try { data = await res.json(); } catch (e) { data = { success: false, message: 'Unexpected server response.' }; }
    if (!res.ok && data.success === undefined) data.success = false;
    return data;
  }
  SP.api = api;

  /* ---------------- toasts ---------------- */
  const ICONS = { success: 'check-circle', danger: 'x-circle', warning: 'exclamation-circle', info: 'info-circle' };
  function toast(message, kind = 'info', ms = 5200) {
    const stack = $('#toastStack');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = 'toast-x ' + kind;
    el.setAttribute('role', kind === 'danger' ? 'alert' : 'status');
    el.innerHTML = `<div class="ti"><i class="bi bi-${ICONS[kind] || ICONS.info}"></i></div><div class="tx"></div><button class="tclose" aria-label="Dismiss">&times;</button>`;
    $('.tx', el).textContent = message;
    // exits the way it entered (to the right), per spatial-consistency
    const dismiss = () => { el.classList.add('leaving'); setTimeout(() => el.parentNode && el.parentNode.removeChild(el), 210); };
    $('.tclose', el).onclick = dismiss;
    stack.appendChild(el);
    setTimeout(dismiss, ms);
  }
  SP.toast = toast;
  try {
    const flashes = JSON.parse(($('#flash-data') || {}).textContent || '[]');
    flashes.forEach(([cat, msg]) => toast(msg, cat === 'error' ? 'danger' : cat));
  } catch (e) { /* ignore */ }

  /* ---------------- theme: follow the OS; an explicit override only when asked ---------------- */
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  SP.isDark = () => { const t = document.documentElement.getAttribute('data-theme'); return t ? t === 'dark' : mq.matches; };
  function setThemeIcon() {
    $$('[data-theme-toggle]').forEach((b) => {
      const i = b.querySelector('i');
      if (i) i.className = SP.isDark() ? 'bi bi-sun' : 'bi bi-moon-stars';
      b.setAttribute('aria-label', SP.isDark() ? 'Use light appearance' : 'Use dark appearance');
    });
  }
  function themeChanged() { setThemeIcon(); document.dispatchEvent(new CustomEvent('sp:theme', { detail: SP.isDark() ? 'dark' : 'light' })); }
  setThemeIcon();
  if (mq.addEventListener) mq.addEventListener('change', themeChanged);
  document.addEventListener('click', (e) => {
    if (!e.target.closest('[data-theme-toggle]')) return;
    const next = SP.isDark() ? 'light' : 'dark';
    const followsSystem = next === (mq.matches ? 'dark' : 'light');
    if (followsSystem) document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', next);
    try { if (followsSystem) localStorage.removeItem('sp-theme'); else localStorage.setItem('sp-theme', next); } catch (err) { /* private mode */ }
    themeChanged();
  });

  /* ---------------- live market stream ---------------- */
  const lastPrice = {};
  $$('[data-ltp]').forEach((el) => { lastPrice[el.dataset.ltp] = parseFloat(el.textContent.replace(/,/g, '')); });
  let since = null;

  function flash(el, dir) {
    el.classList.remove('flash-up', 'flash-down');
    void el.offsetWidth;
    el.classList.add(dir > 0 ? 'flash-up' : 'flash-down');
  }

  function applyQuotes(quotes) {
    Object.entries(quotes).forEach(([id, q]) => {
      const [ltp, chg, chgp, high, low] = q;
      const prev = lastPrice[id];
      const dir = prev === undefined ? 0 : Math.sign(ltp - prev);
      lastPrice[id] = ltp;
      $$(`[data-ltp="${id}"]`).forEach((el) => {
        const txt = fmt(ltp);
        if (el.textContent !== txt) { el.textContent = txt; if (dir) flash(el, dir); }
        if (el.hasAttribute('data-tone-ltp')) el.classList.remove('up', 'down', 'flat'), el.classList.add(tone(chg));
      });
      $$(`[data-chg="${id}"]`).forEach((el) => { el.textContent = signed(chg); });
      $$(`[data-chgp="${id}"]`).forEach((el) => { el.textContent = el.textContent.trim().startsWith('(') ? `(${pct(chgp)})` : pct(chgp); });
      $$(`[data-chg-wrap="${id}"]`).forEach((el) => { el.classList.remove('up', 'down', 'flat'); el.classList.add(tone(chg)); });
      $$(`[data-high="${id}"]`).forEach((el) => { el.textContent = fmt(high); });
      $$(`[data-low="${id}"]`).forEach((el) => { el.textContent = fmt(low); });
      $$(`[data-order][data-stock-id="${id}"]`).forEach((el) => { el.dataset.price = ltp; });
      $$(`form.ticket input[name="stock_id"]`).forEach((inp) => {
        if (inp.value === id) { const f = inp.form; f.dataset.ltp = ltp; updateEstimate(f); }
      });
    });
    recomputeHoldings();
  }

  function recomputeHoldings() {
    const rows = $$('tr[data-holding]');
    if (!rows.length) return;
    let inv = 0, cur = 0, day = 0;
    rows.forEach((tr) => {
      const id = tr.dataset.stock, qty = +tr.dataset.qty, avg = +tr.dataset.avg, prevClose = +tr.dataset.prev;
      const ltp = lastPrice[id] ?? +tr.dataset.ltp;
      const value = qty * ltp, cost = qty * avg, pnl = value - cost, dpnl = qty * (ltp - prevClose);
      inv += cost; cur += value; day += dpnl;
      const set = (sel, text, t) => { const el = $(sel, tr); if (el) { el.textContent = text; if (t !== undefined) { el.classList.remove('up', 'down', 'flat'); el.classList.add(tone(t)); } } };
      set('[data-cv]', fmt(value));
      set('[data-pnl]', signed(pnl), pnl);
      set('[data-pnlp]', pct(cost ? (pnl * 100) / cost : 0), pnl);
      set('[data-daypnl]', signed(dpnl), dpnl);
    });
    const totals = { invested: inv, current: cur, pnl: cur - inv, pnlp: inv ? ((cur - inv) * 100) / inv : 0, day };
    $$('[data-hold-total]').forEach((el) => {
      const k = el.dataset.holdTotal, v = totals[k];
      el.textContent = k === 'pnlp' ? pct(v) : (k === 'pnl' || k === 'day') ? signed(v) : fmt(v);
      if (['pnl', 'pnlp', 'day'].includes(k)) { el.classList.remove('up', 'down', 'flat'); el.classList.add(tone(v)); }
    });
  }

  function applyPortfolio(p) {
    $$('[data-pf]').forEach((el) => {
      const k = el.dataset.pf, v = p[k];
      if (v === undefined) return;
      if (k.endsWith('percent')) el.textContent = pct(v);
      else if (k.includes('pnl')) el.textContent = signed(v, true);
      else el.textContent = inr(v);
      if (k.includes('pnl')) { el.classList.remove('up', 'down', 'flat'); el.classList.add(tone(v)); }
    });
    $$('[data-cash]').forEach((el) => { el.textContent = inr(p.cash_balance); });
    $$('form.ticket').forEach((f) => { f.dataset.avail = p.cash_balance; updateEstimate(f); });
  }

  function applyMarket(m, idx) {
    $$('[data-market-status]').forEach((el) => {
      el.classList.toggle('closed', m.status !== 'OPEN');
      const lbl = $('[data-market-label]', el);
      if (lbl) lbl.textContent = m.status === 'OPEN' ? 'MARKET OPEN' : 'MARKET CLOSED';
    });
    if (idx) {
      $$('[data-index-value]').forEach((el) => { el.textContent = fmt(idx.value); });
      $$('[data-index-chg]').forEach((el) => {
        el.textContent = `${signed(idx.change)} (${pct(idx.change_percent)})`;
        el.classList.remove('up', 'down', 'flat'); el.classList.add(tone(idx.change));
      });
    }
  }

  function applyNotifications(n) {
    if (!n) return;
    (n.alerts || []).forEach((a) => toast(`Price alert: ${a.symbol} is ${a.alert_condition === 'ABOVE' ? 'above' : 'below'} ₹${fmt(a.target_price)} — now ₹${fmt(a.triggered_price)}`, 'warning', 9000));
    (n.orders || []).forEach((o) => {
      if (o.status === 'EXECUTED') toast(`Limit order #${o.order_id} executed: ${o.order_side} ${o.quantity} ${o.symbol} @ ₹${fmt(o.executed_price)}`, 'success', 9000);
      else toast(`Limit order #${o.order_id} rejected: ${o.status_reason || ''}`, 'danger', 9000);
    });
  }

  let polling = false;
  async function poll() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const url = SP.liveUrl + (since ? `?since=${encodeURIComponent(since)}` : '');
      const res = await fetch(url, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!res.ok) return;
      const d = await res.json();
      applyMarket(d.market, d.index);
      applyQuotes(d.quotes || {});
      if (d.portfolio) applyPortfolio(d.portfolio);
      if (since) applyNotifications(d.notifications);
      since = d.server_time;
      $$('[data-unread]').forEach((el) => { el.textContent = d.unread_alerts || 0; el.hidden = !d.unread_alerts; });
      $$('[data-last-update]').forEach((el) => { el.textContent = 'updated ' + d.server_time.slice(11); });
      document.dispatchEvent(new CustomEvent('sp:live', { detail: d }));
    } catch (e) { /* offline: try again next tick */ } finally { polling = false; }
  }
  if (SP.liveUrl && !document.body.classList.contains('no-live')) {
    poll();
    setInterval(poll, 4000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
  }

  /* ---------------- order tickets ---------------- */
  function brokerage(gross) { return Math.min(SP.brokerageCap, Math.round(gross * SP.brokerageRate * 100) / 100); }

  function updateEstimate(form) {
    const side = form.side.value, type = form.order_type.value;
    const qty = Math.max(0, parseInt(form.quantity.value, 10) || 0);
    const price = type === 'LIMIT' ? (parseFloat(form.limit_price.value) || 0) : (parseFloat(form.dataset.ltp) || 0);
    const gross = qty * price, ch = brokerage(gross), net = side === 'BUY' ? gross + ch : gross - ch;
    const set = (sel, v) => { const el = $(sel, form); if (el) el.textContent = v; };
    set('[data-est-gross]', inr(gross));
    set('[data-est-charges]', inr(ch));
    set('[data-est-net]', inr(net));
    set('[data-est-label]', side === 'BUY' ? 'Required (incl. charges)' : 'You receive (after charges)');
    const err = $('[data-t-error]', form);
    let msg = '';
    if (side === 'BUY' && form.dataset.avail && net > parseFloat(form.dataset.avail)) msg = 'Insufficient funds for this order.';
    if (side === 'SELL' && qty > (parseInt(form.dataset.held, 10) || 0)) msg = `You hold ${form.dataset.held || 0} share(s).`;
    if (err) { err.textContent = msg; err.classList.toggle('d-none', !msg); }
  }

  function setSide(form, side) {
    form.side.value = side;
    form.classList.toggle('sell', side === 'SELL');
    $$('[data-side]', form).forEach((b) => b.classList.toggle('on', b.dataset.side === side));
    const submit = $('[data-t-submit]', form);
    if (submit) { submit.className = `btn btn-lg w-100 mt-3 ${side === 'BUY' ? 'btn-buy' : 'btn-sell'}`; submit.textContent = side === 'BUY' ? 'Buy' : 'Sell'; }
    updateEstimate(form);
  }

  function setType(form, type) {
    form.order_type.value = type;
    $$('[data-type]', form).forEach((b) => b.classList.toggle('on', b.dataset.type === type));
    const lp = form.limit_price;
    lp.disabled = type !== 'LIMIT';
    if (type === 'LIMIT' && !lp.value) lp.value = (parseFloat(form.dataset.ltp) || 0).toFixed(2);
    if (type !== 'LIMIT') lp.value = '';
    const hint = $('[data-price-hint]', form);
    if (hint) hint.textContent = type === 'LIMIT' ? '(limit)' : '(market)';
    updateEstimate(form);
  }

  function renderTrace(trace, ms, outcome) {
    if (!trace || !trace.length) return '';
    const kw = (s) => esc(s).replace(/\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|VALUES|SET|WHERE|FROM|FOR UPDATE|AND|BEGIN IMMEDIATE TRANSACTION|START TRANSACTION|COMMIT|ROLLBACK TO SAVEPOINT|ROLLBACK|SAVEPOINT)\b/g, '<span class="kw">$1</span>');
    const lines = trace.map((t, i) => `<div class="trace-line ${t.kind}"><span class="n">${i + 1}</span><span class="sql">${kw(t.sql)}</span><span class="ms">${(t.kind === 'stmt' || t.kind === 'error') && t.ms ? t.ms.toFixed(2) + ' ms' : ''}</span></div>`).join('');
    return `<details class="mt-3" open><summary class="fs-12 fw-600 mb-2" style="cursor:pointer"><i class="bi bi-database-gear"></i> SQL transaction trace · ${trace.length} statements · ${ms} ms · <span class="${outcome === 'COMMIT' ? 'up' : 'down'}">${outcome}</span></summary><div class="trace">${lines}</div></details>`;
  }
  SP.renderTrace = renderTrace;

  function resultHTML(d) {
    const ok = d.success, pending = d.status === 'PENDING';
    const icon = ok ? (pending ? 'hourglass-split' : 'check-circle-fill') : 'x-octagon-fill';
    const cls = ok ? (pending ? 'text-warn' : 'up') : 'down';
    const fill = d.fill ? `<div class="est mt-3">
        <div class="row-line"><span>Executed price</span><span class="num">${inr(d.fill.price)}</span></div>
        <div class="row-line"><span>Gross value</span><span class="num">${inr(d.fill.gross)}</span></div>
        <div class="row-line"><span>Charges</span><span class="num">${inr(d.fill.charges)}</span></div>
        ${d.fill.realized_pnl !== null && d.fill.realized_pnl !== undefined ? `<div class="row-line"><span>Realised P&amp;L</span><span class="num ${tone(d.fill.realized_pnl)}">${signed(d.fill.realized_pnl, true)}</span></div>` : ''}
        <div class="row-line total"><span>Cash balance now</span><span class="num">${inr(d.fill.cash_after)}</span></div></div>` : '';
    return `<div class="text-center pt-2"><i class="bi bi-${icon} ${cls}" style="font-size:38px"></i>
      <div class="fw-700 fs-15 mt-1">${ok ? (pending ? 'Order placed' : 'Order executed') : 'Order rejected'} <span class="status ${d.status || 'REJECTED'} ms-1">${esc(d.status || 'REJECTED')}</span></div>
      <div class="muted fs-13 mt-1">${esc(d.message || '')}</div>${d.order_id ? `<div class="fs-11 text-faint mt-1">Order #${d.order_id}</div>` : ''}</div>
      ${fill}${renderTrace(d.trace, d.trace_ms, d.outcome)}`;
  }

  async function submitTicket(form, resultBox) {
    const btn = $('[data-t-submit]', form);
    btn.disabled = true;
    const label = btn.textContent;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Placing…';
    const body = new FormData(form);
    if (form.order_type.value !== 'LIMIT') body.delete('limit_price');
    const d = await api(SP.orderUrl, { method: 'POST', body });
    btn.disabled = false;
    btn.textContent = label;
    if (resultBox) {
      resultBox.innerHTML = resultHTML(d) + `<div class="d-flex gap-2 mt-3"><button class="btn btn-soft flex-fill" data-ticket-again>New order</button>
        <a class="btn btn-primary flex-fill" href="/orders?tab=${d.status === 'PENDING' ? 'OPEN' : 'HISTORY'}">View orders</a></div>`;
      resultBox.classList.remove('d-none');
      if (form.closest('.modal')) form.classList.add('d-none');
    }
    toast(d.message || (d.success ? 'Order placed.' : 'Order failed.'), d.success ? (d.status === 'PENDING' ? 'info' : 'success') : 'danger');
    if (d.success && d.fill) {
      const held = parseInt(form.dataset.held, 10) || 0;
      form.dataset.held = d.side === 'BUY' ? held + d.quantity : held - d.quantity;
      updateHeldLabel(form);
      poll();
    }
    document.dispatchEvent(new CustomEvent('sp:order', { detail: d }));
  }

  function updateHeldLabel(form) {
    const el = $('[data-t-held]', form);
    if (el) el.textContent = `Holding: ${form.dataset.held || 0} sh`;
  }

  function wireTicket(form, resultBox) {
    if (form.dataset.wired) return;
    form.dataset.wired = '1';
    form.addEventListener('click', (e) => {
      const s = e.target.closest('[data-side]'); if (s) { setSide(form, s.dataset.side); return; }
      const t = e.target.closest('[data-type]'); if (t) { setType(form, t.dataset.type); return; }
      const st = e.target.closest('[data-qty-step]');
      if (st) { const q = form.quantity; q.value = Math.max(1, (parseInt(q.value, 10) || 0) + parseInt(st.dataset.qtyStep, 10)); updateEstimate(form); }
    });
    form.addEventListener('input', () => updateEstimate(form));
    form.addEventListener('submit', (e) => { e.preventDefault(); submitTicket(form, resultBox); });
    if (resultBox) {
      resultBox.addEventListener('click', (e) => {
        if (e.target.closest('[data-ticket-again]')) { resultBox.classList.add('d-none'); form.classList.remove('d-none'); }
      });
    }
    updateHeldLabel(form);
    setSide(form, form.side.value || 'BUY');
  }

  // inline tickets (stock page)
  $$('form.ticket[data-inline]').forEach((f) => wireTicket(f, $(f.dataset.result)));

  // modal ticket
  const modalEl = $('#orderModal');
  const modalForm = $('#orderForm');
  const modalResult = $('#orderResult');
  if (modalForm) wireTicket(modalForm, modalResult);
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-order]');
    if (!b) return;
    e.preventDefault();
    e.stopPropagation();
    if (!SP.isInvestor) { window.location.href = '/login?next=' + encodeURIComponent(location.pathname); return; }
    openOrder(b.dataset.stockId, b.dataset.symbol, b.dataset.price, b.dataset.held, b.dataset.order);
  });

  function openOrder(stockId, symbol, price, held, side) {
    if (!modalForm) return;
    modalForm.classList.remove('d-none');
    modalResult.classList.add('d-none');
    modalForm.stock_id.value = stockId;
    modalForm.dataset.ltp = price;
    modalForm.dataset.held = held || 0;
    $('[data-t-symbol]', modalForm).textContent = symbol;
    const ltpEl = $('[data-t-ltp]', modalForm);
    ltpEl.dataset.ltp = stockId;
    ltpEl.textContent = fmt(price);
    lastPrice[stockId] = lastPrice[stockId] ?? parseFloat(price);
    modalForm.quantity.value = 1;
    setType(modalForm, 'MARKET');
    setSide(modalForm, side || 'BUY');
    updateHeldLabel(modalForm);
    bootstrap.Modal.getOrCreateInstance(modalEl).show();
    setTimeout(() => modalForm.quantity.select(), 250);
  }
  SP.openOrder = openOrder;
  const cashText = ($('[data-cash]') || {}).textContent;
  if (cashText) $$('form.ticket').forEach((f) => { f.dataset.avail = parseFloat(cashText.replace(/[₹,]/g, '')) || 0; updateEstimate(f); });

  /* ---------------- watchlist ---------------- */
  document.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-watch-toggle]');
    if (!b) return;
    e.preventDefault();
    e.stopPropagation();
    if (!SP.isInvestor) { window.location.href = '/login'; return; }
    const d = await api(SP.toggleWatchUrl + b.dataset.watchToggle, { method: 'POST' });
    if (b.hasAttribute('data-remove-row') && !d.in_watchlist) { const row = b.closest('.wl-item, tr'); if (row) row.remove(); }
    const i = b.querySelector('i');
    if (i && !b.hasAttribute('data-remove-row')) { i.className = d.in_watchlist ? 'bi bi-star-fill text-warn' : 'bi bi-star'; }
    if (b.dataset.label !== undefined) b.lastChild.textContent = d.in_watchlist ? ' Watching' : ' Watch';
    toast(d.message || 'Updated', d.success ? 'success' : 'info', 2500);
  });

  document.addEventListener('click', (e) => {
    const row = e.target.closest('.wl-item[data-href]');
    if (row && !e.target.closest('button, a')) window.location.href = row.dataset.href;
  });

  /* ---------------- stock search (rail + palette) ---------------- */
  let searchTimer;
  function searchStocks(q) {
    return fetch(SP.searchUrl + '?q=' + encodeURIComponent(q), { credentials: 'same-origin' }).then((r) => r.json()).catch(() => []);
  }
  function resultRow(s) {
    return `<div class="sym-logo">${esc(s.symbol.slice(0, 2))}</div>
      <div class="flex-fill"><div class="fw-600">${esc(s.symbol)}</div><div class="fs-11 muted">${esc(s.company_name)} · ${esc(s.sector)}</div></div>
      <div class="text-end"><div class="num fw-600">${fmt(s.current_price)}</div><div class="num fs-11 ${tone(s.day_change_percent)}">${pct(s.day_change_percent)}</div></div>`;
  }

  const railInput = $('#railSearch'), railResults = $('#railResults');
  if (railInput) {
    railInput.addEventListener('input', () => {
      clearTimeout(searchTimer);
      const q = railInput.value.trim();
      if (!q) { railResults.classList.remove('show'); return; }
      searchTimer = setTimeout(async () => {
        const rows = await searchStocks(q);
        railResults.innerHTML = rows.length ? rows.map((s) => `<div class="item" data-add="${s.stock_id}">${resultRow(s)}
          <button class="btn btn-soft btn-sm ms-1" data-add-btn="${s.stock_id}" title="Add to watchlist"><i class="bi bi-plus-lg"></i></button></div>`).join('')
          : '<div class="p-3 muted fs-12">No matches</div>';
        railResults.classList.add('show');
      }, 180);
    });
    railResults.addEventListener('click', async (e) => {
      const add = e.target.closest('[data-add-btn]');
      const item = e.target.closest('[data-add]');
      if (add) {
        const d = await api('/watchlist/add/' + add.dataset.addBtn, { method: 'POST' });
        toast(d.message, d.success ? 'success' : 'info', 2500);
        if (d.success) setTimeout(() => location.reload(), 400);
      } else if (item) { window.location.href = SP.stockUrl + item.dataset.add; }
    });
    document.addEventListener('click', (e) => { if (!e.target.closest('.rail-search')) railResults.classList.remove('show'); });
  }

  const palEl = $('#paletteModal'), palInput = $('#paletteInput'), palList = $('#paletteList');
  let palRows = [], palIdx = 0;
  function renderPalette() {
    palList.innerHTML = palRows.length ? palRows.map((s, i) => `<div class="palette-item ${i === palIdx ? 'active' : ''}" data-i="${i}">${resultRow(s)}</div>`).join('')
      : '<div class="p-4 text-center muted">No matching stocks</div>';
  }
  async function refreshPalette() { palRows = await searchStocks(palInput.value.trim()); palIdx = 0; renderPalette(); }
  function openPalette() { if (!palEl) return; bootstrap.Modal.getOrCreateInstance(palEl).show(); palInput.value = ''; refreshPalette(); setTimeout(() => palInput.focus(), 200); }
  if (palEl) {
    palInput.addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(refreshPalette, 150); });
    palInput.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { palIdx = Math.min(palRows.length - 1, palIdx + 1); renderPalette(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { palIdx = Math.max(0, palIdx - 1); renderPalette(); e.preventDefault(); }
      else if (e.key === 'Enter' && palRows[palIdx]) { window.location.href = SP.stockUrl + palRows[palIdx].stock_id; }
      else if ((e.key === 'b' || e.key === 's' || e.key === 'B' || e.key === 'S') && SP.isInvestor && palRows[palIdx] && !palInput.value.trim()) {
        const s = palRows[palIdx]; bootstrap.Modal.getInstance(palEl).hide();
        openOrder(s.stock_id, s.symbol, s.current_price, 0, e.key.toUpperCase() === 'B' ? 'BUY' : 'SELL'); e.preventDefault();
      }
    });
    palList.addEventListener('click', (e) => { const it = e.target.closest('[data-i]'); if (it) window.location.href = SP.stockUrl + palRows[+it.dataset.i].stock_id; });
  }
  $$('[data-open-palette]').forEach((el) => el.addEventListener('click', openPalette));
  document.addEventListener('keydown', (e) => {
    const typing = /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
    else if (e.key === '/' && !typing) { e.preventDefault(); openPalette(); }
  });

  /* ---------------- misc ---------------- */
  document.addEventListener('submit', (e) => {
    const f = e.target.closest('form[data-confirm]');
    if (f && !window.confirm(f.dataset.confirm)) e.preventDefault();
  });
  $$('[data-bs-toggle="tooltip"]').forEach((el) => new bootstrap.Tooltip(el));
  const sideToggle = $('[data-side-toggle]');
  if (sideToggle) sideToggle.addEventListener('click', () => $('.admin-side').classList.toggle('open'));
})();
