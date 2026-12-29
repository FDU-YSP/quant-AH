(function () {
  "use strict";

  let autoTimer = null;
  let countdownTimer = null;
  let secondsLeft = 10;
  let newsAutoTimer = null;
  let newsCountdownTimer = null;
  let newsSecondsLeft = 30;
  let isFetchingNews = false;
  let latestNewsRadar = null;
  let activeNewsTab = "split";
  const seenNewsIds = new Set();
  const newlyArrivedIds = new Set();
  let hasSeededNewsIds = false;
  let activeOverridePrice = null;
  let latestPayload = null;
  let isFetching = false;
  let forceBypassAlertCooldown = false;
  let testDemoToggle = 0;
  let titleBlinkTimer = null;
  let lastVerifiedLivePrice = null;
  const DEFAULT_DOC_TITLE = document.title;
  const ALERT_STORAGE_KEY = "quant_ah_hk1347_alert_cfg_v2";
  const POSITION_STORAGE_KEY = "quant_ah_hk1347_position_v1";
  const COOLDOWN_MS = 15 * 60 * 1000; // 15 minutes per alert slot to prevent 5s polling spam
  const SYNTHETIC_DATA_MODES = new Set([
    "OFFLINE_FALLBACK",
    "OFFLINE_SYNTHETIC",
    "STANDALONE_OFFLINE",
  ]);
  const ALERT_ELIGIBLE_MODES = new Set([
    "LIVE_HKEX_LV1_REALTIME",
    "LIVE_HKEX_SNAPSHOT",
    "BROWSER_DIRECT_LV1",
    "SIMULATED_PRICE_OVERRIDE",
  ]);

  function isSyntheticQuote(q) {
    if (!q) return true;
    const mode = String(q.data_mode || "");
    return !mode || SYNTHETIC_DATA_MODES.has(mode) || mode.startsWith("OFFLINE");
  }

  function isQuotePlausibleForAlert(q) {
    if (!q || !ALERT_ELIGIBLE_MODES.has(String(q.data_mode || ""))) {
      return false;
    }
    const cur = Number(q.last);
    if (!Number.isFinite(cur) || cur <= 0) return false;
    if (q.data_mode === "SIMULATED_PRICE_OVERRIDE") return true;

    const prev = Number(q.prev_close || 0);
    // Reject corrupted ticks or synthetic ~25.95 leaks against real ~78 HKD prev_close
    if (prev > 0 && (cur < prev * 0.45 || cur > prev * 2.2)) {
      return false;
    }
    // Reject single-poll >25% phantom cliff drops that contradict reported intraday low
    const dayLow = Number(q.low || 0);
    if (
      lastVerifiedLivePrice !== null &&
      lastVerifiedLivePrice > 0 &&
      Math.abs(cur - lastVerifiedLivePrice) / lastVerifiedLivePrice > 0.25 &&
      dayLow > cur * 1.05
    ) {
      return false;
    }
    return true;
  }

  const alertState = loadAlertConfig();
  const posState = loadLocalPosition();
  const slotLastFiredAt = { STOP: 0, SELL: 0, BUY: 0, BREAKOUT: 0 };

  function loadLocalPosition() {
    try {
      const raw = localStorage.getItem(POSITION_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          const cp = Number(parsed.cost_price);
          const sh = parseInt(parsed.shares, 10);
          return {
            cost_price: Number.isFinite(cp) && cp > 0 ? Number(cp.toFixed(3)) : null,
            shares: Number.isFinite(sh) && sh > 0 ? sh : 1000,
          };
        }
      }
    } catch (_) {}
    return { cost_price: null, shares: 1000 };
  }

  function saveLocalPosition() {
    try {
      localStorage.setItem(POSITION_STORAGE_KEY, JSON.stringify(posState));
    } catch (_) {}
  }

  function todayIsoStr() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  function loadAlertConfig() {
    try {
      const raw = localStorage.getItem(ALERT_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          const isToday = parsed.date === todayIsoStr();
          return {
            enabled: parsed.enabled !== false,
            sound: parsed.sound !== false,
            date: todayIsoStr(),
            buy: isToday && parsed.buy > 0 ? Number(parsed.buy) : null,
            breakout: isToday && parsed.breakout > 0 ? Number(parsed.breakout) : null,
            sell: isToday && parsed.sell > 0 ? Number(parsed.sell) : null,
            stop: isToday && parsed.stop > 0 ? Number(parsed.stop) : null,
          };
        }
      }
    } catch (_) {}
    return {
      enabled: true,
      sound: true,
      date: todayIsoStr(),
      buy: null,
      breakout: null,
      sell: null,
      stop: null,
    };
  }

  function saveAlertConfig() {
    try {
      alertState.date = todayIsoStr();
      localStorage.setItem(ALERT_STORAGE_KEY, JSON.stringify(alertState));
    } catch (_) {}
  }

  function playAlertChime(mode) {
    if (!alertState.sound) return;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      const ctx = new AudioCtx();
      const notes =
        mode === "stop"
          ? [523.25, 493.88, 392.0]
          : mode === "sell"
          ? [659.25, 783.99, 1046.5]
          : [587.33, 739.99, 880.0];
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = mode === "stop" ? "sawtooth" : "triangle";
        osc.frequency.setValueAtTime(freq, ctx.currentTime + idx * 0.14);
        gain.gain.setValueAtTime(0.001, ctx.currentTime + idx * 0.14);
        gain.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + idx * 0.14 + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.14 + 0.26);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + idx * 0.14);
        osc.stop(ctx.currentTime + idx * 0.14 + 0.28);
      });
      setTimeout(() => ctx.close().catch(() => {}), 1200);
    } catch (_) {}
  }

  function startTitleBlink(shortTag) {
    stopTitleBlink();
    let toggle = false;
    titleBlinkTimer = setInterval(() => {
      toggle = !toggle;
      document.title = toggle ? `🔔 ${shortTag} | 01347.HK` : DEFAULT_DOC_TITLE;
    }, 900);
  }

  function stopTitleBlink() {
    if (titleBlinkTimer) {
      clearInterval(titleBlinkTimer);
      titleBlinkTimer = null;
    }
    document.title = DEFAULT_DOC_TITLE;
  }

  function updateDesktopPermBtnUI() {
    const btn = document.getElementById("btnRequestDesktopPerm");
    if (!btn) return;
    if (!("Notification" in window)) {
      btn.textContent = "🖥️ 当前浏览器仅支持页内弹窗";
      btn.disabled = true;
      return;
    }
    if (Notification.permission === "granted") {
      btn.textContent = "✅ 系统桌面通知已开启";
    } else if (Notification.permission === "denied") {
      btn.textContent = "⚠️ 系统通知受限(页内强弹窗生效)";
    } else {
      btn.textContent = "🖥️ 开启浏览器桌面通知";
    }
  }

  function syncAlertControlUI() {
    const masterBtn = document.getElementById("btnToggleAlertMaster");
    const soundBtn = document.getElementById("btnToggleSound");
    const badge = document.getElementById("alertStatusBadge");
    if (masterBtn) {
      masterBtn.textContent = alertState.enabled ? "🔔 弹窗提醒：开" : "🔕 弹窗提醒：关";
    }
    if (soundBtn) {
      soundBtn.textContent = alertState.sound ? "🔊 提示音：开" : "🔇 提示音：关";
    }
    if (badge) {
      badge.textContent = alertState.enabled ? "实时盯盘监控中" : "盯盘弹窗已暂停";
      badge.className = alertState.enabled ? "pill emerald" : "pill amber";
    }

    const setInputIfIdle = (id, val) => {
      const el = document.getElementById(id);
      if (el && document.activeElement !== el && val !== null && val > 0) {
        el.value = Number(val).toFixed(2);
      }
    };
    setInputIfIdle("watchBuyInput", alertState.buy);
    setInputIfIdle("watchBreakoutInput", alertState.breakout);
    setInputIfIdle("watchSellInput", alertState.sell);
    setInputIfIdle("watchStopInput", alertState.stop);
    updateDesktopPermBtnUI();
  }

  function syncTargetsFromActionPlan(ap, resetCooldowns = false) {
    if (!ap) return;
    alertState.buy = ap.ideal_buy_price;
    alertState.breakout = ap.breakout_buy_price;
    alertState.sell = ap.intraday_t0_sell_price;
    alertState.stop = ap.stop_loss_price;
    if (resetCooldowns) {
      Object.keys(slotLastFiredAt).forEach((k) => {
        slotLastFiredAt[k] = 0;
      });
    }
    saveAlertConfig();
    syncAlertControlUI();
  }

  function triggerBrowserPopupAlert(info) {
    const nowStr = new Date().toLocaleTimeString("zh-CN", { hour12: false });

    // 1. Update inline alert log
    const logEl = document.getElementById("lastAlertLogTxt");
    if (logEl) {
      logEl.textContent = `最近提醒 [${nowStr}]：${info.shortTag} (现价 ${fmtNum(info.curPrice, 2)} HKD)`;
      logEl.style.color = info.mode === "sell" ? "#6ee7b7" : info.mode === "stop" ? "#ddd6fe" : "#fda4af";
    }

    // 2. Show high-visibility in-page modal popup (works 100% without OS permissions)
    const overlay = document.getElementById("hkAlertModalOverlay");
    const card = document.getElementById("hkAlertModalCard");
    if (overlay && card) {
      card.className = `hk-modal-card ${info.mode === "sell" ? "sell-mode" : info.mode === "stop" ? "stop-mode" : ""}`;
      document.getElementById("alertModalBadge").textContent = info.badge;
      document.getElementById("alertModalTime").textContent = `触发时间 ${nowStr}`;
      document.getElementById("alertModalTitle").textContent = info.title;
      document.getElementById("alertModalDesc").textContent = info.desc;
      document.getElementById("alertModalCurPrice").textContent = `${fmtNum(info.curPrice, 2)} HKD`;
      document.getElementById("alertModalTargetLabel").textContent = info.targetLabel;
      document.getElementById("alertModalTargetPrice").textContent = `${fmtNum(info.targetPrice, 2)} HKD`;
      document.getElementById("alertModalLotInfo").textContent =
        `1手(1,000股) ≈ ${Math.round(info.curPrice * 1000).toLocaleString()} HKD`;
      document.getElementById("alertModalExtra").textContent = info.extra;
      overlay.classList.add("show");
    }

    // 3. Fire native OS / Browser Desktop Notification (visible even when Chrome is in background)
    if ("Notification" in window && Notification.permission === "granted") {
      try {
        const n = new Notification(`${info.badge} | 01347.HK 华虹宏力`, {
          body: `实时价 ${fmtNum(info.curPrice, 2)} HKD (${info.targetLabel} ${fmtNum(info.targetPrice, 2)} HKD)\n${info.desc}`,
          tag: `hk1347-${info.slot}`,
          requireInteraction: true,
        });
        n.onclick = () => {
          window.focus();
          n.close();
        };
      } catch (_) {}
    }

    // 4. Play Web Audio chime & blink browser tab title
    playAlertChime(info.mode);
    startTitleBlink(info.shortTag);
  }

  function evaluatePriceAlerts(data, bypassCooldown = false) {
    const q = data.quote;
    const ap = data.action_plan;
    if (!q || !ap) return;

    const toggleFieldCls = (id, active) => {
      const el = document.getElementById(id);
      if (el) el.classList.toggle("triggered-now", Boolean(active));
    };

    // Never allow synthetic fallback quotes (e.g. OFFLINE_FALLBACK 25.95) or bad ticks
    // to poison watch targets or trigger false stop-loss / buy / sell popups!
    if (!isQuotePlausibleForAlert(q)) {
      toggleFieldCls("wfStopLoss", false);
      toggleFieldCls("wfBuyIdeal", false);
      toggleFieldCls("wfSellTarget", false);
      toggleFieldCls("wfBuyBreakout", false);
      return;
    }

    const cur = Number(q.last);
    if (q.data_mode !== "SIMULATED_PRICE_OVERRIDE") {
      lastVerifiedLivePrice = cur;
    }

    // Initialize or self-heal watch targets if uninitialized or left over from a mismatched price scale
    const scaleMismatch =
      q.data_mode !== "SIMULATED_PRICE_OVERRIDE" &&
      (alertState.stop > cur * 1.35 || alertState.stop < cur * 0.45 || alertState.sell < alertState.stop);
    if (!alertState.buy || !alertState.sell || !alertState.stop || !alertState.breakout || scaleMismatch) {
      syncTargetsFromActionPlan(ap, false);
    } else {
      syncAlertControlUI();
    }

    const hitStop = alertState.stop > 0 && cur <= alertState.stop;
    const hitBuy = !hitStop && alertState.buy > 0 && cur <= alertState.buy;
    const hitSell = alertState.sell > 0 && cur >= alertState.sell;
    const hitBreakout = !hitSell && alertState.breakout > 0 && cur >= alertState.breakout;

    toggleFieldCls("wfStopLoss", hitStop);
    toggleFieldCls("wfBuyIdeal", hitBuy);
    toggleFieldCls("wfSellTarget", hitSell);
    toggleFieldCls("wfBuyBreakout", hitBreakout);

    if (!alertState.enabled) return;

    const nowMs = Date.now();
    const canFire = (slot) => bypassCooldown || nowMs - (slotLastFiredAt[slot] || 0) >= COOLDOWN_MS;

    if (hitStop && canFire("STOP")) {
      slotLastFiredAt.STOP = nowMs;
      triggerBrowserPopupAlert({
        slot: "STOP",
        mode: "stop",
        badge: "🛑 破位止损红色警报",
        shortTag: `止损警报 ${fmtNum(cur, 2)}`,
        title: `01347.HK 跌破止损线 ${fmtNum(alertState.stop, 2)} HKD · 注意风控离场`,
        desc: `当前成交价 ${fmtNum(cur, 2)} HKD 已触及或跌破硬性止损位 ${fmtNum(alertState.stop, 2)} HKD。港股无跌停板保护，若 30 分钟内无法放量收回，建议严格执行止损纪律。`,
        curPrice: cur,
        targetLabel: "触发止损阈值 ≤",
        targetPrice: alertState.stop,
        extra: `日内均价 VWAP ${fmtNum(q.vwap, 2)} HKD · 日内低点 ${fmtNum(q.low, 2)} HKD · 港股双边摩擦约 ${fmtNum(q.round_trip_cost_pct, 2)}%`,
      });
    } else if (hitSell && canFire("SELL")) {
      slotLastFiredAt.SELL = nowMs;
      triggerBrowserPopupAlert({
        slot: "SELL",
        mode: "sell",
        badge: "🟢 建议卖出/止盈提醒",
        shortTag: `卖出提醒 ${fmtNum(cur, 2)}`,
        title: `01347.HK 触达建议卖出位 ${fmtNum(alertState.sell, 2)} HKD · 可执行高抛止盈`,
        desc: `当前成交价 ${fmtNum(cur, 2)} HKD 已上穿目标卖出线 ${fmtNum(alertState.sell, 2)} HKD。港股支持 T+0 日内回转，建议结合分时量能分批锁利或兑现波段仓位。`,
        curPrice: cur,
        targetLabel: "触发卖出阈值 ≥",
        targetPrice: alertState.sell,
        extra: `下一阶梯止盈参考：${fmtNum(ap.sell_target_1_price, 2)} / ${fmtNum(ap.sell_target_2_price, 2)} HKD · 日内均价 VWAP ${fmtNum(q.vwap, 2)} HKD`,
      });
    } else if (hitBuy && canFire("BUY")) {
      slotLastFiredAt.BUY = nowMs;
      triggerBrowserPopupAlert({
        slot: "BUY",
        mode: "buy",
        badge: "🔴 建议低吸买入提醒",
        shortTag: `买入提醒 ${fmtNum(cur, 2)}`,
        title: `01347.HK 回踩触达建议买入位 ${fmtNum(alertState.buy, 2)} HKD`,
        desc: `当前成交价 ${fmtNum(cur, 2)} HKD 已回落至预设低吸买入线 ${fmtNum(alertState.buy, 2)} HKD 下方。建议观察分时缩量止跌或均价线承接后，采用限价单分批低吸。`,
        curPrice: cur,
        targetLabel: "触发买入阈值 ≤",
        targetPrice: alertState.buy,
        extra: `强支撑黄金坑参考：${fmtNum(ap.deep_value_buy_price, 2)} HKD · 硬性止损保护线：${fmtNum(alertState.stop, 2)} HKD`,
      });
    } else if (hitBreakout && canFire("BREAKOUT")) {
      slotLastFiredAt.BREAKOUT = nowMs;
      triggerBrowserPopupAlert({
        slot: "BREAKOUT",
        mode: "buy",
        badge: "🚀 右侧放量突破提醒",
        shortTag: `突破提醒 ${fmtNum(cur, 2)}`,
        title: `01347.HK 上破右侧追击位 ${fmtNum(alertState.breakout, 2)} HKD`,
        desc: `当前成交价 ${fmtNum(cur, 2)} HKD 已突破关键颈线位 ${fmtNum(alertState.breakout, 2)} HKD。请确认成交量同步放大且站稳日内均价线 ${fmtNum(q.vwap, 2)} HKD，谨防无量假突破。`,
        curPrice: cur,
        targetLabel: "触发突破阈值 ≥",
        targetPrice: alertState.breakout,
        extra: `上方波段止盈目标：${fmtNum(ap.sell_target_1_price, 2)} HKD · 当前综合量化评分：${fmtNum(ap.composite_score, 1)}/100`,
      });
    }
  }

  // HKEX Spread Table helper for standalone browser fallback
  function getHkTickSize(price) {
    if (price <= 0.25) return 0.001;
    if (price <= 0.5) return 0.005;
    if (price <= 10.0) return 0.01;
    if (price <= 20.0) return 0.02;
    if (price <= 100.0) return 0.05;
    if (price <= 200.0) return 0.1;
    if (price <= 500.0) return 0.2;
    return 0.5;
  }

  function roundHkTick(price) {
    const tick = getHkTickSize(Math.max(price, 0.01));
    return Number((Math.round(price / tick) * tick).toFixed(3));
  }

  function fmtNum(v, dec = 2) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    return Number(v).toFixed(dec);
  }

  function fmtSignedPct(v) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const n = Number(v);
    return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
  }

  function setupHiDPICanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(rect.width, 320);
    const height = Math.max(rect.height, 220);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height };
  }

  function loadQtScriptQuote(ts) {
    return new Promise((resolve) => {
      const script = document.createElement("script");
      script.charset = "gbk";
      script.src = `https://qt.gtimg.cn/q=r_hk01347,hk01347,sh688347,r_hk00981,sh588200,hkHSI,hkHSTECH,whHKDCNY&_=${ts}`;
      const timer = setTimeout(() => {
        script.remove();
        resolve(null);
      }, 3500);
      script.onload = () => {
        clearTimeout(timer);
        script.remove();
        const rawHk = window.v_r_hk01347 || window.v_hk01347 || "";
        resolve({
          hk: rawHk && rawHk.includes("~") ? rawHk.split("~") : null,
          a: (window.v_sh688347 || "").split("~"),
          smic: (window.v_r_hk00981 || "").split("~"),
          etf: (window.v_sh588200 || "").split("~"),
          hsi: (window.v_hkHSI || "").split("~"),
          hstech: (window.v_hkHSTECH || "").split("~"),
          fx: (window.v_whHKDCNY || "").split("~"),
        });
      };
      script.onerror = () => {
        clearTimeout(timer);
        script.remove();
        resolve(null);
      };
      document.head.appendChild(script);
    });
  }

  // Direct browser multi-channel HKEX LV1 fetcher (CORS JSON + GBK script) when backend API is unavailable or 404
  async function fetchDirectBrowserTencentFallback(overridePrice) {
    const ts = Date.now();
    const fetchJsonSafe = async (url) => {
      try {
        const r = await fetch(url, { cache: "no-store" });
        return r.ok ? await r.json() : null;
      } catch (_) {
        return null;
      }
    };

    const [minJson, klineJson, aMinJson, scriptFeed] = await Promise.all([
      fetchJsonSafe(`https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=hk01347&_=${ts}`),
      fetchJsonSafe(`https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk01347,day,,,65,qfq&_=${ts}`),
      fetchJsonSafe(`https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=sh688347&_=${ts}`),
      loadQtScriptQuote(ts),
    ]);

    const hkNode = minJson && minJson.data && minJson.data.hk01347 ? minJson.data.hk01347 : null;
    const qtHk =
      (scriptFeed && scriptFeed.hk) ||
      (hkNode && hkNode.qt && Array.isArray(hkNode.qt.hk01347) ? hkNode.qt.hk01347 : null);
    const aNode = aMinJson && aMinJson.data && aMinJson.data.sh688347 ? aMinJson.data.sh688347 : null;
    const qtA =
      (scriptFeed && scriptFeed.a && scriptFeed.a.length > 32 ? scriptFeed.a : null) ||
      (aNode && aNode.qt && Array.isArray(aNode.qt.sh688347) ? aNode.qt.sh688347 : null);

    // Parse 1-minute intraday bars from web.ifzq.gtimg.cn
    const intradayPts = [];
    const rawMins = hkNode && hkNode.data && Array.isArray(hkNode.data.data) ? hkNode.data.data : [];
    let prevCumVol = 0;
    for (const row of rawMins) {
      const toks = String(row).trim().split(/\s+/);
      if (toks.length < 4) continue;
      const hhmm = toks[0].padStart(4, "0");
      const px = parseFloat(toks[1]);
      const cumVol = parseFloat(toks[2]);
      const cumAmt = parseFloat(toks[3]);
      const minVol = Math.max(0, cumVol - prevCumVol);
      prevCumVol = cumVol;
      intradayPts.push({
        time: `${hhmm.slice(0, 2)}:${hhmm.slice(2)}`,
        price: Number(px.toFixed(3)),
        vwap: Number((cumVol > 0 ? cumAmt / cumVol : px).toFixed(3)),
        volume_shares: Math.round(minVol),
      });
    }

    // Parse 65-day QFQ daily K-line bars & compute real EMA5/20/60
    const kNode = klineJson && klineJson.data && klineJson.data.hk01347 ? klineJson.data.hk01347 : null;
    const rawDays = (kNode && (kNode.qfqday || kNode.day)) || [];
    const parsedDays = [];
    let ema5 = null;
    let ema20 = null;
    let ema60 = null;
    for (const r of rawDays) {
      if (!Array.isArray(r) || r.length < 6) continue;
      const o = parseFloat(r[1]);
      const c = parseFloat(r[2]);
      const h = parseFloat(r[3]);
      const l = parseFloat(r[4]);
      const v = parseFloat(r[5]);
      ema5 = ema5 === null ? c : c * (2 / 6) + ema5 * (4 / 6);
      ema20 = ema20 === null ? c : c * (2 / 21) + ema20 * (19 / 21);
      ema60 = ema60 === null ? c : c * (2 / 61) + ema60 * (59 / 61);
      parsedDays.push({
        date: String(r[0]),
        open: Number(o.toFixed(2)),
        high: Number(h.toFixed(2)),
        low: Number(l.toFixed(2)),
        close: Number(c.toFixed(2)),
        vwap: Number(((h + l + c) / 3).toFixed(2)),
        volume_shares: Math.round(v),
        ema5: Number(ema5.toFixed(2)),
        ema20: Number(ema20.toFixed(2)),
        ema60: Number(ema60.toFixed(2)),
      });
    }

    return buildStandalonePayload(
      {
        hk: qtHk,
        a: qtA,
        smic: scriptFeed ? scriptFeed.smic : null,
        etf: scriptFeed ? scriptFeed.etf : null,
        hsi: scriptFeed ? scriptFeed.hsi : null,
        hstech: scriptFeed ? scriptFeed.hstech : null,
        fx: scriptFeed ? scriptFeed.fx : null,
        intradayPts,
        dailyBars: parsedDays.slice(-40),
      },
      overridePrice
    );
  }

  function buildStandalonePayload(feed, overridePrice) {
    const p = feed && feed.hk && feed.hk.length > 35 ? feed.hk : null;
    let last = p ? parseFloat(p[3]) || 77.5 : 77.5;
    const prev = p ? parseFloat(p[4]) || 76.8 : 76.8;
    const open = p ? parseFloat(p[5]) || 76.6 : 76.6;
    let high = p ? Math.max(parseFloat(p[33]) || last, last, open) : 81.1;
    let low = p ? Math.min(parseFloat(p[34]) || last, last, open) : 73.05;
    const vol = p ? parseFloat(p[6]) || 28500000 : 28500000;
    const amt = p ? parseFloat(p[37]) || last * vol : last * vol;
    const vwap = p && parseFloat(p[73]) > 0 ? parseFloat(p[73]) : amt / Math.max(vol, 1);
    const quoteTime = p && p[30] ? p[30] : new Date().toLocaleString("zh-CN", { hour12: false });

    if (overridePrice && overridePrice > 0) {
      last = roundHkTick(overridePrice);
      high = Math.max(high, last);
      low = Math.min(low, last);
    } else {
      last = roundHkTick(last);
    }

    const tick = getHkTickSize(last);
    const feePct = 0.28;
    const unit = Math.min(Math.max((high - low) * 0.48, last * 0.022), last * 0.04);
    const idealBuy = roundHkTick(Math.min(last - 2 * tick, vwap * 0.5 + (last - 0.65 * unit) * 0.5));
    const aggBuy = roundHkTick(Math.min(last, Math.max(idealBuy + 2 * tick, vwap)));
    const deepBuy = roundHkTick(Math.min(idealBuy - 0.75 * unit, low));
    const stopLoss = roundHkTick(Math.min(deepBuy - 0.55 * unit, idealBuy - 1.55 * unit));
    const breakoutBuy = roundHkTick(Math.max(last + 2 * tick, high + tick));
    const t0Sell = roundHkTick(Math.max(last + 0.75 * unit, idealBuy * 1.016));
    const sellT1 = roundHkTick(Math.max(t0Sell + 0.85 * unit, last + 1.75 * unit));
    const sellT2 = roundHkTick(Math.max(sellT1 + 0.95 * unit, last + 2.75 * unit));

    const fx = feed && feed.fx && parseFloat(feed.fx[3]) > 0.7 ? parseFloat(feed.fx[3]) : 0.8516;
    const aPx = feed && feed.a && parseFloat(feed.a[3]) > 0 ? parseFloat(feed.a[3]) : 215.6;
    const aPct = feed && feed.a && feed.a[32] ? parseFloat(feed.a[32]) : 1.85;
    const ahRatio = Number(((aPx / (last * fx)) * 100).toFixed(2));
    const hDisc = Number(((1 - (last * fx) / aPx) * 100).toFixed(2));
    const pctChg = Number((((last - prev) / prev) * 100).toFixed(2));
    const diffPct = (px) => Number((((px - last) / last) * 100).toFixed(2));

    const dBars = feed && feed.dailyBars && feed.dailyBars.length > 0 ? feed.dailyBars : [];
    const lastBar = dBars.length > 0 ? dBars[dBars.length - 1] : null;
    const prev20 = dBars.length > 2 ? dBars.slice(-21, -1) : [];
    const hi20 = prev20.length > 0 ? Math.max(...prev20.map((b) => b.high)) : sellT2;
    const lo20 = prev20.length > 0 ? Math.min(...prev20.map((b) => b.low)) : stopLoss;

    return {
      quote: {
        symbol: "01347.HK",
        name: "华虹宏力 (华虹半导体)",
        last,
        prev_close: prev,
        open,
        high,
        low,
        vwap: Number(vwap.toFixed(3)),
        change: Number((last - prev).toFixed(3)),
        pct_chg: pctChg,
        amplitude_pct: Number((((high - low) / prev) * 100).toFixed(2)),
        volume_shares: vol,
        turnover_hkd: amt,
        turnover_yi_hkd: Number((amt / 1e8).toFixed(2)),
        turnover_rate_pct: p && parseFloat(p[58]) ? parseFloat(p[58]) : 2.6,
        lot_size: 1000,
        lot_cost_hkd: Number((last * 1000).toFixed(0)),
        tick_size: tick,
        round_trip_cost_pct: feePct,
        quote_time: quoteTime,
        session_status: "LIVE_BROWSER",
        session_status_cn: p ? "浏览器直连港股 LV1 实时行情" : "本地离线演示快照",
        data_mode:
          overridePrice && overridePrice > 0
            ? "SIMULATED_PRICE_OVERRIDE"
            : p
            ? "BROWSER_DIRECT_LV1"
            : "STANDALONE_OFFLINE",
      },
      technical: {
        ema_5: lastBar ? lastBar.ema5 : Number((last * 0.992).toFixed(2)),
        ema_20: lastBar ? lastBar.ema20 : Number((last * 0.975).toFixed(2)),
        ema_60: lastBar ? lastBar.ema60 : Number((last * 1.08).toFixed(2)),
        atr_14: Number((unit * 1.6).toFixed(2)),
        effective_atr: Number(unit.toFixed(2)),
        rsi_14: 54.5,
        vol_ratio_20d: 1.08,
        high_20d_prev: Number(hi20.toFixed(2)),
        low_20d_prev: Number(lo20.toFixed(2)),
        ret_5d_pct: 1.6,
        ret_20d_pct: 4.2,
        vwap_deviation_pct: Number((((last - vwap) / vwap) * 100).toFixed(2)),
        intraday_range_pos_pct: Number((((last - low) / Math.max(high - low, 0.01)) * 100).toFixed(1)),
      },
      action_plan: {
        refreshed_at: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        stance: last >= vwap ? "BUY" : "WATCH",
        stance_cn: last >= vwap ? "🔴 推荐回踩低吸买入" : "👀 重点关注 · 等买点触发",
        intraday_bias_cn:
          last >= vwap
            ? `现价稳居日内均价线(${vwap.toFixed(2)})上方，建议回踩不追高`
            : `现价略低于日内均价线(${vwap.toFixed(2)})，等待缩量企稳低吸`,
        composite_score: last >= vwap ? 68.5 : 59.5,
        tech_score: 64.0,
        intraday_vwap_score: last >= vwap ? 70.0 : 54.0,
        flow_score: 62.0,
        ah_valuation_score: 82.0,
        news_score: 60.0,
        ideal_buy_price: idealBuy,
        aggressive_buy_price: aggBuy,
        deep_value_buy_price: deepBuy,
        breakout_buy_price: breakoutBuy,
        buy_zone_low: idealBuy,
        buy_zone_high: aggBuy,
        intraday_t0_sell_price: t0Sell,
        sell_target_1_price: sellT1,
        sell_target_2_price: sellT2,
        stop_loss_price: stopLoss,
        trailing_protect_price: roundHkTick(Math.max(stopLoss + tick, last - 0.8 * unit)),
        reward_risk_ratio: Number(
          (((sellT1 - idealBuy) / Math.max(idealBuy - stopLoss, 0.2))).toFixed(2)
        ),
        buy_levels: [
          {
            code: "BUY_IDEAL",
            badge_cn: "🎯 首选买点",
            label: "核心低吸买入位 (首选锚点)",
            direction: "BUY",
            price_hkd: idealBuy,
            diff_from_last_pct: diffPct(idealBuy),
            lot_amount_hkd: idealBuy * 1000,
            net_edge_after_fee_pct: Number((((sellT1 - idealBuy) / idealBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `盘中回踩至 ${idealBuy.toFixed(2)} HKD 附近且分时缩量止跌`,
            execution_note: `每手(1,000股)约需 ${(idealBuy * 1000).toLocaleString()} HKD，建议分批限价挂单`,
          },
          {
            code: "BUY_AGGRESSIVE",
            badge_cn: "⚡ 积极承接",
            label: "日内承接买点上限",
            direction: "BUY",
            price_hkd: aggBuy,
            diff_from_last_pct: diffPct(aggBuy),
            lot_amount_hkd: aggBuy * 1000,
            net_edge_after_fee_pct: Number((((sellT1 - aggBuy) / aggBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `站稳日内均价线 ${vwap.toFixed(2)} HKD 时轻仓试错`,
            execution_note: "适合底仓建立或港股 T+0 日内波段",
          },
          {
            code: "BUY_DEEP",
            badge_cn: "🛡️ 强支撑低吸",
            label: "波段强支撑伏击位",
            direction: "BUY",
            price_hkd: deepBuy,
            diff_from_last_pct: diffPct(deepBuy),
            lot_amount_hkd: deepBuy * 1000,
            net_edge_after_fee_pct: Number((((sellT1 - deepBuy) / deepBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `急跌回踩日内前低/强支撑 ${deepBuy.toFixed(2)} HKD 区域`,
            execution_note: "左侧高盈亏比接针点位，严格配合止损线",
          },
          {
            code: "BUY_BREAKOUT",
            badge_cn: "🚀 右侧突破",
            label: "放量突破右侧追击位",
            direction: "BUY",
            price_hkd: breakoutBuy,
            diff_from_last_pct: diffPct(breakoutBuy),
            lot_amount_hkd: breakoutBuy * 1000,
            net_edge_after_fee_pct: Number((((sellT2 - breakoutBuy) / breakoutBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `带量突破日内高点 ${high.toFixed(2)} HKD 确认转强`,
            execution_note: "须伴随成交量显著放大方可右侧跟进",
          },
        ],
        sell_levels: [
          {
            code: "SELL_T0",
            badge_cn: "🔄 T+0 高抛",
            label: "港股 T+0 日内冲高卖出位",
            direction: "SELL",
            price_hkd: t0Sell,
            diff_from_last_pct: diffPct(t0Sell),
            lot_amount_hkd: t0Sell * 1000,
            net_edge_after_fee_pct: Number((((t0Sell - idealBuy) / idealBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `日内拉升触及 ${t0Sell.toFixed(2)} HKD 且偏离均价线过远`,
            execution_note: "扣除双边 0.28% 印花税及规费后仍具稳健日内正收益",
          },
          {
            code: "SELL_TARGET_1",
            badge_cn: "🎯 第一止盈",
            label: "第一波段建议卖出目标位",
            direction: "SELL",
            price_hkd: sellT1,
            diff_from_last_pct: diffPct(sellT1),
            lot_amount_hkd: sellT1 * 1000,
            net_edge_after_fee_pct: Number((((sellT1 - idealBuy) / idealBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `波段反弹触及 ${sellT1.toFixed(2)} HKD 阻力带`,
            execution_note: "建议减仓 50% 锁定利润，余仓上移保护止损",
          },
          {
            code: "SELL_TARGET_2",
            badge_cn: "🏆 主升目标",
            label: "第二波段主升止盈位",
            direction: "SELL",
            price_hkd: sellT2,
            diff_from_last_pct: diffPct(sellT2),
            lot_amount_hkd: sellT2 * 1000,
            net_edge_after_fee_pct: Number((((sellT2 - idealBuy) / idealBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `半导体主线加速冲击 ${sellT2.toFixed(2)} HKD 前高区域`,
            execution_note: "波段情绪高潮区，分批清仓落袋",
          },
          {
            code: "STOP_LOSS",
            badge_cn: "🛑 纪律止损",
            label: "硬性破位止损离场位",
            direction: "STOP",
            price_hkd: stopLoss,
            diff_from_last_pct: diffPct(stopLoss),
            lot_amount_hkd: stopLoss * 1000,
            net_edge_after_fee_pct: Number((((stopLoss - idealBuy) / idealBuy) * 100 - feePct).toFixed(2)),
            trigger_condition: `有效跌破 ${stopLoss.toFixed(2)} HKD 支撑失效`,
            execution_note: "港股无跌停板保护，破位须无条件止损离场",
          },
        ],
        rationale: [
          `实时现价 ${last.toFixed(2)} HKD，日内均价 VWAP ${vwap.toFixed(2)} HKD，振幅 ${(((high - low) / prev) * 100).toFixed(2)}%`,
          `科创板 688347.SH 现价 ¥${aPx.toFixed(2)}，AH 比价指数 ${ahRatio}（港股折价 ${hDisc}%），具备高折价安全边际`,
          "建议启动 `python main.py serve` 获取完整 1 分钟分时序列、120 日前复权 K 线与公告漏斗分析",
        ],
        risk_warnings: [
          `港交所价位规则：当前最小变动单位 ${tick.toFixed(2)} HKD，每手 1,000 股（约 ${(last * 1000).toLocaleString()} HKD）。`,
          "港股双边印花税 + 规费合计约 0.28%，频繁超短线刷单需确保价差覆盖交易摩擦。",
        ],
      },
      position: buildClientPositionFallback(last, feePct, idealBuy, deepBuy, t0Sell, sellT1, stopLoss),
      peer_linkage: {
        a_price_cny: aPx,
        a_pct_chg: aPct,
        fx_hkd_cny: fx,
        h_price_cny_equiv: Number((last * fx).toFixed(2)),
        ah_ratio_pct: ahRatio,
        h_discount_to_a_pct: hDisc,
        ah_percentile_1y: 78.0,
        ah_z_score: 0.85,
        ah_verdict_cn: `科创板 688347.SH 相对港股溢价明显（AH比价 ${ahRatio}，H股折价 ${hDisc}%），港股估值安全垫深厚。`,
        smic_h_price: feed && feed.smic && parseFloat(feed.smic[3]) ? parseFloat(feed.smic[3]) : null,
        smic_h_pct_chg: feed && feed.smic && feed.smic[32] ? parseFloat(feed.smic[32]) : null,
        chip_etf_price: feed && feed.etf && parseFloat(feed.etf[3]) ? parseFloat(feed.etf[3]) : null,
        chip_etf_pct_chg: feed && feed.etf && feed.etf[32] ? parseFloat(feed.etf[32]) : null,
        hsi_last: feed && feed.hsi && parseFloat(feed.hsi[3]) ? parseFloat(feed.hsi[3]) : null,
        hsi_pct_chg: feed && feed.hsi && feed.hsi[32] ? parseFloat(feed.hsi[32]) : null,
        hstech_last: feed && feed.hstech && parseFloat(feed.hstech[3]) ? parseFloat(feed.hstech[3]) : null,
        hstech_pct_chg: feed && feed.hstech && feed.hstech[32] ? parseFloat(feed.hstech[32]) : null,
      },
      intraday_series:
        feed && feed.intradayPts && feed.intradayPts.length > 0
          ? feed.intradayPts
          : [
              { time: "09:30", price: open, vwap: open, volume_shares: 400000 },
              { time: "10:30", price: low + (high - low) * 0.25, vwap: (open + low) * 0.5, volume_shares: 650000 },
              { time: "11:30", price: high * 0.99, vwap, volume_shares: 720000 },
              { time: "13:30", price: last, vwap, volume_shares: 580000 },
            ],
      daily_bars: feed && feed.dailyBars ? feed.dailyBars : [],
      recent_news: [],
    };
  }

  function buildClientPositionFallback(last, feePct, idealBuy, deepBuy, t0Sell, sellT1, stopLoss) {
    const cp = posState.cost_price;
    const shares = Math.max(parseInt(posState.shares, 10) || 1000, 100);
    if (!cp || cp <= 0) {
      return {
        has_position: false,
        cost_price: null,
        shares,
        lots: Number((shares / 1000).toFixed(2)),
        position_zone: "FLAT",
        position_zone_cn: "空仓观望 · 未设置持仓成本",
        primary_action_cn: `当前处于空仓视角：建议围绕首选低吸位 ${idealBuy.toFixed(2)} HKD 分批建仓。`,
        tactical_tips: [
          "在上方输入你的实际持仓成本价后，系统将实时切换为「保本解套 / 移动锁利 / 做T摊薄」专属决策。",
        ],
      };
    }
    const grossPct = Number((((last - cp) / cp) * 100).toFixed(2));
    const netPct = Number((grossPct - feePct).toFixed(2));
    const mktVal = Number((last * shares).toFixed(2));
    const costAmt = Number((cp * shares).toFixed(2));
    const netHkd = Number(((last - cp) * shares - mktVal * (feePct / 100)).toFixed(2));
    const bePx = roundHkTick(cp * (1 + feePct / 100));
    const distBe = Number((((bePx - last) / Math.max(last, 0.01)) * 100).toFixed(2));
    const t0NetLot = Math.max(0, (t0Sell - idealBuy) * 1000 - ((t0Sell + idealBuy) * 500 * feePct) / 100);
    const t0Reduce = Number((t0NetLot / Math.max(shares, 1000)).toFixed(3));
    const add1Avg = Number(((cp * shares + idealBuy * 1000 * (1 + feePct * 0.005)) / (shares + 1000)).toFixed(3));
    const zone =
      netPct >= 3.5
        ? "PROFIT_CUSHION"
        : netPct >= -1.5
        ? "NEAR_BREAKEVEN"
        : netPct >= -7.0
        ? "LIGHT_DRAWDOWN"
        : "DEEP_DRAWDOWN";
    const zoneCn =
      zone === "PROFIT_CUSHION"
        ? `💰 浮盈安全垫 (${fmtSignedPct(netPct)})`
        : zone === "NEAR_BREAKEVEN"
        ? `⚖️ 成本线博弈 (${fmtSignedPct(netPct)})`
        : zone === "LIGHT_DRAWDOWN"
        ? `🛠️ 轻度浮亏 · 做T降本 (${fmtSignedPct(netPct)})`
        : `🚨 深度浮亏风控 (${fmtSignedPct(netPct)})`;
    const protectStop =
      zone === "PROFIT_CUSHION"
        ? roundHkTick(Math.min(last - getHkTickSize(last), Math.max(bePx, cp + 0.42 * (last - cp))))
        : stopLoss;
    const primary =
      zone === "PROFIT_CUSHION"
        ? `当前净浮盈 ${fmtSignedPct(netPct)}：建议在 ${t0Sell.toFixed(2)}~${sellT1.toFixed(2)} HKD 分批锁利，移动保护线上移至 ${protectStop.toFixed(2)} HKD。`
        : zone === "NEAR_BREAKEVEN"
        ? `现价紧贴成本 ${cp.toFixed(2)} HKD（含税保本价 ${bePx.toFixed(2)} HKD）：冲高 ${t0Sell.toFixed(2)} 高抛，回踩 ${idealBuy.toFixed(2)} 接回做T。`
        : `当前净浮亏 ${fmtSignedPct(netPct)}（距保本价 ${bePx.toFixed(2)} 需反弹 ${fmtSignedPct(distBe)}）：建议依托 ${idealBuy.toFixed(2)}~${t0Sell.toFixed(2)} 区间做T摊薄均价。`;
    return {
      has_position: true,
      cost_price: cp,
      shares,
      lots: Number((shares / 1000).toFixed(2)),
      cost_amount_hkd: costAmt,
      market_value_hkd: mktVal,
      gross_pnl_pct: grossPct,
      net_pnl_pct: netPct,
      net_pnl_hkd: netHkd,
      breakeven_price: bePx,
      dist_to_breakeven_pct: distBe,
      protect_stop_price: protectStop,
      add_one_lot_ideal_avg_cost: add1Avg,
      t0_lot_net_profit_hkd: Number(t0NetLot.toFixed(2)),
      t0_cost_reduction_per_share: t0Reduce,
      position_zone: zone,
      position_zone_cn: zoneCn,
      primary_action_cn: primary,
      tactical_tips: [
        `含税费保本价 ${bePx.toFixed(2)} HKD；回踩首选位 ${idealBuy.toFixed(2)} HKD 补1手后预估新均价 ${add1Avg.toFixed(2)} HKD。`,
      ],
    };
  }

  async function apiPositionRequest(path, method, bodyObj) {
    const opts = {
      method,
      cache: "no-store",
      headers: bodyObj ? { "Content-Type": "application/json" } : undefined,
      body: bodyObj ? JSON.stringify(bodyObj) : undefined,
    };
    if (window.location.protocol !== "file:") {
      try {
        const r = await fetch(path, opts);
        if (r.ok) return await r.json();
        if (r.status === 400) {
          const err = await r.json().catch(() => ({}));
          throw new Error(err.detail || "持仓参数无效");
        }
      } catch (e) {
        if (e && e.message && e.message.includes("无法")) throw e;
      }
    }
    if (window.location.port !== "8688") {
      const rLocal = await fetch(`http://127.0.0.1:8688${path}`, opts);
      if (rLocal.ok) return await rLocal.json();
      if (rLocal.status === 400) {
        const err = await rLocal.json().catch(() => ({}));
        throw new Error(err.detail || "持仓参数无效");
      }
    }
    return null;
  }

  async function saveCostPosition(costPrice, shares, note = "") {
    posState.cost_price = costPrice && costPrice > 0 ? Number(Number(costPrice).toFixed(3)) : null;
    posState.shares = Math.max(parseInt(shares, 10) || 1000, 100);
    saveLocalPosition();

    try {
      const resp = await apiPositionRequest("/api/hk1347/position", "POST", {
        cost_price: posState.cost_price,
        shares: posState.shares,
        note,
        override_price: activeOverridePrice,
      });
      if (resp && resp.analysis) {
        latestPayload = resp.analysis;
        renderAll(resp.analysis);
        flashPanels();
        const noteEl = document.getElementById("posUpdatedNote");
        if (noteEl) {
          noteEl.textContent = posState.cost_price
            ? `✅ 已按成本价 ${posState.cost_price.toFixed(2)} HKD (${posState.shares.toLocaleString()}股) 实时重算建议`
            : "✅ 已切换回空仓观望分析视角";
          noteEl.style.color = "#38bdf8";
        }
        return;
      }
    } catch (_) {}
    await refreshHk1347(false);
  }

  async function applyTradeAndRecalc(side, tradePrice, tradeShares) {
    try {
      const resp = await apiPositionRequest("/api/hk1347/position/trade", "POST", {
        side,
        trade_price: tradePrice,
        trade_shares: tradeShares,
        override_price: activeOverridePrice,
      });
      if (resp && resp.config && resp.analysis) {
        posState.cost_price = resp.config.cost_price;
        posState.shares = resp.config.shares || 1000;
        saveLocalPosition();
        const cpEl = document.getElementById("costPriceInput");
        const shEl = document.getElementById("costSharesInput");
        if (cpEl) cpEl.value = posState.cost_price ? posState.cost_price.toFixed(2) : "";
        if (shEl) shEl.value = String(posState.shares);
        latestPayload = resp.analysis;
        renderAll(resp.analysis);
        flashPanels();
        const noteEl = document.getElementById("posUpdatedNote");
        if (noteEl && resp.config.note) {
          noteEl.textContent = `✅ ${resp.config.note}`;
          noteEl.style.color = "#fde68a";
        }
        return;
      }
    } catch (err) {
      const noteEl = document.getElementById("posUpdatedNote");
      if (noteEl) {
        noteEl.textContent = `⚠️ ${err.message || "无法重算持仓成本"}`;
        noteEl.style.color = "#fda4af";
      }
      return;
    }

    // Offline client fallback calculation
    const feeMult = side === "BUY" ? 1.0014 : 0.9986;
    if (side === "BUY") {
      if (!posState.cost_price || posState.cost_price <= 0) {
        posState.cost_price = Number((tradePrice * feeMult).toFixed(3));
        posState.shares = tradeShares;
      } else {
        const totalSh = posState.shares + tradeShares;
        posState.cost_price = Number(
          ((posState.cost_price * posState.shares + tradePrice * feeMult * tradeShares) / totalSh).toFixed(3)
        );
        posState.shares = totalSh;
      }
    } else {
      if (!posState.cost_price) return;
      const rem = posState.shares - tradeShares;
      if (rem <= 0) {
        posState.cost_price = null;
        posState.shares = 1000;
      } else {
        const remCost = posState.cost_price * posState.shares - tradePrice * feeMult * tradeShares;
        posState.cost_price = Number(Math.max(0.01, remCost / rem).toFixed(3));
        posState.shares = rem;
      }
    }
    saveLocalPosition();
    await refreshHk1347(false);
  }

  async function refreshHk1347(forcePost = false) {
    if (isFetching) return;
    isFetching = true;

    const btn = document.getElementById("btnRefreshLevels");
    const btnTxt = document.getElementById("refreshBtnText");
    btn.disabled = true;
    btnTxt.textContent = "正在拉取港股实时价并重算点位...";

    const qParams = new URLSearchParams();
    if (activeOverridePrice) qParams.set("override_price", String(activeOverridePrice));
    qParams.set("_", String(Date.now()));
    const relPath = `${forcePost ? "/api/hk1347/refresh" : "/api/hk1347"}?${qParams.toString()}`;
    let data = null;

    // 1) Try same-origin FastAPI endpoint (when served on :8688)
    if (window.location.protocol !== "file:") {
      try {
        const resp = await fetch(relPath, { method: forcePost ? "POST" : "GET", cache: "no-store" });
        if (resp.ok) {
          data = await resp.json();
        }
      } catch (_) {}
    }

    // 2) If opened from PyCharm built-in server (:63342) or file://, try local FastAPI on 127.0.0.1:8688
    if (!data && window.location.port !== "8688") {
      try {
        const respLocal = await fetch(`http://127.0.0.1:8688${relPath}`, {
          method: forcePost ? "POST" : "GET",
          cache: "no-store",
        });
        if (respLocal.ok) {
          data = await respLocal.json();
        }
      } catch (_) {}
    }

    // 3) If FastAPI isn't running, returned 404, or degraded to OFFLINE_FALLBACK (25.95),
    //    pull directly from browser HKEX LV1 feed so real price is preserved!
    if (!data || (!activeOverridePrice && isSyntheticQuote(data.quote))) {
      const browserLive = await fetchDirectBrowserTencentFallback(activeOverridePrice);
      if (browserLive && !isSyntheticQuote(browserLive.quote)) {
        data = browserLive;
      } else if (latestPayload && !isSyntheticQuote(latestPayload.quote)) {
        // Keep last verified real live snapshot rather than overwriting UI with synthetic 25.95!
        data = latestPayload;
      } else if (!data) {
        data = browserLive;
      }
    }

    if (data) {
      latestPayload = data;
      if (data.news_radar && Array.isArray(data.news_radar.all_items)) {
        ingestNewsRadar(data.news_radar, false);
      } else if (!latestNewsRadar) {
        ingestNewsRadar(buildBrowserFallbackNewsRadar(data), false);
      }
      renderAll(data);
      const shouldBypass = forceBypassAlertCooldown;
      forceBypassAlertCooldown = false;
      evaluatePriceAlerts(data, shouldBypass);
      flashPanels();
    }

    btn.disabled = false;
    btnTxt.textContent = "立即刷新实时价与买卖点位";
    resetCountdown();
    isFetching = false;
  }

  function flashPanels() {
    ["quotePanel", "actionHeroPanel", "positionCostPanel"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.add("flash-update");
      setTimeout(() => el.classList.remove("flash-update"), 480);
    });
  }

  function renderPositionPanel(pos, q) {
    const panel = document.getElementById("positionCostPanel");
    if (!panel || !pos) return;

    const cpInput = document.getElementById("costPriceInput");
    const shInput = document.getElementById("costSharesInput");
    const zoneBadge = document.getElementById("posZoneBadge");
    const kpiStrip = document.getElementById("posKpiStrip");
    const primaryEl = document.getElementById("posPrimaryActionTxt");
    const tipsEl = document.getElementById("posTacticalTipsList");

    if (pos.has_position && pos.cost_price > 0) {
      posState.cost_price = pos.cost_price;
      posState.shares = pos.shares || 1000;
      saveLocalPosition();

      if (cpInput && document.activeElement !== cpInput) {
        cpInput.value = Number(pos.cost_price).toFixed(2);
      }
      if (shInput && document.activeElement !== shInput) {
        shInput.value = String(pos.shares || 1000);
      }

      const isProfit = Number(pos.net_pnl_pct) >= 0;
      panel.className = `pos-cost-panel ${isProfit ? "zone-profit" : "zone-loss"}`;
      if (zoneBadge) {
        zoneBadge.textContent = pos.position_zone_cn || "持仓实时监控";
        zoneBadge.className = isProfit ? "pill rose" : "pill emerald";
        zoneBadge.style.color = isProfit ? "#fda4af" : "#6ee7b7";
      }
      if (kpiStrip) kpiStrip.style.display = "grid";

      const pnlColor = isProfit ? "#fb7185" : "#34d399";
      document.getElementById("pkCostVal").textContent = `${fmtNum(pos.cost_price, 2)} HKD`;
      document.getElementById("pkPositionSub").textContent =
        `${Number(pos.shares).toLocaleString()} 股 (${fmtNum(pos.lots, 1)}手) · 市值 ${Math.round(pos.market_value_hkd).toLocaleString()}`;

      const pnlPctEl = document.getElementById("pkNetPnlPct");
      pnlPctEl.textContent = fmtSignedPct(pos.net_pnl_pct);
      pnlPctEl.style.color = pnlColor;

      const pnlHkdEl = document.getElementById("pkNetPnlHkd");
      const hkdSign = Number(pos.net_pnl_hkd) >= 0 ? "+" : "";
      pnlHkdEl.textContent = `${hkdSign}${Math.round(pos.net_pnl_hkd).toLocaleString()} HKD (毛 ${fmtSignedPct(pos.gross_pnl_pct)})`;
      pnlHkdEl.style.color = pnlColor;

      document.getElementById("pkBreakevenPx").textContent = `${fmtNum(pos.breakeven_price, 2)} HKD`;
      document.getElementById("pkBreakevenDist").textContent =
        Number(pos.dist_to_breakeven_pct) > 0
          ? `距回本需涨 +${fmtNum(pos.dist_to_breakeven_pct, 2)}%`
          : `高于保本线 ${fmtNum(Math.abs(pos.dist_to_breakeven_pct), 2)}%`;

      document.getElementById("pkProtectStopPx").textContent = `${fmtNum(pos.protect_stop_price, 2)} HKD`;
      document.getElementById("pkProtectStopSub").textContent =
        pos.position_zone === "PROFIT_CUSHION" ? "已上移锁利（绝不盈转亏）" : "破位风控纪律止损线";

      document.getElementById("pkT0ReduceVal").textContent =
        `降 ~${fmtNum(pos.t0_cost_reduction_per_share, 2)} HKD/股`;
      document.getElementById("pkAddOneLotAvg").textContent =
        `首选位补1手均价 → ${fmtNum(pos.add_one_lot_ideal_avg_cost, 2)} HKD`;
    } else {
      posState.cost_price = null;
      saveLocalPosition();
      if (cpInput && document.activeElement !== cpInput) cpInput.value = "";
      if (shInput && document.activeElement !== shInput) shInput.value = String(pos.shares || 1000);
      panel.className = "pos-cost-panel";
      if (zoneBadge) {
        zoneBadge.textContent = "空仓观望 · 未设成本";
        zoneBadge.className = "pill";
        zoneBadge.style.color = "";
      }
      if (kpiStrip) kpiStrip.style.display = "none";
    }

    if (primaryEl) primaryEl.textContent = pos.primary_action_cn || "";
    if (tipsEl) {
      tipsEl.innerHTML = (pos.tactical_tips || []).map((t) => `<li>${escHtml(t)}</li>`).join("");
    }
  }

  function renderAll(data) {
    const q = data.quote;
    const t = data.technical;
    const ap = data.action_plan;
    const pl = data.peer_linkage;
    renderPositionPanel(data.position, q);

    // Source badge
    const badge = document.getElementById("hkSourceBadge");
    const badgeTxt = document.getElementById("hkSourceText");
    const isLive = String(q.data_mode || "").includes("LIVE") || String(q.data_mode || "").includes("DIRECT");
    badge.className = `engine-badge ${isLive ? "online" : "offline"}`;
    badgeTxt.textContent =
      q.data_mode === "LIVE_HKEX_LV1_REALTIME"
        ? "HKEX 实时 LV1 · 0延迟直连"
        : q.data_mode === "LIVE_HKEX_CACHED_LAST"
        ? "HKEX 实时缓存保活 (过滤网络抖动)"
        : q.data_mode === "SIMULATED_PRICE_OVERRIDE"
        ? "沙盘推演 · 假设价格重算中"
        : q.data_mode === "BROWSER_DIRECT_LV1"
        ? "浏览器直连港股实时源"
        : q.data_mode;

    // Quote header & live price
    document.getElementById("sessionBadge").textContent = q.session_status_cn || "港股交易监控";
    document.getElementById("tickRuleBadge").textContent = `最小价位 ${fmtNum(q.tick_size, q.tick_size < 0.01 ? 3 : 2)} HKD`;
    document.getElementById("hkQuoteTime").innerHTML =
      `行情时间：<strong>${q.quote_time}</strong> | 自动刷新倒计时：<span id="countdownText">${secondsLeft > 0 ? secondsLeft + "s" : "手动"}</span>`;
    document.getElementById("lotCostValue").textContent = `${Number(q.lot_cost_hkd).toLocaleString()} HKD`;

    const dirCls = q.pct_chg > 0.001 ? "up" : q.pct_chg < -0.001 ? "down" : "flat";
    const priceEl = document.getElementById("livePriceVal");
    priceEl.textContent = fmtNum(q.last, 2);
    priceEl.className = `big-price ${dirCls}`;

    const chgEl = document.getElementById("liveChgPill");
    const sign = q.change >= 0 ? "+" : "";
    chgEl.textContent = `${sign}${fmtNum(q.change, 2)} (${fmtSignedPct(q.pct_chg)})`;
    chgEl.className = `chg-pill ${dirCls}`;

    document.getElementById("overrideNotice").style.display = activeOverridePrice ? "inline-block" : "none";

    document.getElementById("kvOpen").textContent = `${fmtNum(q.open, 2)} HKD`;
    document.getElementById("kvPrev").textContent = `${fmtNum(q.prev_close, 2)} HKD`;
    document.getElementById("kvHigh").textContent = `${fmtNum(q.high, 2)} HKD`;
    document.getElementById("kvLow").textContent = `${fmtNum(q.low, 2)} HKD`;
    document.getElementById("kvVwap").textContent = `${fmtNum(q.vwap, 2)} HKD`;
    document.getElementById("kvAmp").textContent = `${fmtNum(q.amplitude_pct, 2)}%`;
    document.getElementById("kvTurnover").textContent = `${fmtNum(q.turnover_yi_hkd, 2)} 亿 HKD`;
    document.getElementById("kvFee").textContent = `~${fmtNum(q.round_trip_cost_pct, 2)}%`;

    document.getElementById("barLowTxt").textContent = fmtNum(q.low, 2);
    document.getElementById("barHighTxt").textContent = fmtNum(q.high, 2);
    document.getElementById("intradayBiasTxt").textContent =
      `较均价 VWAP ${fmtSignedPct(t.vwap_deviation_pct)} · 日内区间分位 ${fmtNum(t.intraday_range_pos_pct, 0)}%`;
    document.getElementById("intradayPosFill").style.width = `${Math.min(100, Math.max(3, t.intraday_range_pos_pct))}%`;

    // Core Action Hero
    const stanceEl = document.getElementById("stanceBadge");
    stanceEl.textContent = ap.stance_cn;
    stanceEl.className =
      ap.stance === "STRONG_BUY" || ap.stance === "BUY"
        ? "tag buy"
        : ap.stance === "SELL" || ap.stance === "STRONG_SELL"
        ? "tag sell"
        : "tag warn";

    document.getElementById("compScoreVal").textContent = fmtNum(ap.composite_score, 1);
    document.getElementById("rrRatioVal").textContent = fmtNum(ap.reward_risk_ratio, 2);
    document.getElementById("planRefreshTs").textContent = String(ap.refreshed_at || "").split(" ").pop();

    const diffFromLast = (px) => fmtSignedPct(((px - q.last) / Math.max(q.last, 0.01)) * 100);
    document.getElementById("coreIdealBuy").textContent = `${fmtNum(ap.ideal_buy_price, 2)} HKD`;
    document.getElementById("coreBuyDiff").textContent = `距现价 ${diffFromLast(ap.ideal_buy_price)}`;
    document.getElementById("coreBuyZone").textContent =
      `建仓区间：${fmtNum(ap.buy_zone_low, 2)} ~ ${fmtNum(ap.buy_zone_high, 2)} HKD`;

    document.getElementById("coreT0Sell").textContent = `${fmtNum(ap.intraday_t0_sell_price, 2)} HKD`;
    document.getElementById("coreT0Diff").textContent = `距现价 ${diffFromLast(ap.intraday_t0_sell_price)}`;
    document.getElementById("coreT0Sub").textContent =
      `右侧放量突破追击位：${fmtNum(ap.breakout_buy_price, 2)} HKD`;

    document.getElementById("coreTarget1").textContent = `${fmtNum(ap.sell_target_1_price, 2)} HKD`;
    document.getElementById("coreSellDiff").textContent = `距现价 ${diffFromLast(ap.sell_target_1_price)}`;
    document.getElementById("coreTarget2").textContent =
      `第二主升止盈位：${fmtNum(ap.sell_target_2_price, 2)} HKD (${diffFromLast(ap.sell_target_2_price)})`;

    document.getElementById("coreStopLoss").textContent = `${fmtNum(ap.stop_loss_price, 2)} HKD`;
    document.getElementById("coreStopDiff").textContent = `距现价 ${diffFromLast(ap.stop_loss_price)}`;
    document.getElementById("coreTrailing").textContent =
      `日内移动保护参考：${fmtNum(ap.trailing_protect_price, 2)} HKD`;

    // Render Buy & Sell Level Ladders
    renderLevelCards("buyLevelsContainer", ap.buy_levels || [], "buy");
    renderLevelCards("sellLevelsContainer", ap.sell_levels || [], "sell");

    // Peer Linkage
    const fmtQuoteCell = (px, pct, prefix = "") => {
      if (px === null || px === undefined) return "--";
      const cls = Number(pct) >= 0 ? "pos" : "neg";
      return `${prefix}${fmtNum(px, 2)} <span class="${cls}" style="font-size:0.76rem">(${fmtSignedPct(pct)})</span>`;
    };
    document.getElementById("peerAPrice").innerHTML = fmtQuoteCell(pl.a_price_cny, pl.a_pct_chg, "¥");
    document.getElementById("peerFx").textContent = fmtNum(pl.fx_hkd_cny, 4);
    document.getElementById("peerAhRatio").textContent = `${fmtNum(pl.ah_ratio_pct, 1)} (${fmtNum(pl.ah_percentile_1y, 0)}%分位)`;
    document.getElementById("peerHDiscount").textContent = `-${fmtNum(pl.h_discount_to_a_pct, 1)}%`;
    document.getElementById("peerSmic").innerHTML = fmtQuoteCell(pl.smic_h_price, pl.smic_h_pct_chg, "");
    document.getElementById("peerChipEtf").innerHTML =
      pl.chip_etf_price !== null && pl.chip_etf_price !== undefined
        ? `${fmtNum(pl.chip_etf_price, 3)} <span class="${Number(pl.chip_etf_pct_chg) >= 0 ? "pos" : "neg"}" style="font-size:0.76rem">(${fmtSignedPct(pl.chip_etf_pct_chg)})</span>`
        : "--";
    document.getElementById("peerHsi").innerHTML = fmtQuoteCell(pl.hsi_last, pl.hsi_pct_chg, "");
    document.getElementById("peerHstech").innerHTML = fmtQuoteCell(pl.hstech_last, pl.hstech_pct_chg, "");
    document.getElementById("ahVerdictBox").textContent = pl.ah_verdict_cn || "";

    // News (Bottom summary list + Right-hand Bull/Bear Live Sidebar)
    const newsEl = document.getElementById("hkNewsList");
    const newsArr =
      (latestNewsRadar && latestNewsRadar.all_items && latestNewsRadar.all_items.slice(0, 5)) ||
      data.recent_news ||
      [];
    if (!newsArr.length) {
      newsEl.innerHTML = `<div style="color:#94a3b8">近期暂无触发异常阈值的重大公告，当前价格主要由半导体板块景气与港股日内量价驱动。</div>`;
    } else {
      newsEl.innerHTML = newsArr
        .map((n) => {
          const sCls = n.is_veto
            ? "neg"
            : n.polarity === "BULLISH" || n.sentiment_score > 0.1
            ? "pos"
            : n.polarity === "BEARISH" || n.sentiment_score < -0.1
            ? "neg"
            : "";
          const badgeTxt = n.polarity_cn ? `${escHtml(n.polarity_cn)} · ` : "";
          return `<div style="padding:7px 10px;background:rgba(20,30,52,0.68);border-radius:8px;border:1px solid rgba(148,163,184,0.12)">
            <span style="font-family:var(--mono);font-size:0.72rem;color:#94a3b8">[${escHtml(n.published_at)} · ${escHtml(n.source)}]</span>
            <span class="${sCls}" style="margin-left:6px">${badgeTxt}${escHtml(n.title)}</span>
          </div>`;
        })
        .join("");
    }
    if (latestNewsRadar) {
      renderNewsSidebar(latestNewsRadar);
    }

    // Factor Breakdown & Rationale
    const factors = [
      ["多周期均线与箱体趋势", ap.tech_score],
      ["日内 VWAP 与盘口位置", ap.intraday_vwap_score],
      ["南向资金与量价承接流", ap.flow_score],
      ["688347/01347 折价安全垫", ap.ah_valuation_score],
      ["公告与事件催化情绪", ap.news_score],
    ];
    document.getElementById("factorBarsBox").innerHTML = factors
      .map(
        ([label, score]) => `
        <div class="f-row">
          <span style="color:#cbd5e1">${label}</span>
          <div class="f-track"><div class="f-fill" style="width:${Math.min(100, Math.max(4, score))}%"></div></div>
          <span style="font-family:var(--mono);font-weight:700;text-align:right;color:#f8fafc">${fmtNum(score, 1)}</span>
        </div>`
      )
      .join("");

    document.getElementById("rationaleList").innerHTML = (ap.rationale || [])
      .map((r) => `<li>${r}</li>`)
      .join("");
    document.getElementById("warningList").innerHTML = (ap.risk_warnings || [])
      .map((w) => `<li>${w}</li>`)
      .join("");

    document.getElementById("emaSummarySub").textContent =
      `EMA5 ${fmtNum(t.ema_5, 2)} · EMA20 ${fmtNum(t.ema_20, 2)} · EMA60 ${fmtNum(t.ema_60, 2)} · RSI(14) ${fmtNum(t.rsi_14, 1)} · 量比 ${fmtNum(t.vol_ratio_20d, 2)}x`;
    document.getElementById("atrBadge").textContent = `ATR(14) ${fmtNum(t.atr_14, 2)} HKD`;
    document.getElementById("intradayCountBadge").textContent = `分时采样 ${(data.intraday_series || []).length} 点`;

    drawIntradayChart(data.intraday_series || [], q, ap);
    drawDailyKlineChart(data.daily_bars || [], ap);
  }

  function renderLevelCards(containerId, levels, side) {
    const box = document.getElementById(containerId);
    if (!box) return;
    const curPx = latestPayload && latestPayload.quote ? Number(latestPayload.quote.last) : null;
    box.innerHTML = levels
      .map((lv) => {
        const isStop = lv.direction === "STOP";
        const isBrk = lv.code === "BUY_BREAKOUT";
        const cardCls = isStop ? "stop-lv" : side === "buy" ? "buy-lv" : "sell-lv";
        const priceColor = isStop ? "#c4b5fd" : side === "buy" ? "#fb7185" : "#34d399";
        const edgeLabel =
          lv.edge_ref_label_cn || (side === "buy" ? "至第一止盈扣费净空间" : "相对首选买点扣费净收益");
        const postAvgSpan =
          lv.post_trade_avg_cost_hkd && lv.post_trade_avg_cost_hkd > 0
            ? `<span>+1手后均价: <strong style="color:#38bdf8">${fmtNum(lv.post_trade_avg_cost_hkd, 2)} HKD</strong></span>`
            : "";
        const slotType = isStop ? "stop" : isBrk ? "breakout" : side === "buy" ? "buy" : "sell";
        const reached =
          curPx !== null &&
          (isStop
            ? curPx <= lv.price_hkd
            : isBrk || side === "sell"
            ? curPx >= lv.price_hkd
            : curPx <= lv.price_hkd);
        const reachBadge = reached
          ? `<span class="tag buy" style="margin-left:6px;font-size:0.7rem">⚡ 已触达</span>`
          : "";
        return `
          <div class="level-card ${cardCls}">
            <div class="lv-top">
              <div class="lv-title">${lv.badge_cn} · ${lv.label}${reachBadge}</div>
              <div style="display:flex;align-items:center;gap:8px">
                <div class="lv-price" style="color:${priceColor}">${fmtNum(lv.price_hkd, 2)} HKD</div>
                <button type="button" class="lv-pin-btn" data-pin-slot="${slotType}" data-pin-price="${lv.price_hkd}">
                  🔔 设此价弹窗
                </button>
              </div>
            </div>
            <div class="lv-meta">
              <span>距实时现价: <strong style="color:#f8fafc">${fmtSignedPct(lv.diff_from_last_pct)}</strong></span>
              <span>1手(1,000股): <strong style="color:#f8fafc">${Number(lv.lot_amount_hkd).toLocaleString()} HKD</strong></span>
              <span>${edgeLabel}: <strong style="color:${lv.net_edge_after_fee_pct >= 0 ? "#fb7185" : "#34d399"}">${fmtSignedPct(lv.net_edge_after_fee_pct)}</strong></span>
              ${postAvgSpan}
            </div>
            <div class="lv-cond">🎯 <strong>触发条件：</strong>${lv.trigger_condition}</div>
            <div class="lv-note">💡 <strong>执行细节：</strong>${lv.execution_note}</div>
          </div>`;
      })
      .join("");

    box.querySelectorAll("[data-pin-slot]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const slot = btn.getAttribute("data-pin-slot");
        const px = parseFloat(btn.getAttribute("data-pin-price"));
        if (!slot || !(px > 0)) return;
        alertState[slot] = roundHkTick(px);
        alertState.enabled = true;
        slotLastFiredAt[slot.toUpperCase()] = 0;
        saveAlertConfig();
        syncAlertControlUI();
        const logEl = document.getElementById("lastAlertLogTxt");
        if (logEl) {
          logEl.textContent = `已锁定新提醒价：${slot === "buy" ? "低吸买入 ≤" : slot === "breakout" ? "突破追涨 ≥" : slot === "sell" ? "卖出止盈 ≥" : "破位止损 ≤"} ${px.toFixed(2)} HKD`;
          logEl.style.color = "#fde68a";
        }
        if (latestPayload) {
          evaluatePriceAlerts(latestPayload, true);
          drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
        }
      });
    });
  }

  function drawIntradayChart(series, quote, plan) {
    const canvas = document.getElementById("hkIntradayCanvas");
    if (!canvas || !series.length) return;
    const { ctx, width, height } = setupHiDPICanvas(canvas);
    ctx.clearRect(0, 0, width, height);

    const pad = { top: 18, right: 78, bottom: 26, left: 14 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const prices = series.map((p) => p.price);
    const vwaps = series.map((p) => p.vwap);
    const buyLineVal = alertState.buy > 0 ? alertState.buy : plan.ideal_buy_price;
    const sellLineVal = alertState.sell > 0 ? alertState.sell : plan.intraday_t0_sell_price;
    const activeCostPx =
      latestPayload && latestPayload.position && latestPayload.position.has_position
        ? Number(latestPayload.position.cost_price)
        : 0;
    const refLevels = [buyLineVal, sellLineVal, quote.prev_close].filter((v) => v > 0);
    if (activeCostPx > 0 && activeCostPx >= quote.last * 0.85 && activeCostPx <= quote.last * 1.15) {
      refLevels.push(activeCostPx);
    }
    const allVals = prices.concat(vwaps, refLevels);
    let minY = Math.min(...allVals);
    let maxY = Math.max(...allVals);
    const span = Math.max(maxY - minY, 0.4);
    minY -= span * 0.08;
    maxY += span * 0.08;

    const xOf = (i) => pad.left + (i / Math.max(series.length - 1, 1)) * plotW;
    const yOf = (v) => pad.top + ((maxY - v) / (maxY - minY)) * plotH;

    // Subtle horizontal grid
    ctx.strokeStyle = "rgba(148, 163, 184, 0.1)";
    ctx.lineWidth = 1;
    for (let g = 0; g <= 4; g++) {
      const gy = pad.top + (g / 4) * plotH;
      ctx.beginPath();
      ctx.moveTo(pad.left, gy);
      ctx.lineTo(pad.left + plotW, gy);
      ctx.stroke();
    }

    // Horizontal reference helper
    function drawRefLine(val, color, label) {
      if (val < minY || val > maxY) return;
      const y = yOf(val);
      ctx.save();
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = color;
      ctx.font = "600 11px JetBrains Mono, monospace";
      ctx.fillText(`${label} ${val.toFixed(2)}`, pad.left + plotW + 5, y + 4);
      ctx.restore();
    }

    drawRefLine(quote.prev_close, "rgba(148, 163, 184, 0.65)", "昨收");
    drawRefLine(buyLineVal, "#fb7185", "买弹窗");
    drawRefLine(sellLineVal, "#34d399", "卖弹窗");
    if (activeCostPx > 0) {
      drawRefLine(activeCostPx, "#e879f9", "成本");
    }

    // Area fill under intraday price
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    grad.addColorStop(0, "rgba(56, 189, 248, 0.28)");
    grad.addColorStop(1, "rgba(56, 189, 248, 0.01)");
    ctx.beginPath();
    series.forEach((p, i) => {
      if (i === 0) ctx.moveTo(xOf(i), yOf(p.price));
      else ctx.lineTo(xOf(i), yOf(p.price));
    });
    ctx.lineTo(xOf(series.length - 1), pad.top + plotH);
    ctx.lineTo(xOf(0), pad.top + plotH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // VWAP dashed curve
    ctx.save();
    ctx.setLineDash([4, 3]);
    ctx.strokeStyle = "#f59e0b";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    series.forEach((p, i) => {
      if (i === 0) ctx.moveTo(xOf(i), yOf(p.vwap));
      else ctx.lineTo(xOf(i), yOf(p.vwap));
    });
    ctx.stroke();
    ctx.restore();

    // Real-time price curve
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.1;
    ctx.beginPath();
    series.forEach((p, i) => {
      if (i === 0) ctx.moveTo(xOf(i), yOf(p.price));
      else ctx.lineTo(xOf(i), yOf(p.price));
    });
    ctx.stroke();

    // Latest pulse dot
    const lx = xOf(series.length - 1);
    const ly = yOf(series[series.length - 1].price);
    ctx.fillStyle = "#38bdf8";
    ctx.beginPath();
    ctx.arc(lx, ly, 4, 0, Math.PI * 2);
    ctx.fill();

    // Time axis labels
    ctx.fillStyle = "#94a3b8";
    ctx.font = "11px JetBrains Mono, monospace";
    const step = Math.max(1, Math.floor(series.length / 4));
    for (let i = 0; i < series.length; i += step) {
      ctx.fillText(series[i].time, xOf(i), height - 6);
    }
  }

  function drawDailyKlineChart(bars, plan) {
    const canvas = document.getElementById("hkDailyCanvas");
    if (!canvas) return;
    const { ctx, width, height } = setupHiDPICanvas(canvas);
    ctx.clearRect(0, 0, width, height);

    if (!bars.length) {
      ctx.fillStyle = "#94a3b8";
      ctx.font = "13px sans-serif";
      ctx.fillText("启动 `python main.py serve` 后自动加载 01347.HK 近 40 日前复权 K 线与均线", 24, height / 2);
      return;
    }

    const pad = { top: 18, right: 66, bottom: 26, left: 12 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    let minP = Infinity;
    let maxP = -Infinity;
    bars.forEach((b) => {
      minP = Math.min(minP, b.low, b.ema5, b.ema20, b.ema60);
      maxP = Math.max(maxP, b.high, b.ema5, b.ema20, b.ema60);
    });
    const span = Math.max(maxP - minP, 1.0);
    minP -= span * 0.06;
    maxP += span * 0.06;

    const n = bars.length;
    const slotW = plotW / n;
    const bodyW = Math.max(3, Math.min(10, slotW * 0.62));
    const xCenter = (i) => pad.left + (i + 0.5) * slotW;
    const yOf = (v) => pad.top + ((maxP - v) / (maxP - minP)) * plotH;

    // Grid
    ctx.strokeStyle = "rgba(148, 163, 184, 0.1)";
    for (let g = 0; g <= 4; g++) {
      const gy = pad.top + (g / 4) * plotH;
      const val = maxP - (g / 4) * (maxP - minP);
      ctx.beginPath();
      ctx.moveTo(pad.left, gy);
      ctx.lineTo(pad.left + plotW, gy);
      ctx.stroke();
      ctx.fillStyle = "#94a3b8";
      ctx.font = "10px JetBrains Mono, monospace";
      ctx.fillText(val.toFixed(1), pad.left + plotW + 6, gy + 3);
    }

    // Candlesticks (Chinese convention: Red up, Green down)
    bars.forEach((b, i) => {
      const cx = xCenter(i);
      const isUp = b.close >= b.open;
      const color = isUp ? "#fb7185" : "#34d399";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(cx, yOf(b.high));
      ctx.lineTo(cx, yOf(b.low));
      ctx.stroke();

      const topY = yOf(Math.max(b.open, b.close));
      const botY = yOf(Math.min(b.open, b.close));
      ctx.fillRect(cx - bodyW / 2, topY, bodyW, Math.max(1.5, botY - topY));
    });

    // EMA lines
    function drawEma(key, color) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      bars.forEach((b, i) => {
        if (i === 0) ctx.moveTo(xCenter(i), yOf(b[key]));
        else ctx.lineTo(xCenter(i), yOf(b[key]));
      });
      ctx.stroke();
    }
    drawEma("ema5", "#38bdf8");
    drawEma("ema20", "#f59e0b");
    drawEma("ema60", "#a78bfa");

    // Draw holding cost line on 40D K-line if within chart range
    const klineCostPx =
      latestPayload && latestPayload.position && latestPayload.position.has_position
        ? Number(latestPayload.position.cost_price)
        : 0;
    if (klineCostPx >= minP && klineCostPx <= maxP) {
      const cy = yOf(klineCostPx);
      ctx.save();
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = "#e879f9";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(pad.left, cy);
      ctx.lineTo(pad.left + plotW, cy);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#e879f9";
      ctx.font = "700 10px JetBrains Mono, monospace";
      ctx.fillText(`成本 ${klineCostPx.toFixed(2)}`, pad.left + 6, Math.max(pad.top + 12, cy - 4));
      ctx.restore();
    }

    // Date ticks
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px JetBrains Mono, monospace";
    [0, Math.floor(n / 2), n - 1].forEach((idx) => {
      if (bars[idx]) {
        ctx.fillText(bars[idx].date.slice(5), Math.max(pad.left, xCenter(idx) - 16), height - 6);
      }
    });
  }

  function resetCountdown() {
    const sel = document.getElementById("autoRefreshSelect");
    const sec = parseInt(sel ? sel.value : "10", 10) || 0;
    secondsLeft = sec;
    if (autoTimer) clearInterval(autoTimer);
    if (countdownTimer) clearInterval(countdownTimer);

    const cdEl = document.getElementById("countdownText");
    if (sec <= 0) {
      if (cdEl) cdEl.textContent = "手动";
      return;
    }
    if (cdEl) cdEl.textContent = `${secondsLeft}s`;

    countdownTimer = setInterval(() => {
      secondsLeft = Math.max(0, secondsLeft - 1);
      const el = document.getElementById("countdownText");
      if (el) el.textContent = `${secondsLeft}s`;
    }, 1000);

    autoTimer = setInterval(() => {
      refreshHk1347(false);
    }, sec * 1000);
  }

  // ==================== DYNAMIC BULLISH / BEARISH NEWS SIDEBAR ENGINE ====================
  function escHtml(str) {
    return String(str === null || str === undefined ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function defaultClientRules() {
    return [
      {
        rule_id: "R1",
        name: "晶圆代工景气与稼动率",
        weight_range: "+32 / -32",
        bullish_criteria: "满载、涨价、扩产、流片成功、良率提升、订单饱满、量产、功率器件、AI芯片",
        bearish_criteria: "砍单、降价、产能过剩、去库存缓慢、稼动率下滑、需求疲软、停产",
      },
      {
        rule_id: "R2",
        name: "财报业绩指引与大行研报",
        weight_range: "+30 / -32",
        bullish_criteria: "超预期、上调目标价、买入评级、跑赢大市、扭亏、毛利率回升、营收增长",
        bearish_criteria: "不及预期、下调目标价、下调评级、跑输大市、亏损扩大、毛利率承压",
      },
      {
        rule_id: "R3",
        name: "港股外资持仓与资本运作",
        weight_range: "+26 / -34",
        bullish_criteria: "增持、加仓、回购、港股通净买入、大基金增资、资产注入、战略配售",
        bearish_criteria: "减持、清仓、折价配售、先旧后新、抽血、解禁、南向资金净卖出、做空",
      },
      {
        rule_id: "R4",
        name: "产业政策催化 vs 地缘管制",
        weight_range: "+24 / -58 (VETO)",
        bullish_criteria: "国产替代、大基金三期、自主可控、芯片补贴、研发突破",
        bearish_criteria: "实体清单、出口管制、制裁、禁令、断供、立案调查、停牌核查",
      },
      {
        rule_id: "R5",
        name: "半导体赛道与港股盘口共振",
        weight_range: "+20 / -22",
        bullish_criteria: "集体拉升、芯片股走强、主力净流入、站上均价线 VWAP、AH高折价安全垫",
        bearish_criteria: "跳水、集体走弱、主力净流出、跌破均价线 VWAP、获利回吐",
      },
      {
        rule_id: "R6",
        name: "数值语义与持仓变动正则",
        weight_range: "+28 / -38",
        bullish_criteria: "持股比例从X%升至Y%、同比/环比大增≥15%、成交额刷新历史天量",
        bearish_criteria: "持股比例从X%降至Y%、同比/环比下滑≥15%、盘中重挫≥3%",
      },
    ];
  }

  function buildBrowserFallbackNewsRadar(data) {
    const q = (data && data.quote) || {};
    const pl = (data && data.peer_linkage) || {};
    const nowTs = q.quote_time || new Date().toTimeString().slice(0, 8);
    const items = [];
    const pct = Number(q.pct_chg || 0);
    const vwap = Number(q.vwap || q.last || 0);
    const last = Number(q.last || 0);

    if (pct >= 0.6 || (vwap > 0 && last > vwap * 1.004)) {
      items.push({
        news_id: `bf_bull_tape_${Math.round(pct * 10)}`,
        published_at: nowTs,
        title: `01347.HK 盘中走强 (${fmtSignedPct(pct)})，现价 ${fmtNum(last, 2)} 站稳日内均价 VWAP (${fmtNum(vwap, 2)}) 上方`,
        summary: `港股华虹半导体多头承接积极，实时成交额 ${fmtNum(q.turnover_yi_hkd, 2)} 亿港元。`,
        source: "港交所 LV1 盘口雷达",
        url: "",
        scope: "HK_TECH_TAPE",
        scope_cn: "⚡ 实时盘口异动",
        polarity: "BULLISH",
        polarity_level: pct >= 2.5 ? "STRONG_BULL" : "BULL",
        polarity_cn: pct >= 2.5 ? "🔥 重大利好" : "🔴 偏多利好",
        impact_score: Math.min(48, 20 + pct * 5),
        sentiment_score: 0.35,
        matched_rules: ["R5 赛道与盘面走强"],
        matched_keywords: ["站上VWAP", "盘中走强"],
        is_veto: false,
      });
    } else if (pct <= -0.6 || (vwap > 0 && last < vwap * 0.996)) {
      items.push({
        news_id: `bf_bear_tape_${Math.round(pct * 10)}`,
        published_at: nowTs,
        title: `01347.HK 日内回调承压 (${fmtSignedPct(pct)})，现价运行于日内均价线 VWAP (${fmtNum(vwap, 2)}) 下方`,
        summary: `短线抛压占优，建议耐心等待回踩低吸支撑位企稳信号，切勿盲目接飞刀。`,
        source: "港交所 LV1 盘口雷达",
        url: "",
        scope: "HK_TECH_TAPE",
        scope_cn: "⚡ 实时盘口异动",
        polarity: "BEARISH",
        polarity_level: pct <= -3.0 ? "STRONG_BEAR" : "BEAR",
        polarity_cn: pct <= -3.0 ? "🚨 重大利空" : "🟢 偏空利空",
        impact_score: Math.max(-48, -20 + pct * 5),
        sentiment_score: -0.35,
        matched_rules: ["R5 板块走弱/盘口抛压"],
        matched_keywords: ["低于VWAP", "回调承压"],
        is_veto: false,
      });
    }

    if (Number(pl.h_discount_to_a_pct || 0) >= 48) {
      items.push({
        news_id: "bf_ah_discount",
        published_at: nowTs,
        title: `华虹港股较科创板 688347.SH 深度折价 ${fmtNum(pl.h_discount_to_a_pct, 1)}%，具备跨市场估值安全垫`,
        summary: `同股同权下 H 股折价率处于高位区间，中线南向配置性价比突出。`,
        source: "AH 跨市场实时比价",
        url: "",
        scope: "HK_TECH_TAPE",
        scope_cn: "⚡ 实时盘口异动",
        polarity: "BULLISH",
        polarity_level: "BULL",
        polarity_cn: "🔴 偏多利好",
        impact_score: 24,
        sentiment_score: 0.24,
        matched_rules: ["R5 赛道与盘面走强"],
        matched_keywords: ["深度折价", "安全垫"],
        is_veto: false,
      });
    }

    if (pl.smic_h_pct_chg !== null && pl.smic_h_pct_chg !== undefined && Math.abs(Number(pl.smic_h_pct_chg)) >= 0.8) {
      const smicUp = Number(pl.smic_h_pct_chg) > 0;
      items.push({
        news_id: `bf_smic_${smicUp ? "up" : "dn"}`,
        published_at: nowTs,
        title: `同业龙头中芯国际 (00981.HK) 盘中${smicUp ? "走强" : "走弱"} (${fmtSignedPct(pl.smic_h_pct_chg)})，港股晶圆双雄共振`,
        summary: `港股晶圆代工板块资金联动紧密，可参照龙头情绪验证买卖点位突破有效性。`,
        source: "港股同业联动监控",
        url: "",
        scope: "INDUSTRY",
        scope_cn: "🔬 芯片/港股链",
        polarity: smicUp ? "BULLISH" : "BEARISH",
        polarity_level: smicUp ? "BULL" : "BEAR",
        polarity_cn: smicUp ? "🔴 偏多利好" : "🟢 偏空利空",
        impact_score: smicUp ? 20 : -20,
        sentiment_score: smicUp ? 0.2 : -0.2,
        matched_rules: [smicUp ? "R5 赛道与盘面走强" : "R5 板块走弱/盘口抛压"],
        matched_keywords: ["00981.HK", smicUp ? "走强" : "走弱"],
        is_veto: false,
      });
    }

    const bullItems = items.filter((x) => x.polarity === "BULLISH");
    const bearItems = items.filter((x) => x.polarity === "BEARISH");
    const netIdx = bullItems.length - bearItems.length > 0 ? 32 : bullItems.length < bearItems.length ? -28 : 0;
    return {
      refreshed_at: nowTs,
      data_mode: "BROWSER_TAPE_RADAR",
      total_count: items.length,
      bullish_count: bullItems.length,
      bearish_count: bearItems.length,
      neutral_count: 0,
      net_sentiment_index: netIdx,
      barometer_label_cn:
        netIdx > 10 ? "🔴 盘口偏多共振" : netIdx < -10 ? "🟢 盘口短线承压" : "⚖️ 盘口多空均衡",
      rules: defaultClientRules(),
      all_items: items,
      bullish_items: bullItems,
      bearish_items: bearItems,
      neutral_items: [],
    };
  }

  function ingestNewsRadar(radar, flashOnUpdate = false) {
    const allArr = radar && (radar.all_items || radar.items);
    if (!radar || !Array.isArray(allArr)) return;
    radar.all_items = allArr;
    newlyArrivedIds.clear();
    allArr.forEach((item) => {
      if (!item || !item.news_id) return;
      if (hasSeededNewsIds && !seenNewsIds.has(item.news_id)) {
        newlyArrivedIds.add(item.news_id);
      }
      seenNewsIds.add(item.news_id);
    });
    hasSeededNewsIds = true;
    latestNewsRadar = radar;
    renderNewsSidebar(radar);

    if (flashOnUpdate || newlyArrivedIds.size > 0) {
      const sb = document.getElementById("hkNewsSidebar");
      if (sb) {
        sb.classList.add("flash-news");
        setTimeout(() => sb.classList.remove("flash-news"), 650);
      }
    }
  }

  async function refreshNewsRadarOnly(forcePost = false) {
    if (isFetchingNews) return;
    isFetchingNews = true;
    const btn = document.getElementById("btnRefreshNewsOnly");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "⏳ 刷新中";
    }

    const relPath = `${forcePost ? "/api/hk1347/news/refresh" : "/api/hk1347/news"}?_=${Date.now()}`;
    let radar = null;

    if (window.location.protocol !== "file:") {
      try {
        const resp = await fetch(relPath, { method: forcePost ? "POST" : "GET", cache: "no-store" });
        if (resp.ok) radar = await resp.json();
      } catch (_) {}
    }
    if (!radar && window.location.port !== "8688") {
      try {
        const respLocal = await fetch(`http://127.0.0.1:8688${relPath}`, {
          method: forcePost ? "POST" : "GET",
          cache: "no-store",
        });
        if (respLocal.ok) radar = await respLocal.json();
      } catch (_) {}
    }

    if (radar && Array.isArray(radar.all_items || radar.items)) {
      ingestNewsRadar(radar, true);
    } else if (latestPayload && !latestNewsRadar) {
      ingestNewsRadar(buildBrowserFallbackNewsRadar(latestPayload), true);
    }

    if (btn) {
      btn.disabled = false;
      btn.textContent = "🔄 刷消息";
    }
    resetNewsCountdown();
    isFetchingNews = false;
  }

  function renderSingleNewsCard(item) {
    const isBull = item.polarity === "BULLISH";
    const isBear = item.polarity === "BEARISH";
    const cardCls = item.is_veto ? "veto-card" : isBull ? "bull-card" : isBear ? "bear-card" : "";
    const badgeCls = isBull ? "bull" : isBear ? "bear" : "neutral";
    const scoreStr =
      item.impact_score > 0
        ? `+${Math.round(item.impact_score)}`
        : item.impact_score < 0
        ? `${Math.round(item.impact_score)}`
        : "0";
    const isNew = newlyArrivedIds.has(item.news_id);
    const newPill = isNew ? `<span class="ns-new-pill">🆕 新刷出</span>` : "";
    const vetoPill = item.is_veto
      ? `<span class="ns-badge" style="background:rgba(167,139,250,0.28);color:#ede9fe;border:1px solid rgba(167,139,250,0.55)">🛑 一票否决风险</span>`
      : "";

    const safeTitle = escHtml(item.title);
    const safeUrl = item.url && /^https?:\/\//i.test(item.url) ? escHtml(item.url) : "";
    const headlineHtml = safeUrl
      ? `<a class="ns-headline" href="${safeUrl}" target="_blank" rel="noopener noreferrer">${safeTitle} ↗</a>`
      : `<div class="ns-headline">${safeTitle}</div>`;

    const summaryHtml =
      item.summary && item.summary !== item.title
        ? `<div class="ns-summary">${escHtml(item.summary)}</div>`
        : "";

    const rules = (item.matched_rules || []).slice(0, 2);
    const kws = (item.matched_keywords || []).slice(0, 3);
    const ruleChips = rules
      .map((r) => `<span class="ns-rule-chip">📐 ${escHtml(r)}</span>`)
      .concat(kws.length ? [`<span class="ns-rule-chip">🔑 ${escHtml(kws.join(" / "))}</span>`] : [])
      .join("");

    const pubShort = String(item.published_at || "").replace(/^20\d{2}-/, "");

    return `
      <article class="ns-card ${cardCls}">
        <div class="ns-card-meta">
          <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
            <span class="ns-badge ${badgeCls}">${escHtml(item.polarity_cn || "⚪ 中性")} (${scoreStr})</span>
            ${vetoPill}
            <span class="ns-scope-tag">${escHtml(item.scope_cn || "关联动态")}</span>
            ${newPill}
          </div>
          <span style="font-family:var(--mono);color:#94a3b8">${escHtml(pubShort)}</span>
        </div>
        ${headlineHtml}
        ${summaryHtml}
        <div class="ns-rule-foot">
          <span>${escHtml(item.source || "实时快讯")}</span>
          ${ruleChips}
        </div>
      </article>
    `;
  }

  function renderNewsSidebar(radar) {
    const bodyEl = document.getElementById("nsScrollBody");
    if (!bodyEl || !radar) return;

    const modeBadge = document.getElementById("nsSourceModeBadge");
    if (modeBadge) {
      const isLiveMode = String(radar.data_mode || "").includes("LIVE");
      modeBadge.textContent = isLiveMode
        ? "东财/港交所/电报直连"
        : radar.data_mode === "BROWSER_TAPE_RADAR"
        ? "盘口实时归因"
        : "离线缓存";
      modeBadge.className = isLiveMode ? "pill emerald" : "pill amber";
    }

    const tsEl = document.getElementById("nsUpdatedAtTxt");
    if (tsEl) {
      const rawTs = radar.refreshed_at || radar.updated_at || "";
      tsEl.textContent = String(rawTs).split(" ").pop() || "--:--:--";
    }

    const bullN = Number(radar.bullish_count || 0);
    const bearN = Number(radar.bearish_count || 0);
    const neuN = Number(radar.neutral_count || 0);
    const total = Math.max(1, bullN + bearN + neuN);

    document.getElementById("nsBullCount").textContent = String(bullN);
    document.getElementById("nsNeutralCount").textContent = String(neuN);
    document.getElementById("nsBearCount").textContent = String(bearN);

    const bullBtn = document.getElementById("nsTabBullBtn");
    const bearBtn = document.getElementById("nsTabBearBtn");
    if (bullBtn) bullBtn.textContent = `🔴 利好(${bullN})`;
    if (bearBtn) bearBtn.textContent = `🟢 利空(${bearN})`;

    const netIdx = Number(radar.net_sentiment_index || 0);
    const netEl = document.getElementById("nsNetIndexVal");
    if (netEl) {
      netEl.textContent = `${netIdx >= 0 ? "+" : ""}${netIdx.toFixed(1)}`;
      netEl.style.color = netIdx > 12 ? "#fda4af" : netIdx < -12 ? "#6ee7b7" : "#cbd5e1";
    }
    const baroLabel = document.getElementById("nsBarometerLabel");
    if (baroLabel) {
      baroLabel.textContent = radar.barometer_label_cn || "⚖️ 多空因子均衡";
      baroLabel.style.color = netIdx > 12 ? "#fda4af" : netIdx < -12 ? "#6ee7b7" : "#fde68a";
    }

    document.getElementById("nsTugBull").style.width = `${Math.max(6, (bullN / total) * 100)}%`;
    document.getElementById("nsTugNeutral").style.width = `${Math.max(4, (neuN / total) * 100)}%`;
    document.getElementById("nsTugBear").style.width = `${Math.max(6, (bearN / total) * 100)}%`;

    const allList = radar.all_items || radar.items || [];
    const bullList = radar.bullish_items || allList.filter((x) => x.polarity === "BULLISH");
    const bearList = radar.bearish_items || allList.filter((x) => x.polarity === "BEARISH");
    const ruleSpecs = radar.rules && radar.rules.length ? radar.rules : defaultClientRules();

    if (activeNewsTab === "rules") {
      bodyEl.innerHTML =
        `<div style="font-size:0.75rem;color:#cbd5e1;padding:6px 8px;background:rgba(56,189,248,0.1);border:1px solid rgba(56,189,248,0.24);border-radius:8px">
          ⚙️ <strong>华虹 01347 专属六维多空分类引擎：</strong>标题权重 1.0x、摘要权重 0.45x，华虹/688347 直属消息赋予 1.25x 放大系数；总分 ≥ +14 判定<strong>利好</strong>，≤ -14 判定<strong>利空</strong>。
        </div>` +
        ruleSpecs
          .map(
            (r) => `
          <div class="ns-rule-spec-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
              <strong style="color:#f8fafc">${escHtml(r.rule_id)} · ${escHtml(r.name || r.name_cn)}</strong>
              <span style="font-family:var(--mono);font-size:0.7rem;color:#38bdf8">${escHtml(r.weight_range || r.weight_hint)}</span>
            </div>
            <div style="margin-bottom:4px"><span style="color:#fda4af;font-weight:700">🔴 利好判定：</span><span style="color:#cbd5e1">${escHtml(r.bullish_criteria || (r.bullish_keywords || []).join("、"))}</span></div>
            <div><span style="color:#6ee7b7;font-weight:700">🟢 利空判定：</span><span style="color:#cbd5e1">${escHtml(r.bearish_criteria || (r.bearish_keywords || []).join("、"))}</span></div>
          </div>`
          )
          .join("");
      return;
    }

    if (activeNewsTab === "split") {
      const bullHtml = bullList.length
        ? bullList.slice(0, 6).map(renderSingleNewsCard).join("")
        : `<div style="font-size:0.76rem;color:#94a3b8;padding:8px 10px;background:rgba(20,30,52,0.5);border-radius:8px">当前窗口暂无显著利好催化消息</div>`;
      const bearHtml = bearList.length
        ? bearList.slice(0, 6).map(renderSingleNewsCard).join("")
        : `<div style="font-size:0.76rem;color:#94a3b8;padding:8px 10px;background:rgba(20,30,52,0.5);border-radius:8px">当前窗口未检出减持、下调评级或制裁等利空信号</div>`;

      bodyEl.innerHTML = `
        <div class="ns-group-banner bull-banner">
          <span>🔴 实时利好催化池 (Bullish Catalysts)</span>
          <span>共 ${bullList.length} 条</span>
        </div>
        ${bullHtml}
        <div class="ns-group-banner bear-banner" style="margin-top:6px">
          <span>🟢 实时利空风险池 (Bearish Risks)</span>
          <span>共 ${bearList.length} 条</span>
        </div>
        ${bearHtml}
      `;
      return;
    }

    const targetArr =
      activeNewsTab === "bull" ? bullList : activeNewsTab === "bear" ? bearList : allList;
    if (!targetArr.length) {
      bodyEl.innerHTML = `<div style="color:#94a3b8;font-size:0.78rem;padding:18px 8px;text-align:center">当前筛选维度下暂无匹配消息，可切换至「⚖️ 对照」或「🕒 实时流」查看全部动态。</div>`;
      return;
    }
    bodyEl.innerHTML = targetArr.map(renderSingleNewsCard).join("");
  }

  function resetNewsCountdown() {
    const sel = document.getElementById("newsRefreshSelect");
    const sec = parseInt(sel ? sel.value : "30", 10) || 0;
    newsSecondsLeft = sec;
    if (newsAutoTimer) clearInterval(newsAutoTimer);
    if (newsCountdownTimer) clearInterval(newsCountdownTimer);

    const cdEl = document.getElementById("nsCountdownTxt");
    if (sec <= 0) {
      if (cdEl) cdEl.textContent = "手动";
      return;
    }
    if (cdEl) cdEl.textContent = `${newsSecondsLeft}s`;

    newsCountdownTimer = setInterval(() => {
      newsSecondsLeft = Math.max(0, newsSecondsLeft - 1);
      const el = document.getElementById("nsCountdownTxt");
      if (el) el.textContent = `${newsSecondsLeft}s`;
    }, 1000);

    newsAutoTimer = setInterval(() => {
      refreshNewsRadarOnly(false);
    }, sec * 1000);
  }

  document.addEventListener("DOMContentLoaded", () => {
    syncAlertControlUI();

    document.getElementById("btnRefreshLevels").addEventListener("click", () => refreshHk1347(true));
    document.getElementById("autoRefreshSelect").addEventListener("change", () => resetCountdown());

    // Alert Master / Sound / Permission / Sync / Test handlers
    document.getElementById("btnToggleAlertMaster").addEventListener("click", () => {
      alertState.enabled = !alertState.enabled;
      if (!alertState.enabled) stopTitleBlink();
      saveAlertConfig();
      syncAlertControlUI();
    });

    document.getElementById("btnToggleSound").addEventListener("click", () => {
      alertState.sound = !alertState.sound;
      saveAlertConfig();
      syncAlertControlUI();
      if (alertState.sound) playAlertChime("buy");
    });

    document.getElementById("btnRequestDesktopPerm").addEventListener("click", async () => {
      if (!("Notification" in window)) return;
      try {
        const perm = await Notification.requestPermission();
        updateDesktopPermBtnUI();
        if (perm === "granted") {
          new Notification("✅ 01347.HK 桌面弹窗已激活", {
            body: "当华虹宏力实时价格触达买入/卖出/止损线时，即使切换标签页也会收到桌面弹窗提醒。",
            tag: "hk1347-perm-ok",
          });
        }
      } catch (_) {
        updateDesktopPermBtnUI();
      }
    });

    document.getElementById("btnSyncQuantTargets").addEventListener("click", () => {
      if (latestPayload && latestPayload.action_plan) {
        syncTargetsFromActionPlan(latestPayload.action_plan, true);
        const logEl = document.getElementById("lastAlertLogTxt");
        if (logEl) {
          logEl.textContent = "已将 4 个弹窗阈值同步为最新量化推荐点位";
          logEl.style.color = "#38bdf8";
        }
        drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
      }
    });

    document.getElementById("btnTestPopupAlert").addEventListener("click", async () => {
      if ("Notification" in window && Notification.permission === "default") {
        try {
          await Notification.requestPermission();
          updateDesktopPermBtnUI();
        } catch (_) {}
      }
      const q = latestPayload ? latestPayload.quote : { last: 78.0, vwap: 77.7, round_trip_cost_pct: 0.28 };
      const isSellDemo = testDemoToggle % 2 === 1;
      testDemoToggle += 1;
      if (!isSellDemo) {
        const buyPx = alertState.buy || roundHkTick(q.last * 0.98);
        triggerBrowserPopupAlert({
          slot: "TEST_BUY",
          mode: "buy",
          badge: "🔴 建议低吸买入提醒 (演示预览)",
          shortTag: `买入信号 ${fmtNum(buyPx, 2)}`,
          title: `华虹宏力 (01347.HK) 触达预设买入位 ${fmtNum(buyPx, 2)} HKD`,
          desc: `实盘中当最新成交价回踩 ≤ ${fmtNum(buyPx, 2)} HKD 时，将自动弹出此窗口并发送浏览器系统桌面通知与提示音（再次点击测试按钮可预览【卖出止盈弹窗】）。`,
          curPrice: buyPx,
          targetLabel: "触发买入阈值 ≤",
          targetPrice: buyPx,
          extra: `当前真实盘口价：${fmtNum(q.last, 2)} HKD · 日内均价 VWAP：${fmtNum(q.vwap, 2)} HKD · 1手 = 1,000 股`,
        });
      } else {
        const sellPx = alertState.sell || roundHkTick(q.last * 1.03);
        triggerBrowserPopupAlert({
          slot: "TEST_SELL",
          mode: "sell",
          badge: "🟢 建议卖出/止盈提醒 (演示预览)",
          shortTag: `卖出信号 ${fmtNum(sellPx, 2)}`,
          title: `华虹宏力 (01347.HK) 触达预设卖出位 ${fmtNum(sellPx, 2)} HKD`,
          desc: `实盘中当最新成交价拉升 ≥ ${fmtNum(sellPx, 2)} HKD 时，将自动弹出此卖出止盈提醒，辅助执行港股 T+0 日内高抛或波段锁利。`,
          curPrice: sellPx,
          targetLabel: "触发卖出阈值 ≥",
          targetPrice: sellPx,
          extra: `当前真实盘口价：${fmtNum(q.last, 2)} HKD · 已扣除港股双边印花税及规费约 ${fmtNum(q.round_trip_cost_pct, 2)}%`,
        });
      }
    });

    // Editable watch threshold inputs
    [
      ["watchBuyInput", "buy", "BUY"],
      ["watchBreakoutInput", "breakout", "BREAKOUT"],
      ["watchSellInput", "sell", "SELL"],
      ["watchStopInput", "stop", "STOP"],
    ].forEach(([inputId, key, slot]) => {
      const el = document.getElementById(inputId);
      if (!el) return;
      el.addEventListener("change", () => {
        const v = parseFloat(el.value);
        if (v && v > 0) {
          alertState[key] = roundHkTick(v);
          el.value = alertState[key].toFixed(2);
          slotLastFiredAt[slot] = 0;
          saveAlertConfig();
          if (latestPayload) {
            evaluatePriceAlerts(latestPayload, true);
            drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
          }
        }
      });
    });

    // Modal dismiss & re-anchor buttons
    const closeAlertModal = () => {
      const overlay = document.getElementById("hkAlertModalOverlay");
      if (overlay) overlay.classList.remove("show");
      stopTitleBlink();
    };
    document.getElementById("btnModalAck").addEventListener("click", closeAlertModal);
    document.getElementById("btnModalReanchor").addEventListener("click", () => {
      if (latestPayload && latestPayload.action_plan) {
        syncTargetsFromActionPlan(latestPayload.action_plan, true);
        drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
      }
      closeAlertModal();
    });
    document.getElementById("hkAlertModalOverlay").addEventListener("click", (e) => {
      if (e.target && e.target.id === "hkAlertModalOverlay") closeAlertModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeAlertModal();
    });
    window.addEventListener("focus", stopTitleBlink);

    document.getElementById("btnApplyOverride").addEventListener("click", () => {
      const val = parseFloat(document.getElementById("overridePriceInput").value);
      if (val && val > 0) {
        activeOverridePrice = val;
        forceBypassAlertCooldown = true;
        refreshHk1347(false);
      }
    });

    document.getElementById("overridePriceInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        document.getElementById("btnApplyOverride").click();
      }
    });

    document.getElementById("btnClearOverride").addEventListener("click", () => {
      activeOverridePrice = null;
      document.getElementById("overridePriceInput").value = "";
      refreshHk1347(true);
    });

    // Position cost-basis controls & trade fill cost calculator
    const btnSaveCost = document.getElementById("btnSaveCostPrice");
    if (btnSaveCost) {
      btnSaveCost.addEventListener("click", () => {
        const cpVal = parseFloat(document.getElementById("costPriceInput").value);
        const shVal = parseInt(document.getElementById("costSharesInput").value, 10) || 1000;
        if (!Number.isFinite(cpVal) || cpVal <= 0) {
          const noteEl = document.getElementById("posUpdatedNote");
          if (noteEl) {
            noteEl.textContent = "⚠️ 请输入有效的港币成本价（例如 78.50），或点击「清空(空仓)」";
            noteEl.style.color = "#fda4af";
          }
          return;
        }
        saveCostPosition(cpVal, shVal, "手动更新持仓成本");
      });
    }

    ["costPriceInput", "costSharesInput"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && btnSaveCost) btnSaveCost.click();
        });
      }
    });

    const btnClearCost = document.getElementById("btnClearCostPrice");
    if (btnClearCost) {
      btnClearCost.addEventListener("click", () => {
        const cpEl = document.getElementById("costPriceInput");
        if (cpEl) cpEl.value = "";
        saveCostPosition(null, 1000, "");
      });
    }

    const btnToggleTrade = document.getElementById("btnToggleTradeCalc");
    if (btnToggleTrade) {
      btnToggleTrade.addEventListener("click", () => {
        const drawer = document.getElementById("tradeCalcDrawer");
        if (!drawer) return;
        const open = drawer.classList.toggle("open");
        if (open) {
          const pxEl = document.getElementById("tradeExecPriceInput");
          if (pxEl && !pxEl.value && latestPayload && latestPayload.quote) {
            pxEl.value = Number(latestPayload.quote.last).toFixed(2);
          }
        }
      });
    }

    const btnFillLivePx = document.getElementById("btnFillLivePxToTrade");
    if (btnFillLivePx) {
      btnFillLivePx.addEventListener("click", () => {
        const pxEl = document.getElementById("tradeExecPriceInput");
        if (pxEl && latestPayload && latestPayload.quote) {
          pxEl.value = Number(latestPayload.quote.last).toFixed(2);
        }
      });
    }

    const btnApplyTrade = document.getElementById("btnApplyTradeCalc");
    if (btnApplyTrade) {
      btnApplyTrade.addEventListener("click", () => {
        const side = document.getElementById("tradeSideSelect").value || "BUY";
        const px = parseFloat(document.getElementById("tradeExecPriceInput").value);
        const sh = parseInt(document.getElementById("tradeExecSharesInput").value, 10) || 1000;
        if (!Number.isFinite(px) || px <= 0 || sh <= 0) {
          const noteEl = document.getElementById("posUpdatedNote");
          if (noteEl) {
            noteEl.textContent = "⚠️ 请输入有效的成交均价与成交股数（如 1000 股）";
            noteEl.style.color = "#fda4af";
          }
          return;
        }
        applyTradeAndRecalc(side, px, sh);
      });
    }

    const btnPinProtect = document.getElementById("btnPinProtectStop");
    if (btnPinProtect) {
      btnPinProtect.addEventListener("click", () => {
        if (latestPayload && latestPayload.position && latestPayload.position.protect_stop_price > 0) {
          const px = roundHkTick(latestPayload.position.protect_stop_price);
          alertState.stop = px;
          alertState.enabled = true;
          slotLastFiredAt.STOP = 0;
          saveAlertConfig();
          syncAlertControlUI();
          const logEl = document.getElementById("lastAlertLogTxt");
          if (logEl) {
            logEl.textContent = `已将保护止损线 ${px.toFixed(2)} HKD 设为自动弹窗监控`;
            logEl.style.color = "#c4b5fd";
          }
          drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
        }
      });
    }

    window.addEventListener("resize", () => {
      if (latestPayload) {
        drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
        drawDailyKlineChart(latestPayload.daily_bars || [], latestPayload.action_plan);
      }
    });

    refreshHk1347(false);
    resetNewsCountdown();

    // News Sidebar controls & filter tabs
    const btnNewsOnly = document.getElementById("btnRefreshNewsOnly");
    if (btnNewsOnly) {
      btnNewsOnly.addEventListener("click", () => refreshNewsRadarOnly(true));
    }
    const selNewsFreq = document.getElementById("newsRefreshSelect");
    if (selNewsFreq) {
      selNewsFreq.addEventListener("change", () => resetNewsCountdown());
    }
    const tabsWrap = document.getElementById("newsFilterTabs");
    if (tabsWrap) {
      tabsWrap.querySelectorAll("[data-ns-tab]").forEach((tabBtn) => {
        tabBtn.addEventListener("click", () => {
          activeNewsTab = tabBtn.getAttribute("data-ns-tab") || "split";
          tabsWrap.querySelectorAll("[data-ns-tab]").forEach((b) => b.classList.remove("active"));
          tabBtn.classList.add("active");
          if (latestNewsRadar) renderNewsSidebar(latestNewsRadar);
        });
      });
    }
    const btnToggleSidebar = document.getElementById("btnToggleNewsSidebar");
    if (btnToggleSidebar) {
      btnToggleSidebar.addEventListener("click", () => {
        const ws = document.getElementById("hkWorkspaceLayout");
        if (!ws) return;
        const collapsed = ws.classList.toggle("sidebar-collapsed");
        btnToggleSidebar.textContent = collapsed ? "📰 展开消息侧栏" : "📰 利好/利空侧栏";
        setTimeout(() => {
          if (latestPayload) {
            drawIntradayChart(latestPayload.intraday_series || [], latestPayload.quote, latestPayload.action_plan);
            drawDailyKlineChart(latestPayload.daily_bars || [], latestPayload.action_plan);
          }
        }, 60);
      });
    }
  });
})();
