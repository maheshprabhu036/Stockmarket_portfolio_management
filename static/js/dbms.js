/* Data platform: data model (Mermaid), query console, transaction health checks. */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const post = (url, body) => SP.api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  function grid(res) {
    if (!res.columns || !res.columns.length) return '<div class="muted p-3">Statement returned no columns.</div>';
    const head = res.columns.map((c) => `<th>${esc(c)}</th>`).join('');
    const body = res.rows.map((r) => '<tr>' + r.map((v) => v === null ? '<td class="null">NULL</td>' : `<td>${esc(v)}</td>`).join('') + '</tr>').join('');
    return `<div class="result-grid"><table class="tbl"><thead><tr>${head}</tr></thead><tbody>${body || `<tr><td colspan="${res.columns.length}" class="text-center muted p-3">0 rows — the condition matched nothing (for integrity checks, that's a pass ✓)</td></tr>`}</tbody></table></div>`;
  }

  /* ---------- Shared Chen ER SVG builder ---------- */
  function buildChenSVG(chenData, dark, opts) {
        opts = opts || {};
        const showAttrs = opts.showAttrs !== false;
        const ents = chenData.entities;
        const rels = chenData.relationships;

        const bg = dark ? '#16191E' : '#FFFFFF';
        const entityFill = dark ? '#1E3A5F' : '#EBF4FF';
        const entityStroke = dark ? '#60A5FA' : '#1D4ED8';
        const relFill = dark ? '#3B2516' : '#FFF7ED';
        const relStroke = dark ? '#FB923C' : '#C2410C';
        const attrFill = dark ? '#1F2937' : '#F8FAFC';
        const attrStroke = dark ? '#A78BFA' : '#6D28D9';
        const derivedFill = dark ? '#132A24' : '#ECFDF5';
        const derivedStroke = dark ? '#34D399' : '#047857';
        const pkFill = dark ? '#331D2C' : '#FEF2F2';
        const pkStroke = dark ? '#F87171' : '#B91C1C';
        const textColor = dark ? '#F1F5F9' : '#0F172A';
        const subTextColor = dark ? '#94A3B8' : '#475569';
        const lineColor = dark ? '#64748B' : '#475569';
        const totalLineColor = dark ? '#60A5FA' : '#1D4ED8';

        const W = 3400, H = 2240;

        // 3x3 Member-Segregated Grid Layout (zero crossings, explicit orthogonal & loop branches)
        // Col 1 (Member 1): Fund_Transactions (top), Users (mid-right), Audit_Log (bottom)
        // Col 2 (Member 3): Transactions (top), Orders (mid), Portfolio Associative Entity (bottom)
        // Col 3 (Member 2): Price_Alerts (top), Stocks (mid), Stock_Price_History (bottom)
        const layout = {
          Fund_Transactions:   { x: 520,  y: 450,  fan: [150, 260],  r: [135, 220] },
          Users:               { x: 860,  y: 1080, fan: [-68, -36],  r: [140, 215], fan2: [55, 88] },
          Audit_Log:           { x: 520,  y: 1710, fan: [110, 235],  r: [145, 235] },
          Transactions:        { x: 1760, y: 470,  fan: [-68, 12],   r: [145, 235] },
          Orders:              { x: 1760, y: 1080, fan: [32, 148],   r: [135, 220] },
          Price_Alerts:        { x: 2760, y: 470,  fan: [-22, 48],   r: [150, 235] },
          Stocks:              { x: 2760, y: 1080, fan: [-55, 55],   r: [165, 285] },
          Stock_Price_History: { x: 2760, y: 1710, fan: [-25, 115],  r: [145, 235] },
        };

        const relLayout = {
          Fund_Transactions_reference_id: { x: 1140, y: 450 },
          Fund_Transactions_user_id:      { x: 690,  y: 765 },
          Users_role_assigned_by:         { x: 430,  y: 1080 },
          Audit_Log_acting_user_id:       { x: 590,  y: 1395 },
          Audit_Log_affected_user_id:     { x: 770,  y: 1445 },
          Transactions_user_id:           { x: 1310, y: 775 },
          Orders_user_id:                 { x: 1310, y: 1080 },
          Transactions_order_id:          { x: 1760, y: 775 },
          Transactions_stock_id:          { x: 2260, y: 775 },
          Orders_stock_id:                { x: 2260, y: 1080 },
          Price_Alerts_user_id:           { x: 1760, y: 205 },
          Price_Alerts_stock_id:          { x: 2760, y: 775 },
          Portfolio:                      { x: 1760, y: 1710 },
          Stock_Price_History_stock_id:   { x: 2760, y: 1395 },
        };

        const entPos = {};
        let fallbackIdx = 0;
        ents.forEach((e) => {
          if (layout[e.name]) {
            entPos[e.name] = Object.assign({ name: e.name }, layout[e.name]);
          } else {
            entPos[e.name] = { x: 300 + (fallbackIdx % 5) * 550, y: 2100, fan: [45, 135], r: [120, 190] };
            fallbackIdx++;
          }
        });

        const parts = [];
        parts.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;background:${bg};font-family:system-ui,-apple-system,sans-serif">`);

        // Title header inside diagram
        parts.push(`<text x="${W / 2}" y="48" fill="${textColor}" font-size="32" font-weight="700" text-anchor="middle">StockPulse — Conceptual &amp; Branched ER Diagram (Chen / EER Notation)</text>`);
        parts.push(`<text x="${W / 2}" y="78" fill="${subTextColor}" font-size="17" text-anchor="middle">9 Normalized Relations (3 per Team Member) · 15 Foreign Keys · Orthogonal Branches, Self-FK Loop &amp; Portfolio Associative Entity</text>`);

        // Subtle 3-Member Ownership Zones
        const zoneBorder = dark ? '#334155' : '#CBD5E1';
        const zoneBg1 = dark ? 'rgba(59,130,246,0.04)' : 'rgba(59,130,246,0.025)';
        const zoneBg2 = dark ? 'rgba(16,185,129,0.04)' : 'rgba(16,185,129,0.025)';
        const zoneBg3 = dark ? 'rgba(249,115,22,0.04)' : 'rgba(249,115,22,0.025)';
        [
          { m: 1, x: 60,   y: 120, w: 980,  h: 1995, bg: zoneBg1, title: 'MEMBER 1 · Identity, Security & Cash Ledger (Users, Audit_Log, Fund_Transactions)' },
          { m: 3, x: 1120, y: 275, w: 1120, h: 1840, bg: zoneBg3, title: 'MEMBER 3 · Trading Engine & Portfolio (Orders, Transactions, Portfolio)' },
          { m: 2, x: 2320, y: 275, w: 1020, h: 1840, bg: zoneBg2, title: 'MEMBER 2 · Market, History & Alerts (Stocks, History, Price_Alerts)' },
        ].forEach((z) => {
          parts.push(`<g class="er-zone" data-member="${z.m}">`);
          parts.push(`<rect x="${z.x}" y="${z.y}" width="${z.w}" height="${z.h}" rx="18" fill="${z.bg}" stroke="${zoneBorder}" stroke-width="1.6" stroke-dasharray="8,6"/>`);
          parts.push(`<text x="${z.x + 22}" y="${z.y + 28}" fill="${subTextColor}" font-size="13.5" font-weight="700">${esc(z.title)}</text>`);
          parts.push(`</g>`);
        });

        function drawEdge(x1, y1, x2, y2, isTotal) {
          if (isTotal) {
            parts.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${totalLineColor}" stroke-width="5.5" stroke-linecap="round"/>`);
            parts.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${bg}" stroke-width="2" stroke-linecap="round"/>`);
          } else {
            parts.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${lineColor}" stroke-width="1.9"/>`);
          }
        }

        function drawPath(d, isTotal) {
          if (isTotal) {
            parts.push(`<path d="${d}" fill="none" stroke="${totalLineColor}" stroke-width="5.5" stroke-linejoin="round" stroke-linecap="round"/>`);
            parts.push(`<path d="${d}" fill="none" stroke="${bg}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
          } else {
            parts.push(`<path d="${d}" fill="none" stroke="${lineColor}" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>`);
          }
        }

        function drawCardPill(x, y, text) {
          const r = text.length > 2 ? 18 : 15;
          parts.push(`<circle cx="${x}" cy="${y}" r="${r}" fill="${bg}" stroke="${lineColor}" stroke-width="1.5"/>`);
          parts.push(`<text x="${x}" y="${y + 5}" fill="${textColor}" font-size="13.5" font-weight="700" text-anchor="middle">${esc(text)}</text>`);
        }

        // Helper to draw non-overlapping attribute ovals
        function drawAttrs(cx, cy, attrs, cfg, owner) {
          if (!showAttrs || !attrs || !attrs.length) return;
          const nodes = [];
          const splitIdx = cfg.fan2 ? Math.ceil(attrs.length * 0.5) : attrs.length;
          attrs.forEach((attr, i) => {
            const useFan2 = cfg.fan2 && i >= splitIdx;
            const range = useFan2 ? cfg.fan2 : (cfg.fan || [-140, -40]);
            const idxInFan = useFan2 ? (i - splitIdx) : i;
            const countInFan = useFan2 ? (attrs.length - splitIdx) : splitIdx;
            const a0 = range[0] * Math.PI / 180, a1 = range[1] * Math.PI / 180;
            const ang = countInFan > 1 ? a0 + ((a1 - a0) * idxInFan) / (countInFan - 1) : (a0 + a1) / 2;
            const dist = (i % 2 === 0 ? cfg.r[0] : cfg.r[1]) + (countInFan > 7 ? 18 : 0);
            const rx = Math.max(attr.name.length * 4.4 + 14, 38);
            const ry = 15.5;
            nodes.push({
              attr, rx, ry,
              x: cx + dist * Math.cos(ang),
              y: cy + dist * Math.sin(ang),
            });
          });

          for (let iter = 0; iter < 40; iter++) {
            for (let i = 0; i < nodes.length; i++) {
              for (let j = i + 1; j < nodes.length; j++) {
                const a = nodes[i], b = nodes[j];
                const minDx = a.rx + b.rx + 12;
                const minDy = a.ry + b.ry + 10;
                const dx = b.x - a.x, dy = b.y - a.y;
                if (Math.abs(dx) < minDx && Math.abs(dy) < minDy) {
                  const pushX = (minDx - Math.abs(dx)) * 0.35 * (dx >= 0 ? 1 : -1 || 1);
                  const pushY = (minDy - Math.abs(dy)) * 0.35 * (dy >= 0 ? 1 : -1 || 1);
                  if (Math.abs(dx) / minDx > Math.abs(dy) / minDy) {
                    a.x -= pushX; b.x += pushX;
                  } else {
                    a.y -= pushY; b.y += pushY;
                  }
                }
              }
            }
          }

          parts.push(`<g class="er-attrs" data-owner="${esc(owner || '')}">`);
          nodes.forEach((n) => {
            const a = n.attr;
            const fill = a.is_pk ? pkFill : (a.is_derived ? derivedFill : attrFill);
            const stroke = a.is_pk ? pkStroke : (a.is_derived ? derivedStroke : attrStroke);
            const dash = a.is_derived ? '5,3' : 'none';
            parts.push(`<line x1="${cx}" y1="${cy}" x2="${n.x}" y2="${n.y}" stroke="${lineColor}" stroke-width="1.2" stroke-dasharray="${a.is_derived ? '4,3' : 'none'}"/>`);
            parts.push(`<ellipse cx="${n.x}" cy="${n.y}" rx="${n.rx}" ry="${n.ry}" fill="${fill}" stroke="${stroke}" stroke-width="1.6" stroke-dasharray="${dash}"/>`);
            const label = a.is_unique ? `${a.name} (UK)` : a.name;
            const deco = a.is_pk ? ' text-decoration="underline" font-weight="700"' : '';
            parts.push(`<text x="${n.x}" y="${n.y + 4}" fill="${textColor}" font-size="11.5"${deco} text-anchor="middle">${esc(label)}</text>`);
          });
          parts.push(`</g>`);
        }

        // --- 1. Draw Relationships (behind entities)
        rels.forEach((rel) => {
          const e1 = rel.entities[0].name, e2 = rel.entities[1].name;
          const pos1 = entPos[e1];
          const pos2 = entPos[e2];
          if (!pos1 || !pos2) return;
          const rPos = relLayout[rel.id] || { x: (pos1.x + pos2.x) / 2, y: (pos1.y + pos2.y) / 2 };

          parts.push(`<g class="er-edge" data-rel="${esc(rel.id)}" data-e1="${esc(e1)}" data-e2="${esc(e2)}">`);
          if (rel.self_ref) {
            const ux = pos1.x - 70, uyTop = pos1.y - 16, uyBot = pos1.y + 16;
            drawPath(`M ${rPos.x} ${rPos.y - 45} L ${rPos.x} ${pos1.y - 85} L ${ux} ${pos1.y - 85} L ${ux} ${uyTop}`, false);
            drawPath(`M ${rPos.x} ${rPos.y + 45} L ${rPos.x} ${pos1.y + 85} L ${ux} ${pos1.y + 85} L ${ux} ${uyBot}`, false);
            drawCardPill((rPos.x + ux) / 2, pos1.y - 85, rel.entities[0].cardinality);
            drawCardPill((rPos.x + ux) / 2, pos1.y + 85, rel.entities[1].cardinality);
          } else if (rel.id === 'Price_Alerts_user_id') {
            drawPath(`M ${pos1.x - 18} ${pos1.y} L ${pos1.x - 18} 195 L ${rPos.x} 195`, false);
            drawPath(`M ${rPos.x} 195 L ${pos2.x} 195 L ${pos2.x} ${pos2.y}`, true);
            drawCardPill(pos1.x - 18, 290, '1');
            drawCardPill(pos2.x, 365, 'N');
          } else if (rel.id === 'Audit_Log_acting_user_id') {
            drawPath(`M ${pos2.x + 40} ${pos2.y} L ${rPos.x} ${rPos.y} L ${pos1.x - 45} ${pos1.y + 18}`, false);
            drawCardPill((pos2.x + 40 + rPos.x) / 2, (pos2.y + rPos.y) / 2, 'N');
            drawCardPill((rPos.x + pos1.x - 45) / 2, (rPos.y + pos1.y + 18) / 2, '1');
          } else if (rel.id === 'Audit_Log_affected_user_id') {
            drawPath(`M ${pos2.x + 65} ${pos2.y} L ${rPos.x} ${rPos.y} L ${pos1.x - 15} ${pos1.y + 22}`, false);
            drawCardPill((pos2.x + 65 + rPos.x) / 2, (pos2.y + rPos.y) / 2, 'N');
            drawCardPill((rPos.x + pos1.x - 15) / 2, (rPos.y + pos1.y + 22) / 2, '1');
          } else if (rel.id === 'Portfolio') {
            drawPath(`M ${pos1.x + 45} ${pos1.y + 22} L ${rPos.x - 115} ${rPos.y}`, true);
            drawPath(`M ${rPos.x + 115} ${rPos.y} L ${pos2.x - 45} ${pos2.y + 22}`, true);
            drawCardPill((pos1.x + 45 + rPos.x - 115) / 2, (pos1.y + 22 + rPos.y) / 2, 'M');
            drawCardPill((rPos.x + 115 + pos2.x - 45) / 2, (rPos.y + pos2.y + 22) / 2, 'N');
          } else {
            rel.entities.forEach((ent, idx) => {
              const ep = entPos[ent.name];
              if (!ep) return;
              drawEdge(rPos.x, rPos.y, ep.x, ep.y, ent.participation === 'total');
              const cardText = (rel.id === 'Transactions_order_id' && idx === 1) ? '0..1' : ent.cardinality;
              drawCardPill(rPos.x + (ep.x - rPos.x) * 0.48, rPos.y + (ep.y - rPos.y) * 0.48, cardText);
            });
          }
          parts.push(`</g>`);

          if (rel.attrs && rel.attrs.length) {
            drawAttrs(rPos.x, rPos.y, rel.attrs, { fan: [32, 148], r: [138, 205] }, rel.id);
          }

          if (rel.id === 'Portfolio') {
            const bw = 240, bh = 114;
            parts.push(`<g class="er-node er-entity" data-entity="Portfolio" data-rel="Portfolio" data-e1="${esc(e1)}" data-e2="${esc(e2)}">`);
            parts.push(`<rect x="${rPos.x - bw / 2}" y="${rPos.y - bh / 2}" width="${bw}" height="${bh}" fill="${entityFill}" stroke="${entityStroke}" stroke-width="2.6" rx="6"/>`);
            parts.push(`<polygon points="${rPos.x},${rPos.y - bh / 2 + 6} ${rPos.x + bw / 2 - 8},${rPos.y} ${rPos.x},${rPos.y + bh / 2 - 6} ${rPos.x - bw / 2 + 8},${rPos.y}" fill="${relFill}" stroke="${relStroke}" stroke-width="2"/>`);
            parts.push(`<text x="${rPos.x}" y="${rPos.y - 6}" fill="${textColor}" font-size="14.5" font-weight="700" text-anchor="middle">PORTFOLIO</text>`);
            parts.push(`<text x="${rPos.x}" y="${rPos.y + 11}" fill="${subTextColor}" font-size="11.5" font-weight="600" text-anchor="middle">Holds / Watches (M:N)</text>`);
            parts.push(`<text x="${rPos.x}" y="${rPos.y + 26}" fill="${subTextColor}" font-size="10.5" text-anchor="middle">UNIQUE(user_id, stock_id)</text>`);
            parts.push(`</g>`);
          } else {
            const dw = rel.sublabel ? 126 : 96;
            const dh = rel.sublabel ? 52 : 44;
            parts.push(`<g class="er-node er-rel" data-rel="${esc(rel.id)}" data-e1="${esc(e1)}" data-e2="${esc(e2)}">`);
            parts.push(`<polygon points="${rPos.x},${rPos.y - dh} ${rPos.x + dw},${rPos.y} ${rPos.x},${rPos.y + dh} ${rPos.x - dw},${rPos.y}" fill="${relFill}" stroke="${relStroke}" stroke-width="2.2"/>`);
            if (rel.sublabel) {
              parts.push(`<text x="${rPos.x}" y="${rPos.y - 2}" fill="${textColor}" font-size="13.5" font-weight="700" text-anchor="middle">${esc(rel.name)}</text>`);
              parts.push(`<text x="${rPos.x}" y="${rPos.y + 14}" fill="${subTextColor}" font-size="10.5" text-anchor="middle">${esc(rel.sublabel)}</text>`);
            } else {
              parts.push(`<text x="${rPos.x}" y="${rPos.y + 5}" fill="${textColor}" font-size="13.5" font-weight="700" text-anchor="middle">${esc(rel.name)}</text>`);
            }
            parts.push(`</g>`);
          }
        });

        // --- 2. Draw Entity Attributes & Rectangles (rectangles sit cleanly on top of lines)
        ents.forEach((ent) => {
          const pos = entPos[ent.name];
          if (!pos) return;
          drawAttrs(pos.x, pos.y, ent.attrs, pos, ent.name);

          const ew = Math.max(ent.name.length * 11.5 + 36, 155);
          const eh = 46;
          parts.push(`<g class="er-node er-entity" data-entity="${esc(ent.name)}">`);
          parts.push(`<rect x="${pos.x - ew / 2}" y="${pos.y - eh / 2}" width="${ew}" height="${eh}" fill="${entityFill}" stroke="${entityStroke}" stroke-width="2.6" rx="4"/>`);
          parts.push(`<text x="${pos.x}" y="${pos.y + 6}" fill="${textColor}" font-size="15.5" font-weight="700" text-anchor="middle">${esc(ent.name.toUpperCase())}</text>`);
          parts.push(`</g>`);
        });

        // --- 3. Bottom Legend
        const ly = H - 56;
        parts.push(`<rect x="60" y="${ly - 28}" width="${W - 120}" height="56" rx="10" fill="${dark ? '#1E242D' : '#F8FAFC'}" stroke="${dark ? '#334155' : '#CBD5E1'}" stroke-width="1.5"/>`);
        parts.push(`<rect x="95" y="${ly - 11}" width="30" height="22" fill="${entityFill}" stroke="${entityStroke}" stroke-width="2.4" rx="3"/>`);
        parts.push(`<text x="136" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Entity Set</text>`);
        parts.push(`<polygon points="275,${ly - 14} 301,${ly} 275,${ly + 14} 249,${ly}" fill="${relFill}" stroke="${relStroke}" stroke-width="2"/>`);
        parts.push(`<text x="312" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Relationship + FK</text>`);
        parts.push(`<rect x="475" y="${ly - 13}" width="38" height="26" fill="${entityFill}" stroke="${entityStroke}" stroke-width="2" rx="3"/>`);
        parts.push(`<polygon points="494,${ly - 10} 510,${ly} 494,${ly + 10} 478,${ly}" fill="${relFill}" stroke="${relStroke}" stroke-width="1.5"/>`);
        parts.push(`<text x="524" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Associative Entity (M:N Table)</text>`);
        parts.push(`<ellipse cx="785" cy="${ly}" rx="22" ry="11" fill="${attrFill}" stroke="${attrStroke}" stroke-width="1.6"/>`);
        parts.push(`<text x="816" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Attribute</text>`);
        parts.push(`<ellipse cx="930" cy="${ly}" rx="26" ry="11" fill="${pkFill}" stroke="${pkStroke}" stroke-width="1.6"/>`);
        parts.push(`<text x="930" y="${ly + 4}" fill="${textColor}" font-size="11" font-weight="700" text-decoration="underline" text-anchor="middle">PK</text>`);
        parts.push(`<text x="966" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Primary Key</text>`);
        parts.push(`<ellipse cx="1105" cy="${ly}" rx="26" ry="11" fill="${derivedFill}" stroke="${derivedStroke}" stroke-width="1.6" stroke-dasharray="4,2"/>`);
        parts.push(`<text x="1141" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Derived (View)</text>`);
        parts.push(`<line x1="1295" y1="${ly}" x2="1345" y2="${ly}" stroke="${totalLineColor}" stroke-width="5"/><line x1="1295" y1="${ly}" x2="1345" y2="${ly}" stroke="${bg}" stroke-width="1.8"/>`);
        parts.push(`<text x="1356" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Total Participation (NOT NULL)</text>`);
        parts.push(`<line x1="1635" y1="${ly}" x2="1685" y2="${ly}" stroke="${lineColor}" stroke-width="1.9"/>`);
        parts.push(`<text x="1696" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Partial Participation (NULL / 0..N)</text>`);
        parts.push(`<circle cx="1985" cy="${ly}" r="14" fill="${bg}" stroke="${lineColor}" stroke-width="1.5"/>`);
        parts.push(`<text x="1985" y="${ly + 5}" fill="${textColor}" font-size="13" font-weight="700" text-anchor="middle">N</text>`);
        parts.push(`<text x="2008" y="${ly + 5}" fill="${textColor}" font-size="13.5" font-weight="600">Cardinality (1:0..1, 1:N, M:N)</text>`);

        parts.push('</svg>');
        return parts.join('');
      }

  window.DBMS = {
    _buildChenSVG: buildChenSVG,

    /* ------------------------------------------------ ER diagram */
    initER() {
      const data = JSON.parse($('#erData').textContent);
      const chenData = JSON.parse($('#chenData').textContent);
      const canvas = $('#erCanvas');
      const legendChen = $('#erLegendChen');
      const legendSchema = $('#erLegendSchema');
      let mode = 'chen', zoom = 1, n = 0;

      function renderChen() {
        canvas.innerHTML = buildChenSVG(chenData, SP.isDark(), { showAttrs: true });
      }

      /* ---------- Mermaid renderer ---------- */
      async function renderMermaid() {
        const dark = SP.isDark();
        mermaid.initialize({ startOnLoad: false, theme: dark ? 'dark' : 'default', securityLevel: 'strict',
          er: { useMaxWidth: true, layoutDirection: 'TB', entityPadding: 12, fontSize: 13 },
          themeVariables: dark ? { primaryColor: '#16191E', primaryBorderColor: '#353B45', lineColor: '#6A717B', primaryTextColor: '#E8EAED', fontFamily: 'system-ui' } : { primaryColor: '#FFFFFF', primaryBorderColor: '#CDD2D9', lineColor: '#8B919B', primaryTextColor: '#15181D', fontFamily: 'system-ui' } });
        try {
          const { svg } = await mermaid.render('er' + (n++), data[mode]);
          canvas.innerHTML = svg;
        } catch (e) { canvas.innerHTML = `<pre class="code">${esc(e.message || e)}</pre>`; }
      }

      function render() {
        if (mode === 'chen') {
          legendChen.style.display = '';
          legendSchema.style.display = 'none';
          renderChen();
        } else {
          legendChen.style.display = 'none';
          legendSchema.style.display = '';
          renderMermaid();
        }
      }

      $$('#erMode [data-mode]').forEach((b) => b.addEventListener('click', () => {
        $$('#erMode button').forEach((x) => x.classList.remove('active')); b.classList.add('active'); mode = b.dataset.mode; render();
      }));
      $$('[data-zoom]').forEach((b) => b.addEventListener('click', () => {
        const z = +b.dataset.zoom; zoom = z === 0 ? 1 : Math.min(2.5, Math.max(0.3, zoom + z * 0.2));
        canvas.style.transform = `scale(${zoom})`;
      }));
      document.addEventListener('sp:theme', render);
      render();
    },

    /* ---------------- Dedicated Interactive Diagram Section */
    initInteractiveDiagram() {
      const erData = JSON.parse($('#erData').textContent);
      const chenData = JSON.parse($('#chenData').textContent);
      const tables = JSON.parse($('#diagramTablesData').textContent);
      const wrap = $('#erWrap');
      const canvas = $('#erCanvas');
      const body = $('#erInspectorBody');
      const clearBtn = $('#erClearSelection');
      const zoomLbl = $('#erZoomLabel');
      const card = $('#erInteractiveCard');
      const defaultHTML = body.innerHTML;
      const relById = {};
      chenData.relationships.forEach((r) => { relById[r.id] = r; });

      let mode = 'chen', showAttrs = true, memberFilter = 'all';
      let zoom = 1, panX = 0, panY = 0, n = 0;
      let selected = null; // { kind: 'entity'|'rel', id: string }

      function applyTransform() {
        canvas.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
        if (zoomLbl) zoomLbl.textContent = `${Math.round(zoom * 100)}%`;
      }

      function applyHighlight() {
        const svg = canvas.querySelector('svg');
        if (!svg || mode !== 'chen') return;
        const focusNodes = svg.querySelectorAll('.er-node, .er-edge, .er-attrs, .er-zone');
        focusNodes.forEach((el) => el.classList.remove('er-dim'));

        let activeEntities = null;
        let activeRelIds = null;
        if (selected) {
          activeEntities = new Set();
          activeRelIds = new Set();
          if (selected.kind === 'entity') {
            activeEntities.add(selected.id);
            chenData.relationships.forEach((r) => {
              const e1 = r.entities[0].name, e2 = r.entities[1].name;
              if (e1 === selected.id || e2 === selected.id || r.id === selected.id) {
                activeRelIds.add(r.id);
                activeEntities.add(e1);
                activeEntities.add(e2);
                if (r.id === 'Portfolio') activeEntities.add('Portfolio');
              }
            });
          } else if (selected.kind === 'rel' && relById[selected.id]) {
            const r = relById[selected.id];
            activeRelIds.add(r.id);
            activeEntities.add(r.entities[0].name);
            activeEntities.add(r.entities[1].name);
          }
        } else if (memberFilter !== 'all') {
          const mNum = +memberFilter;
          activeEntities = new Set(Object.keys(tables).filter((k) => tables[k].member === mNum));
          activeRelIds = new Set();
          chenData.relationships.forEach((r) => {
            if (activeEntities.has(r.entities[0].name) || activeEntities.has(r.entities[1].name) || activeEntities.has(r.id)) {
              activeRelIds.add(r.id);
            }
          });
        }

        if (!activeEntities) {
          svg.classList.remove('has-focus');
          clearBtn.hidden = true;
          return;
        }
        svg.classList.add('has-focus');
        clearBtn.hidden = !selected && memberFilter === 'all';

        svg.querySelectorAll('.er-entity').forEach((el) => {
          if (!activeEntities.has(el.dataset.entity)) el.classList.add('er-dim');
        });
        svg.querySelectorAll('.er-rel').forEach((el) => {
          if (!activeRelIds.has(el.dataset.rel)) el.classList.add('er-dim');
        });
        svg.querySelectorAll('.er-edge').forEach((el) => {
          if (!activeRelIds.has(el.dataset.rel)) el.classList.add('er-dim');
        });
        svg.querySelectorAll('.er-attrs').forEach((el) => {
          const ow = el.dataset.owner;
          if (!activeEntities.has(ow) && !activeRelIds.has(ow)) el.classList.add('er-dim');
        });
        svg.querySelectorAll('.er-zone').forEach((el) => {
          if (memberFilter !== 'all' && +el.dataset.member !== +memberFilter) el.classList.add('er-dim');
        });
      }

      function renderEntityInspector(name) {
        const t = tables[name];
        if (!t) return;
        const memberTitle = { 1: 'Member 1 · Identity & Ledger', 2: 'Member 2 · Market & Alerts', 3: 'Member 3 · Trading & Portfolio' }[t.member] || '';
        const incoming = chenData.relationships.filter((r) => r.entities[0].name === name && r.id !== name);
        const colsHtml = t.columns.map((c) => {
          const badges = [
            c.pk ? '<span class="chip warn">PK</span>' : '',
            c.fk ? '<span class="chip accent">FK</span>' : '',
            c.unique && !c.pk ? '<span class="chip">UK</span>' : '',
          ].filter(Boolean).join(' ');
          return `<div class="d-flex justify-content-between align-items-center py-1 border-bottom fs-12" style="border-color: var(--border) !important">
            <span><span class="mono fw-600">${esc(c.name)}</span> ${badges}</span>
            <span class="mono fs-11 muted">${esc(c.type)}</span>
          </div>`;
        }).join('');

        const fkHtml = t.foreign_keys.map((fk) => `
          <div class="d-flex justify-content-between align-items-center py-1 fs-12">
            <span><code class="fs-11">${esc(fk.column)}</code> → <button type="button" class="btn btn-link p-0 fs-12" data-pick-entity="${esc(fk.ref_table)}">${esc(fk.ref_table)}</button></span>
            <span class="chip fs-11">${esc(fk.on_delete)}</span>
          </div>`).join('');

        const childHtml = incoming.map((r) => `
          <div class="d-flex justify-content-between align-items-center py-1 fs-12">
            <span><button type="button" class="btn btn-link p-0 fs-12" data-pick-entity="${esc(r.entities[1].name)}">${esc(r.entities[1].name)}</button> <span class="muted">(${esc(r.name)})</span></span>
            <span class="chip fs-11">${esc(r.entities[0].cardinality)}:${esc(r.entities[1].cardinality)}</span>
          </div>`).join('');

        const chkHtml = t.checks.length
          ? `<div class="mt-3"><div class="fs-11 fw-600 muted mb-1">CHECK Constraints (${t.checks.length})</div>` +
            t.checks.map((ch) => `<div class="fs-11 mono muted mb-1">• ${esc(ch.clause)}</div>`).join('') + '</div>'
          : '';

        body.innerHTML = `
          <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
            <div>
              <div class="fs-11 muted fw-600">${esc(memberTitle)}</div>
              <h4 class="fs-18 fw-700 mb-0">${esc(t.name)}</h4>
            </div>
            <span class="chip up num">${t.rows} rows</span>
          </div>
          ${fkHtml ? `<div class="mt-3"><div class="fs-11 fw-600 muted mb-1">Outgoing Foreign Keys (${t.foreign_keys.length})</div>${fkHtml}</div>` : ''}
          ${childHtml ? `<div class="mt-3"><div class="fs-11 fw-600 muted mb-1">Referenced By (${incoming.length})</div>${childHtml}</div>` : ''}
          <div class="mt-3"><div class="fs-11 fw-600 muted mb-1">Attributes / Columns (${t.columns.length})</div>${colsHtml}</div>
          ${chkHtml}
        `;
      }

      function renderRelInspector(relId) {
        const r = relById[relId];
        if (!r) return;
        const e1 = r.entities[0], e2 = r.entities[1];
        body.innerHTML = `
          <div class="fs-11 muted fw-600">Relationship</div>
          <h4 class="fs-18 fw-700 mb-1">${esc(r.name)}</h4>
          ${r.sublabel ? `<div class="mb-3"><span class="chip accent">${esc(r.sublabel)}</span></div>` : ''}
          <div class="card-x mb-3"><div class="bd p-2 fs-12">
            <div class="d-flex justify-content-between py-1">
              <span>Parent / Left: <button type="button" class="btn btn-link p-0 fs-12 fw-600" data-pick-entity="${esc(e1.name)}">${esc(e1.name)}</button></span>
              <span class="chip">${esc(e1.cardinality)} (${esc(e1.participation)})</span>
            </div>
            <div class="d-flex justify-content-between py-1">
              <span>Child / Right: <button type="button" class="btn btn-link p-0 fs-12 fw-600" data-pick-entity="${esc(e2.name)}">${esc(e2.name)}</button></span>
              <span class="chip">${esc(e2.cardinality)} (${esc(e2.participation)})</span>
            </div>
          </div></div>
          ${r.attrs && r.attrs.length ? `<div class="fs-11 fw-600 muted mb-1">Relationship Attributes</div>` +
            r.attrs.map((a) => `<div class="fs-12 mono py-1">• ${esc(a.name)} ${a.is_derived ? '<span class="chip up">derived</span>' : ''}</div>`).join('') : ''}
        `;
      }

      function selectEntity(name) {
        selected = { kind: 'entity', id: name };
        renderEntityInspector(name);
        applyHighlight();
      }

      function selectRel(relId) {
        if (relId === 'Portfolio') { selectEntity('Portfolio'); return; }
        selected = { kind: 'rel', id: relId };
        renderRelInspector(relId);
        applyHighlight();
      }

      function resetSelection() {
        selected = null;
        memberFilter = 'all';
        $$('#erMemberFilter button').forEach((b) => b.classList.toggle('active', b.dataset.member === 'all'));
        body.innerHTML = defaultHTML;
        applyHighlight();
      }

      async function render() {
        if (mode === 'chen') {
          canvas.innerHTML = window.DBMS._buildChenSVG(chenData, SP.isDark(), { showAttrs });
          applyHighlight();
        } else {
          const dark = SP.isDark();
          mermaid.initialize({ startOnLoad: false, theme: dark ? 'dark' : 'default', securityLevel: 'strict',
            er: { useMaxWidth: true, layoutDirection: 'TB', entityPadding: 12, fontSize: 13 },
            themeVariables: dark ? { primaryColor: '#16191E', primaryBorderColor: '#353B45', lineColor: '#6A717B', primaryTextColor: '#E8EAED', fontFamily: 'system-ui' } : { primaryColor: '#FFFFFF', primaryBorderColor: '#CDD2D9', lineColor: '#8B919B', primaryTextColor: '#15181D', fontFamily: 'system-ui' } });
          try {
            const { svg } = await mermaid.render('erD' + (n++), erData[mode]);
            canvas.innerHTML = svg;
          } catch (e) { canvas.innerHTML = `<pre class="code">${esc(e.message || e)}</pre>`; }
        }
      }

      // Drag to pan & click detection
      let dragging = false, moved = false, startX = 0, startY = 0;
      wrap.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;
        dragging = true; moved = false;
        startX = e.clientX - panX; startY = e.clientY - panY;
        wrap.classList.add('grabbing');
      });
      window.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const nx = e.clientX - startX, ny = e.clientY - startY;
        if (Math.abs(nx - panX) > 4 || Math.abs(ny - panY) > 4) moved = true;
        panX = nx; panY = ny;
        applyTransform();
      });
      window.addEventListener('mouseup', () => {
        if (dragging) { dragging = false; wrap.classList.remove('grabbing'); }
      });

      wrap.addEventListener('click', (e) => {
        if (moved || mode !== 'chen') return;
        const node = e.target.closest('.er-node');
        if (!node) {
          if (selected) { selected = null; body.innerHTML = defaultHTML; applyHighlight(); }
          return;
        }
        if (node.dataset.entity) selectEntity(node.dataset.entity);
        else if (node.dataset.rel) selectRel(node.dataset.rel);
      });

      wrap.addEventListener('wheel', (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.1 : 0.9;
        const nextZoom = Math.min(3.5, Math.max(0.4, zoom * factor));
        const rect = wrap.getBoundingClientRect();
        const mx = e.clientX - rect.left, my = e.clientY - rect.top;
        panX = mx - (mx - panX) * (nextZoom / zoom);
        panY = my - (my - panY) * (nextZoom / zoom);
        zoom = nextZoom;
        applyTransform();
      }, { passive: false });

      body.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-pick-entity]');
        if (btn) {
          if (mode !== 'chen') {
            mode = 'chen';
            $$('#erMode button').forEach((x) => x.classList.toggle('active', x.dataset.mode === 'chen'));
            render().then(() => selectEntity(btn.dataset.pickEntity));
          } else {
            selectEntity(btn.dataset.pickEntity);
          }
        }
      });

      $$('#erMode [data-mode]').forEach((b) => b.addEventListener('click', () => {
        $$('#erMode button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        mode = b.dataset.mode;
        render();
      }));

      $$('#erMemberFilter [data-member]').forEach((b) => b.addEventListener('click', () => {
        $$('#erMemberFilter button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        memberFilter = b.dataset.member;
        selected = null;
        body.innerHTML = defaultHTML;
        if (mode !== 'chen') {
          mode = 'chen';
          $$('#erMode button').forEach((x) => x.classList.toggle('active', x.dataset.mode === 'chen'));
          render();
        } else {
          applyHighlight();
        }
      }));

      $('#erToggleAttrs').addEventListener('click', (e) => {
        showAttrs = !showAttrs;
        e.currentTarget.classList.toggle('active', showAttrs);
        render();
      });

      $$('[data-zoom]').forEach((b) => b.addEventListener('click', () => {
        const z = +b.dataset.zoom;
        if (z === 0) { zoom = 1; panX = 0; panY = 0; }
        else { zoom = Math.min(3.5, Math.max(0.4, zoom + z * 0.2)); }
        applyTransform();
      }));

      clearBtn.addEventListener('click', resetSelection);
      $('#erFullscreenBtn').addEventListener('click', () => {
        if (!document.fullscreenElement) card.requestFullscreen && card.requestFullscreen();
        else document.exitFullscreen && document.exitFullscreen();
      });
      $('#erDownloadBtn').addEventListener('click', () => {
        const svg = canvas.querySelector('svg');
        if (!svg) return;
        const blob = new Blob([svg.outerHTML], { type: 'image/svg+xml;charset=utf-8' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'stockpulse_er_diagram.svg';
        a.click();
        URL.revokeObjectURL(a.href);
      });

      document.addEventListener('sp:theme', render);
      applyTransform();
      render();
    },

    /* ---------------- query console */
    initSQL(runUrl, selected) {
      const gallery = JSON.parse($('#galleryData').textContent);
      const byId = {};
      Object.values(gallery).forEach((items) => items.forEach((q) => { byId[q.id] = q; }));
      const editor = $('#sqlEditor'), box = $('#resBox'), meta = $('#resMeta');
      let current = null;

      function select(id) {
        const q = byId[id]; if (!q) return;
        current = q;
        $$('.q-item').forEach((el) => el.classList.toggle('active', el.dataset.qid === id));
        editor.value = q.sql;
        $('#qTitle').innerHTML = `<i class="bi bi-terminal"></i> ${esc(q.title)}`;
        $('#qDesc').textContent = q.description;
        $('#qConcept').textContent = q.concept;
        history.replaceState(null, '', '?q=' + id);
        run(false);
      }

      async function run(explain) {
        box.innerHTML = '<div class="p-4 text-center muted"><span class="spinner-border spinner-border-sm"></span> Running…</div>';
        const sql = editor.value;
        const body = current && current.sql === sql ? { query_id: current.id, explain } : { sql, explain };
        const t0 = performance.now();
        const d = await post(runUrl, body);
        if (!d.success) {
          box.innerHTML = `<div class="p-3 rounded" style="background: var(--down-soft); color: var(--down)"><i class="bi bi-x-octagon"></i> ${esc(d.message)}</div>`;
          meta.textContent = 'error';
          return;
        }
        meta.innerHTML = `${explain ? '<span class="chip warn">EXPLAIN</span> ' : ''}${d.row_count} row${d.row_count === 1 ? '' : 's'}${d.truncated ? ' (truncated)' : ''} · ${d.ms} ms in DB · ${Math.round(performance.now() - t0)} ms round-trip`;
        box.innerHTML = grid(d);
      }

      $('#qList').addEventListener('click', (e) => { const it = e.target.closest('[data-qid]'); if (it) select(it.dataset.qid); });
      $('#runBtn').addEventListener('click', () => run(false));
      $('#explainBtn').addEventListener('click', () => run(true));
      $('#copyBtn').addEventListener('click', () => { navigator.clipboard && navigator.clipboard.writeText(editor.value); SP.toast('SQL copied', 'success', 1500); });
      $$('[data-snippet]').forEach((b) => b.addEventListener('click', () => { current = null; editor.value = b.dataset.snippet; run(false); }));
      editor.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); run(false); }
        if (e.key === 'Tab') { e.preventDefault(); const s = editor.selectionStart; editor.setRangeText('    ', s, editor.selectionEnd, 'end'); }
      });
      editor.addEventListener('input', () => { if (current && editor.value !== current.sql) current = null; });
      const hashView = (location.hash.match(/view=(\w+)/) || [])[1];
      if (hashView) { editor.value = `SELECT * FROM ${hashView} LIMIT 50`; run(false); }
      else if (selected && byId[selected]) select(selected);
    },

    /* ---------------- transaction health */
    initACID(urlTemplate) {
      const out = $('#demoOut');
      async function runDemo(key, append) {
        const card = $(`[data-demo="${key}"]`);
        $('[data-badge]', card).innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
        const d = await post(urlTemplate.replace('__D__', key));
        if (!d.success) { $('[data-badge]', card).innerHTML = '<span class="status FAILED">ERROR</span>'; SP.toast(d.message, 'danger'); return; }
        $('[data-badge]', card).innerHTML = `<span class="status ${d.passed ? 'SUCCESS' : 'FAILED'}">${d.passed ? 'PASSED' : 'FAILED'}</span>`;
        const facts = (d.facts || []).map(([k, v]) => `<div class="fact-row"><span class="muted">${esc(k)}</span><b class="num">${typeof v === 'number' && /balance/i.test(k) ? '₹' + SP.fmt.fmt(v) : esc(v)}</b></div>`).join('');
        const html = `<div class="card-x mb-3"><div class="hd"><h3><i class="bi bi-arrow-repeat"></i> ${esc(d.title)}</h3><span class="status ${d.passed ? 'SUCCESS' : 'FAILED'}">${d.passed ? 'PASSED' : 'FAILED'}</span></div>
          <div class="bd"><p class="mb-3">${esc(d.story)}</p><div class="row g-3"><div class="col-lg-5">${facts}
          ${d.error ? `<div class="mt-3 p-2 rounded fs-12" style="background: var(--down-soft); color: var(--down)"><b>Database said:</b> ${esc(d.error)}</div>` : ''}</div>
          <div class="col-lg-7">${d.trace && d.trace.length ? SP.renderTrace(d.trace.map((t) => Object.assign({ ms: 0 }, t)), '—', d.trace.some((t) => t.kind === 'commit') ? 'COMMIT' : 'ROLLBACK') : '<div class="muted fs-12">No statements — informational demo.</div>'}</div></div></div></div>`;
        if (append) out.insertAdjacentHTML('beforeend', html); else out.innerHTML = html;
      }
      $$('[data-demo]').forEach((c) => c.addEventListener('click', () => runDemo(c.dataset.demo, false)));
      $('#runAll').addEventListener('click', async () => {
        out.innerHTML = '';
        for (const c of $$('[data-demo]')) { await runDemo(c.dataset.demo, true); }
      });
    },
  };
})();
