/* StockPulse chart helpers (Chart.js 4 + TradingView Lightweight Charts 4). */
(function () {
  'use strict';
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const PALETTE = ['#1A56C4', '#0E7C86', '#B7791F', '#5F6B7A', '#B4532A', '#2F855A', '#7C8DB5', '#9A6B4F', '#4A7A99', '#A3A9B3', '#6E8B3D', '#8B5E83'];
  const charts = [];
  const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

  function themeDefaults() {
    if (!window.Chart) return;
    Chart.defaults.color = css('--muted');
    Chart.defaults.borderColor = css('--border');
    Chart.defaults.font.family = 'system-ui, -apple-system, Segoe UI, sans-serif';
    Chart.defaults.font.size = 11.5;
    Chart.defaults.plugins.legend.labels.boxWidth = 10;
    Chart.defaults.plugins.legend.labels.boxHeight = 10;
    Chart.defaults.plugins.tooltip.backgroundColor = css('--surface-3');
    Chart.defaults.plugins.tooltip.titleColor = css('--text');
    Chart.defaults.plugins.tooltip.bodyColor = css('--text-2');
    Chart.defaults.plugins.tooltip.borderColor = css('--border-strong');
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.padding = 10;
  }

  function make(el, config) {
    if (!el || !window.Chart) return null;
    themeDefaults();
    const c = new Chart(el, config);
    charts.push(c);
    return c;
  }

  const money = (v) => '₹' + nf.format(v);

  window.SPCharts = {
    PALETTE,
    donut(el, labels, values, opts = {}) {
      return make(el, {
        type: 'doughnut',
        data: { labels, datasets: [{ data: values, backgroundColor: PALETTE, borderColor: css('--surface'), borderWidth: 2, hoverOffset: 6 }] },
        options: {
          cutout: '68%', maintainAspectRatio: false,
          plugins: {
            legend: { position: opts.legend || 'right' },
            tooltip: { callbacks: { label: (ctx) => {
              const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
              return ` ${ctx.label}: ${money(ctx.parsed)} (${((ctx.parsed * 100) / total).toFixed(1)}%)`;
            } } },
          },
        },
      });
    },
    area(el, labels, series, opts = {}) {
      const ctx = el.getContext('2d');
      return make(el, {
        type: 'line',
        data: {
          labels,
          datasets: series.map((s, i) => {
            const color = s.color || PALETTE[i];
            const g = ctx.createLinearGradient(0, 0, 0, el.clientHeight || 260);
            g.addColorStop(0, color + '55'); g.addColorStop(1, color + '00');
            return { label: s.label, data: s.data, borderColor: color, backgroundColor: s.fill === false ? 'transparent' : g,
                     fill: s.fill !== false, tension: 0.32, pointRadius: 0, borderWidth: s.width || 2, borderDash: s.dash || [] };
          }),
        },
        options: {
          maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
          plugins: { legend: { display: series.length > 1, align: 'end' },
                     tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${money(c.parsed.y)}` } } },
          scales: {
            x: { grid: { display: false }, ticks: { maxTicksLimit: opts.xTicks || 7 } },
            y: { position: 'right', grid: { color: css('--border') }, ticks: { callback: (v) => money(v), maxTicksLimit: 5 } },
          },
        },
      });
    },
    bars(el, labels, series, opts = {}) {
      return make(el, {
        type: 'bar',
        data: { labels, datasets: series.map((s, i) => ({ label: s.label, data: s.data, backgroundColor: s.color || PALETTE[i],
                                                           borderRadius: 5, maxBarThickness: 26, stack: opts.stacked ? 'a' : undefined })) },
        options: {
          maintainAspectRatio: false, indexAxis: opts.horizontal ? 'y' : 'x',
          plugins: { legend: { display: series.length > 1, align: 'end' } },
          scales: {
            x: { stacked: !!opts.stacked, grid: { display: !!opts.horizontal, color: css('--border') }, ticks: opts.horizontal ? { callback: (v) => money(v) } : {} },
            y: { stacked: !!opts.stacked, grid: { display: !opts.horizontal, color: css('--border') }, ticks: opts.horizontal ? {} : { callback: (v) => money(v), maxTicksLimit: 5 } },
          },
        },
      });
    },
    redraw() { charts.forEach((c) => { themeDefaults(); c.options.scales && Object.values(c.options.scales).forEach((s) => { if (s.grid) s.grid.color = css('--border'); }); c.update('none'); }); },

    /* Candlestick chart with SQL-computed SMA overlays and volume histogram */
    candles(container, url, opts = {}) {
      if (!window.LightweightCharts || !container) return null;
      const LC = window.LightweightCharts;
      const chart = LC.createChart(container, {
        autoSize: true,
        layout: { background: { type: 'solid', color: 'transparent' }, textColor: css('--muted'), fontFamily: 'Geist Mono, ui-monospace, monospace', fontSize: 11 },
        grid: { vertLines: { color: css('--border') + '66' }, horzLines: { color: css('--border') + '66' } },
        rightPriceScale: { borderColor: css('--border') },
        timeScale: { borderColor: css('--border'), timeVisible: false },
        crosshair: { mode: LC.CrosshairMode.Normal },
      });
      const up = css('--up'), down = css('--down');
      const candle = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
      const sma20 = chart.addLineSeries({ color: '#B7791F', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      const sma50 = chart.addLineSeries({ color: '#7C8DB5', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      const vol = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol', lastValueVisible: false, priceLineVisible: false });
      chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      candle.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.22 } });
      let lastCandle = null;

      async function load(days) {
        const r = await fetch(`${url}?days=${days}`, { credentials: 'same-origin' });
        const d = await r.json();
        candle.setData(d.candles);
        sma20.setData(d.sma20);
        sma50.setData(d.sma50);
        vol.setData(d.volume.map((v) => ({ time: v.time, value: v.value, color: (v.up ? up : down) + '66' })));
        lastCandle = d.candles[d.candles.length - 1] || null;
        chart.timeScale().fitContent();
        if (opts.onLoad) opts.onLoad(d);
      }
      // live: extend today's candle with each streamed price
      document.addEventListener('sp:live', (e) => {
        const q = (e.detail.quotes || {})[opts.stockId];
        if (!q || !lastCandle) return;
        const price = q[0];
        lastCandle = { ...lastCandle, close: price, high: Math.max(lastCandle.high, price), low: Math.min(lastCandle.low, price) };
        candle.update(lastCandle);
      });
      load(opts.days || 180);
      return { chart, load };
    },
  };

  document.addEventListener('sp:theme', () => window.SPCharts.redraw());
})();
