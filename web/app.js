const NODE_DETAILS = {
  sources_market: {
    tag: "MODULE INSPECTOR · LAYER 1A",
    title: "1A. A+H 行情与跨境资金源",
    desc: "统一接入沪深 A 股与港交所 H 股历史复权日线、盘中分钟级/快照行情、恒生 AH 溢价指数、南向港股通资金流与实时 HKD/CNY 汇率。",
    bullets: [
      "支持 AKShare 免费主源 + 轻量异步 HTTP 快照 + 确定性离线高保真回退，断网亦可验证全流程",
      "维护 A+H 同股同权配对字典（如 600036.SH ↔ 03968.HK、601088.SH ↔ 01088.HK）",
      "严格区分 A 股 100 股整手与港股动态每手股数 (Lot Size) 及分段最小价位表 (Spread Table)"
    ],
    path: "📂 模块路径: src/quant_ah/data/market_provider.py"
  },
  sources_news: {
    tag: "MODULE INSPECTOR · LAYER 1B",
    title: "1B. 法定公告与 7x24 财经快讯源",
    desc: "聚焦高可信度法定披露源（巨潮资讯 A 股公告、港交所披露易 HKEXnews 中英文公告）与高时效电报流，从源头提升信噪比。",
    bullets: [
      "精确记录秒级发布时间戳 published_at，盘后公告严禁计入当日收盘前信号（杜绝未来函数）",
      "实体链接器自动将公司简称、英文名映射至对应 A 股与 H 股双证券代码",
      "针对港股老千股常见『先旧后新折价配股 / 供股 / 合股 / 延迟业绩』建立最高优先级拦截词库"
    ],
    path: "📂 模块路径: src/quant_ah/data/news_provider.py"
  },
  data_layer: {
    tag: "MODULE INSPECTOR · LAYER 2",
    title: "2. 标准化主表与本地存储底座 (DuckDB + SQLite)",
    desc: "采用零运维单机列式分析库 DuckDB + Parquet 存储海量 K 线与因子序列，配合 SQLite 维护事务型信号状态、冷却锁与虚拟持仓。",
    bullets: [
      "DuckDB 支持亿级历史 K 线毫秒级向量化聚合与 Pandas 3.1 零拷贝交互",
      "SQLite 持久化 signals、shadow_positions、signal_audits、daily_reviews 四大核心账本",
      "内置 Data Readiness Gate，收盘复盘前自动核验数据落盘完整性"
    ],
    path: "📂 模块路径: src/quant_ah/data/storage.py"
  },
  quant_engine: {
    tag: "MODULE INSPECTOR · LAYER 3A",
    title: "3A. 走势与跨市场量化因子引擎",
    desc: "融合多周期技术趋势、聪明钱资金流向、AH 折溢价历史分位均值回归以及 PyTorch 深度学习时序特征。",
    bullets: [
      "多周期共振：EMA20/60 趋势多头 + 布林收口放量突破 + VWAP 承接度 + ATR 动态波动率",
      "AH 跨市场因子：滚动 250 日溢价率 Z-Score 极值回归 + 15:00-16:10 港股独交易时段尾盘传导",
      "依托 Conda d2l 环境 PyTorch 2.15 提供轻量时序动量辅助评分器"
    ],
    path: "📂 模块路径: src/quant_ah/analytics/technical/ & cross_market/"
  },
  nlp_engine: {
    tag: "MODULE INSPECTOR · LAYER 3B",
    title: "3B. 两级漏斗消息与事件驱动引擎",
    desc: "兼顾毫秒级盘中响应与长公告深度理解：第一级去重与规则快筛，第二级本地金融语义评分与可选外部 LLM API 精析。",
    bullets: [
      "SimHash 指纹去重合并 30 分钟内多平台转载快讯，防止同一利好被重复加权",
      "正负面催化结构化输出：回购注销、业绩预增、控股股东增持 vs 折价配售、减持、监管立案",
      "支持配置 DeepSeek / Qwen / OpenAI 兼容接口输出严格校验的 Pydantic 事件 Schema"
    ],
    path: "📂 模块路径: src/quant_ah/analytics/nlp_news/"
  },
  signal_risk: {
    tag: "MODULE INSPECTOR · LAYER 4 & 5",
    title: "4 & 5. 策略融合打分卡、硬风控与虚拟持仓闭环",
    desc: "零交易权限安全边界下的核心决策大脑：不仅生成买入代码，还通过 Shadow Portfolio 全程跟踪持仓直至发出止盈/止损卖出信号。",
    bullets: [
      "一票否决权 (Veto Rule)：遇重大负面公告无视技术图形直接阻断买入，持仓标的立即触发 RISK_EXIT",
      "A 股 T+1 锁：当日发出买入信号的 A 股锁死 LOCKED_T0，避免发出违规日内平仓指令",
      "硬风控：剔除 ST/仙股、一字涨停不追、港股扣除 0.28%+ 税费点差后评估净盈亏比、3 小时同向冷却"
    ],
    path: "📂 模块路径: src/quant_ah/strategy/ & src/quant_ah/risk/"
  },
  notifier: {
    tag: "MODULE INSPECTOR · LAYER 6A",
    title: "6A. 多渠道即时买卖信号推送网关",
    desc: "异步 HTTPX 极速推送格式化信号卡片，包含明确股票代码、关联 AH 代码、建议介入区间、2x ATR 止损位与核心触发逻辑。",
    bullets: [
      "原生支持飞书 Webhook、企业微信机器人、钉钉、Telegram Bot、iOS Bark 强提醒与终端输出",
      "区分盘前早报 (08:45)、盘中突发异动告警与盘后复盘总结三类卡片模板",
      "所有推送记录写入 SQLite 审计表，供盘后复盘系统逐笔核验"
    ],
    path: "📂 模块路径: src/quant_ah/notifier/"
  },
  auto_review: {
    tag: "MODULE INSPECTOR · LAYER 6B",
    title: "6B. 每日收盘+30min 自动复盘与策略验证引擎",
    desc: "在每个开盘日结束半小时后自动启动，客观检验当日大盘预判与每一笔买卖信号的真实含金量，驱动策略自我进化。",
    bullets: [
      "智能日历触发：A+H 常态日 15:30 固化 A 股 + 16:40 全市场总复盘；仅 A 股日 15:30；港股半日市 12:40",
      "逐笔信号审计：对比触发价 vs 收盘价、统计日内 MFE/MAE 择时精准度与卖出排雷避险幅度",
      "滚动胜率记分牌：统计 T-1~T-20 超额 Alpha，子策略胜率跌破 40% 自动亮黄灯预警，并生成明日观察池"
    ],
    path: "📂 模块路径: src/quant_ah/review/"
  }
};

const CALENDAR_SCENARIOS = {
  joint: {
    a: [
      { left: 6.2, width: 25.0, cls: "a-share", text: "09:30-11:30 早盘" },
      { left: 50.0, width: 25.0, cls: "a-share", text: "13:00-15:00 午盘" }
    ],
    h: [
      { left: 6.2, width: 31.25, cls: "h-share", text: "09:30-12:00 港股早盘" },
      { left: 50.0, width: 37.5, cls: "h-share", text: "13:00-16:00 午盘" },
      { left: 87.5, width: 3.5, cls: "leadlag", text: "CAS" }
    ],
    sys: [
      { left: 0, width: 5.5, cls: "a-share", text: "08:45早报" },
      { left: 31.25, width: 6.25, cls: "leadlag", text: "港独交易" },
      { left: 81.25, width: 6.0, cls: "a-share", text: "15:30固化" },
      { left: 75.0, width: 14.5, cls: "leadlag", text: "15:00-16:10尾盘传导" },
      { left: 93.5, width: 6.5, cls: "review", text: "16:40总复盘" }
    ],
    explain: "📌 常态 A+H 共同交易日：15:30 后台固化 A 股收盘与涨跌停数据；港股 16:10 收市竞价结束半小时后（16:40）自动触发 A+H 全市场深度复盘与信号验证推送。"
  },
  a_only: {
    a: [
      { left: 6.2, width: 25.0, cls: "a-share", text: "09:30-11:30 早盘" },
      { left: 50.0, width: 25.0, cls: "a-share", text: "13:00-15:00 午盘" }
    ],
    h: [
      { left: 6.2, width: 84.0, cls: "seg", text: "香港公众假期休市 (如圣诞/复活节/重阳)" }
    ],
    sys: [
      { left: 0, width: 5.5, cls: "a-share", text: "08:45早报" },
      { left: 81.25, width: 13.0, cls: "review", text: "15:30 自动完整复盘 (A股收盘+30m)" }
    ],
    explain: "📌 仅 A 股开盘日：识别到港股全天休市，全市场最后收盘时间为 A 股 15:00，自动提前至 15:30 执行当日完整复盘与策略验证！"
  },
  hk_only: {
    a: [
      { left: 6.2, width: 69.0, cls: "seg", text: "内地长假或调休休市 (如国庆黄金周/五一)" }
    ],
    h: [
      { left: 6.2, width: 31.25, cls: "h-share", text: "09:30-12:00 港股早盘" },
      { left: 50.0, width: 37.5, cls: "h-share", text: "13:00-16:00 午盘" },
      { left: 87.5, width: 3.5, cls: "leadlag", text: "16:10" }
    ],
    sys: [
      { left: 0, width: 5.5, cls: "h-share", text: "08:45早报" },
      { left: 93.5, width: 6.5, cls: "review", text: "16:40港股复盘" }
    ],
    explain: "📌 仅 H 股全日市：港股 16:10 收市竞价结束后，于 16:40 自动触发港股信号复盘，并额外输出『假期港股累计表现对节后 A 股开盘映射预判』。"
  },
  hk_half: {
    a: [
      { left: 6.2, width: 69.0, cls: "seg", text: "内地除夕休市" }
    ],
    h: [
      { left: 6.2, width: 31.25, cls: "h-share", text: "09:30-12:00 港股半日市" },
      { left: 37.5, width: 3.5, cls: "leadlag", text: "12:10收市" }
    ],
    sys: [
      { left: 45.8, width: 16.0, cls: "review", text: "12:40 自动复盘 (半日市收盘+30m)" }
    ],
    explain: "📌 港股半日市（除夕/圣诞前夕/元旦前夕）：12:08-12:10 随机收市竞价结束，调度器自动在半小时后的 12:40 准时完成半日市复盘！"
  }
};

const DEFAULT_AUDITS = [
  {
    time: "10:15:08",
    symbol: "03968.HK 招商银行",
    market: "港股 H股 (T+0)",
    action: "STRONG_BUY · 量价+消息共振",
    actionCls: "buy",
    priceStr: "52.10 → 52.30 HKD (+0.38%)",
    pnlPositive: true,
    mfeMae: "+1.15% / -0.28%",
    verdict: "✅ 有效放量突破，承接强劲"
  },
  {
    time: "11:05:22",
    symbol: "00981.HK 中芯国际",
    market: "港股 H股 (T+0)",
    action: "BUY · AH极值折价+科技催化",
    actionCls: "buy",
    priceStr: "53.40 → 54.00 HKD (+0.84%)",
    pnlPositive: true,
    mfeMae: "+1.68% / -0.45%",
    verdict: "✅ A/H 比价超 290%，H股高安全边际承接强"
  },
  {
    time: "13:35:40",
    symbol: "603986.SH 兆易创新",
    market: "沪市 A股 (T+1)",
    action: "BUY · 多周期趋势突破",
    actionCls: "buy",
    priceStr: "225.80 → 228.50 CNY (+1.05%)",
    pnlPositive: true,
    mfeMae: "+1.85% / -0.41%",
    verdict: "✅ 收盘封稳，盘后已解锁明日 T+1"
  }
];

const DEFAULT_QUOTES = [
  { symbol: "00981.HK", name: "中芯国际", market: "H_SHARE", currency: "HKD", last: 54.00, pct_chg: 1.12, ah_ratio_pct: 292.1, breakout_price: 55.20, support_price: 51.80, in_watchlist: true, preview_score: 78.4, catalyst_tag: "半导体 / AH极值折价", quote_time: "实时待同步" },
  { symbol: "688981.SH", name: "中芯国际", market: "A_SHARE", currency: "CNY", last: 133.84, pct_chg: 0.65, ah_ratio_pct: 292.1, breakout_price: 136.50, support_price: 129.80, in_watchlist: false, preview_score: null, catalyst_tag: "半导体", quote_time: "实时待同步" },
  { symbol: "600036.SH", name: "招商银行", market: "A_SHARE", currency: "CNY", last: 42.43, pct_chg: 0.45, ah_ratio_pct: 95.6, breakout_price: 42.90, support_price: 41.60, in_watchlist: true, preview_score: 74.2, catalyst_tag: "银行 / 高股息", quote_time: "实时待同步" },
  { symbol: "03968.HK", name: "招商银行", market: "H_SHARE", currency: "HKD", last: 52.30, pct_chg: 0.58, ah_ratio_pct: 95.6, breakout_price: 53.10, support_price: 51.20, in_watchlist: false, preview_score: null, catalyst_tag: "银行", quote_time: "实时待同步" },
  { symbol: "00700.HK", name: "腾讯控股", market: "H_SHARE", currency: "HKD", last: 353.60, pct_chg: 0.91, ah_ratio_pct: null, breakout_price: 358.80, support_price: 346.00, in_watchlist: true, preview_score: 76.5, catalyst_tag: "互联网龙头", quote_time: "实时待同步" },
  { symbol: "603986.SH", name: "兆易创新", market: "A_SHARE", currency: "CNY", last: 228.50, pct_chg: 1.38, ah_ratio_pct: null, breakout_price: 232.00, support_price: 221.40, in_watchlist: true, preview_score: 75.1, catalyst_tag: "存储芯片", quote_time: "实时待同步" }
];

const DEFAULT_REVIEW_MD = `📊 【Quant-AH 每日盘后复盘与策略验证报告】 (连接后端将自动替换为实时行情复盘)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⏰ 执行机制：Close + 30min 自动触发 (联合交易日 15:30 初评 + 16:40 全量终评)
💡 提示：启动 python main.py serve 后，此处与上方表格均自动展示沪深/港股真实实时行情、南向港股通净流入与真实信号审计。`;

// 0. Two-View Workspace Switcher ("overview" vs "trading") + 5-Subtab Strategy Switcher
const TRADING_HASHES = new Set([
  "#trading",
  "#sector-overview",
  "#live-quotes",
  "#etf-recommendations",
  "#charts",
  "#review",
  "#simulator"
]);
const US_HASHES = new Set(["#us-trading", "#us-market", "#us-stocks", "#us-sectors", "#us-etfs", "#us-adr"]);
const ANALYTICS_HASHES = new Set(["#analytics", "#decision-warehouse", "#regression"]);
const LIMITUP_HASHES = new Set(["#limit-up", "#zt", "#zt-sectors", "#zt-picks", "#zt-strategy"]);
let currentActiveView = "overview";
let currentTradingSubtab = "sectors";
let currentUsSubtab = "us-stocks";
let currentZtSubtab = "sectors";
let latestAhSeries = null;
let latestEquitySeries = null;
let latestUsEquityCurves = null;
let latestUsAdrPairs = [];
let latestAnalyticsSummary = null;
let latestLimitUpPayload = null;

function switchTradingSubtab(subtabName) {
  const valid = new Set(["sectors", "stocks", "etfs", "review", "sandbox"]);
  const target = valid.has(subtabName) ? subtabName : "sectors";
  currentTradingSubtab = target;

  document.querySelectorAll(".trading-subpanel").forEach((panel) => {
    panel.classList.toggle("active-subpanel", panel.id === `subpanel-${target}`);
  });
  document.querySelectorAll(".subtab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-subtab") === target);
  });

  if (target === "review" && currentActiveView === "trading") {
    requestAnimationFrame(() => {
      drawAHChart(latestAhSeries);
      drawEquityChart(latestEquitySeries);
    });
  }
}

function switchUsSubtab(subtabName) {
  const valid = new Set(["us-stocks", "us-sectors", "us-etfs", "us-adr"]);
  const target = valid.has(subtabName) ? subtabName : "us-stocks";
  currentUsSubtab = target;

  document.querySelectorAll(".us-subpanel").forEach((panel) => {
    panel.classList.toggle("active-subpanel", panel.id === `us-subpanel-${target}`);
  });
  document.querySelectorAll(".us-subtab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-us-subtab") === target);
  });

  if (target === "us-adr" && currentActiveView === "us-trading") {
    requestAnimationFrame(() => {
      drawUsEquityChart(latestUsEquityCurves);
      drawUsAdrChart(latestUsAdrPairs);
    });
  }
}

function switchView(viewName, options = {}) {
  const target =
    viewName === "trading"
      ? "trading"
      : viewName === "limit-up"
        ? "limit-up"
        : viewName === "us-trading"
          ? "us-trading"
          : viewName === "analytics"
            ? "analytics"
            : "overview";
  currentActiveView = target;

  document.querySelectorAll(".view-panel").forEach((panel) => {
    panel.classList.toggle("active-view", panel.id === `view-${target}`);
  });

  document.querySelectorAll(".view-tab").forEach((btn) => {
    const isActive = btn.getAttribute("data-switch-view") === target;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-selected", isActive ? "true" : "false");
  });

  if (options.updateHash !== false) {
    history.replaceState(null, "", `#${target}`);
  }
  if (options.scrollTop !== false) {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // Re-measure and redraw Retina Canvas charts when visible
  if (target === "trading" && currentTradingSubtab === "review") {
    requestAnimationFrame(() => {
      drawAHChart(latestAhSeries);
      drawEquityChart(latestEquitySeries);
    });
  } else if (target === "limit-up") {
    syncLimitUpWithBackend({ force: false });
  } else if (target === "us-trading" && currentUsSubtab === "us-adr") {
    requestAnimationFrame(() => {
      drawUsEquityChart(latestUsEquityCurves);
      drawUsAdrChart(latestUsAdrPairs);
    });
  } else if (target === "analytics") {
    requestAnimationFrame(() => {
      if (latestAnalyticsSummary) {
        drawFactorIcChart(latestAnalyticsSummary.regression);
        drawTierRetChart(latestAnalyticsSummary.tier_scorecard);
      }
      syncAnalyticsWithBackend({ autoBackfillIfEmpty: true });
    });
  }
}

document.querySelectorAll(".us-subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchUsSubtab(btn.getAttribute("data-us-subtab"));
  });
});

document.querySelectorAll(".subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchTradingSubtab(btn.getAttribute("data-subtab"));
  });
});

document.querySelectorAll("[data-switch-view]").forEach((el) => {
  el.addEventListener("click", () => {
    switchView(el.getAttribute("data-switch-view"));
  });
});

document.querySelectorAll("[data-target-view]").forEach((anchor) => {
  anchor.addEventListener("click", (e) => {
    const targetView = anchor.getAttribute("data-target-view");
    const href = anchor.getAttribute("href");
    if (targetView && targetView !== currentActiveView) {
      e.preventDefault();
      switchView(targetView, { updateHash: false, scrollTop: false });
      requestAnimationFrame(() => {
        const sec = href ? document.querySelector(href) : null;
        if (sec) sec.scrollIntoView({ behavior: "smooth" });
      });
    }
  });
});

// 1. Architecture SVG Inspector Interaction
document.querySelectorAll(".arch-node").forEach((node) => {
  node.addEventListener("click", () => {
    document.querySelectorAll(".arch-node").forEach((n) => n.classList.remove("active"));
    node.classList.add("active");
    const key = node.getAttribute("data-node");
    const info = NODE_DETAILS[key];
    if (!info) return;
    document.getElementById("inspTag").textContent = info.tag;
    document.getElementById("inspTitle").textContent = info.title;
    document.getElementById("inspDesc").textContent = info.desc;
    document.getElementById("inspPath").textContent = info.path;
    const ul = document.getElementById("inspBullets");
    ul.innerHTML = info.bullets.map((b) => `<li>${b}</li>`).join("");
  });
});

// 2. Calendar Timeline Renderer
function renderCalendarScenario(key) {
  const sc = CALENDAR_SCENARIOS[key];
  if (!sc) return;
  const fillTrack = (elId, items) => {
    const bar = document.getElementById(elId);
    const playhead = '<div class="playhead"></div>';
    bar.innerHTML =
      items
        .map(
          (it) =>
            `<div class="seg ${it.cls}" style="left:${it.left}%;width:${it.width}%">${it.text}</div>`
        )
        .join("") + playhead;
  };
  fillTrack("trackA", sc.a);
  fillTrack("trackH", sc.h);
  fillTrack("trackSys", sc.sys);
  document.getElementById("calendarExplain").innerHTML = `<span>${sc.explain}</span><span style="font-family:var(--mono)">Close + 30min</span>`;
}

document.querySelectorAll("#calendarTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#calendarTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    renderCalendarScenario(btn.getAttribute("data-cal"));
  });
});
renderCalendarScenario("joint");

let sandboxRefQuote = { symbol: "00981.HK", name: "中芯国际", paired: "688981.SH", last: 54.00 };

// 3. Interactive Composite Score Sandbox
function updateSignalSandbox() {
  const sTech = Number(document.getElementById("slTech").value);
  const sFlow = Number(document.getElementById("slFlow").value);
  const sAH = Number(document.getElementById("slAH").value);
  const sNews = Number(document.getElementById("slNews").value);
  const regime = Number(document.getElementById("slRegime").value) / 100;
  const veto = document.getElementById("chkVeto").checked;

  document.getElementById("valTech").textContent = sTech;
  document.getElementById("valFlow").textContent = sFlow;
  document.getElementById("valAH").textContent = sAH;
  document.getElementById("valNews").textContent = sNews;
  document.getElementById("valRegime").textContent = regime.toFixed(2) + "x";

  let raw = 0.35 * sTech + 0.20 * sFlow + 0.20 * sAH + 0.25 * sNews;
  let score = Math.min(100, Math.max(0, raw * regime));
  let action = "WATCH";
  let color = "#38bdf8";

  if (veto) {
    score = 0;
    action = "VETO / RISK_EXIT";
    color = "#10b981";
  } else if (score >= 82) {
    action = "STRONG_BUY";
    color = "#f43f5e";
  } else if (score >= 70) {
    action = "BUY";
    color = "#ff6b7a";
  } else if (score >= 58) {
    action = "WATCH";
    color = "#f59e0b";
  } else if (score <= 35) {
    action = "SELL / AVOID";
    color = "#10b981";
  } else {
    action = "NEUTRAL_HOLD";
    color = "#94a3b8";
  }

  const circumference = 2 * Math.PI * 66;
  const offset = circumference * (1 - score / 100);
  const arc = document.getElementById("gaugeArc");
  arc.style.strokeDashoffset = offset.toFixed(1);
  arc.style.stroke = color;

  document.getElementById("gaugeScore").textContent = score.toFixed(1);
  const actEl = document.getElementById("gaugeAction");
  actEl.textContent = action;
  actEl.setAttribute("fill", color);

  const preview = document.getElementById("signalCardPreview");
  preview.style.borderLeftColor = color;
  const px = Number(sandboxRefQuote.last || 54.0);
  const bandLow = (px * 0.996).toFixed(2);
  const bandHigh = (px * 1.004).toFixed(2);
  const stopPx = (px * 0.945).toFixed(2);
  const targetPx = (px * 1.095).toFixed(2);

  if (veto) {
    preview.textContent = `🚨 【一票否决 / 紧急排雷信号 | VETO TRIGGERED】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 标的：${sandboxRefQuote.name} (${sandboxRefQuote.symbol}) [关联A股: ${sandboxRefQuote.paired}]
⚡ 动作：RISK_EXIT (禁止买入 / 虚拟持仓立即离场)
🛑 触发原因：L1 公告引擎捕获【先旧后新折价配售 / 重大负面事件】(交互沙盘模拟)
💡 系统保护：即便技术得分高达 ${sTech} 分，风控否决权强制清零综合分，规避港股无跌停闪崩风险。`;
  } else {
    const sbIcon = action === "SELL / AVOID" ? "🟢" : "🔴";
    preview.textContent = `${sbIcon} 【${action} | 四维融合沙盘实时推演卡片】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 标的：${sandboxRefQuote.name} (${sandboxRefQuote.symbol}) [关联A股: ${sandboxRefQuote.paired}]
🏷️ 市场：港股 H股 (T+0 | 实时现价 ${px.toFixed(2)} HKD | Tick 0.05 HKD)
📊 综合评分：${score.toFixed(1)} / 100 (大盘系数 ${regime.toFixed(2)}x)
💰 参考区间：${bandLow} - ${bandHigh} HKD | 🛡️ 止损位：${stopPx} HKD (2x ATR)
🎯 阶段目标：${targetPx} HKD (+9.5%, 扣除港股 0.28% 摩擦后净盈亏比 2.1:1)
🔍 因子拆解：走势(${sTech}) · 资金(${sFlow}) · AH折价(${sAH}) · 消息(${sNews})`;
  }
}

["slTech", "slFlow", "slAH", "slNews", "slRegime", "chkVeto"].forEach((id) => {
  document.getElementById(id).addEventListener("input", updateSignalSandbox);
  document.getElementById(id).addEventListener("change", updateSignalSandbox);
});
updateSignalSandbox();

// 4. Retina HTML5 Canvas Charts
function setupCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const width = rect.width || 560;
  const height = rect.height || 250;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  return { ctx, width, height };
}

let liveAHSeries = null;

function drawAHChart(customSeries) {
  const canvas = document.getElementById("canvasAH");
  if (!canvas) return;
  if (Array.isArray(customSeries) && customSeries.length > 5) {
    liveAHSeries = customSeries;
  }
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const series = liveAHSeries || [
    278.5, 280.2, 281.6, 279.8, 283.1, 285.4, 286.9, 288.2, 287.6, 289.4,
    291.0, 293.2, 295.8, 294.1, 296.9, 297.6, 295.2, 293.4, 292.8, 292.1
  ];
  const sorted = [...series].sort((a, b) => a - b);
  const threshVal = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.85))];
  const spreadPad = Math.max(2.0, (Math.max(...series) - Math.min(...series)) * 0.18);
  const minY = Math.min(...series, threshVal) - spreadPad;
  const maxY = Math.max(...series, threshVal) + spreadPad;
  const pad = { l: 48, r: 18, t: 20, b: 28 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;

  // Grid lines
  ctx.strokeStyle = "rgba(148,163,184,0.12)";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (ph * i) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(width - pad.r, y);
    ctx.stroke();
    const val = (maxY - ((maxY - minY) * i) / 4).toFixed(1);
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText(val + "%", 4, y + 4);
  }

  // Dynamic upper-percentile threshold line
  const threshY = pad.t + ((maxY - threshVal) / (maxY - minY)) * ph;
  ctx.save();
  ctx.setLineDash([5, 5]);
  ctx.strokeStyle = "#f59e0b";
  ctx.beginPath();
  ctx.moveTo(pad.l, threshY);
  ctx.lineTo(width - pad.r, threshY);
  ctx.stroke();
  ctx.fillStyle = "#fbbf24";
  ctx.font = "11px sans-serif";
  ctx.fillText(`高位极值分位线 ${threshVal.toFixed(1)}% (触发H股折价配置关注)`, pad.l + 8, Math.max(14, threshY - 6));
  ctx.restore();

  // Area & Line
  const pts = series.map((v, idx) => ({
    x: pad.l + (idx / (series.length - 1)) * pw,
    y: pad.t + ((maxY - v) / (maxY - minY)) * ph,
    v
  }));

  const grad = ctx.createLinearGradient(0, pad.t, 0, height - pad.b);
  grad.addColorStop(0, "rgba(56, 189, 248, 0.36)");
  grad.addColorStop(1, "rgba(56, 189, 248, 0.01)");

  ctx.beginPath();
  ctx.moveTo(pts[0].x, height - pad.b);
  pts.forEach((p) => ctx.lineTo(p.x, p.y));
  ctx.lineTo(pts[pts.length - 1].x, height - pad.b);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  ctx.beginPath();
  pts.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 2.4;
  ctx.stroke();

  // Signal trigger markers where v >= threshVal (Red bullish trigger)
  pts.forEach((p) => {
    if (p.v >= threshVal) {
      ctx.beginPath();
      ctx.arc(p.x, p.y, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = "#f43f5e";
      ctx.fill();
      ctx.strokeStyle = "#4c0519";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  });
}

let liveEquitySeries = null;

function drawEquityChart(customResonance) {
  const canvas = document.getElementById("canvasEquity");
  if (!canvas) return;
  if (customResonance) liveEquitySeries = customResonance;
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const defaultResonance = [1.0, 1.008, 1.015, 1.012, 1.026, 1.034, 1.031, 1.045, 1.052, 1.061, 1.058, 1.074, 1.083, 1.091, 1.088, 1.102, 1.114, 1.119, 1.128, 1.136];
  const resonance = (Array.isArray(liveEquitySeries) && liveEquitySeries.length >= 6) ? liveEquitySeries : defaultResonance;
  const nPts = resonance.length;
  const ahSpread  = [1.0, 1.003, 1.007, 1.009, 1.014, 1.018, 1.021, 1.020, 1.027, 1.033, 1.039, 1.042, 1.048, 1.051, 1.055, 1.061, 1.066, 1.071, 1.074, 1.081].slice(0, nPts);
  const benchmark = [1.0, 0.996, 1.002, 0.994, 1.001, 1.008, 1.003, 1.011, 1.007, 1.014, 1.009, 1.016, 1.021, 1.015, 1.012, 1.019, 1.024, 1.020, 1.027, 1.032].slice(0, nPts);

  const all = [...resonance, ...ahSpread, ...benchmark];
  const minY = Math.min(...all) - 0.01;
  const maxY = Math.max(...all) + 0.01;
  const pad = { l: 48, r: 18, t: 22, b: 28 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;

  ctx.strokeStyle = "rgba(148,163,184,0.12)";
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (ph * i) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(width - pad.r, y);
    ctx.stroke();
    const val = (((maxY - ((maxY - minY) * i) / 4) - 1) * 100).toFixed(1);
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText((val >= 0 ? "+" : "") + val + "%", 2, y + 4);
  }

  const plotLine = (arr, color, lineW) => {
    ctx.beginPath();
    arr.forEach((v, idx) => {
      const x = pad.l + (idx / (arr.length - 1)) * pw;
      const y = pad.t + ((maxY - v) / (maxY - minY)) * ph;
      idx === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = lineW;
    ctx.stroke();
  };

  plotLine(benchmark, "#64748b", 1.6);
  plotLine(ahSpread, "#38bdf8", 2.1);
  plotLine(resonance, "#f43f5e", 2.6);

  // Dynamic Legend
  const fmtRet = (arr) => {
    const r = (arr[arr.length - 1] - 1) * 100;
    return (r >= 0 ? "+" : "") + r.toFixed(1) + "%";
  };
  const items = [
    { c: "#f43f5e", t: `综合信号回测净值 (${fmtRet(resonance)})` },
    { c: "#38bdf8", t: `AH溢价均值回归 (${fmtRet(ahSpread)})` },
    { c: "#64748b", t: `跨市场等权基准 (${fmtRet(benchmark)})` }
  ];
  let lx = pad.l + 4;
  items.forEach((it) => {
    ctx.fillStyle = it.c;
    ctx.fillRect(lx, 6, 12, 4);
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "11px sans-serif";
    ctx.fillText(it.t, lx + 16, 11);
    lx += ctx.measureText(it.t).width + 32;
  });
}

window.addEventListener("resize", () => {
  if (currentActiveView === "trading" && currentTradingSubtab === "review") {
    drawAHChart(latestAhSeries);
    drawEquityChart(latestEquitySeries);
  } else if (currentActiveView === "us-trading" && currentUsSubtab === "us-adr") {
    drawUsEquityChart(latestUsEquityCurves);
    drawUsAdrChart(latestUsAdrPairs);
  } else if (currentActiveView === "analytics" && latestAnalyticsSummary) {
    drawFactorIcChart(latestAnalyticsSummary.regression);
    drawTierRetChart(latestAnalyticsSummary.tier_scorecard);
  }
});

// 5. Sector Rotation Grid, Stock Buy/Sell Price Table, ETF 0.001 Table & Review Audit
let activeStepIdx = 0;
setInterval(() => {
  const steps = document.querySelectorAll("#reviewStepper .step-item");
  if (!steps.length) return;
  steps.forEach((s) => s.classList.remove("active-step"));
  activeStepIdx = (activeStepIdx + 1) % steps.length;
  steps[activeStepIdx].classList.add("active-step");
}, 2400);

let allSectorsData = [];
let allStocksData = [];
let allEtfsData = [];
let activeStockTier = "ACTIONABLE_BUY";
let activeSectorFilter = "ALL";
let activeEtfFilter = "ALL";

function jumpToSectorStocks(sectorName) {
  activeSectorFilter = sectorName || "ALL";
  activeStockTier = "ALL";
  const sel = document.getElementById("sectorFilterSelect");
  if (sel) sel.value = activeSectorFilter;
  document.querySelectorAll("#stockTierTabs .sc-btn").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-stock-tier") === "ALL");
  });
  renderStockRecommendations();
  switchTradingSubtab("stocks");
}

function renderSectorOverview(sectors, focusSectors, avoidSectors, summaryText) {
  allSectorsData = Array.isArray(sectors) ? sectors : [];
  const summaryEl = document.getElementById("marketSummaryText");
  if (summaryEl && summaryText) {
    summaryEl.textContent = `🧭 ${summaryText}`;
  }

  const focusBox = document.getElementById("focusSectorPills");
  if (focusBox) {
    const rawFocus = Array.isArray(focusSectors) && focusSectors.length ? focusSectors : allSectorsData.slice(0, 3);
    focusBox.innerHTML = rawFocus
      .map((item) => {
        const sec = typeof item === "string" ? item : item.sector;
        const heat = typeof item === "object" && item.sector_heat_score !== undefined ? ` (${Number(item.sector_heat_score).toFixed(0)}分)` : "";
        return `<button class="sector-pill focus" data-jump-sector="${sec}">${sec}${heat} ↗</button>`;
      })
      .join("");
  }

  const avoidBox = document.getElementById("avoidSectorPills");
  if (avoidBox) {
    const rawAvoid = Array.isArray(avoidSectors) ? avoidSectors : [];
    avoidBox.innerHTML = rawAvoid.length
      ? rawAvoid
          .map((item) => {
            const sec = typeof item === "string" ? item : item.sector;
            return `<button class="sector-pill avoid" data-jump-sector="${sec}">${sec}</button>`;
          })
          .join("")
      : `<span style="font-size:0.76rem;color:var(--text-muted)">当前无系统性破位高危板块</span>`;
  }

  document.querySelectorAll("[data-jump-sector]").forEach((pill) => {
    pill.addEventListener("click", () => jumpToSectorStocks(pill.getAttribute("data-jump-sector")));
  });

  // Populate Sector Filter Dropdown in Stock Workspace
  const sel = document.getElementById("sectorFilterSelect");
  if (sel && allSectorsData.length) {
    const prev = sel.value || "ALL";
    sel.innerHTML =
      `<option value="ALL">全部 12 大板块 (${allStocksData.length || 66})</option>` +
      allSectorsData
        .map(
          (s) =>
            `<option value="${s.sector}">${s.stance === "FOCUS_OVERWEIGHT" ? "🔥 " : ""}${s.sector} (${s.stock_count}只 · ${Number(s.sector_heat_score || 0).toFixed(1)}分)</option>`
        )
        .join("");
    sel.value = allSectorsData.some((s) => s.sector === prev) ? prev : "ALL";
  }

  const cntSectors = document.getElementById("cntSectors");
  if (cntSectors && allSectorsData.length) cntSectors.textContent = String(allSectorsData.length);

  const grid = document.getElementById("sectorGrid");
  if (!grid) return;
  if (!allSectorsData.length) {
    grid.innerHTML = `<div style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:24px">正在同步 12 大行业板块实时热度与资金流向...</div>`;
    return;
  }

  grid.innerHTML = allSectorsData
    .map((s) => {
      const chg = Number(s.avg_pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const ret5 = Number(s.ret_5d_pct || 0);
      const ret5Str = (ret5 >= 0 ? "+" : "") + ret5.toFixed(2) + "%";
      const heat = Number(s.sector_heat_score || 0);
      const upPct = s.stock_count ? ((Number(s.up_count || 0) / Number(s.stock_count)) * 100).toFixed(0) : "0";
      const emaPct = Number(s.above_ema20_ratio_pct || 0).toFixed(0);
      let tagCls = "info";
      let barColor = "linear-gradient(90deg, #38bdf8, #818cf8)";
      if (s.stance === "FOCUS_OVERWEIGHT") {
        tagCls = "buy";
        barColor = "linear-gradient(90deg, #f43f5e, #fb7185)";
      } else if (s.stance === "AVOID_UNDERWEIGHT") {
        tagCls = "sell";
        barColor = "linear-gradient(90deg, #10b981, #34d399)";
      } else if (s.stance === "NEUTRAL_HOLD") {
        tagCls = "warn";
        barColor = "linear-gradient(90deg, #f59e0b, #fbbf24)";
      }
      const etfLine =
        Array.isArray(s.linked_etfs) && s.linked_etfs.length
          ? `<div class="sector-etf-chip">📈 联动ETF: ${s.linked_etfs[0]}</div>`
          : "";
      const leaderLine = s.leader_symbol
        ? `<div style="font-size:0.75rem;color:#cbd5e1">领涨龙头：<strong>${s.leader_name} (${s.leader_symbol})</strong> <span class="${Number(s.leader_pct_chg || 0) >= 0 ? "pos" : "neg"}">${Number(s.leader_pct_chg || 0) >= 0 ? "+" : ""}${Number(s.leader_pct_chg || 0).toFixed(2)}%</span></div>`
        : "";
      return `
      <div class="sector-card stance-${s.stance}" data-sector-card="${s.sector}">
        <div class="sector-card-head">
          <div class="sector-name">${s.sector}</div>
          <span class="tag ${tagCls}">${s.stance_cn || s.stance}</span>
        </div>
        <div class="sector-metrics-row">
          <span>热度 <strong>${heat.toFixed(1)}</strong>/100</span>
          <span>今日 <span class="${chgCls}">${chgStr}</span></span>
          <span>5日 ${ret5Str}</span>
        </div>
        <div class="heat-track">
          <div class="heat-fill" style="width:${Math.min(100, Math.max(8, heat))}%;background:${barColor}"></div>
        </div>
        <div class="sector-metrics-row" style="font-size:0.74rem;color:var(--text-muted)">
          <span>上涨宽度 ${upPct}% (${s.up_count}/${s.stock_count}) | 站上EMA20 ${emaPct}%</span>
          <span>成交 ${Number(s.total_turnover_yi || 0).toFixed(1)}亿</span>
        </div>
        ${leaderLine}
        <div class="sector-summary">${s.summary || ""}</div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-top:auto">
          ${etfLine}
          <span style="font-size:0.74rem;color:var(--cyan);font-weight:600">点击查看 ${s.stock_count} 只成分股买卖价 →</span>
        </div>
      </div>`;
    })
    .join("");

  grid.querySelectorAll("[data-sector-card]").forEach((card) => {
    card.addEventListener("click", () => jumpToSectorStocks(card.getAttribute("data-sector-card")));
  });
}

function formatRecPrice(val, decimals) {
  return Number(val || 0).toFixed(decimals);
}

function getActionBadge(action, label) {
  const clean = String(label || "")
    .replace(/^(🔥|✅|🟢|🔴|👀|🚨|⚠️|🔻|⚖️)\s*/u, "")
    .trim();
  if (action === "STRONG_BUY") return `<span class="tag buy">🔥 ${clean || "强烈推荐买入"}</span>`;
  if (action === "BUY") return `<span class="tag buy">🔴 ${clean || "推荐逢低买入"}</span>`;
  if (action === "WATCH") return `<span class="tag info">👀 ${clean || "重点关注跟踪"}</span>`;
  if (action === "STRONG_SELL") return `<span class="tag sell">🟢 ${clean || "强烈建议卖出"}</span>`;
  if (action === "SELL") return `<span class="tag sell">🟢 ${clean || "建议逢高卖出"}</span>`;
  return `<span class="tag warn">⚖️ ${clean || "中性持有观望"}</span>`;
}

function renderStockRecommendations() {
  const tbody = document.getElementById("quotesTableBody");
  if (!tbody) return;

  const filtered = allStocksData.filter((item) => {
    if (activeSectorFilter !== "ALL" && item.sector !== activeSectorFilter) return false;
    if (activeStockTier === "ACTIONABLE_BUY") return item.tier === "STRONG_BUY" || item.tier === "BUY";
    if (activeStockTier === "STRONG_BUY") return item.tier === "STRONG_BUY";
    if (activeStockTier === "WATCH") return item.tier === "WATCH";
    if (activeStockTier === "ACTIONABLE_SELL") return item.tier === "STRONG_SELL" || item.tier === "SELL";
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="9" style="text-align:center;color:var(--text-muted);padding:22px">
          当前筛选条件下暂无标的，可点击右上角切换【全部标的】或选择其他行业板块查看完整买卖点位。
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const chg = Number(r.pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const mktBadge = r.market === "A_SHARE" ? "A股 T+1" : "港股 T+0";
      const ahNote = r.ah_ratio_pct ? `<span class="sub-Zone">AH比价 ${Number(r.ah_ratio_pct).toFixed(1)}%</span>` : "";
      const isSell = r.tier === "SELL" || r.tier === "STRONG_SELL";
      const curPx = Number(r.current_price || 0);
      const upsidePct =
        r.ideal_buy_price > 0 ? (((Number(r.sell_target_price) - Number(r.ideal_buy_price)) / Number(r.ideal_buy_price)) * 100).toFixed(1) : "0.0";
      const rationaleText = Array.isArray(r.rationale) ? r.rationale.join("；") : r.rationale || "";

      const buyCol = isSell
        ? `<span style="color:var(--text-muted);font-family:var(--mono);font-size:0.8rem">⏸️ 企稳观察 ${formatRecPrice(r.ideal_buy_price, 2)}</span>
           <span class="sub-Zone">破位下跌未企稳暂勿抄底</span>`
        : `<span class="price-buy">${formatRecPrice(r.ideal_buy_price, 2)} ${r.currency}</span>
           <span class="sub-Zone">区间 ${formatRecPrice(r.buy_zone_low, 2)} ~ ${formatRecPrice(r.buy_zone_high, 2)}</span>`;

      const sellCol = isSell
        ? `<span style="color:#34d399;font-family:var(--mono);font-weight:700">🟢 建议卖出 ${formatRecPrice(r.sell_target_price, 2)}</span>
           <span class="price-stop">反抽压制止损 ≤ ${formatRecPrice(r.stop_loss_price, 2)}</span>`
        : `<span class="price-sell">🎯 止盈 ${formatRecPrice(r.sell_target_price, 2)}</span>
           <span class="price-stop">🟢 止损 ${formatRecPrice(r.stop_loss_price, 2)}</span>`;

      const rrCol = isSell
        ? `<span class="neg">下行风险释放</span><span class="sub-Zone">优先兑现/规避</span>`
        : `<span style="font-family:var(--mono);font-weight:700;color:#e2e8f0">${Number(r.reward_risk_ratio || 0).toFixed(2)} : 1</span>
           <span class="sub-Zone">目标空间 +${upsidePct}%</span>`;

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${r.name}</span>
            <span class="stock-code">${r.symbol}</span>
          </div>
          <span class="sub-Zone">${mktBadge} ${r.paired_symbol ? `· 配对 ${r.paired_symbol}` : ""}</span>
        </td>
        <td>
          <span style="font-weight:600;color:#cbd5e1">${r.sector}</span>
          ${ahNote}
        </td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">${formatRecPrice(curPx, 2)} ${r.currency}</span>
          <span class="sub-Zone ${chgCls}">${chgStr}</span>
        </td>
        <td>${getActionBadge(r.tier, r.tier_cn)}</td>
        <td>${buyCol}</td>
        <td>${sellCol}</td>
        <td>${rrCol}</td>
        <td style="font-family:var(--mono);font-weight:700;color:var(--cyan)">${Number(r.composite_score || 0).toFixed(1)}</td>
        <td style="font-size:0.78rem;color:#cbd5e1;max-width:300px;line-height:1.42">
          <div>${rationaleText}</div>
          <div style="color:var(--text-muted);font-size:0.72rem;margin-top:2px">${r.trading_rule_tag || ""}</div>
        </td>
      </tr>`;
    })
    .join("");
}

function renderEtfRecommendations() {
  const tbody = document.getElementById("etfTableBody");
  if (!tbody) return;

  const filtered = allEtfsData.filter((item) => {
    if (activeEtfFilter === "BUY") return item.tier === "STRONG_BUY" || item.tier === "BUY";
    if (activeEtfFilter === "SELL") return item.tier === "STRONG_SELL" || item.tier === "SELL";
    if (activeEtfFilter === "T0") return Boolean(item.t0_tradable);
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="9" style="text-align:center;color:var(--text-muted);padding:20px">
          当前筛选条件下暂无对应 ETF（例如当前全部 18 只 ETF 趋势稳健、无破位卖出信号），可切换【全部 18 只核心 ETF】查看完整点位。
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((e) => {
      const chg = Number(e.pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const alpha = Number(e.alpha_20d_pct || 0);
      const alphaCls = alpha >= 0 ? "pos" : "neg";
      const alphaStr = (alpha >= 0 ? "+" : "") + alpha.toFixed(2) + "%";
      const ruleBadge = e.t0_tradable
        ? `<span class="tag info">⚡ T+0 日内回转</span> <span class="sub-Zone">0印花税 · 0.001精度</span>`
        : `<span style="font-size:0.75rem;color:#cbd5e1">T+1 · 免征印花税</span><span class="sub-Zone">${e.etf_category || e.sector}</span>`;
      const isSell = e.tier === "SELL" || e.tier === "STRONG_SELL";
      const rationaleText = Array.isArray(e.rationale) ? e.rationale.join("；") : e.rationale || "";

      const buyCol = isSell
        ? `<span style="color:var(--text-muted);font-family:var(--mono);font-size:0.8rem">⏸️ 支撑观察 ${formatRecPrice(e.ideal_buy_price, 3)}</span>
           <span class="sub-Zone">等待均线企稳</span>`
        : `<span class="price-buy">${formatRecPrice(e.ideal_buy_price, 3)} CNY</span>
           <span class="sub-Zone">区间 ${formatRecPrice(e.buy_zone_low, 3)} ~ ${formatRecPrice(e.buy_zone_high, 3)}</span>`;

      const sellCol = isSell
        ? `<span style="color:#34d399;font-family:var(--mono);font-weight:700">🟢 建议减仓价 ${formatRecPrice(e.sell_target_price, 3)}</span>
           <span class="price-stop">反抽阻力 ≤ ${formatRecPrice(e.stop_loss_price, 3)}</span>`
        : `<span class="price-sell">🎯 止盈 ${formatRecPrice(e.sell_target_price, 3)}</span>
           <span class="price-stop">🟢 止损 ${formatRecPrice(e.stop_loss_price, 3)}</span>`;

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${e.name}</span>
            <span class="stock-code">${e.symbol}</span>
          </div>
          <span class="sub-Zone">跟踪赛道: ${e.sector}</span>
        </td>
        <td>${ruleBadge}</td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">${formatRecPrice(e.current_price, 3)} CNY</span>
          <span class="sub-Zone ${chgCls}">${chgStr}</span>
        </td>
        <td>${getActionBadge(e.tier, e.tier_cn)}</td>
        <td>${buyCol}</td>
        <td>${sellCol}</td>
        <td>
          <span class="${alphaCls}">${alphaStr}</span>
          <span class="sub-Zone">盈亏比 ${Number(e.reward_risk_ratio || 0).toFixed(2)}:1</span>
        </td>
        <td style="font-family:var(--mono);font-weight:700;color:var(--cyan)">${Number(e.composite_score || 0).toFixed(1)}</td>
        <td style="font-size:0.78rem;color:#cbd5e1;max-width:300px;line-height:1.42">${rationaleText}</td>
      </tr>`;
    })
    .join("");
}

document.querySelectorAll("#stockTierTabs .tab-btn, #stockTierTabs .sc-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#stockTierTabs .tab-btn, #stockTierTabs .sc-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeStockTier = btn.getAttribute("data-stock-tier") || "ALL";
    renderStockRecommendations();
  });
});

const sectorFilterSelectEl = document.getElementById("sectorFilterSelect");
if (sectorFilterSelectEl) {
  sectorFilterSelectEl.addEventListener("change", (e) => {
    activeSectorFilter = e.target.value || "ALL";
    renderStockRecommendations();
  });
}

document.querySelectorAll("#etfFilterTabs .tab-btn, #etfFilterTabs .sc-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#etfFilterTabs .tab-btn, #etfFilterTabs .sc-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeEtfFilter = btn.getAttribute("data-etf-filter") || "ALL";
    renderEtfRecommendations();
  });
});

function renderAuditTable(rows) {
  const tbody = document.getElementById("auditTableBody");
  if (!rows || rows.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="text-align:center;color:var(--text-muted);padding:18px">
          📡 实时监控运行中：点击右上角【⚡ 立即全市场扫描】即可将最新强烈买入/卖出股票与 A股 ETF 信号写入审计账本。
        </td>
      </tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td style="font-family:var(--mono)">${r.time}</td>
        <td class="stock-cell"><span class="stock-name">${r.symbol}</span></td>
        <td>${r.market}</td>
        <td><span class="tag ${r.actionCls}">${r.action}</span></td>
        <td class="${r.pnlPositive ? "pos" : "neg"}">${r.priceStr}</td>
        <td style="font-family:var(--mono)">${r.mfeMae}</td>
        <td>${r.verdict}</td>
      </tr>`
    )
    .join("");
}

renderAuditTable(DEFAULT_AUDITS);

// ==================== 5b. SPACIOUS REVIEW & MORNING BRIEF READER ====================
let currentReviewRawText = DEFAULT_REVIEW_MD;
let activeReviewChapter = "ALL";
let reviewSearchQuery = "";
let reviewFontRem = 0.92;
const collapsedChapterSet = new Set();

function escapeRevHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeRegExp(str) {
  return String(str || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function decorateReviewSegment(seg) {
  let s = escapeRevHtml(seg);
  s = s.replace(/(⚠️[^\n<]*)/g, '<span class="rev-hl-warn">$1</span>');
  s = s.replace(/(🔴\[[^\]]+\]|浮盈 \+[0-9.]+%|🔥[^\n<]*)/g, '<span class="rev-hl-buy">$1</span>');
  s = s.replace(/(🟢\[[^\]]+\]|🛡️ 排雷\/止损有效[^\n<]*|浮盈 -[0-9.]+%)/g, '<span class="rev-hl-sell">$1</span>');
  return s;
}

function formatReviewBlock(text, query) {
  if (!query) {
    return decorateReviewSegment(text);
  }
  const re = new RegExp(`(${escapeRegExp(query)})`, "gi");
  const parts = String(text || "").split(re);
  return parts
    .map((part, idx) =>
      idx % 2 === 1
        ? `<mark class="rev-mark">${escapeRevHtml(part)}</mark>`
        : decorateReviewSegment(part)
    )
    .join("");
}

function parseReviewDocument(rawText) {
  const lines = String(rawText || "").replace(/\r\n/g, "\n").split("\n");
  const chapterHeadingRe = /^(?:[^\w\s]+\s*)?[一二三四五六七八九十]+、|^#{1,3}\s+/;
  const dividerRe = /^[━─═\-]{8,}$/;

  const headerLines = [];
  const chapters = [];
  let current = null;

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (dividerRe.test(trimmed)) continue;

    if (chapterHeadingRe.test(trimmed)) {
      current = {
        id: String(chapters.length),
        title: trimmed.replace(/^#{1,3}\s+/, ""),
        lines: []
      };
      chapters.push(current);
    } else if (current) {
      current.lines.push(rawLine);
    } else if (trimmed.length > 0 || headerLines.length > 0) {
      headerLines.push(rawLine);
    }
  }

  return {
    headerLines: headerLines.filter((l, idx, arr) => !(idx === arr.length - 1 && !l.trim())),
    chapters,
    totalLines: lines.length
  };
}

function filterChapterLinesWithContext(lines, query) {
  if (!query) {
    return lines.join("\n").trim();
  }
  const qLower = query.toLowerCase();
  const keepIdx = new Set();
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].toLowerCase().includes(qLower)) {
      keepIdx.add(i);
      // Keep paired parent/child item lines together (e.g. numbered stock line + indented MFE/MAE bullet)
      if (/^\s+[•└├]/.test(lines[i]) && i > 0) {
        keepIdx.add(i - 1);
      }
      if (/^\d+\.\s/.test(lines[i].trim()) && i + 1 < lines.length && /^\s+[•└├]/.test(lines[i + 1])) {
        keepIdx.add(i + 1);
      }
    }
  }
  return lines
    .filter((_, idx) => keepIdx.has(idx))
    .join("\n")
    .trim();
}

function renderReviewReader() {
  const box = document.getElementById("reviewMarkdownBox");
  if (!box) return;
  box.style.fontSize = `${reviewFontRem.toFixed(2)}rem`;

  const parsed = parseReviewDocument(currentReviewRawText);
  const badge = document.getElementById("reviewLineCountBadge");
  if (badge) {
    badge.textContent =
      parsed.chapters.length > 0
        ? `共 ${parsed.chapters.length} 大章节 · ${parsed.totalLines} 行`
        : `共 ${parsed.totalLines} 行`;
  }

  // Render chapter tabs
  const tabsEl = document.getElementById("reviewChapterTabs");
  if (tabsEl) {
    if (parsed.chapters.length <= 1) {
      tabsEl.innerHTML = "";
    } else {
      const validIds = new Set(parsed.chapters.map((c) => c.id));
      if (activeReviewChapter !== "ALL" && !validIds.has(activeReviewChapter)) {
        activeReviewChapter = "ALL";
      }
      const pills = [
        `<button type="button" class="rev-chapter-pill ${activeReviewChapter === "ALL" ? "active" : ""}" data-rev-chap="ALL">📚 全部章节 (${parsed.chapters.length})</button>`
      ];
      parsed.chapters.forEach((ch) => {
        const shortLabel = ch.title.split("(")[0].trim().slice(0, 22);
        const nonEmptyCount = ch.lines.filter((l) => l.trim().length > 0).length;
        pills.push(
          `<button type="button" class="rev-chapter-pill ${activeReviewChapter === ch.id ? "active" : ""}" data-rev-chap="${ch.id}" title="${escapeRevHtml(ch.title)}">${escapeRevHtml(shortLabel)} (${nonEmptyCount})</button>`
        );
      });
      tabsEl.innerHTML = pills.join("");
      tabsEl.querySelectorAll("[data-rev-chap]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeReviewChapter = btn.getAttribute("data-rev-chap") || "ALL";
          renderReviewReader();
        });
      });
    }
  }

  // Fallback for unstructured text
  if (parsed.chapters.length === 0) {
    const bodyText = filterChapterLinesWithContext(
      String(currentReviewRawText || "").split("\n"),
      reviewSearchQuery
    );
    box.innerHTML = bodyText
      ? formatReviewBlock(bodyText, reviewSearchQuery)
      : `<div style="color:var(--text-muted);padding:18px 0">🔍 未匹配到包含「${escapeRevHtml(reviewSearchQuery)}」的复盘记录</div>`;
    return;
  }

  const htmlParts = [];
  if (parsed.headerLines.length > 0) {
    const titleLine = parsed.headerLines[0] || "";
    const subLines = parsed.headerLines.slice(1).join("\n").trim();
    htmlParts.push(
      `<div class="rev-doc-banner">` +
        `<div class="rev-doc-banner-title">${formatReviewBlock(titleLine, reviewSearchQuery)}</div>` +
        (subLines ? `<div>${formatReviewBlock(subLines, reviewSearchQuery)}</div>` : "") +
      `</div>`
    );
  }

  let visibleChapters = 0;
  parsed.chapters.forEach((ch) => {
    if (activeReviewChapter !== "ALL" && activeReviewChapter !== ch.id) return;
    const filteredBody = filterChapterLinesWithContext(ch.lines, reviewSearchQuery);
    const titleMatches =
      reviewSearchQuery && ch.title.toLowerCase().includes(reviewSearchQuery.toLowerCase());
    if (reviewSearchQuery && !filteredBody && !titleMatches) return;

    visibleChapters += 1;
    const isCollapsed = !reviewSearchQuery && activeReviewChapter === "ALL" && collapsedChapterSet.has(ch.id);
    const lineCount = ch.lines.filter((l) => l.trim().length > 0).length;
    htmlParts.push(
      `<div class="rev-chapter-card ${isCollapsed ? "collapsed" : ""}" data-chap-card="${ch.id}">` +
        `<div class="rev-chapter-head">` +
          `<span class="rev-chapter-head-title">${formatReviewBlock(ch.title, reviewSearchQuery)}</span>` +
          `<button type="button" class="rev-chapter-fold-btn" data-fold-chap="${ch.id}">${isCollapsed ? `展开本章 (${lineCount}行)` : "收起本章"}</button>` +
        `</div>` +
        `<div class="rev-chapter-body">${formatReviewBlock(filteredBody || ch.lines.join("\n").trim(), reviewSearchQuery)}</div>` +
      `</div>`
    );
  });

  if (visibleChapters === 0 && reviewSearchQuery) {
    htmlParts.push(
      `<div style="color:var(--text-muted);padding:24px;text-align:center">🔍 当前章节中未匹配到「${escapeRevHtml(reviewSearchQuery)}」，可清空搜索词或切换至「全部章节」。</div>`
    );
  }

  box.innerHTML = htmlParts.join("");
  box.querySelectorAll("[data-fold-chap]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-fold-chap");
      if (!id) return;
      if (collapsedChapterSet.has(id)) collapsedChapterSet.delete(id);
      else collapsedChapterSet.add(id);
      renderReviewReader();
    });
  });
}

function setReviewReportContent(rawText) {
  currentReviewRawText = String(rawText || "");
  collapsedChapterSet.clear();
  renderReviewReader();
}

(function initReviewReaderControls() {
  const shell = document.getElementById("reviewReaderShell");
  const box = document.getElementById("reviewMarkdownBox");
  const searchInput = document.getElementById("reviewSearchInput");
  const btnFullscreen = document.getElementById("btnRevFullscreen");
  const btnFontDec = document.getElementById("btnRevFontDec");
  const btnFontInc = document.getElementById("btnRevFontInc");
  const btnCopy = document.getElementById("btnRevCopy");
  const btnToggleTable = document.getElementById("btnToggleAuditTable");
  const btnJumpReader = document.getElementById("btnJumpReviewReader");
  const auditWrap = document.getElementById("auditTableWrap");

  document.querySelectorAll("[data-rev-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-rev-mode");
      document.querySelectorAll("[data-rev-mode]").forEach((b) => b.classList.toggle("active", b === btn));
      if (box) {
        box.classList.toggle("mode-expanded", mode === "expanded");
        box.classList.toggle("mode-tall", mode === "tall");
      }
      if (shell && shell.classList.contains("fullscreen-mode")) {
        shell.classList.remove("fullscreen-mode");
        if (btnFullscreen) btnFullscreen.textContent = "🖥️ 全屏阅读";
      }
    });
  });

  if (btnFullscreen && shell) {
    btnFullscreen.addEventListener("click", () => {
      const isFull = shell.classList.toggle("fullscreen-mode");
      btnFullscreen.classList.toggle("active", isFull);
      btnFullscreen.textContent = isFull ? "✕ 退出全屏" : "🖥️ 全屏阅读";
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && shell.classList.contains("fullscreen-mode")) {
        shell.classList.remove("fullscreen-mode");
        btnFullscreen.classList.remove("active");
        btnFullscreen.textContent = "🖥️ 全屏阅读";
      }
    });
  }

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      reviewSearchQuery = searchInput.value.trim();
      renderReviewReader();
    });
  }

  if (btnFontDec) {
    btnFontDec.addEventListener("click", () => {
      reviewFontRem = Math.max(0.78, +(reviewFontRem - 0.06).toFixed(2));
      renderReviewReader();
    });
  }
  if (btnFontInc) {
    btnFontInc.addEventListener("click", () => {
      reviewFontRem = Math.min(1.20, +(reviewFontRem + 0.06).toFixed(2));
      renderReviewReader();
    });
  }

  if (btnCopy) {
    btnCopy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(currentReviewRawText);
        btnCopy.textContent = "✅ 已复制";
        setTimeout(() => (btnCopy.textContent = "📋 复制"), 1800);
      } catch (_) {}
    });
  }

  if (btnToggleTable && auditWrap) {
    btnToggleTable.addEventListener("click", () => {
      const exp = auditWrap.classList.toggle("expanded");
      btnToggleTable.textContent = exp ? "↕️ 收起审计表" : "↕️ 展开完整审计表";
    });
  }

  if (btnJumpReader && shell) {
    btnJumpReader.addEventListener("click", () => {
      shell.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
})();

setReviewReportContent(DEFAULT_REVIEW_MD);

// 6. Live FastAPI Backend Integration (Graceful Auto-Detection)
async function syncWithBackend() {
  try {
    const res = await fetch("/api/dashboard", { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();

    const badge = document.getElementById("engineBadge");
    badge.classList.remove("offline");
    document.getElementById("engineStatusText").textContent = `LIVE REALTIME · ${data.python_env || "d2l"}`;

    if (data.data_mode && data.fx_hkd_cny) {
      const sub = document.getElementById("liveDataSourceSub");
      if (sub) {
        sub.textContent = `数据源：${data.data_mode} | 实时汇率 1 HKD = ${data.fx_hkd_cny} CNY | 覆盖 12大板块 · ${data.stock_count || 66}只A+H股 · ${data.etf_count || 18}只ETF`;
      }
      const mEl = document.getElementById("tradeKpiMode");
      if (mEl) mEl.textContent = data.data_mode;
      const fxEl = document.getElementById("tradeKpiFx");
      if (fxEl) fxEl.textContent = `${data.fx_hkd_cny} CNY`;
    }
    if (data.universe_count) {
      document.getElementById("kpiUniverse").textContent = `${data.universe_count} 标的 (含${data.etf_count || 18}只ETF)`;
    }
    if (data.next_review_trigger) {
      document.getElementById("kpiNextReview").textContent = data.next_review_trigger;
      const scEl = document.getElementById("tradeKpiSchedule");
      if (scEl) scEl.textContent = data.next_review_trigger;
    }
    if (data.rolling_win_rate !== undefined) {
      document.getElementById("kpiWinRate").textContent = `${(data.rolling_win_rate * 100).toFixed(1)}%`;
    }
    if (data.regime_label) {
      document.getElementById("kpiRegime").textContent = data.regime_label;
      const rgEl = document.getElementById("tradeKpiRegime");
      if (rgEl) rgEl.textContent = data.regime_label;
    }

    if (Array.isArray(data.stock_recommendations)) {
      allStocksData = data.stock_recommendations;
      const buyCnt = allStocksData.filter((s) => s.tier === "STRONG_BUY" || s.tier === "BUY").length;
      const sellCnt = allStocksData.filter((s) => s.tier === "STRONG_SELL" || s.tier === "SELL").length;
      const cntEl = document.getElementById("cntStockActionable");
      if (cntEl) cntEl.textContent = `买${buyCnt}/卖${sellCnt}`;
      renderStockRecommendations();
    }

    if (Array.isArray(data.etf_recommendations)) {
      allEtfsData = data.etf_recommendations;
      const etfBuyCnt = allEtfsData.filter((e) => e.tier === "STRONG_BUY" || e.tier === "BUY").length;
      const cntEtfEl = document.getElementById("cntEtfActionable");
      if (cntEtfEl) cntEtfEl.textContent = `买${etfBuyCnt}/${allEtfsData.length}`;
      renderEtfRecommendations();
    }

    if (Array.isArray(data.sectors)) {
      renderSectorOverview(data.sectors, data.focus_sectors, data.avoid_sectors, data.market_summary_text);
    }

    if (Array.isArray(data.quotes) && data.quotes.length > 0) {
      const smic = data.quotes.find((q) => q.symbol === "00981.HK");
      if (smic && smic.last) {
        sandboxRefQuote = {
          symbol: smic.symbol,
          name: smic.name,
          paired: smic.paired_symbol || "688981.SH",
          last: smic.last
        };
        updateSignalSandbox();
      }
    }
    if (Array.isArray(data.audits)) {
      renderAuditTable(data.audits);
      const cntRev = document.getElementById("cntReviewSignals");
      if (cntRev) cntRev.textContent = String(data.audits.length);
    }
    if (data.ah_pair_label) {
      const titleEl = document.getElementById("ahChartTitle");
      if (titleEl) titleEl.textContent = data.ah_pair_label;
    }
    if (data.latest_review_markdown) {
      setReviewReportContent(data.latest_review_markdown);
    }
    if (Array.isArray(data.ah_premium_series) && data.ah_premium_series.length > 5) {
      latestAhSeries = data.ah_premium_series;
    }
    if (Array.isArray(data.equity_series) && data.equity_series.length >= 6) {
      latestEquitySeries = data.equity_series;
    }
    if (currentActiveView === "trading" && currentTradingSubtab === "review") {
      drawAHChart(latestAhSeries);
      drawEquityChart(latestEquitySeries);
    }
  } catch (_) {
    // Offline fallback
  }
}

document.getElementById("btnRunScan").addEventListener("click", async () => {
  switchView("trading", { scrollTop: false });
  const btn = document.getElementById("btnRunScan");
  btn.textContent = "⏳ 正在扫描 12板块+ETF...";
  try {
    const res = await fetch("/api/scan", { method: "POST" });
    if (res.ok) {
      const out = await res.json();
      await syncWithBackend();
      if (currentTradingSubtab !== "stocks" && currentTradingSubtab !== "etfs") {
        switchTradingSubtab("stocks");
      }
      btn.textContent = `✅ 已生成 ${out.signals_generated} 条信号`;
      setTimeout(() => (btn.textContent = "⚡ 立即全市场扫描"), 2800);
      return;
    }
    if (window.location.protocol !== "file:") {
      btn.textContent = `⚠️ 扫描接口异常 (HTTP ${res.status})，请重试`;
      setTimeout(() => (btn.textContent = "⚡ 立即全市场扫描"), 3200);
      return;
    }
  } catch (_) {}
  btn.textContent = "💡 请运行 python main.py serve 连接实时引擎";
  setTimeout(() => (btn.textContent = "⚡ 立即全市场扫描"), 3000);
});

const btnMorningBrief = document.getElementById("btnMorningBrief");
if (btnMorningBrief) {
  btnMorningBrief.addEventListener("click", async () => {
    switchView("trading", { scrollTop: false });
    switchTradingSubtab("review");
    btnMorningBrief.textContent = "⏳ 正在生成 08:45 盘前早报...";
    try {
      const res = await fetch("/api/morning-brief", { method: "POST" });
      if (res.ok) {
        const out = await res.json();
        if (out.markdown) {
          setReviewReportContent(out.markdown);
        }
        btnMorningBrief.textContent = "✅ 盘前早报已生成";
        const shellEl = document.getElementById("reviewReaderShell") || document.getElementById("reviewMarkdownBox");
        if (shellEl) shellEl.scrollIntoView({ behavior: "smooth", block: "start" });
        setTimeout(() => (btnMorningBrief.textContent = "🌅 08:45盘前早报"), 2800);
        return;
      }
      if (window.location.protocol !== "file:") {
        btnMorningBrief.textContent = `⚠️ 早报接口异常 (HTTP ${res.status})`;
        setTimeout(() => (btnMorningBrief.textContent = "🌅 08:45盘前早报"), 3000);
        return;
      }
    } catch (_) {}
    btnMorningBrief.textContent = "💡 请连接后端生成实时早报";
    setTimeout(() => (btnMorningBrief.textContent = "🌅 08:45盘前早报"), 3000);
  });
}

document.getElementById("btnRunReview").addEventListener("click", async () => {
  switchView("trading", { scrollTop: false });
  switchTradingSubtab("review");
  const btn = document.getElementById("btnRunReview");
  btn.textContent = "⏳ 正在执行盘后复盘审计...";
  try {
    const res = await fetch("/api/review", { method: "POST" });
    if (res.ok) {
      await syncWithBackend();
      btn.textContent = "✅ 复盘已完成并归档";
      const shellEl = document.getElementById("reviewReaderShell") || document.getElementById("review");
      if (shellEl) shellEl.scrollIntoView({ behavior: "smooth", block: "start" });
      setTimeout(() => (btn.textContent = "📊 收盘+30m复盘验证"), 2800);
      return;
    }
    if (window.location.protocol !== "file:") {
      btn.textContent = `⚠️ 复盘接口异常 (HTTP ${res.status})`;
      setTimeout(() => (btn.textContent = "📊 收盘+30m复盘验证"), 3000);
      return;
    }
  } catch (_) {}
  document.getElementById("review").scrollIntoView({ behavior: "smooth" });
  btn.textContent = "📊 已定位至复盘演示台 (连接后端可实时重算)";
  setTimeout(() => (btn.textContent = "📊 收盘+30m复盘验证"), 3000);
});

// ==================== 7. INDEPENDENT US EQUITY MODULE (NASDAQ / NYSE / US ETF / ADR) ====================
let allUsSectorsData = [];
let allUsStocksData = [
  {
    symbol: "NVDA", name: "英伟达", exchange: "NASDAQ", sector: "AI算力与半导体", asset_type: "STOCK",
    current_price: 150.49, pct_chg: 0.80, turnover_usd_bn: 27.95, market_cap_usd_bn: 3685.0,
    tier: "BUY", tier_cn: "🔴 推荐逢低买入", composite_score: 79.6,
    ideal_buy_price: 149.85, buy_zone_low: 148.60, buy_zone_high: 150.65,
    sell_target_price: 162.80, stop_loss_price: 143.20, reward_risk_ratio: 1.89,
    alpha_vs_spy_20d_pct: 4.85,
    rationale: ["趋势多头：股价站稳美股 EMA20 与 EMA60 上方", "20日相对标普500超额 +4.85%", "Blackwell AI 算力核心龙头"],
    trading_rule_tag: "NASDAQ · T+0无限回转 · 无涨跌停 · 1股起买 · 扣除点差与SEC费约4.5bps"
  },
  {
    symbol: "MSFT", name: "微软", exchange: "NASDAQ", sector: "科技七巨头与云软件", asset_type: "STOCK",
    current_price: 446.20, pct_chg: 1.15, turnover_usd_bn: 9.84, market_cap_usd_bn: 3310.0,
    tier: "STRONG_BUY", tier_cn: "🔥 强烈推荐买入", composite_score: 84.8,
    ideal_buy_price: 444.90, buy_zone_low: 442.10, buy_zone_high: 446.80,
    sell_target_price: 478.50, stop_loss_price: 428.00, reward_risk_ratio: 1.98,
    alpha_vs_spy_20d_pct: 3.60,
    rationale: ["Azure AI 云增速稳健，日线多头排列", "机构主力美元成交温和高企"],
    trading_rule_tag: "NASDAQ · T+0无限回转 · 无涨跌停 · 1股起买 · 扣除点差与SEC费约4.2bps"
  },
  {
    symbol: "TSLA", name: "特斯拉", exchange: "NASDAQ", sector: "智能电车与自动驾驶", asset_type: "STOCK",
    current_price: 342.50, pct_chg: 2.65, turnover_usd_bn: 24.10, market_cap_usd_bn: 1095.0,
    tier: "BUY", tier_cn: "🔴 推荐逢低买入", composite_score: 77.2,
    ideal_buy_price: 339.80, buy_zone_low: 335.40, buy_zone_high: 343.10,
    sell_target_price: 376.00, stop_loss_price: 321.50, reward_risk_ratio: 1.97,
    alpha_vs_spy_20d_pct: 6.40,
    rationale: ["FSD 自动驾驶与 Robotaxi 催化", "美元流动性极佳，2x ATR 动态止损保护"],
    trading_rule_tag: "NASDAQ · T+0无限回转 · 无涨跌停 · 1股起买 · 扣除点差与SEC费约4.3bps"
  },
  {
    symbol: "BABA", name: "阿里巴巴", exchange: "NYSE", sector: "中概互联ADR专区", asset_type: "STOCK",
    current_price: 98.60, pct_chg: 2.10, turnover_usd_bn: 2.15, market_cap_usd_bn: 235.0,
    tier: "BUY", tier_cn: "🔴 推荐逢低买入", composite_score: 76.4,
    ideal_buy_price: 98.10, buy_zone_low: 97.20, buy_zone_high: 98.80,
    sell_target_price: 108.40, stop_loss_price: 92.80, reward_risk_ratio: 1.94,
    alpha_vs_spy_20d_pct: 2.90,
    hk_paired_symbol: "09988.HK", adr_premium_pct: -0.35,
    rationale: ["回购注销与云AI重估", "双地上市比价：相对港股 09988.HK 折价 -0.35%，价差收敛"],
    trading_rule_tag: "NYSE · T+0无限回转 · 无涨跌停 · 1股起买 · 扣除点差与SEC费约4.8bps"
  }
];
let allUsEtfsData = [
  {
    symbol: "QQQ", name: "纳指100ETF-Invesco", exchange: "NASDAQ", sector: "科技七巨头与云软件", asset_type: "ETF",
    current_price: 525.40, pct_chg: 1.45, turnover_usd_bn: 18.50,
    tier: "BUY", tier_cn: "🔴 推荐逢低买入", composite_score: 78.5,
    ideal_buy_price: 523.80, buy_zone_low: 521.50, buy_zone_high: 525.90,
    sell_target_price: 552.00, stop_loss_price: 509.40, reward_risk_ratio: 1.95,
    alpha_vs_spy_20d_pct: 1.85,
    rationale: ["纳斯达克100核心宽基，T+0 极低点差配置工具"],
    trading_rule_tag: "NASDAQ ETF · 日内T+0 · 1股起买 · 极低点差"
  }
];
let activeUsStockTier = "ALL";
let activeUsExchangeFilter = "ALL";
let activeUsSectorFilter = "ALL";
let activeUsEtfFilter = "ALL";

function jumpToUsSectorStocks(sectorName) {
  activeUsSectorFilter = sectorName || "ALL";
  activeUsStockTier = "ALL";
  const sel = document.getElementById("usSectorFilterSelect");
  if (sel) sel.value = activeUsSectorFilter;
  document.querySelectorAll("#usStockTierTabs .tab-btn").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-us-tier") === "ALL");
  });
  renderUsStocks();
  switchUsSubtab("us-stocks");
}

function renderUsOverview(ov, dataMode) {
  if (!ov) return;
  const setIdx = (valId, chgId, idxObj) => {
    if (!idxObj) return;
    const vEl = document.getElementById(valId);
    const cEl = document.getElementById(chgId);
    const chg = Number(idxObj.pct_chg || 0);
    if (vEl) vEl.textContent = Number(idxObj.last || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (cEl) {
      cEl.className = `us-idx-chg ${chg >= 0 ? "pos" : "neg"}`;
      cEl.textContent = `${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%`;
    }
  };
  setIdx("usIdxSpxVal", "usIdxSpxChg", ov.sp500);
  setIdx("usIdxIxicVal", "usIdxIxicChg", ov.nasdaq);
  setIdx("usIdxNdxVal", "usIdxNdxChg", ov.ndx100 || ov.nasdaq100);
  setIdx("usIdxDjiVal", "usIdxDjiChg", ov.dow);

  const sesEl = document.getElementById("usKpiSession");
  if (sesEl && ov.session_status_cn) {
    sesEl.textContent = `${ov.session_status_cn} (${ov.dst_mode_cn || ""})`;
  }
  const covEl = document.getElementById("usKpiCoverage");
  if (covEl && ov.sector_count) {
    covEl.textContent = `${ov.sector_count}大赛道 · ${ov.stock_count}只美股 · ${ov.etf_count}只ETF`;
  }
  const fxEl = document.getElementById("usKpiFx");
  if (fxEl && ov.usd_cny) {
    fxEl.textContent = `USD/CNY ${Number(ov.usd_cny).toFixed(4)} · USD/HKD ${Number(ov.usd_hkd).toFixed(4)}`;
  }
  const regEl = document.getElementById("usKpiRegime");
  if (regEl && ov.regime_label) {
    regEl.textContent = ov.regime_label;
  }
  const subEl = document.getElementById("usDataSourceSub");
  const modeStr = dataMode || ov.data_mode;
  if (subEl && modeStr) {
    subEl.textContent = `数据源：${modeStr} | 汇率 1 USD = ${Number(ov.usd_cny).toFixed(4)} CNY / ${Number(ov.usd_hkd).toFixed(4)} HKD | 独立评分：34%走势 + 26%相对SPY超额 + 22%美元资金流 + 18%催化与ADR比价`;
  }
}

function renderUsSectors(sectors, focusSectors, avoidSectors, summaryText) {
  allUsSectorsData = Array.isArray(sectors) ? sectors : [];
  const sumEl = document.getElementById("usMarketSummaryText");
  if (sumEl && summaryText) sumEl.textContent = `🇺🇸 ${summaryText}`;

  const focusBox = document.getElementById("usFocusSectorPills");
  if (focusBox) {
    const list = Array.isArray(focusSectors) && focusSectors.length
      ? focusSectors
      : allUsSectorsData.slice(0, 3);
    focusBox.innerHTML = list
      .map((item) => {
        const sec = typeof item === "string" ? item : item.sector;
        const heat = typeof item === "object" && item.sector_heat_score !== undefined ? ` (${Number(item.sector_heat_score).toFixed(0)}分)` : "";
        return `<button class="sector-pill focus" data-jump-us-sector="${sec}">${sec}${heat} ↗</button>`;
      })
      .join("");
  }

  const avoidBox = document.getElementById("usAvoidSectorPills");
  if (avoidBox) {
    const list = Array.isArray(avoidSectors) ? avoidSectors : [];
    avoidBox.innerHTML = list.length
      ? list
          .map((item) => {
            const sec = typeof item === "string" ? item : item.sector;
            return `<button class="sector-pill avoid" data-jump-us-sector="${sec}">${sec}</button>`;
          })
          .join("")
      : `<span style="font-size:0.78rem;color:var(--text-muted)">当前无系统性破位美股赛道</span>`;
  }

  document.querySelectorAll("[data-jump-us-sector]").forEach((pill) => {
    pill.addEventListener("click", () => jumpToUsSectorStocks(pill.getAttribute("data-jump-us-sector")));
  });

  const sel = document.getElementById("usSectorFilterSelect");
  if (sel && allUsSectorsData.length) {
    const prev = sel.value || "ALL";
    sel.innerHTML =
      `<option value="ALL">全部 ${allUsSectorsData.length} 大美股赛道 (${allUsStocksData.length}只)</option>` +
      allUsSectorsData
        .map(
          (s) =>
            `<option value="${s.sector}">${s.stance === "FOCUS_OVERWEIGHT" ? "🔥 " : ""}${s.sector} (${s.stock_count}只 · ${Number(s.sector_heat_score || 0).toFixed(1)}分)</option>`
        )
        .join("");
    sel.value = allUsSectorsData.some((s) => s.sector === prev) ? prev : "ALL";
  }

  const cntSec = document.getElementById("cntUsSectors");
  if (cntSec && allUsSectorsData.length) cntSec.textContent = String(allUsSectorsData.length);

  const grid = document.getElementById("usSectorGrid");
  if (!grid) return;
  if (!allUsSectorsData.length) {
    grid.innerHTML = `<div style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:24px">正在同步美股 8 大核心赛道实时热度与美元成交额...</div>`;
    return;
  }

  grid.innerHTML = allUsSectorsData
    .map((s) => {
      const chg = Number(s.avg_pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const ret5 = Number(s.ret_5d_pct || 0);
      const ret5Str = (ret5 >= 0 ? "+" : "") + ret5.toFixed(2) + "%";
      const heat = Number(s.sector_heat_score || 0);
      const upPct = s.stock_count ? ((Number(s.up_count || 0) / Number(s.stock_count)) * 100).toFixed(0) : "0";
      const emaPct = Number(s.above_ema20_ratio_pct || 0).toFixed(0);
      let tagCls = "info";
      let barColor = "linear-gradient(90deg, #38bdf8, #818cf8)";
      if (s.stance === "FOCUS_OVERWEIGHT") {
        tagCls = "buy";
        barColor = "linear-gradient(90deg, #f43f5e, #fb7185)";
      } else if (s.stance === "AVOID_UNDERWEIGHT") {
        tagCls = "sell";
        barColor = "linear-gradient(90deg, #10b981, #34d399)";
      }
      return `
      <div class="sector-card stance-${s.stance}" data-us-sector-card="${s.sector}">
        <div class="sector-card-head">
          <div class="sector-name">${s.sector}</div>
          <span class="tag ${tagCls}">${s.stance_cn || s.stance}</span>
        </div>
        <div class="sector-metrics-row">
          <span>热度 <strong>${heat.toFixed(1)}</strong>/100</span>
          <span>最新 <span class="${chgCls}">${chgStr}</span></span>
          <span>5日 ${ret5Str}</span>
        </div>
        <div class="heat-track">
          <div class="heat-fill" style="width:${Math.min(100, Math.max(8, heat))}%;background:${barColor}"></div>
        </div>
        <div class="sector-metrics-row" style="font-size:0.75rem;color:var(--text-muted)">
          <span>上涨宽度 ${upPct}% (${s.up_count}/${s.stock_count}) | 站上EMA20 ${emaPct}%</span>
          <span>成交 $${Number(s.total_turnover_usd_bn || 0).toFixed(2)}B</span>
        </div>
        <div style="font-size:0.78rem;color:#cbd5e1">领涨龙头：<strong>${s.leader_name} (${s.leader_symbol})</strong> <span class="${Number(s.leader_pct_chg || 0) >= 0 ? "pos" : "neg"}">${Number(s.leader_pct_chg || 0) >= 0 ? "+" : ""}${Number(s.leader_pct_chg || 0).toFixed(2)}%</span></div>
        <div class="sector-summary">${s.summary || ""}</div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-top:auto">
          ${Array.isArray(s.linked_etfs) && s.linked_etfs.length ? `<div class="sector-etf-chip">📈 美股ETF: ${s.linked_etfs[0]}</div>` : ""}
          <span style="font-size:0.76rem;color:#a5b4fc;font-weight:600">查看 ${s.stock_count} 只美股美元买卖价 →</span>
        </div>
      </div>`;
    })
    .join("");

  grid.querySelectorAll("[data-us-sector-card]").forEach((card) => {
    card.addEventListener("click", () => jumpToUsSectorStocks(card.getAttribute("data-us-sector-card")));
  });
}

function renderUsStocks() {
  const tbody = document.getElementById("usQuotesTableBody");
  if (!tbody) return;

  const filtered = allUsStocksData.filter((item) => {
    if (activeUsExchangeFilter !== "ALL" && item.exchange !== activeUsExchangeFilter) return false;
    if (activeUsSectorFilter !== "ALL" && item.sector !== activeUsSectorFilter) return false;
    if (activeUsStockTier === "ACTIONABLE_BUY") return item.tier === "STRONG_BUY" || item.tier === "BUY";
    if (activeUsStockTier === "STRONG_BUY") return item.tier === "STRONG_BUY";
    if (activeUsStockTier === "WATCH") return item.tier === "WATCH";
    if (activeUsStockTier === "ACTIONABLE_SELL") return item.tier === "STRONG_SELL" || item.tier === "SELL";
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="9" style="text-align:center;color:var(--text-muted);padding:22px">
          当前筛选条件下暂无匹配美股，可切换上方【🌐 全部 38 只美股】或更换交易所/赛道筛选查看完整美元点位。
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const chg = Number(r.pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const alpha = Number(r.alpha_vs_spy_20d_pct || 0);
      const alphaCls = alpha >= 0 ? "pos" : "neg";
      const alphaStr = (alpha >= 0 ? "+" : "") + alpha.toFixed(2) + "%";
      const isSell = r.tier === "SELL" || r.tier === "STRONG_SELL";
      const exchCls = r.exchange === "NYSE" ? "exch-badge nyse" : "exch-badge";
      const capVal = Number(r.market_cap_usd_bn || 0);
      const capStr = capVal > 0 ? `$${capVal.toFixed(0)}B` : "--";
      const hkPair = r.hk_paired_symbol || r.paired_hk_symbol;
      const adrLine = hkPair
        ? `<span class="sub-Zone" style="color:#a5b4fc">港股 ${hkPair}${r.adr_premium_pct !== null && r.adr_premium_pct !== undefined ? ` · ADR ${r.adr_premium_pct >= 0 ? "+" : ""}${Number(r.adr_premium_pct).toFixed(2)}%` : ""}</span>`
        : `<span class="sub-Zone">市值 ${capStr} · 成交 $${Number(r.turnover_usd_bn || 0).toFixed(2)}B</span>`;

      const buyCol = isSell
        ? `<span style="color:var(--text-muted);font-family:var(--mono);font-size:0.84rem">⏸️ 企稳观察 $${formatRecPrice(r.ideal_buy_price, 2)}</span>
           <span class="sub-Zone">暂不左侧盲目抄底</span>`
        : `<span class="price-buy">$${formatRecPrice(r.ideal_buy_price, 2)}</span>
           <span class="sub-Zone">区间 $${formatRecPrice(r.buy_zone_low, 2)} ~ $${formatRecPrice(r.buy_zone_high, 2)}</span>`;

      const sellCol = isSell
        ? `<span style="color:#34d399;font-family:var(--mono);font-weight:700">🟢 建议止盈/离场 $${formatRecPrice(r.sell_target_price, 2)}</span>
           <span class="price-stop">反抽压力 ≤ $${formatRecPrice(r.stop_loss_price, 2)}</span>`
        : `<span class="price-sell">🎯 止盈 $${formatRecPrice(r.sell_target_price, 2)}</span>
           <span class="price-stop">🟢 止损 $${formatRecPrice(r.stop_loss_price, 2)}</span>`;

      const rationaleText = Array.isArray(r.rationale) ? r.rationale.join("；") : r.rationale || "";

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${r.name}</span>
            <span class="stock-code us-stock-code">${r.symbol}</span>
          </div>
          <span class="sub-Zone"><span class="${exchCls}">${r.exchange}</span> · T+0 · 1股起买</span>
        </td>
        <td>
          <span style="font-weight:600;color:#cbd5e1">${r.sector}</span>
          ${adrLine}
        </td>
        <td>
          <span style="font-family:var(--mono);font-weight:700;font-size:0.96rem">$${formatRecPrice(r.current_price, 2)}</span>
          <span class="sub-Zone ${chgCls}">${chgStr}</span>
        </td>
        <td>${getActionBadge(r.tier, r.tier_cn)}</td>
        <td>${buyCol}</td>
        <td>${sellCol}</td>
        <td>
          <span class="${alphaCls}">${alphaStr}</span>
          <span class="sub-Zone">盈亏比 ${Number(r.reward_risk_ratio || 0).toFixed(2)}:1</span>
        </td>
        <td style="font-family:var(--mono);font-weight:700;color:#a5b4fc;font-size:0.96rem">${Number(r.composite_score || 0).toFixed(1)}</td>
        <td style="font-size:0.8rem;color:#cbd5e1;max-width:310px;line-height:1.44">
          <div>${rationaleText}</div>
          <div style="color:var(--text-muted);font-size:0.73rem;margin-top:3px">${r.trading_rule_tag || ""}</div>
        </td>
      </tr>`;
    })
    .join("");
}

function renderUsEtfs() {
  const tbody = document.getElementById("usEtfTableBody");
  if (!tbody) return;

  const filtered = allUsEtfsData.filter((item) => {
    if (activeUsEtfFilter === "BUY") return item.tier === "STRONG_BUY" || item.tier === "BUY";
    if (activeUsEtfFilter === "SELL") return item.tier === "STRONG_SELL" || item.tier === "SELL";
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="9" style="text-align:center;color:var(--text-muted);padding:20px">
          当前筛选条件下暂无对应美股 ETF，可切换【全部 6 只核心美股 ETF】查看完整美元点位。
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((e) => {
      const chg = Number(e.pct_chg || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chgStr = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
      const alpha = Number(e.alpha_vs_spy_20d_pct || 0);
      const alphaCls = alpha >= 0 ? "pos" : "neg";
      const alphaStr = (alpha >= 0 ? "+" : "") + alpha.toFixed(2) + "%";
      const isSell = e.tier === "SELL" || e.tier === "STRONG_SELL";
      const rationaleText = Array.isArray(e.rationale) ? e.rationale.join("；") : e.rationale || "";

      const buyCol = isSell
        ? `<span style="color:var(--text-muted);font-family:var(--mono)">⏸️ 支撑观察 $${formatRecPrice(e.ideal_buy_price, 2)}</span>`
        : `<span class="price-buy">$${formatRecPrice(e.ideal_buy_price, 2)}</span>
           <span class="sub-Zone">区间 $${formatRecPrice(e.buy_zone_low, 2)} ~ $${formatRecPrice(e.buy_zone_high, 2)}</span>`;

      const sellCol = isSell
        ? `<span style="color:#34d399;font-family:var(--mono);font-weight:700">🟢 建议减仓 $${formatRecPrice(e.sell_target_price, 2)}</span>
           <span class="price-stop">阻力 ≤ $${formatRecPrice(e.stop_loss_price, 2)}</span>`
        : `<span class="price-sell">🎯 止盈 $${formatRecPrice(e.sell_target_price, 2)}</span>
           <span class="price-stop">🟢 止损 $${formatRecPrice(e.stop_loss_price, 2)}</span>`;

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${e.name}</span>
            <span class="stock-code us-stock-code">${e.symbol}</span>
          </div>
          <span class="sub-Zone">映射赛道: ${e.sector}</span>
        </td>
        <td>
          <span class="exch-badge">${e.exchange}</span>
          <span class="sub-Zone">T+0回转 · 0印花税</span>
        </td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">$${formatRecPrice(e.current_price, 2)}</span>
          <span class="sub-Zone ${chgCls}">${chgStr}</span>
        </td>
        <td>${getActionBadge(e.tier, e.tier_cn)}</td>
        <td>${buyCol}</td>
        <td>${sellCol}</td>
        <td>
          <span class="${alphaCls}">${alphaStr}</span>
          <span class="sub-Zone">盈亏比 ${Number(e.reward_risk_ratio || 0).toFixed(2)}:1</span>
        </td>
        <td style="font-family:var(--mono);font-weight:700;color:#a5b4fc">${Number(e.composite_score || 0).toFixed(1)}</td>
        <td style="font-size:0.8rem;color:#cbd5e1;max-width:300px;line-height:1.42">${rationaleText}</td>
      </tr>`;
    })
    .join("");
}

function renderUsAdrTable(pairs) {
  latestUsAdrPairs = Array.isArray(pairs) ? pairs : [];
  const tbody = document.getElementById("usAdrTableBody");
  if (!tbody) return;
  if (!latestUsAdrPairs.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:18px">正在同步中概 ADR ↔ 港股实时汇率折算比价...</td></tr>`;
    return;
  }
  const cntAdr = document.getElementById("cntUsAdr");
  if (cntAdr) cntAdr.textContent = `${latestUsAdrPairs.length}对`;

  tbody.innerHTML = latestUsAdrPairs
    .map((p) => {
      const prem = Number(p.adr_premium_pct || 0);
      const premCls = prem >= 0 ? "pos" : "neg";
      const premStr = (prem >= 0 ? "+" : "") + prem.toFixed(2) + "%";
      const usChg = Number(p.us_pct_chg || 0);
      const hkChg = Number(p.hk_pct_chg || 0);
      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${p.name}</span>
            <span class="stock-code us-stock-code">${p.us_symbol}</span>
            <span class="stock-code">${p.hk_symbol}</span>
          </div>
        </td>
        <td style="font-family:var(--mono)">${p.adr_ratio_desc || `1 ADR = ${p.adr_hk_ratio} 港股`}</td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">$${Number(p.us_price_usd).toFixed(2)} USD</span>
          <span class="sub-Zone ${usChg >= 0 ? "pos" : "neg"}">${usChg >= 0 ? "+" : ""}${usChg.toFixed(2)}%</span>
        </td>
        <td style="font-family:var(--mono);font-weight:700;color:#a5b4fc">$${Number(p.implied_hk_price_hkd).toFixed(2)} HKD</td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">$${Number(p.hk_price_hkd).toFixed(2)} HKD</span>
          <span class="sub-Zone ${hkChg >= 0 ? "pos" : "neg"}">${hkChg >= 0 ? "+" : ""}${hkChg.toFixed(2)}%</span>
        </td>
        <td><span class="${premCls}" style="font-size:0.95rem">${premStr}</span></td>
        <td style="font-size:0.82rem;color:#cbd5e1">${p.arb_signal_cn || p.arbitrage_hint || ""}</td>
      </tr>`;
    })
    .join("");
}

function drawUsEquityChart(curves) {
  const canvas = document.getElementById("canvasUsEquity");
  if (!canvas) return;
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const strat = (curves && Array.isArray(curves.strategy_nav) && curves.strategy_nav.length >= 6)
    ? curves.strategy_nav
    : [1.0, 1.006, 1.014, 1.011, 1.022, 1.031, 1.029, 1.041, 1.049, 1.057, 1.054, 1.068, 1.077, 1.084, 1.092, 1.101, 1.109, 1.116, 1.124, 1.132];
  const nPts = strat.length;
  const qqq = (curves && Array.isArray(curves.qqq_nav) && curves.qqq_nav.length >= nPts)
    ? curves.qqq_nav.slice(0, nPts)
    : [1.0, 1.004, 1.009, 1.005, 1.013, 1.019, 1.016, 1.024, 1.031, 1.036, 1.032, 1.041, 1.048, 1.052, 1.058, 1.063, 1.069, 1.074, 1.079, 1.085].slice(0, nPts);
  const spy = (curves && Array.isArray(curves.spy_nav) && curves.spy_nav.length >= nPts)
    ? curves.spy_nav.slice(0, nPts)
    : [1.0, 1.002, 1.005, 1.003, 1.008, 1.012, 1.010, 1.015, 1.019, 1.023, 1.021, 1.026, 1.031, 1.034, 1.038, 1.042, 1.045, 1.049, 1.052, 1.056].slice(0, nPts);

  const all = [...strat, ...qqq, ...spy];
  const minY = Math.min(...all) - 0.01;
  const maxY = Math.max(...all) + 0.01;
  const pad = { l: 50, r: 18, t: 24, b: 28 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;

  ctx.strokeStyle = "rgba(148,163,184,0.12)";
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (ph * i) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(width - pad.r, y);
    ctx.stroke();
    const val = (((maxY - ((maxY - minY) * i) / 4) - 1) * 100).toFixed(1);
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText((val >= 0 ? "+" : "") + val + "%", 2, y + 4);
  }

  const plot = (arr, color, lw) => {
    ctx.beginPath();
    arr.forEach((v, idx) => {
      const x = pad.l + (idx / (arr.length - 1)) * pw;
      const y = pad.t + ((maxY - v) / (maxY - minY)) * ph;
      idx === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = lw;
    ctx.stroke();
  };

  plot(spy, "#64748b", 1.7);
  plot(qqq, "#38bdf8", 2.1);
  plot(strat, "#f43f5e", 2.7);

  const fmt = (arr) => {
    const r = (arr[arr.length - 1] - 1) * 100;
    return (r >= 0 ? "+" : "") + r.toFixed(1) + "%";
  };
  const legends = [
    { c: "#f43f5e", t: `美股量化优选 (${fmt(strat)})` },
    { c: "#38bdf8", t: `纳指 QQQ (${fmt(qqq)})` },
    { c: "#64748b", t: `标普 SPY (${fmt(spy)})` }
  ];
  let lx = pad.l + 4;
  legends.forEach((it) => {
    ctx.fillStyle = it.c;
    ctx.fillRect(lx, 7, 12, 4);
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "11px sans-serif";
    ctx.fillText(it.t, lx + 16, 12);
    lx += ctx.measureText(it.t).width + 28;
  });
}

function drawUsAdrChart(pairs) {
  const canvas = document.getElementById("canvasUsAdr");
  if (!canvas) return;
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const items = Array.isArray(pairs) && pairs.length
    ? pairs
    : [
        { us_symbol: "BABA", adr_premium_pct: -0.35 },
        { us_symbol: "JD", adr_premium_pct: 0.42 },
        { us_symbol: "BIDU", adr_premium_pct: -0.68 },
        { us_symbol: "LI", adr_premium_pct: 0.95 },
        { us_symbol: "NIO", adr_premium_pct: -0.25 }
      ];

  const maxAbs = Math.max(2.0, ...items.map((x) => Math.abs(Number(x.adr_premium_pct || 0))) ) * 1.25;
  const pad = { l: 48, r: 20, t: 24, b: 34 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;
  const zeroY = pad.t + ph / 2;

  ctx.strokeStyle = "rgba(148,163,184,0.2)";
  ctx.beginPath();
  ctx.moveTo(pad.l, zeroY);
  ctx.lineTo(width - pad.r, zeroY);
  ctx.stroke();

  [-maxAbs, -maxAbs / 2, 0, maxAbs / 2, maxAbs].forEach((v, idx) => {
    const y = pad.t + (ph * (4 - idx)) / 4;
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText((v >= 0 ? "+" : "") + v.toFixed(1) + "%", 2, y + 4);
  });

  const stepW = pw / items.length;
  const barW = Math.min(46, stepW * 0.52);
  items.forEach((it, idx) => {
    const val = Number(it.adr_premium_pct || 0);
    const cx = pad.l + stepW * idx + stepW / 2;
    const barH = (Math.abs(val) / maxAbs) * (ph / 2);
    const topY = val >= 0 ? zeroY - barH : zeroY;
    ctx.fillStyle = val >= 0 ? "rgba(244, 63, 94, 0.80)" : "rgba(16, 185, 129, 0.80)";
    ctx.fillRect(cx - barW / 2, topY, barW, Math.max(3, barH));

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "bold 12px monospace";
    ctx.textAlign = "center";
    ctx.fillText(it.us_symbol, cx, height - 10);

    ctx.fillStyle = val >= 0 ? "#ff6b7a" : "#34d399";
    ctx.font = "11px monospace";
    ctx.fillText(`${val >= 0 ? "+" : ""}${val.toFixed(2)}%`, cx, val >= 0 ? topY - 6 : topY + barH + 13);
  });
  ctx.textAlign = "start";
}

document.querySelectorAll("#usStockTierTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#usStockTierTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeUsStockTier = btn.getAttribute("data-us-tier") || "ALL";
    renderUsStocks();
  });
});

const usExchSel = document.getElementById("usExchangeFilterSelect");
if (usExchSel) {
  usExchSel.addEventListener("change", (e) => {
    activeUsExchangeFilter = e.target.value || "ALL";
    renderUsStocks();
  });
}

const usSecSel = document.getElementById("usSectorFilterSelect");
if (usSecSel) {
  usSecSel.addEventListener("change", (e) => {
    activeUsSectorFilter = e.target.value || "ALL";
    renderUsStocks();
  });
}

document.querySelectorAll("#usEtfFilterTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#usEtfFilterTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeUsEtfFilter = btn.getAttribute("data-us-etf-filter") || "ALL";
    renderUsEtfs();
  });
});

// Initial render with offline fallback before live sync completes
renderUsStocks();
renderUsEtfs();

function applyUsPayload(usData) {
  if (!usData) return;
  if (usData.overview) renderUsOverview(usData.overview, usData.data_mode);
  if (Array.isArray(usData.stock_recommendations)) {
    allUsStocksData = usData.stock_recommendations;
    const buyCnt = allUsStocksData.filter((s) => s.tier === "STRONG_BUY" || s.tier === "BUY").length;
    const cntUs = document.getElementById("cntUsStocks");
    if (cntUs) cntUs.textContent = `买${buyCnt}/${allUsStocksData.length}`;
    renderUsStocks();
  }
  if (Array.isArray(usData.etf_recommendations)) {
    allUsEtfsData = usData.etf_recommendations;
    const cntEtf = document.getElementById("cntUsEtfs");
    if (cntEtf) cntEtf.textContent = String(allUsEtfsData.length);
    renderUsEtfs();
  }
  if (Array.isArray(usData.sectors)) {
    renderUsSectors(usData.sectors, usData.focus_sectors, usData.avoid_sectors, usData.market_summary_text);
  }
  const adrList = usData.adr_parities || usData.adr_parity_list;
  if (Array.isArray(adrList)) {
    renderUsAdrTable(adrList);
  }
  if (usData.relative_curves) {
    latestUsEquityCurves = usData.relative_curves;
  }
  if (currentActiveView === "us-trading" && currentUsSubtab === "us-adr") {
    drawUsEquityChart(latestUsEquityCurves);
    drawUsAdrChart(latestUsAdrPairs);
  }
}

async function syncUsMarketWithBackend() {
  try {
    const res = await fetch("/api/us-market", { cache: "no-store" });
    if (!res.ok) return;
    const usData = await res.json();
    applyUsPayload(usData);
  } catch (_) {
    // Graceful offline fallback
  }
}

const btnRunUsScan = document.getElementById("btnRunUsScan");
if (btnRunUsScan) {
  btnRunUsScan.addEventListener("click", async () => {
    switchView("us-trading", { scrollTop: false });
    btnRunUsScan.textContent = "⏳ 正在扫描 38只美股+6只ETF...";
    try {
      const res = await fetch("/api/us-scan", { method: "POST" });
      if (res.ok) {
        const usData = await res.json();
        applyUsPayload(usData);
        const buyCnt = (usData.stock_recommendations || []).filter(
          (s) => s.tier === "STRONG_BUY" || s.tier === "BUY"
        ).length;
        btnRunUsScan.textContent = `✅ 美股扫描完成 (推荐买入 ${buyCnt} 只)`;
        setTimeout(() => (btnRunUsScan.textContent = "⚡ 立即扫描美股全市场"), 2800);
        return;
      }
      if (window.location.protocol !== "file:") {
        btnRunUsScan.textContent = `⚠️ 美股扫描异常 (HTTP ${res.status})，请重试`;
        setTimeout(() => (btnRunUsScan.textContent = "⚡ 立即扫描美股全市场"), 3200);
        return;
      }
    } catch (_) {}
    btnRunUsScan.textContent = "💡 请运行 python main.py serve 连接实时引擎";
    setTimeout(() => (btnRunUsScan.textContent = "⚡ 立即扫描美股全市场"), 3000);
  });
}

// Initialize view based on URL hash (#analytics, #us-trading, #trading, or #overview) and support browser Back/Forward
let hasAutoSeededAnalytics = false;

function getAnalyticsFilterParams() {
  const scopeEl = document.getElementById("anaScopeSelect");
  const modeEl = document.getElementById("anaReplayModeSelect");
  const tierEl = document.getElementById("anaTierFilter");
  const symEl = document.getElementById("anaSymbolSearch");
  return {
    scope: scopeEl ? scopeEl.value : "ALL",
    includeReplay: modeEl ? modeEl.value !== "LIVE_ONLY" : true,
    tier: tierEl ? tierEl.value : "ALL",
    symbol: symEl ? symEl.value.trim() : ""
  };
}

function formatTriggerSourceBadge(src) {
  const map = {
    dashboard_refresh: ["🌐 页面自动落盘", "info"],
    manual_scan: ["⚡ 手动扫描落盘", "buy"],
    us_refresh: ["🇺🇸 美股刷新落盘", "info"],
    us_scan: ["⚡ 美股主动扫描", "buy"],
    cli: ["💻 命令行扫描", "info"],
    scheduler: ["⏰ 守护定时扫描", "info"],
    historical_pit_replay: ["🕰️ 历史PIT校准", "warn"]
  };
  const [txt, cls] = map[src] || [src || "snapshot", "info"];
  return `<span class="tag ${cls}">${txt}</span>`;
}

function drawFactorIcChart(reg) {
  const canvas = document.getElementById("canvasFactorIc");
  if (!canvas) return;
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const factors = reg && Array.isArray(reg.factors) && reg.factors.length
    ? reg.factors
    : [
        { factor_name: "技术趋势 (S_Tech)", rank_ic: 0.082, ols_beta_std: 0.42 },
        { factor_name: "资金流向 (S_Flow)", rank_ic: 0.054, ols_beta_std: 0.26 },
        { factor_name: "AH/超额 (S_Alpha)", rank_ic: 0.068, ols_beta_std: 0.34 },
        { factor_name: "事件催化 (S_Cat)", rank_ic: 0.041, ols_beta_std: 0.19 },
        { factor_name: "赛道共振 (S_Sec)", rank_ic: 0.049, ols_beta_std: 0.22 }
      ];

  const shortNames = ["技术趋势", "资金流向", "AH/超额", "事件催化", "赛道共振"];
  const vals = factors.map((f) => Number(f.rank_ic || 0) * 100.0);
  const maxAbs = Math.max(8.0, ...vals.map((v) => Math.abs(v))) * 1.28;
  const pad = { l: 52, r: 18, t: 26, b: 36 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;
  const zeroY = pad.t + ph / 2;

  ctx.strokeStyle = "rgba(148,163,184,0.22)";
  ctx.beginPath();
  ctx.moveTo(pad.l, zeroY);
  ctx.lineTo(width - pad.r, zeroY);
  ctx.stroke();

  [-maxAbs, -maxAbs / 2, 0, maxAbs / 2, maxAbs].forEach((v, idx) => {
    const y = pad.t + (ph * (4 - idx)) / 4;
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText((v >= 0 ? "+" : "") + v.toFixed(1) + "%", 2, y + 4);
  });

  const stepW = pw / factors.length;
  const barW = Math.min(44, stepW * 0.5);
  factors.forEach((f, idx) => {
    const icPct = Number(f.rank_ic || 0) * 100.0;
    const cx = pad.l + stepW * idx + stepW / 2;
    const barH = (Math.abs(icPct) / maxAbs) * (ph / 2);
    const topY = icPct >= 0 ? zeroY - barH : zeroY;

    ctx.fillStyle = icPct >= 0 ? "rgba(244, 63, 94, 0.84)" : "rgba(16, 185, 129, 0.84)";
    ctx.fillRect(cx - barW / 2, topY, barW, Math.max(3, barH));

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(shortNames[idx] || f.factor_key, cx, height - 11);

    ctx.fillStyle = icPct >= 0 ? "#ff6b7a" : "#34d399";
    ctx.font = "bold 11px monospace";
    const lbl = `${icPct >= 0 ? "+" : ""}${icPct.toFixed(1)}%`;
    ctx.fillText(lbl, cx, icPct >= 0 ? topY - 6 : topY + barH + 13);
  });
  ctx.textAlign = "start";
}

function drawTierRetChart(tiers) {
  const canvas = document.getElementById("canvasTierRet");
  if (!canvas) return;
  const { ctx, width, height } = setupCanvas(canvas);
  ctx.clearRect(0, 0, width, height);

  const items = Array.isArray(tiers) && tiers.length
    ? tiers
    : [
        { tier: "STRONG_BUY", avg_ret_5d_pct: 2.85 },
        { tier: "BUY", avg_ret_5d_pct: 1.46 },
        { tier: "WATCH", avg_ret_5d_pct: 0.35 },
        { tier: "NEUTRAL", avg_ret_5d_pct: -0.12 },
        { tier: "SELL", avg_ret_5d_pct: -1.64 }
      ];

  const getVal = (it) => {
    if (it.avg_ret_5d_pct !== null && it.avg_ret_5d_pct !== undefined) return Number(it.avg_ret_5d_pct);
    if (it.avg_ret_1d_pct !== null && it.avg_ret_1d_pct !== undefined) return Number(it.avg_ret_1d_pct);
    return Number(it.avg_intraday_pct || 0);
  };

  const vals = items.map(getVal);
  const maxAbs = Math.max(1.5, ...vals.map((v) => Math.abs(v))) * 1.28;
  const pad = { l: 50, r: 18, t: 26, b: 36 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;
  const zeroY = pad.t + ph / 2;

  ctx.strokeStyle = "rgba(148,163,184,0.22)";
  ctx.beginPath();
  ctx.moveTo(pad.l, zeroY);
  ctx.lineTo(width - pad.r, zeroY);
  ctx.stroke();

  [-maxAbs, -maxAbs / 2, 0, maxAbs / 2, maxAbs].forEach((v, idx) => {
    const y = pad.t + (ph * (4 - idx)) / 4;
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText((v >= 0 ? "+" : "") + v.toFixed(2) + "%", 2, y + 4);
  });

  const stepW = pw / items.length;
  const barW = Math.min(46, stepW * 0.52);
  items.forEach((it, idx) => {
    const val = vals[idx];
    const cx = pad.l + stepW * idx + stepW / 2;
    const barH = (Math.abs(val) / maxAbs) * (ph / 2);
    const topY = val >= 0 ? zeroY - barH : zeroY;

    ctx.fillStyle = val >= 0 ? "rgba(244, 63, 94, 0.84)" : "rgba(16, 185, 129, 0.84)";
    ctx.fillRect(cx - barW / 2, topY, barW, Math.max(3, barH));

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "bold 11px monospace";
    ctx.textAlign = "center";
    ctx.fillText(it.tier, cx, height - 11);

    ctx.fillStyle = val >= 0 ? "#ff6b7a" : "#34d399";
    ctx.font = "11px monospace";
    ctx.fillText(`${val >= 0 ? "+" : ""}${val.toFixed(2)}%`, cx, val >= 0 ? topY - 6 : topY + barH + 13);
  });
  ctx.textAlign = "start";
}

function fmtSignedPct(val, digits = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return `<span style="color:var(--text-muted)">待收盘回填</span>`;
  }
  const n = Number(val);
  const cls = n >= 0 ? "pos" : "neg";
  return `<span class="${cls}">${n >= 0 ? "+" : ""}${n.toFixed(digits)}%</span>`;
}

function renderAnalyticsSummary(summary) {
  if (!summary) return;
  latestAnalyticsSummary = summary;
  const st = summary.storage || {};
  const reg = summary.regression || {};

  const setTxt = (id, v) => {
    const el = document.getElementById(id);
    if (el && v !== undefined && v !== null) el.textContent = String(v);
  };
  setTxt("anaKpiEngine", st.engine || "Apache Parquet + DuckDB");
  setTxt("anaKpiDir", st.analytics_dir || "data/analytics");
  setTxt("anaKpiLatestAh", st.latest_ah_ts || "等待落盘");
  setTxt("anaKpiLatestUs", st.latest_us_ts || "等待落盘");
  setTxt("anaKpiDisk", `${Number(st.disk_size_kb || 0).toFixed(1)} KB`);

  setTxt("anaValTotalRows", Number(st.total_rows || 0).toLocaleString());
  setTxt("anaSubTotalRows", `真实刷新 ${st.live_rows || 0} 条 · 历史PIT ${st.replay_rows || 0} 条`);
  setTxt("anaValBatches", `${st.total_batches || 0} 批`);
  setTxt("anaSubBatches", `真实批次 ${st.live_batches || 0} · 覆盖 ${st.covered_dates_count || 0} 个交易日`);

  const icEl = document.getElementById("anaValRankIc");
  const icSub = document.getElementById("anaSubRankIc");
  if (icEl) {
    if (reg.ready) {
      const icVal = Number(reg.composite_rank_ic || 0);
      icEl.className = `us-idx-val ${icVal >= 0 ? "pos" : "neg"}`;
      icEl.textContent = `${icVal >= 0 ? "+" : ""}${icVal.toFixed(4)}`;
      if (icSub) icSub.textContent = `基于 ${reg.sample_count} 条样本 (${reg.batch_count_used} 批)`;
    } else {
      icEl.className = "us-idx-val";
      icEl.textContent = "--";
      if (icSub) icSub.textContent = "点击右上角回溯校准即可生成";
    }
  }

  setTxt("anaValR2", reg.ready ? `${(Number(reg.r_squared || 0) * 100).toFixed(2)}%` : "--");
  setTxt("anaSubR2", reg.target_label || "");
  setTxt("anaModelInsightText", `🗄️ ${reg.model_insight || ""}`);
  if (st.duckdb_sample_sql) {
    setTxt("anaDuckdbSqlBox", `SQL直查示例 (DuckDB): ${st.duckdb_sample_sql}`);
  }
  if (reg.target_label) {
    setTxt("anaRegTargetSub", `因变量 y：${reg.target_label} | 自变量 X：五维标准化因子得分 (Z-Score) | 样本数 N = ${reg.sample_count || 0}`);
  }

  // Factor Regression Table
  const facBody = document.getElementById("anaFactorTableBody");
  if (facBody) {
    const facs = Array.isArray(reg.factors) ? reg.factors : [];
    facBody.innerHTML = facs.length
      ? facs
          .map((f) => {
            const pIc = Number(f.pearson_ic || 0);
            const rIc = Number(f.rank_ic || 0);
            const beta = Number(f.ols_beta_std || 0);
            const tStat = Number(f.t_stat || 0);
            return `
            <tr>
              <td style="font-weight:700;color:#f8fafc">${f.factor_name}</td>
              <td><span class="${pIc >= 0 ? "pos" : "neg"}">${pIc >= 0 ? "+" : ""}${pIc.toFixed(4)}</span></td>
              <td><span class="${rIc >= 0 ? "pos" : "neg"}" style="font-size:0.95rem">${rIc >= 0 ? "+" : ""}${rIc.toFixed(4)}</span></td>
              <td style="font-family:var(--mono)">${Number(f.ic_ir || 0) >= 0 ? "+" : ""}${Number(f.ic_ir || 0).toFixed(2)}</td>
              <td><span class="${beta >= 0 ? "pos" : "neg"}">${beta >= 0 ? "+" : ""}${beta.toFixed(4)}</span></td>
              <td style="font-family:var(--mono);color:${Math.abs(tStat) >= 1.96 ? "#fbbf24" : "#cbd5e1"}">${tStat >= 0 ? "+" : ""}${tStat.toFixed(2)}</td>
              <td style="font-family:var(--mono)">${Number(f.baseline_weight_pct || 0).toFixed(1)}%</td>
              <td style="font-family:var(--mono);font-weight:700;color:var(--cyan)">${Number(f.suggested_weight_pct || 0).toFixed(1)}%</td>
              <td style="font-size:0.8rem">${f.verdict}</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:20px">暂无足够跨日后验收益样本，可点击右上角【🔄 回溯PIT样本 & 对齐后验收益】立即完成校准。</td></tr>`;
  }

  // Tier Monotonicity Table
  const tierBody = document.getElementById("anaTierTableBody");
  if (tierBody) {
    const tiers = Array.isArray(summary.tier_scorecard) ? summary.tier_scorecard : [];
    tierBody.innerHTML = tiers.length
      ? tiers
          .map((t) => {
            const wr = t.directional_win_rate_pct;
            const wrHtml = wr !== null && wr !== undefined
              ? `<span class="${Number(wr) >= 50 ? "pos" : "neg"}">${Number(wr).toFixed(1)}%</span>`
              : `<span style="color:var(--text-muted)">--</span>`;
            const fillHtml = t.buy_fill_rate_5d_pct !== null && t.buy_fill_rate_5d_pct !== undefined
              ? `<span style="font-family:var(--mono);color:#f8fafc">${Number(t.buy_fill_rate_5d_pct).toFixed(1)}%</span>`
              : `<span style="color:var(--text-muted)">--</span>`;
            const hitHtml = t.target_hit_rate_5d_pct !== null && t.target_hit_rate_5d_pct !== undefined
              ? `<span style="color:#fbbf24;font-family:var(--mono)">止盈 ${Number(t.target_hit_rate_5d_pct).toFixed(1)}%</span> / <span class="price-stop">止损 ${Number(t.stop_hit_rate_5d_pct || 0).toFixed(1)}%</span>`
              : `<span style="color:var(--text-muted)">待对齐</span>`;
            return `
            <tr>
              <td>${getActionBadge(t.tier, t.tier_label)}</td>
              <td style="font-family:var(--mono)"><strong>${t.count}</strong> 条 <span class="sub-Zone">已核验 ${t.evaluated_count} 条</span></td>
              <td style="font-family:var(--mono);font-weight:700;color:var(--cyan)">${Number(t.avg_score).toFixed(1)}</td>
              <td>${wrHtml}</td>
              <td>${fmtSignedPct(t.avg_ret_1d_pct)}</td>
              <td>${fmtSignedPct(t.avg_ret_3d_pct)}</td>
              <td>${fmtSignedPct(t.avg_ret_5d_pct)}</td>
              <td>${fillHtml}</td>
              <td>${hitHtml}</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:18px">正在统计持久化快照数据...</td></tr>`;
  }

  // Intraday Drift Box
  const driftBox = document.getElementById("anaDriftBox");
  const driftBody = document.getElementById("anaDriftTableBody");
  const drifts = Array.isArray(summary.intraday_drifts) ? summary.intraday_drifts : [];
  if (driftBox && driftBody) {
    if (drifts.length) {
      driftBox.style.display = "block";
      driftBody.innerHTML = drifts
        .slice(0, 8)
        .map((d) => {
          const sd = Number(d.score_delta || 0);
          return `
          <tr>
            <td class="stock-cell">
              <div class="stock-title">
                <span class="stock-name">${d.name}</span>
                <span class="stock-code">${d.symbol}</span>
              </div>
            </td>
            <td style="font-family:var(--mono)">${d.first_ts} → ${d.last_ts}</td>
            <td>${getActionBadge(d.tier_first, d.tier_first)} → ${getActionBadge(d.tier_last, d.tier_last)}</td>
            <td><span class="${sd >= 0 ? "pos" : "neg"}">${d.score_first} → ${d.score_last} (${sd >= 0 ? "+" : ""}${sd.toFixed(2)})</span></td>
            <td>${fmtSignedPct(d.price_delta_pct)}</td>
          </tr>`;
        })
        .join("");
    } else {
      driftBox.style.display = "none";
    }
  }

  if (currentActiveView === "analytics") {
    drawFactorIcChart(reg);
    drawTierRetChart(summary.tier_scorecard);
  }
}

function renderAnalyticsDecisionRows(rows) {
  const tbody = document.getElementById("anaDecisionsTableBody");
  if (!tbody) return;
  if (!Array.isArray(rows) || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:22px">当前筛选条件下暂无持久化决策记录。</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const dec = r.asset_type === "ETF" && r.market === "A_SHARE" ? 3 : 2;
      const ccyPrefix = r.currency === "USD" ? "$" : "";
      const ccySuffix = r.currency === "USD" ? "" : ` ${r.currency}`;
      const mfeMae =
        r.fwd_mfe_5d_pct !== null && r.fwd_mfe_5d_pct !== undefined
          ? `<span class="sub-Zone">MFE +${Number(r.fwd_mfe_5d_pct).toFixed(1)}% / MAE ${Number(r.fwd_mae_5d_pct || 0).toFixed(1)}%</span>`
          : "";
      const hitTags = [];
      if (r.hit_ideal_buy_5d === true) hitTags.push(`<span class="tag buy">买点成交</span>`);
      if (r.hit_target_5d === true) hitTags.push(`<span class="tag warn">🎯 触达止盈</span>`);
      if (r.hit_stop_5d === true) hitTags.push(`<span class="tag sell">🟢 触及止损</span>`);
      const hitStr = hitTags.length ? hitTags.join(" ") : `<span style="color:var(--text-muted);font-size:0.76rem">持仓观察中</span>`;

      return `
      <tr>
        <td>
          <span style="font-family:var(--mono);font-size:0.8rem;color:#e2e8f0">${r.snapshot_ts}</span>
          <div style="margin-top:3px">${formatTriggerSourceBadge(r.trigger_source)}</div>
        </td>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${r.name}</span>
            <span class="stock-code ${r.market_scope === "US" ? "us-stock-code" : ""}">${r.symbol}</span>
          </div>
          <span class="sub-Zone">${r.market} · ${r.sector}</span>
        </td>
        <td>${getActionBadge(r.tier, r.tier_cn)}</td>
        <td>
          <span style="font-family:var(--mono);font-weight:700">${ccyPrefix}${formatRecPrice(r.current_price, dec)}${ccySuffix}</span>
          <span class="price-buy" style="display:block;font-size:0.78rem">买价 ${ccyPrefix}${formatRecPrice(r.ideal_buy_price, dec)}</span>
        </td>
        <td>
          <span class="price-sell">🎯 ${ccyPrefix}${formatRecPrice(r.sell_target_price, dec)}</span>
          <span class="price-stop" style="display:block">🟢 ${ccyPrefix}${formatRecPrice(r.stop_loss_price, dec)}</span>
        </td>
        <td>
          <span style="font-family:var(--mono);font-weight:700;color:var(--cyan)">总分 ${Number(r.composite_score).toFixed(1)}</span>
          <span class="sub-Zone">技${r.factor_tech_score} / 资${r.factor_flow_score} / 超${r.factor_cross_or_alpha_score} / 催${r.factor_catalyst_score} / 赛${r.factor_sector_score}</span>
        </td>
        <td>${fmtSignedPct(r.fwd_ret_1d_pct)}</td>
        <td>
          ${fmtSignedPct(r.fwd_ret_5d_pct)}
          ${mfeMae}
        </td>
        <td>${hitStr}</td>
      </tr>`;
    })
    .join("");
}

async function syncAnalyticsWithBackend(options = {}) {
  const { scope, includeReplay, tier, symbol } = getAnalyticsFilterParams();
  try {
    const qSum = new URLSearchParams({
      scope,
      include_replay: includeReplay ? "true" : "false"
    });
    const resSum = await fetch(`/api/analytics/summary?${qSum.toString()}`, { cache: "no-store" });
    if (!resSum.ok) return;
    let summary = await resSum.json();

    if (
      options.autoBackfillIfEmpty &&
      !hasAutoSeededAnalytics &&
      includeReplay &&
      (!summary.regression || !summary.regression.ready)
    ) {
      hasAutoSeededAnalytics = true;
      const bfRes = await fetch(`/api/analytics/backfill?days=8&scope=${encodeURIComponent(scope)}`, {
        method: "POST"
      });
      if (bfRes.ok) {
        const bfJson = await bfRes.json();
        if (bfJson.summary) summary = bfJson.summary;
      }
    }

    renderAnalyticsSummary(summary);

    const qRows = new URLSearchParams({
      scope,
      tier,
      include_replay: includeReplay ? "true" : "false",
      limit: "100"
    });
    if (symbol) qRows.set("symbol", symbol);
    const resRows = await fetch(`/api/analytics/decisions?${qRows.toString()}`, { cache: "no-store" });
    if (resRows.ok) {
      const rows = await resRows.json();
      renderAnalyticsDecisionRows(rows);
    }
  } catch (_) {
    drawFactorIcChart(null);
    drawTierRetChart(null);
  }
}

["anaScopeSelect", "anaReplayModeSelect", "anaTierFilter"].forEach((id) => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("change", () => syncAnalyticsWithBackend());
  }
});

const btnRefreshAnalyticsRows = document.getElementById("btnRefreshAnalyticsRows");
if (btnRefreshAnalyticsRows) {
  btnRefreshAnalyticsRows.addEventListener("click", () => syncAnalyticsWithBackend());
}
const anaSymSearch = document.getElementById("anaSymbolSearch");
if (anaSymSearch) {
  anaSymSearch.addEventListener("keydown", (e) => {
    if (e.key === "Enter") syncAnalyticsWithBackend();
  });
}

const btnBackfillAnalytics = document.getElementById("btnBackfillAnalytics");
if (btnBackfillAnalytics) {
  btnBackfillAnalytics.addEventListener("click", async () => {
    const { scope } = getAnalyticsFilterParams();
    btnBackfillAnalytics.textContent = "⏳ 正在回溯PIT决策样本并对齐后验收益...";
    try {
      const res = await fetch(`/api/analytics/backfill?days=10&scope=${encodeURIComponent(scope)}`, {
        method: "POST"
      });
      if (res.ok) {
        await syncAnalyticsWithBackend();
        btnBackfillAnalytics.textContent = "✅ 历史样本与后验收益已回填";
        setTimeout(() => (btnBackfillAnalytics.textContent = "🔄 回溯PIT样本 & 对齐后验收益"), 2600);
        return;
      }
    } catch (_) {}
    btnBackfillAnalytics.textContent = "💡 请连接实时后端后重试";
    setTimeout(() => (btnBackfillAnalytics.textContent = "🔄 回溯PIT样本 & 对齐后验收益"), 2800);
  });
}

const btnExportAnalyticsCsv = document.getElementById("btnExportAnalyticsCsv");
if (btnExportAnalyticsCsv) {
  btnExportAnalyticsCsv.addEventListener("click", () => {
    const { scope, includeReplay } = getAnalyticsFilterParams();
    const url = `/api/analytics/export.csv?dataset=decisions&scope=${encodeURIComponent(scope)}&include_replay=${includeReplay ? "true" : "false"}`;
    window.open(url, "_blank");
  });
}

// ==================== VIEW 5: A-SHARE SEALED LIMIT-UP & NEXT-DAY CONTINUATION ENGINE ====================
const DEFAULT_STRATEGY_PILLARS = [
  {
    key: "seal_hardness",
    title: "① 封单硬度与主力锁仓比",
    weight_pct: 25,
    core_metric: "封流比 (买一封单额/流通市值) ≥ 2.5% & 封成比 (封单额/成交额) ≥ 25%",
    bullish_standard: "买一真金白银排队锁筹，封流比超 3%、封成比超 35% 代表盘口抛压枯竭、大资金抢筹未果，次日集合竞价极易惯性高开。",
    trap_warning: "封流比 < 0.35% 且封成比 < 6% 属「虚封纸糊板」，主力随时撤单，次日平/低开概率大。"
  },
  {
    key: "seal_timing",
    title: "② 首封时点与零炸板定力",
    weight_pct: 20,
    core_metric: "首封时间 ≤ 10:00 + 盘中炸板次数 = 0",
    bullish_standard: "09:25~10:00 早盘快速封死且全天纹丝不动，代表场内资金高度共识，抢得板块先手溢价。",
    trap_warning: "14:20 后尾盘偷拉封板（避开日内抛压偷鸡）或盘中反复开板 ≥ 3 次烂板，次日极易遭遇获利盘核按钮。"
  },
  {
    key: "turnover_structure",
    title: "③ 筹码换手健康度（倒U型黄金曲线）",
    weight_pct: 20,
    core_metric: "首板/2板理想换手率 6% ~ 16.5%（T字放量回封佳）",
    bullish_standard: "充分清洗前高套牢盘与短线浮筹，新进主力持仓成本垫高至涨停价附近，次日拉升抛压最轻。",
    trap_warning: "换手率 > 28%~30% 属「死亡天量对倒派发」；而 ≥3 板后连续 <1.5% 极度缩量一字板一旦松动易出现筹码断层。"
  },
  {
    key: "sector_synergy",
    title: "④ 板块集群梯队与龙头身位溢价",
    weight_pct: 15,
    core_metric: "同板块封板 ≥ 3 家 + 板块封板率 ≥ 70% + 身位龙/先锋龙",
    bullish_standard: "A股短线遵循「资金聚焦主线、龙头多一条命」：板块涨停成群且个股为最高连板空间龙、最早封板先锋或百亿容量中军时，次日溢价显著放大。",
    trap_warning: "孤立冷门板块独苗涨停（板块仅1只涨停且伴随多只炸板），缺乏板块梯队掩护，极易一日游。"
  },
  {
    key: "streak_momentum",
    title: "⑤ 连板晋级梯队与 20cm 制度弹性",
    weight_pct: 10,
    core_metric: "2进3 / 3进4 换手龙、N天M板强股基因、创业板/科创板 20cm 首二板",
    bullish_standard: "2连板及以上确立辨识度；历史具备「5天4板/4天3板」妖股记忆的反包板，以及 20cm 主线首板弹性最强。",
    trap_warning: "无题材支撑的僵尸股偶发脉冲首板，或 ≥6 板极高位纯情绪博弈板需严格控制仓位。"
  },
  {
    key: "cap_liquidity",
    title: "⑥ 流通市值与游资/机构容量适配",
    weight_pct: 10,
    core_metric: "黄金弹性盘 25亿 ~ 180亿 RMB（或成交 > 15亿的百亿容量中军）",
    bullish_standard: "流通盘适中既不会因盘子过大拉不动，又能容纳一线游资与量化席位数千万级资金合力封板与次日接力。",
    trap_warning: "ST/退市风险股一票降级；市值过小且成交低迷的庄股流动性折价大。"
  }
];

let activeZtGroupMode = "industry"; // "industry" | "macro"
let activeZtFilter = "ALL";         // "ALL" | "HIGH_PROB" | "GOOD_PLUS" | "STREAK" | "20CM"
let activeZtSelectedSector = "ALL"; // "ALL" or specific sector name
let activeZtSearchQuery = "";
let activeZtPicksTier = "HIGH_ONLY";
let ztAutoRefreshSeconds = 1800;    // Default 30 minutes (1800s)
let ztRemainingSeconds = 1800;
let ztCountdownTimerId = null;
let isSyncingLimitUp = false;
let latestZtReviewReport = null;
let latestAdaptiveStrategyState = null;

const DEFAULT_ADAPTIVE_STRATEGY_STATE = {
  version: "v1.0",
  auto_update_enabled: true,
  updated_at: "基准先验运行",
  last_trigger: "baseline_init",
  verified_sample_count: 0,
  verified_snapshot_count: 0,
  active_regime_mode: "均衡标准模式",
  high_prob_threshold: 77.0,
  good_premium_threshold: 66.0,
  neutral_watch_threshold: 53.0,
  optimal_turnover_low_pct: 6.0,
  optimal_turnover_high_pct: 16.5,
  broken_board_penalty_pts: 13.0,
  cm20_bonus_pts: 10.0,
  late_sneak_cap_score: 52.0,
  rotten_board_cap_score: 48.0,
  update_summary: "先验基准参数运行中；完成次日 T+1 快照验证或点击「复盘分析 / 策略自校准」后自动进化权重与阈值。",
  strategies: [
    {
      code: "S_SEAL",
      name: "① 盘口封单硬度策略",
      category: "因子权重自学习",
      base_weight_pct: 25.0,
      current_weight_pct: 25.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前生效权重 25.0%（基准 25.0%）",
      scoring_logic: "综合买一封单金额、封流比与封成比评估锁筹强度，高封流比与高封成比获满分。",
      auto_update_logic: "依据历史 T+1 截面 RankIC 贝叶斯收缩调权，并在冰点/退潮期自动上调封单安全垫权重。",
      last_update_note: "先验基准权重生效中，累计足够 T+1 样本后自动校准。"
    },
    {
      code: "S_TIMING",
      name: "② 首封时机与抗分歧定力策略",
      category: "因子权重+惩罚自校准",
      base_weight_pct: 20.0,
      current_weight_pct: 20.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前权重 20.0% · 单次炸板扣分 -13.0pts",
      scoring_logic: "09:25~10:00 早盘快速封板且零炸板得高分，午后尾盘偷拉与反复开板扣分。",
      auto_update_logic: "对比零炸板与曾开板股次日真实收盘差，动态校准炸板惩罚系数与因子权重。",
      last_update_note: "先验基准运行中，炸板惩罚随烂板亏钱效应自动调整。"
    },
    {
      code: "S_TURNOVER",
      name: "③ 倒U型良性换手甜点带自适应策略",
      category: "权重+甜点区间自校准",
      base_weight_pct: 20.0,
      current_weight_pct: 20.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前权重 20.0% · 黄金换手甜点带 6.0% ~ 16.5%",
      scoring_logic: "首二板处于黄金换手甜点区得最高分，死亡天量派发与高位缩量断层双向折价。",
      auto_update_logic: "提取 T+1 正收益晋级样本的分位数（P25~P75），自动漂移最优换手上下界。",
      last_update_note: "黄金换手区间随近期盈利连板股真实换手分布自动漂移。"
    },
    {
      code: "S_SECTOR",
      name: "④ 主线板块集群共振与龙头身位策略",
      category: "权重+龙头溢价自适应",
      base_weight_pct: 15.0,
      current_weight_pct: 15.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前权重 15.0% · 龙头身位加成 1.00x",
      scoring_logic: "同板块涨停家数越多、板块封板率越高且个股具备空间龙/先锋龙/中军身位时显著加分。",
      auto_update_logic: "主升共振期自动放大主线龙头溢价乘数；电风扇轮动期自动收缩题材追高权重。",
      last_update_note: "随市场主线集中度与板块效应持续性自动调节。"
    },
    {
      code: "S_MOMENTUM",
      name: "⑤ 连板晋级基因与空间高度策略",
      category: "因子权重+情绪斜率自适应",
      base_weight_pct: 10.0,
      current_weight_pct: 10.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前权重 10.0%（2~4连板及N天M板妖股记忆加分）",
      scoring_logic: "2进3/3进4换手晋级龙及近期具备多次涨停基因的活跃标的获动量溢价。",
      auto_update_logic: "跟踪高标股次日接力溢价率：连板赚钱效应强时提权，高标核按钮期自动降权防守。",
      last_update_note: "根据连板股次日晋级率与情绪温度动态伸缩。"
    },
    {
      code: "S_CAP",
      name: "⑥ 流通盘容量适配与 20cm/30cm 弹性策略",
      category: "权重+双创制度弹性自校准",
      base_weight_pct: 10.0,
      current_weight_pct: 10.0,
      weight_delta_pct: 0.0,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "⚖️ 先验基准运行",
      active_params_text: "当前权重 10.0% · 20cm/30cm 弹性加分 +10.0pts",
      scoring_logic: "25~180亿游资黄金弹性盘与百亿成交容量中军高分，叠加创业板/科创板弹性溢价。",
      auto_update_logic: "统计近期 20cm 涨停股对比 10cm 主板涨停股的次日超额溢价，自动升降双创弹性加分。",
      last_update_note: "实时追踪双创 20cm 赚钱效应强弱动态调整加分。"
    },
    {
      code: "S_REGIME_VETO",
      name: "⑦ 情绪周期动态分层阈值与一票降级排雷策略",
      category: "情绪门控+风控封顶自适应",
      base_weight_pct: null,
      current_weight_pct: null,
      weight_delta_pct: null,
      empirical_ic: null,
      empirical_spread_pct: null,
      effectiveness_label: "🛡️ 实时门控生效",
      active_params_text: "极高概率≥77.0 | 看好≥66.0 | 尾盘偷袭封顶≤52.0 | 烂板封顶≤48.0",
      scoring_logic: "对尾盘偷袭、天量烂板、高位一字断层、ST风险股执行一票封顶降级，并按动态门槛划分四档。",
      auto_update_logic: "冰点退潮期自动提高精选入选门槛并压低陷阱板封顶分；主升期适度拓宽精选捕获率。",
      last_update_note: "随实时情绪温度与高分组实测胜率自动收放准入门槛。"
    }
  ],
  evolution_history: []
};

function escapeZtHtml(str) {
  return String(str === null || str === undefined ? "" : str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatZtMoneyCnyMn(mnVal) {
  const mn = Number(mnVal || 0);
  if (mn >= 100) {
    return `${(mn / 100).toFixed(2)}亿`;
  }
  return `${mn.toFixed(1)}百万`;
}

function switchZtSubtab(subtabName) {
  const valid = new Set(["sectors", "picks", "review", "archive", "strategy"]);
  const target = valid.has(subtabName) ? subtabName : "sectors";
  currentZtSubtab = target;

  document.querySelectorAll(".zt-subpanel").forEach((panel) => {
    panel.classList.toggle("active-subpanel", panel.id === `zt-subpanel-${target}`);
  });
  document.querySelectorAll(".zt-subtab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-zt-subtab") === target);
  });
  if (target === "archive") {
    loadLimitUpSnapshotsOverview();
  } else if (target === "review" && !latestZtReviewReport) {
    loadLatestLimitUpReview({ silent: true });
  } else if (target === "strategy") {
    renderZtAdaptiveStrategyCenter(latestAdaptiveStrategyState || DEFAULT_ADAPTIVE_STRATEGY_STATE);
  }
}

document.querySelectorAll(".zt-subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchZtSubtab(btn.getAttribute("data-zt-subtab"));
  });
});

function formatZtCountdown(sec) {
  if (ztAutoRefreshSeconds <= 0) return "已暂停 (仅手动)";
  const s = Math.max(0, Math.floor(sec));
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `${mm}:${ss} 后刷新`;
}

function resetZtCountdownTimer() {
  if (ztAutoRefreshSeconds > 0) {
    ztRemainingSeconds = ztAutoRefreshSeconds;
  }
  const el = document.getElementById("ztCountdownText");
  if (el) el.textContent = formatZtCountdown(ztRemainingSeconds);
}

function startZtAutoRefreshLoop() {
  if (ztCountdownTimerId) clearInterval(ztCountdownTimerId);
  ztCountdownTimerId = setInterval(() => {
    const el = document.getElementById("ztCountdownText");
    if (ztAutoRefreshSeconds <= 0) {
      if (el) el.textContent = "已暂停 (仅手动)";
      return;
    }
    ztRemainingSeconds -= 1;
    if (ztRemainingSeconds <= 0) {
      ztRemainingSeconds = ztAutoRefreshSeconds;
      syncLimitUpWithBackend({ force: true, reason: "auto_timer" });
    }
    if (el) el.textContent = formatZtCountdown(ztRemainingSeconds);
  }, 1000);
}

function scoreColorClass(tier) {
  if (tier === "HIGH_PROB_SURGE") return "surge";
  if (tier === "GOOD_PREMIUM") return "good";
  if (tier === "TRAP_CAUTION") return "trap";
  return "neutral";
}

function matchesZtStockFilters(stock) {
  const tierVal = stock.tier || stock.continuation_tier;
  if (activeZtFilter === "HIGH_PROB" && tierVal !== "HIGH_PROB_SURGE") return false;
  if (
    activeZtFilter === "GOOD_PLUS" &&
    tierVal !== "HIGH_PROB_SURGE" &&
    tierVal !== "GOOD_PREMIUM"
  ) {
    return false;
  }
  if (activeZtFilter === "STREAK" && Number(stock.streak_count || stock.board_count || 1) < 2) return false;
  if (activeZtFilter === "20CM" && Number(stock.limit_pct_rule || stock.limit_pct_type || 10) < 20) return false;

  if (activeZtSearchQuery) {
    const q = activeZtSearchQuery.toLowerCase();
    const hay = `${stock.symbol} ${stock.name} ${stock.sector} ${stock.macro_theme || ""} ${stock.zt_stats_label || ""} ${stock.sector_role || ""}`.toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

function buildEffectiveSectorGroups(payload) {
  const rawGroups = Array.isArray(payload?.sectors)
    ? payload.sectors
    : Array.isArray(payload?.sector_groups)
      ? payload.sector_groups
      : [];
  if (activeZtGroupMode !== "macro") {
    return rawGroups.map((g) => ({
      key: g.sector,
      title: g.sector,
      subBadge: g.macro_theme || "",
      sealed_count: g.sealed_count,
      broken_count: g.broken_count,
      sector_seal_rate_pct: g.sector_seal_rate_pct,
      total_seal_funds_cny_mn: g.total_seal_funds_mn ?? g.total_seal_funds_cny_mn ?? 0,
      avg_continuation_score: g.avg_continuation_score,
      max_board_count: g.max_streak ?? g.max_board_count ?? 1,
      stocks: Array.isArray(g.stocks) ? g.stocks : []
    }));
  }

  // Aggregate by 10 macro themes
  const map = new Map();
  rawGroups.forEach((g) => {
    const theme = g.macro_theme || "综合多元题材";
    if (!map.has(theme)) {
      map.set(theme, {
        key: theme,
        title: theme,
        subIndustries: new Set(),
        sealed_count: 0,
        broken_count: 0,
        total_seal_funds_cny_mn: 0,
        scoreSum: 0,
        max_board_count: 1,
        stocks: []
      });
    }
    const bucket = map.get(theme);
    bucket.subIndustries.add(g.sector);
    bucket.sealed_count += Number(g.sealed_count || 0);
    bucket.broken_count += Number(g.broken_count || 0);
    bucket.total_seal_funds_cny_mn += Number(g.total_seal_funds_mn ?? g.total_seal_funds_cny_mn ?? 0);
    bucket.max_board_count = Math.max(bucket.max_board_count, Number(g.max_streak ?? g.max_board_count ?? 1));
    (g.stocks || []).forEach((s) => {
      bucket.stocks.push(s);
      bucket.scoreSum += Number(s.continuation_score || 0);
    });
  });

  const out = Array.from(map.values()).map((b) => {
    b.stocks.sort((a, c) => Number(c.continuation_score || 0) - Number(a.continuation_score || 0));
    const totTouch = b.sealed_count + b.broken_count;
    return {
      key: b.key,
      title: b.title,
      subBadge: `含 ${Array.from(b.subIndustries).slice(0, 4).join(" / ")}${b.subIndustries.size > 4 ? ` 等${b.subIndustries.size}个细分板块` : ""}`,
      sealed_count: b.sealed_count,
      broken_count: b.broken_count,
      sector_seal_rate_pct: totTouch > 0 ? (b.sealed_count / totTouch) * 100 : 100,
      total_seal_funds_cny_mn: b.total_seal_funds_cny_mn,
      avg_continuation_score: b.stocks.length ? b.scoreSum / b.stocks.length : 0,
      max_board_count: b.max_board_count,
      stocks: b.stocks
    };
  });

  out.sort(
    (a, b) =>
      b.sealed_count - a.sealed_count ||
      b.avg_continuation_score - a.avg_continuation_score ||
      b.total_seal_funds_cny_mn - a.total_seal_funds_cny_mn
  );
  return out;
}

function renderFactorBarsHtml(bd) {
  const f = bd || {};
  const items = [
    ["封单硬度(25%)", f.seal_strength ?? f.seal_hardness_score],
    ["首封稳定(20%)", f.seal_timing ?? f.seal_timing_score],
    ["良性换手(20%)", f.chip_turnover ?? f.turnover_structure_score],
    ["板块共振(15%)", f.sector_synergy ?? f.sector_synergy_score],
    ["连板弹性(10%)", f.streak_momentum ?? f.streak_momentum_score],
    ["市值容量(10%)", f.cap_elasticity ?? f.cap_liquidity_score]
  ];
  return `
    <div class="zt-factor-mini-grid">
      ${items
        .map(([lbl, val]) => {
          const v = Math.max(0, Math.min(100, Number(val || 0)));
          return `
            <div class="zt-fbar-item">
              <div style="display:flex;justify-content:space-between">
                <span>${lbl}</span>
                <strong style="font-family:var(--mono)">${v.toFixed(0)}</strong>
              </div>
              <div class="zt-fbar-track"><div class="zt-fbar-fill" style="width:${Math.max(6, v)}%"></div></div>
            </div>`;
        })
        .join("")}
    </div>`;
}

function renderZtSectorGroups() {
  const container = document.getElementById("ztSectorGroupsContainer");
  const pillsWrap = document.getElementById("ztSectorQuickPills");
  if (!container) return;

  if (!latestLimitUpPayload) {
    container.innerHTML = `<div style="text-align:center;color:var(--text-muted);padding:28px">正在同步全市场封板涨停股及板块归属...</div>`;
    return;
  }

  const allGroups = buildEffectiveSectorGroups(latestLimitUpPayload);
  if (!allGroups.some((g) => g.key === activeZtSelectedSector)) {
    activeZtSelectedSector = "ALL";
  }

  // Render quick sector jump/filter pills
  if (pillsWrap) {
    const totalStocks = allGroups.reduce((acc, g) => acc + g.stocks.length, 0);
    const pillsHtml = [
      `<button type="button" class="zt-sector-pill ${activeZtSelectedSector === "ALL" ? "active" : ""}" data-zt-sec-pill="ALL">
         🌐 全部涨停板块 <span class="pill-cnt">${allGroups.length}板块 / ${totalStocks}只</span>
       </button>`
    ];
    allGroups.forEach((g) => {
      const highCnt = g.stocks.filter((s) => (s.tier || s.continuation_tier) === "HIGH_PROB_SURGE").length;
      const fireMark = highCnt > 0 ? `🔥` : "";
      pillsHtml.push(
        `<button type="button" class="zt-sector-pill ${activeZtSelectedSector === g.key ? "active" : ""}" data-zt-sec-pill="${escapeZtHtml(g.key)}">
           ${fireMark}${escapeZtHtml(g.title)} <span class="pill-cnt">${g.sealed_count}</span>
         </button>`
      );
    });
    pillsWrap.innerHTML = pillsHtml.join("");
    pillsWrap.querySelectorAll("[data-zt-sec-pill]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const picked = btn.getAttribute("data-zt-sec-pill") || "ALL";
        activeZtSelectedSector = activeZtSelectedSector === picked && picked !== "ALL" ? "ALL" : picked;
        renderZtSectorGroups();
      });
    });
  }

  const visibleGroups = allGroups
    .filter((g) => activeZtSelectedSector === "ALL" || g.key === activeZtSelectedSector)
    .map((g) => ({
      ...g,
      filteredStocks: g.stocks.filter(matchesZtStockFilters)
    }))
    .filter((g) => g.filteredStocks.length > 0);

  if (!visibleGroups.length) {
    container.innerHTML = `
      <div style="text-align:center;color:var(--text-muted);padding:32px;background:rgba(15,23,42,0.6);border-radius:12px;border:1px dashed rgba(148,163,184,0.25)">
        当前筛选条件下暂无匹配的封板涨停股，可点击上方【全部封板股】或【🌐 全部涨停板块】恢复完整列表。
      </div>`;
    return;
  }

  container.innerHTML = visibleGroups
    .map((g) => {
      const isHot = g.sealed_count >= 2 || g.avg_continuation_score >= 76;
      const cardsHtml = g.filteredStocks
        .map((s) => {
          const tierVal = s.tier || s.continuation_tier || "NEUTRAL_WATCH";
          const tierCn = s.tier_cn || s.continuation_tier_cn || tierVal;
          const limitRule = Number(s.limit_pct_rule || s.limit_pct_type || 10);
          const streakCnt = Number(s.streak_count || s.board_count || 1);
          const streakLabel = s.zt_stats_label || s.streak_desc || `${streakCnt}板`;
          const is20cm = limitRule >= 20;
          const isMulti = streakCnt >= 2;
          const scCls = scoreColorClass(tierVal);
          const roleHtml = s.sector_role
            ? `<span class="zt-role-badge">${escapeZtHtml(s.sector_role)}</span>`
            : "";
          const cmHtml = is20cm
            ? `<span class="zt-20cm-badge">${limitRule}cm弹性</span>`
            : "";
          const subSectorTag =
            activeZtGroupMode === "macro"
              ? `<span class="zt-macro-badge">${escapeZtHtml(s.sector)}</span>`
              : "";
          const ratArr = s.rationale || s.bull_rationale || [];
          const ratHtml = ratArr
            .slice(0, 3)
            .map((r) => `• ${escapeZtHtml(r)}`)
            .join("<br/>");
          const riskHtml =
            Array.isArray(s.risk_flags) && s.risk_flags.length
              ? `<div class="zt-risk-line">⚠️ ${escapeZtHtml(s.risk_flags[0])}</div>`
              : "";
          const uid = `zt-exp-${s.symbol.replace(/[^a-zA-Z0-9]/g, "")}`;
          const floatCap = Number(s.float_mkt_cap_bn ?? s.float_cap_cny_bn ?? 0);
          const winProb = Number(s.next_day_up_prob_pct ?? s.next_day_win_prob_pct ?? 50);
          const expOpen = s.expected_next_open_range || s.expected_open_range || "";

          return `
          <div class="zt-stock-card tier-${tierVal}">
            <div class="zt-stock-top">
              <div>
                <div class="zt-stock-ident">
                  <span class="stock-name" style="font-size:0.98rem">${escapeZtHtml(s.name)}</span>
                  <span class="stock-code">${escapeZtHtml(s.symbol)}</span>
                  <span class="zt-streak-badge ${isMulti ? "multi" : ""}">${escapeZtHtml(streakLabel)}</span>
                  ${cmHtml}
                  ${roleHtml}
                  ${subSectorTag}
                </div>
                <div style="font-size:0.76rem;color:#94a3b8;margin-top:3px;font-family:var(--mono)">
                  涨停现价 <strong style="color:#ff6b7a">¥${Number(s.price).toFixed(2)} (+${Number(s.pct_chg).toFixed(2)}%)</strong>
                  · 流通市值 ${floatCap.toFixed(1)}亿 · ${escapeZtHtml(s.board_shape)}
                </div>
              </div>
              <div class="zt-score-box">
                <div class="zt-score-num ${scCls}">${Number(s.continuation_score).toFixed(1)}<span style="font-size:0.72rem;font-weight:600">分</span></div>
                <div style="font-size:0.7rem;color:#cbd5e1;font-family:var(--mono)">续涨胜率 ~${winProb.toFixed(0)}%</div>
              </div>
            </div>

            <div class="zt-metrics-strip">
              <div class="zt-m-item">
                <span>首封 / 末封</span>
                <strong>${escapeZtHtml(s.first_seal_time)}${s.last_seal_time && s.last_seal_time !== s.first_seal_time ? `/${escapeZtHtml(s.last_seal_time.slice(0, 5))}` : ""}</strong>
              </div>
              <div class="zt-m-item">
                <span>买一封单额</span>
                <strong style="color:#fda4af">${formatZtMoneyCnyMn(s.seal_funds_cny_mn)}</strong>
              </div>
              <div class="zt-m-item">
                <span>封成比 / 封流比</span>
                <strong>${Number(s.seal_to_turnover_pct).toFixed(1)}% / ${Number(s.seal_to_float_pct).toFixed(2)}%</strong>
              </div>
              <div class="zt-m-item">
                <span>换手率 / 炸板</span>
                <strong>${Number(s.turnover_rate_pct).toFixed(1)}% / ${s.broken_count}炸</strong>
              </div>
            </div>

            <div class="zt-verdict-bar">
              <span class="zt-tier-pill ${tierVal}">${escapeZtHtml(tierCn)}</span>
              <span style="font-family:var(--mono);font-size:0.76rem;color:#fde68a">📈 次日预期: ${escapeZtHtml(expOpen)}</span>
            </div>

            <div class="zt-rationale-list">${ratHtml}</div>
            ${riskHtml}

            <button type="button" class="zt-detail-toggle" data-zt-toggle="${uid}">
              📋 查看六维量化拆解 &amp; 次日集合竞价实操预案 ▾
            </button>
            <div class="zt-expand-box" id="${uid}">
              ${renderFactorBarsHtml(s.factor_scores || s.factor_breakdown)}
              <div style="color:#e2e8f0;line-height:1.5">
                <strong style="color:#38bdf8">🎯 次日竞价与盘中预案：</strong>${escapeZtHtml(s.next_day_plan)}
              </div>
            </div>
          </div>`;
        })
        .join("");

      return `
      <div class="zt-sector-group-card ${isHot ? "hot-cluster" : ""}">
        <div class="zt-sector-group-head">
          <div class="zt-sector-title-wrap">
            <span class="zt-sector-title">【${escapeZtHtml(g.title)}】</span>
            <span class="tag buy">封死涨停 ${g.sealed_count} 只</span>
            ${g.broken_count > 0 ? `<span class="tag sell">炸板 ${g.broken_count} 只</span>` : `<span class="tag info">0 炸板铁封</span>`}
            ${g.subBadge ? `<span class="zt-macro-badge">${escapeZtHtml(g.subBadge)}</span>` : ""}
          </div>
          <div class="zt-sector-stats">
            <span>板块封板率 <strong class="${g.sector_seal_rate_pct >= 65 ? "pos" : ""}">${Number(g.sector_seal_rate_pct).toFixed(0)}%</strong></span>
            <span>最高空间 <strong style="color:#fbbf24">${g.max_board_count}板</strong></span>
            <span>板块总封单 <strong style="color:#fda4af">${formatZtMoneyCnyMn(g.total_seal_funds_cny_mn)}</strong></span>
            <span>次日续涨均分 <strong style="color:#38bdf8">${Number(g.avg_continuation_score).toFixed(1)}</strong></span>
          </div>
        </div>
        <div class="zt-stocks-in-sector">
          ${cardsHtml}
        </div>
      </div>`;
    })
    .join("");

  container.querySelectorAll("[data-zt-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-zt-toggle");
      const box = id ? document.getElementById(id) : null;
      if (box) {
        const open = box.classList.toggle("open");
        btn.innerHTML = open
          ? "🔼 收起六维量化拆解 &amp; 次日预案"
          : "📋 查看六维量化拆解 &amp; 次日集合竞价实操预案 ▾";
      }
    });
  });
}

function renderZtPicksTable() {
  const tbody = document.getElementById("ztPicksTableBody");
  if (!tbody) return;
  if (!latestLimitUpPayload) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:24px">正在计算全市场涨停股次日续涨概率排名...</td></tr>`;
    return;
  }

  // Flatten all stocks from sectors and sort descending by continuation_score
  const allStocks = [];
  const secArr = latestLimitUpPayload.sectors || latestLimitUpPayload.sector_groups || [];
  secArr.forEach((g) => {
    (g.stocks || []).forEach((s) => allStocks.push(s));
  });
  allStocks.sort(
    (a, b) =>
      Number(b.continuation_score || 0) - Number(a.continuation_score || 0) ||
      Number(b.seal_to_float_pct || 0) - Number(a.seal_to_float_pct || 0)
  );

  const filtered = allStocks.filter((s) => {
    const tierVal = s.tier || s.continuation_tier;
    if (activeZtPicksTier === "HIGH_ONLY") return tierVal === "HIGH_PROB_SURGE";
    if (activeZtPicksTier === "GOOD_PLUS") {
      return tierVal === "HIGH_PROB_SURGE" || tierVal === "GOOD_PREMIUM";
    }
    if (activeZtPicksTier === "TRAP_ONLY") {
      return tierVal === "TRAP_CAUTION" || (Array.isArray(s.risk_flags) && s.risk_flags.length > 0);
    }
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" style="text-align:center;color:var(--text-muted);padding:24px">
          当前档位下暂无标的，可切换【🔥+🔴 极高概率 + 看好高开池】或【📊 全部封板股续涨评分总榜】查看。
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((s, idx) => {
      const tierVal = s.tier || s.continuation_tier || "NEUTRAL_WATCH";
      const tierCn = s.tier_cn || s.continuation_tier_cn || tierVal;
      const scCls = scoreColorClass(tierVal);
      const bd = s.factor_scores || s.factor_breakdown || {};
      const limitRule = Number(s.limit_pct_rule || s.limit_pct_type || 10);
      const streakCnt = Number(s.streak_count || s.board_count || 1);
      const streakLabel = s.zt_stats_label || s.streak_desc || `${streakCnt}板`;
      const floatCap = Number(s.float_mkt_cap_bn ?? s.float_cap_cny_bn ?? 0);
      const winProb = Number(s.next_day_up_prob_pct ?? s.next_day_win_prob_pct ?? 50);
      const expOpen = s.expected_next_open_range || s.expected_open_range || "";
      const ratText = (s.rationale || s.bull_rationale || []).map((x) => `• ${escapeZtHtml(x)}`).join("<br/>");
      const riskText =
        Array.isArray(s.risk_flags) && s.risk_flags.length
          ? `<div style="color:#fbbf24;margin-top:4px;font-size:0.74rem">⚠️ ${escapeZtHtml(s.risk_flags.join("；"))}</div>`
          : "";

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span style="font-family:var(--mono);font-weight:800;color:#fbbf24;margin-right:4px">#${idx + 1}</span>
            <span class="stock-name">${escapeZtHtml(s.name)}</span>
            <span class="stock-code">${escapeZtHtml(s.symbol)}</span>
          </div>
          <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:4px">
            ${s.sector_role ? `<span class="zt-role-badge">${escapeZtHtml(s.sector_role)}</span>` : ""}
            ${limitRule >= 20 ? `<span class="zt-20cm-badge">${limitRule}cm</span>` : ""}
            <span class="sub-Zone">现价 ¥${Number(s.price).toFixed(2)} (+${Number(s.pct_chg).toFixed(2)}%)</span>
          </div>
        </td>
        <td>
          <div style="font-weight:700;color:#f8fafc">${escapeZtHtml(s.sector)}</div>
          <span class="sub-Zone">${escapeZtHtml(s.macro_theme || "")}</span>
          <div style="margin-top:4px"><span class="zt-streak-badge ${streakCnt >= 2 ? "multi" : ""}">${escapeZtHtml(streakLabel)}</span></div>
        </td>
        <td style="font-family:var(--mono);font-size:0.78rem;line-height:1.5">
          <div>首封 <strong>${escapeZtHtml(s.first_seal_time)}</strong> · ${escapeZtHtml(s.board_shape)}</div>
          <div>封单 <strong style="color:#fda4af">${formatZtMoneyCnyMn(s.seal_funds_cny_mn)}</strong> (封成比 ${Number(s.seal_to_turnover_pct).toFixed(1)}%)</div>
          <div>换手 <strong>${Number(s.turnover_rate_pct).toFixed(1)}%</strong> · 炸板 ${s.broken_count} 次 · 流通 ${floatCap.toFixed(1)}亿</div>
        </td>
        <td>
          <div class="zt-score-num ${scCls}" style="font-size:1.18rem">${Number(s.continuation_score).toFixed(1)} 分</div>
          <div style="margin:4px 0"><span class="zt-tier-pill ${tierVal}">${escapeZtHtml(tierCn)}</span></div>
          <span class="sub-Zone">预估次日续涨胜率 <strong>~${winProb.toFixed(0)}%</strong></span>
        </td>
        <td style="font-family:var(--mono);font-size:0.75rem;color:#cbd5e1;line-height:1.55">
          <div>封单硬度: <strong>${Number(bd.seal_strength ?? bd.seal_hardness_score ?? 0).toFixed(0)}</strong> ｜ 首封定力: <strong>${Number(bd.seal_timing ?? bd.seal_timing_score ?? 0).toFixed(0)}</strong></div>
          <div>换手结构: <strong>${Number(bd.chip_turnover ?? bd.turnover_structure_score ?? 0).toFixed(0)}</strong> ｜ 板块共振: <strong>${Number(bd.sector_synergy ?? bd.sector_synergy_score ?? 0).toFixed(0)}</strong></div>
          <div>连板基因: <strong>${Number(bd.streak_momentum ?? bd.streak_momentum_score ?? 0).toFixed(0)}</strong> ｜ 容量适配: <strong>${Number(bd.cap_elasticity ?? bd.cap_liquidity_score ?? 0).toFixed(0)}</strong></div>
        </td>
        <td style="font-family:var(--mono);font-weight:700;color:#fde68a;font-size:0.82rem">
          ${escapeZtHtml(expOpen)}
        </td>
        <td style="font-size:0.78rem;color:#cbd5e1;max-width:290px;line-height:1.45">
          <div>${ratText}</div>
          ${riskText}
        </td>
        <td style="font-size:0.78rem;color:#e2e8f0;max-width:270px;line-height:1.48">
          ${escapeZtHtml(s.next_day_plan)}
        </td>
      </tr>`;
    })
    .join("");
}

function renderZtStrategyPillars(pillars) {
  const grid = document.getElementById("ztStrategyPillarsGrid");
  if (!grid) return;
  const list = Array.isArray(pillars) && pillars.length ? pillars : DEFAULT_STRATEGY_PILLARS;
  grid.innerHTML = list
    .map(
      (p) => {
        const wText = p.weight_label || (p.weight_pct ? `权重 ${p.weight_pct}%` : "核心因子");
        const metricText = p.core_metrics || p.core_metric || "";
        const bullText = p.bullish_logic || p.bullish_standard || "";
        return `
      <div class="zt-pillar-card">
        <div class="zt-pillar-head">
          <strong style="font-size:0.95rem;color:#f8fafc">${escapeZtHtml(p.title)}</strong>
          <span class="zt-pillar-weight">${escapeZtHtml(wText)}</span>
        </div>
        <div style="font-family:var(--mono);font-size:0.75rem;color:#38bdf8;background:rgba(56,189,248,0.1);padding:5px 8px;border-radius:6px">
          核心观测指标：${escapeZtHtml(metricText)}
        </div>
        <div style="font-size:0.8rem;color:#cbd5e1;line-height:1.48">
          <strong style="color:#fda4af">🔴 看涨高溢价特征：</strong>${escapeZtHtml(bullText)}
        </div>
        <div style="font-size:0.78rem;color:#94a3b8;line-height:1.45;margin-top:auto;padding-top:6px;border-top:1px dashed rgba(148,163,184,0.18)">
          <strong style="color:#34d399">⚠️ 风险折价信号：</strong>${escapeZtHtml(p.trap_warning)}
        </div>
      </div>`;
      }
    )
    .join("");
}

function applyLimitUpPayload(data) {
  if (!data) return;
  latestLimitUpPayload = data;
  const secArr = data.sectors || data.sector_groups || [];

  const setTxt = (id, v) => {
    const el = document.getElementById(id);
    if (el && v !== undefined && v !== null) el.textContent = String(v);
  };

  setTxt("ztSessionLabel", `${data.trade_date || "--"} · ${data.market_session_label || data.market_phase || ""}`);
  setTxt("ztSourceBadge", data.data_source || data.source || "东方财富涨停池 + 腾讯LV1五档");
  setTxt("ztLastUpdated", (data.generated_at || "").split(" ")[1] || data.generated_at || "--");

  setTxt("ztValSealedCount", `${data.total_sealed_count || 0} 只`);
  setTxt("ztSubSealedBreakup", `首板 ${data.first_board_count || 0} 只 · 连板 ${data.multi_board_count || 0} 只 · 20cm ${data.board_20cm_count ?? data.cm20_sealed_count ?? 0} 只`);

  const srEl = document.getElementById("ztValSealRate");
  if (srEl) {
    const sr = Number(data.market_seal_rate_pct ?? data.overall_seal_rate_pct ?? 0);
    srEl.className = `us-idx-val ${sr >= 60 ? "pos" : sr < 50 ? "neg" : ""}`;
    srEl.textContent = `${sr.toFixed(1)}%`;
  }
  setTxt("ztSubBrokenCount", `炸板未回封 ${data.total_broken_count || 0} 只`);

  setTxt("ztValMaxBoard", `${data.max_streak_count ?? data.max_board_height ?? 1} 连板`);
  const leadersRaw = data.max_streak_stocks || data.max_board_stocks || [];
  const leaders = Array.isArray(leadersRaw) && leadersRaw.length
    ? leadersRaw.join("、")
    : "首板博弈";
  setTxt("ztSubMaxBoardNames", `高度标杆: ${leaders}`);

  setTxt("ztValHighProbCount", `${data.high_prob_count || 0} 只`);
  setTxt("ztSubGoodPremCount", `🔴 另有看好高开溢价 ${data.good_premium_count || 0} 只`);

  const rawEmoLbl = String(data.market_emotion_label || data.market_regime_cn || "--");
  const emoScoreFixed = Number(data.market_emotion_score ?? data.sentiment_temperature ?? 50).toFixed(0);
  setTxt("ztValRegime", rawEmoLbl.includes("℃") ? rawEmoLbl : `${rawEmoLbl} (${emoScoreFixed}℃)`);
  setTxt("ztSubSectorCount", `分布于 ${secArr.length} 个细分股票板块`);

  setTxt("ztMarketSummaryText", `🔥 ${data.executive_summary || data.market_summary || ""}`);
  setTxt("cntZtSectors", `${secArr.length}个板块`);
  setTxt("cntZtHighProb", `${data.high_prob_count || 0}只极高胜率`);

  if (data.persistence_status) {
    const ps = data.persistence_status;
    const snapTotal = Number(ps.total_snapshots || 0);
    setTxt(
      "ztAutoPersistBadge",
      ps.auto_persisted
        ? `✅ 已自动保存 (${ps.snapshot_id || data.trade_date} · ${ps.disk_size_kb || 0}KB)`
        : `就绪 (${ps.storage_dir || "data/limit_up"})`
    );
    if (snapTotal > 0) {
      setTxt("ztSavedArchiveBadge", `${snapTotal} 批`);
      setTxt("cntZtArchives", `${snapTotal}批`);
    }
  }

  if (data.adaptive_strategy) {
    latestAdaptiveStrategyState = data.adaptive_strategy;
    renderZtAdaptiveStrategyCenter(data.adaptive_strategy);
  } else if (!latestAdaptiveStrategyState) {
    renderZtAdaptiveStrategyCenter(DEFAULT_ADAPTIVE_STRATEGY_STATE);
  }

  renderZtSectorGroups();
  renderZtPicksTable();
  renderZtStrategyPillars(data.strategy_pillars);
}

async function syncLimitUpWithBackend(options = {}) {
  if (isSyncingLimitUp) return;
  isSyncingLimitUp = true;
  const btn = document.getElementById("btnManualRefreshLimitUp");
  const isManual = options.reason === "manual";
  if (btn && isManual) {
    btn.textContent = "⏳ 正在拉取全市场封板池 & 六维验算...";
  }
  try {
    const url = options.force ? "/api/limit-up/refresh" : "/api/limit-up";
    const method = options.force ? "POST" : "GET";
    const res = await fetch(url, { method, cache: "no-store" });
    if (res.ok) {
      const data = await res.json();
      applyLimitUpPayload(data);
      resetZtCountdownTimer();
      if (btn && isManual) {
        btn.textContent = `✅ 已刷新 (${data.total_sealed_count}只封板 · ${data.high_prob_count}只极高概率续涨)`;
        setTimeout(() => {
          btn.textContent = "🔄 立即手动刷新封板池";
        }, 2800);
      }
      return;
    }
    if (btn && isManual) {
      btn.textContent = `⚠️ 刷新返回 HTTP ${res.status}，请检查后端服务`;
      setTimeout(() => {
        btn.textContent = "🔄 立即手动刷新封板池";
      }, 3000);
    }
  } catch (_) {
    renderZtStrategyPillars(DEFAULT_STRATEGY_PILLARS);
    if (btn && isManual) {
      btn.textContent = "💡 请运行 ./quant.sh start 启动实时引擎";
      setTimeout(() => {
        btn.textContent = "🔄 立即手动刷新封板池";
      }, 3000);
    }
  } finally {
    isSyncingLimitUp = false;
  }
}

document.querySelectorAll("#ztGroupModeTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#ztGroupModeTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeZtGroupMode = btn.getAttribute("data-zt-group-mode") || "industry";
    activeZtSelectedSector = "ALL";
    renderZtSectorGroups();
  });
});

document.querySelectorAll("#ztStockFilterTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#ztStockFilterTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeZtFilter = btn.getAttribute("data-zt-filter") || "ALL";
    renderZtSectorGroups();
  });
});

const ztSearchEl = document.getElementById("ztSearchInput");
if (ztSearchEl) {
  ztSearchEl.addEventListener("input", (e) => {
    activeZtSearchQuery = (e.target.value || "").trim();
    renderZtSectorGroups();
  });
}

document.querySelectorAll("#ztPicksTierTabs .tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#ztPicksTierTabs .tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activeZtPicksTier = btn.getAttribute("data-zt-picks-tier") || "HIGH_ONLY";
    renderZtPicksTable();
  });
});

const ztIntervalSel = document.getElementById("ztRefreshIntervalSelect");
if (ztIntervalSel) {
  ztIntervalSel.addEventListener("change", (e) => {
    ztAutoRefreshSeconds = Math.max(0, Number(e.target.value || 1800));
    resetZtCountdownTimer();
  });
}

const btnManualRefreshLimitUp = document.getElementById("btnManualRefreshLimitUp");
if (btnManualRefreshLimitUp) {
  btnManualRefreshLimitUp.addEventListener("click", () => {
    syncLimitUpWithBackend({ force: true, reason: "manual" });
  });
}

// ==================== 8B. LIMIT-UP LOCAL SNAPSHOT PERSISTENCE & T+1 VERIFICATION ====================
let latestZtArchiveDetail = null;
let activeZtVerifyTierFilter = "ALL";
let activeZtVerifySectorFilter = "ALL";

function formatSignedPctHtml(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return `<span style="color:var(--text-muted)">待开盘</span>`;
  }
  const num = Number(val);
  const cls = num > 0 ? "pos" : num < 0 ? "neg" : "";
  const sign = num > 0 ? "+" : "";
  return `<span class="${cls}" style="font-family:var(--mono);font-weight:700">${sign}${num.toFixed(2)}%</span>`;
}

function outcomeBadgeClass(label) {
  const s = String(label || "");
  if (s.includes("晋级") || s.includes("大肉") || s.includes("弱转强")) return "reseal";
  if (s.includes("正溢价") || s.includes("冲高给溢价") || s.includes("红盘")) return "gain";
  if (s.includes("回落") || s.includes("排雷命中") || s.includes("炸板")) return "drop";
  return "pending";
}

function updateZtSnapshotsOverviewUi(overview, preferredSnapshotId = null) {
  if (!overview) return;
  const list = Array.isArray(overview.snapshots) ? overview.snapshots : [];
  const totalBatches = Number(overview.total_snapshots || list.length || 0);

  const badgeEl = document.getElementById("ztSavedArchiveBadge");
  if (badgeEl) badgeEl.textContent = `${totalBatches} 批`;
  const cntEl = document.getElementById("cntZtArchives");
  if (cntEl) cntEl.textContent = `${totalBatches}批`;

  const sel = document.getElementById("ztSnapshotSelect");
  if (!sel) return;
  if (!list.length) {
    sel.innerHTML = `<option value="">暂无已保存快照（请点击「💾 保存涨停池到本地」）</option>`;
    return;
  }

  const currentVal = preferredSnapshotId || sel.value || list[0].snapshot_id;
  sel.innerHTML = list
    .map((item) => {
      const statusMap = {
        VERIFIED_NEXT_DAY: "✅ 已完成T+1验证",
        VERIFIED_T1: "✅ 已完成T+1验证",
        SAME_DAY_TRACKING: "📡 当日封单跟踪",
        PENDING_NEXT_DAY: "⏳ 待次日对比验证"
      };
      const stTxt = statusMap[item.verify_status] || item.verify_status || "⏳ 待验证";
      const tDate = item.trade_date || item.saved_trade_date || "--";
      const noteTxt = item.note ? ` · ${item.note}` : "";
      return `<option value="${escapeZtHtml(item.snapshot_id)}">${escapeZtHtml(tDate)} (${escapeZtHtml((item.saved_at || "").slice(11, 16) || "快照")}) · ${item.stock_count}只封板/${item.sector_count}板块 · [${stTxt}]${escapeZtHtml(noteTxt)}</option>`;
    })
    .join("");

  const targetId = list.some((x) => x.snapshot_id === currentVal) ? currentVal : list[0].snapshot_id;
  sel.value = targetId;
}

function renderZtArchiveVerifyDetail(detail) {
  latestZtArchiveDetail = detail;
  const tierTbody = document.getElementById("ztVerifyTierTableBody");
  const stockTbody = document.getElementById("ztVerifyStocksTableBody");
  const secPills = document.getElementById("ztVerifySectorPills");
  const secSel = document.getElementById("ztVerifySectorFilter");

  if (!detail || !detail.found) {
    if (tierTbody) {
      tierTbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:18px">暂无已保存本地快照，请点击右上角【💾 保存涨停池到本地 (次日复盘)】落盘当前涨停股及板块明细。</td></tr>`;
    }
    if (stockTbody) {
      stockTbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:20px">保存快照后即可在此逐股对比第 1 天封板预测与第 2 天真实行情表现。</td></tr>`;
    }
    if (secPills) secPills.innerHTML = "";
    return;
  }

  const meta = detail.snapshot_meta || {};
  const tierCards = Array.isArray(detail.tier_scorecard) ? detail.tier_scorecard : [];
  const secCards = Array.isArray(detail.sector_scorecard) ? detail.sector_scorecard : [];
  const stocks = Array.isArray(detail.rows) ? detail.rows : Array.isArray(detail.stocks) ? detail.stocks : [];
  const files = meta.files || detail.files || {};
  const snapDate = meta.trade_date || meta.saved_trade_date || "--";
  const isVerifiedT1 = meta.verify_status === "VERIFIED_NEXT_DAY" || meta.verify_status === "VERIFIED_T1";

  // 1. Update 4 KPI Cards
  const metaValEl = document.getElementById("ztArcValMeta");
  const metaSubEl = document.getElementById("ztArcSubMeta");
  if (metaValEl) metaValEl.textContent = `${snapDate} · ${meta.stock_count || stocks.length} 只`;
  if (metaSubEl) {
    metaSubEl.textContent = `${meta.sector_count || secCards.length} 个板块 · 保存于 ${meta.saved_at || "--"}${meta.note ? ` · ${meta.note}` : ""}`;
  }

  const stValEl = document.getElementById("ztArcValStatus");
  const stSubEl = document.getElementById("ztArcSubStatus");
  if (stValEl) {
    if (isVerifiedT1) {
      stValEl.className = "us-idx-val pos";
      stValEl.style.fontSize = "1.18rem";
      stValEl.textContent = `✅ 已完成 T+1 复盘验证`;
    } else if (meta.verify_status === "SAME_DAY_TRACKING") {
      stValEl.className = "us-idx-val";
      stValEl.style.fontSize = "1.18rem";
      stValEl.textContent = `📡 当日盘中/盘后封板跟踪`;
    } else {
      stValEl.className = "us-idx-val";
      stValEl.style.fontSize = "1.18rem";
      stValEl.textContent = `⏳ 待次日行情对比验证`;
    }
  }
  if (stSubEl) {
    stSubEl.textContent = meta.verified_at
      ? `对比行情日期: ${meta.verify_trade_date || "--"} (核验时间 ${meta.verified_at})`
      : `次日 09:25 竞价后或收盘后点击「🔍 拉取最新行情对比验证」`;
  }

  const highRow = tierCards.find((t) => t.tier === "HIGH_PROB_SURGE");
  const hiValEl = document.getElementById("ztArcValHighTier");
  const hiSubEl = document.getElementById("ztArcSubHighTier");
  if (hiValEl && hiSubEl) {
    if (highRow && highRow.verified_count > 0) {
      const avgCl = Number(highRow.avg_close_pct || 0);
      const winPct = Number(highRow.close_win_rate_pct ?? highRow.pos_close_rate_pct ?? 0);
      const rsCnt = Number(highRow.re_seal_count ?? highRow.reseal_count ?? 0);
      hiValEl.className = `us-idx-val ${avgCl >= 0 ? "pos" : "neg"}`;
      hiValEl.style.fontSize = "1.22rem";
      hiValEl.textContent = `${avgCl >= 0 ? "+" : ""}${avgCl.toFixed(2)}% (红盘率 ${winPct.toFixed(0)}%)`;
      hiSubEl.textContent = `${highRow.count}只精选 · 平均开盘 ${highRow.avg_open_pct >= 0 ? "+" : ""}${Number(highRow.avg_open_pct || 0).toFixed(2)}% · 最高冲高 +${Number(highRow.avg_high_pct || 0).toFixed(2)}% · 晋级 ${rsCnt} 板`;
    } else {
      hiValEl.className = "us-idx-val pos";
      hiValEl.style.fontSize = "1.22rem";
      hiValEl.textContent = `${highRow ? highRow.count : 0} 只极高胜率精选`;
      hiSubEl.textContent = `待次日交易开启后验证实际开盘与连板率`;
    }
  }

  const verifiedStocks = stocks.filter((r) => r.next_close_pct !== null && r.next_close_pct !== undefined);
  const ovValEl = document.getElementById("ztArcValOverall");
  const ovSubEl = document.getElementById("ztArcSubOverall");
  if (ovValEl && ovSubEl) {
    if (verifiedStocks.length > 0) {
      const posCnt = verifiedStocks.filter((r) => Number(r.next_close_pct) > 0).length;
      const resealCnt = verifiedStocks.filter((r) => Boolean(r.hit_next_limit_up)).length;
      const avgAllClose = verifiedStocks.reduce((acc, r) => acc + Number(r.next_close_pct || 0), 0) / verifiedStocks.length;
      const winRate = (posCnt / verifiedStocks.length) * 100;
      ovValEl.className = `us-idx-val ${winRate >= 50 ? "pos" : "neg"}`;
      ovValEl.style.fontSize = "1.22rem";
      ovValEl.textContent = `红盘 ${winRate.toFixed(1)}% · 连板 ${resealCnt} 只`;
      ovSubEl.textContent = `全池次日均涨 ${avgAllClose >= 0 ? "+" : ""}${avgAllClose.toFixed(2)}% (已核验 ${verifiedStocks.length}/${stocks.length} 只)`;
    } else {
      ovValEl.className = "us-idx-val";
      ovValEl.style.fontSize = "1.22rem";
      ovValEl.textContent = `共 ${stocks.length} 只待核验`;
      ovSubEl.textContent = `点击「🔍 拉取最新行情对比验证」更新实时表现`;
    }
  }

  // 2. Render Local File Paths Box
  const filesBox = document.getElementById("ztArcFilePathsBox");
  const csvPathStr = files.csv_path || files.daily_csv || "";
  const mdPathStr = files.markdown_path || files.daily_markdown || "";
  const pqPathStr = files.parquet_path || files.parquet_warehouse || "";
  if (filesBox && csvPathStr) {
    filesBox.innerHTML = `
      <div>📁 <strong>当前快照已持久化落盘至本地文件（支持 Excel / VS Code / Pandas 直接读取）：</strong></div>
      <div style="margin-top:4px;display:flex;flex-wrap:wrap;gap:8px">
        <span>📊 Excel/CSV 明细：<code>${escapeZtHtml(csvPathStr)}</code></span>
        <span>📝 Markdown 复盘报告：<code>${escapeZtHtml(mdPathStr)}</code></span>
        <span>🗄️ Parquet 历史总表：<code>${escapeZtHtml(pqPathStr)}</code></span>
      </div>`;
  }

  // 3. Render 4-Tier Prediction vs Actual Scorecard
  if (tierTbody) {
    tierTbody.innerHTML = tierCards
      .map((tc) => {
        const hasV = Number(tc.verified_count || 0) > 0;
        const rsCnt = Number(tc.re_seal_count ?? tc.reseal_count ?? 0);
        const rsRate = Number(tc.re_seal_rate_pct ?? tc.reseal_rate_pct ?? 0);
        const winPct = Number(tc.close_win_rate_pct ?? tc.pos_close_rate_pct ?? 0);
        const resealStr = hasV
          ? `<strong>${rsCnt} 只</strong> (${rsRate.toFixed(1)}%)`
          : `<span style="color:var(--text-muted)">待次日验证</span>`;
        const winStr = hasV
          ? `<strong class="${winPct >= 55 ? "pos" : ""}">${winPct.toFixed(1)}%</strong>`
          : `<span style="color:var(--text-muted)">--</span>`;
        return `
        <tr>
          <td><span class="zt-tier-pill ${escapeZtHtml(tc.tier)}">${escapeZtHtml(tc.tier_label)}</span></td>
          <td style="font-family:var(--mono)"><strong>${tc.count}</strong> 只 <span style="color:var(--text-muted)">(已核验 ${tc.verified_count || 0})</span></td>
          <td style="font-family:var(--mono);font-weight:700">${tc.count > 0 ? `${Number(tc.avg_score || 0).toFixed(1)} 分` : "--"}</td>
          <td>${hasV ? formatSignedPctHtml(tc.avg_open_pct) : `<span style="color:var(--text-muted)">--</span>`}</td>
          <td>${hasV ? formatSignedPctHtml(tc.avg_high_pct) : `<span style="color:var(--text-muted)">--</span>`}</td>
          <td>${hasV ? formatSignedPctHtml(tc.avg_close_pct) : `<span style="color:var(--text-muted)">--</span>`}</td>
          <td style="font-family:var(--mono)">${winStr}</td>
          <td style="font-family:var(--mono)">${resealStr}</td>
        </tr>`;
      })
      .join("");
  }

  // 4. Populate Sector Filter Dropdown & Pills
  if (secSel) {
    const prevSec = activeZtVerifySectorFilter;
    secSel.innerHTML =
      `<option value="ALL">全部涨停板块 (${secCards.length}个)</option>` +
      secCards
        .map((sc) => {
          const avgTxt =
            sc.avg_close_pct !== null && sc.avg_close_pct !== undefined
              ? ` · 次日均 ${sc.avg_close_pct >= 0 ? "+" : ""}${Number(sc.avg_close_pct).toFixed(2)}%`
              : "";
          return `<option value="${escapeZtHtml(sc.sector)}">${escapeZtHtml(sc.sector)} (${sc.stock_count}只${avgTxt})</option>`;
        })
        .join("");
    if (secCards.some((s) => s.sector === prevSec)) {
      secSel.value = prevSec;
    } else {
      activeZtVerifySectorFilter = "ALL";
      secSel.value = "ALL";
    }
  }

  if (secPills) {
    const pills = [
      `<button type="button" class="zt-sector-pill ${activeZtVerifySectorFilter === "ALL" ? "active" : ""}" data-zt-vsec="ALL">
         🌐 全部板块 <span class="pill-cnt">${stocks.length}只</span>
       </button>`
    ];
    secCards.forEach((sc) => {
      const clStr =
        sc.avg_close_pct !== null && sc.avg_close_pct !== undefined
          ? ` ${sc.avg_close_pct >= 0 ? "+" : ""}${Number(sc.avg_close_pct).toFixed(1)}%`
          : "";
      pills.push(
        `<button type="button" class="zt-sector-pill ${activeZtVerifySectorFilter === sc.sector ? "active" : ""}" data-zt-vsec="${escapeZtHtml(sc.sector)}">
           ${escapeZtHtml(sc.sector)} <span class="pill-cnt">${sc.stock_count}只${escapeZtHtml(clStr)}</span>
         </button>`
      );
    });
    secPills.innerHTML = pills.join("");
    secPills.querySelectorAll("[data-zt-vsec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const picked = btn.getAttribute("data-zt-vsec") || "ALL";
        activeZtVerifySectorFilter = activeZtVerifySectorFilter === picked && picked !== "ALL" ? "ALL" : picked;
        if (secSel) secSel.value = activeZtVerifySectorFilter;
        renderZtArchiveStocksRows(stocks);
        secPills.querySelectorAll("[data-zt-vsec]").forEach((b) => {
          b.classList.toggle("active", b.getAttribute("data-zt-vsec") === activeZtVerifySectorFilter);
        });
      });
    });
  }

  renderZtArchiveStocksRows(stocks);
}

function renderZtArchiveStocksRows(stocks) {
  const stockTbody = document.getElementById("ztVerifyStocksTableBody");
  if (!stockTbody) return;
  const filtered = (Array.isArray(stocks) ? stocks : []).filter((s) => {
    if (activeZtVerifySectorFilter !== "ALL" && s.sector !== activeZtVerifySectorFilter) return false;
    if (activeZtVerifyTierFilter === "HIGH_PROB_SURGE" && s.tier !== "HIGH_PROB_SURGE") return false;
    if (activeZtVerifyTierFilter === "GOOD_PLUS" && s.tier !== "HIGH_PROB_SURGE" && s.tier !== "GOOD_PREMIUM") return false;
    if (activeZtVerifyTierFilter === "TRAP_CAUTION" && s.tier !== "TRAP_CAUTION") return false;
    return true;
  });

  if (!filtered.length) {
    stockTbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:18px">当前筛选条件下无匹配涨停复盘记录，请切换上方板块或评级筛选。</td></tr>`;
    return;
  }

  stockTbody.innerHTML = filtered
    .map((s) => {
      const tierVal = s.tier || "NEUTRAL_WATCH";
      const scCls = scoreColorClass(tierVal);
      const streakCnt = Number(s.streak_count || 1);
      const openPct = s.next_open_pct ?? s.t1_open_pct;
      const highPct = s.next_high_pct ?? s.t1_high_pct;
      const lowPct = s.next_low_pct ?? s.t1_low_pct;
      const closePct = s.next_close_pct ?? s.t1_close_pct;
      const closePx = s.next_close_price ?? s.t1_close;
      const savedPctChg = s.pct_chg ?? s.saved_pct_chg ?? 0;

      const hiLoHtml =
        highPct !== null && highPct !== undefined
          ? `<div>最高 ${formatSignedPctHtml(highPct)}</div><div style="font-size:0.74rem;margin-top:2px">最低 ${formatSignedPctHtml(lowPct)}</div>`
          : `<span style="color:var(--text-muted)">待次日验证</span>`;
      const closePriceSub =
        closePx !== null && closePx !== undefined
          ? `<div class="sub-Zone">现价/收盘 ¥${Number(closePx).toFixed(2)}</div>`
          : "";
      const outLbl = s.verdict_label || s.t1_outcome_label || "⏳ 待次日对比验证";
      const outCls = outcomeBadgeClass(outLbl);

      return `
      <tr>
        <td class="stock-cell">
          <div class="stock-title">
            <span class="stock-name">${escapeZtHtml(s.name)}</span>
            <span class="stock-code">${escapeZtHtml(s.symbol)}</span>
          </div>
          <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:3px">
            ${s.sector_role ? `<span class="zt-role-badge">${escapeZtHtml(s.sector_role)}</span>` : ""}
            ${Number(s.limit_pct_rule || 10) >= 20 ? `<span class="zt-20cm-badge">${s.limit_pct_rule}cm</span>` : ""}
          </div>
        </td>
        <td>
          <div style="font-weight:700;color:#f8fafc">${escapeZtHtml(s.sector)}</div>
          <span class="sub-Zone">${escapeZtHtml(s.macro_theme || "")}</span>
          <div style="margin-top:3px"><span class="zt-streak-badge ${streakCnt >= 2 ? "multi" : ""}">${escapeZtHtml(s.zt_stats_label || `${streakCnt}板`)}</span></div>
        </td>
        <td style="font-family:var(--mono);font-size:0.77rem;line-height:1.5">
          <div>封板价 <strong>¥${Number(s.saved_price || 0).toFixed(2)}</strong> (+${Number(savedPctChg).toFixed(2)}%)</div>
          <div>首封 <strong>${escapeZtHtml(s.first_seal_time || "--")}</strong> · 封单 <strong style="color:#fda4af">${formatZtMoneyCnyMn(s.seal_funds_cny_mn)}</strong></div>
          <div>换手 ${Number(s.turnover_rate_pct || 0).toFixed(1)}% · 炸板 ${Number(s.broken_count || 0)} 次</div>
        </td>
        <td>
          <div class="zt-score-num ${scCls}" style="font-size:1.06rem">${Number(s.continuation_score || 0).toFixed(1)} 分</div>
          <div style="margin:3px 0"><span class="zt-tier-pill ${escapeZtHtml(tierVal)}">${escapeZtHtml(s.tier_cn || tierVal)}</span></div>
          <div class="sub-Zone" style="color:#fde68a">预计: ${escapeZtHtml(s.expected_next_open_range || "--")}</div>
        </td>
        <td>${formatSignedPctHtml(openPct)}</td>
        <td>${hiLoHtml}</td>
        <td>
          ${formatSignedPctHtml(closePct)}
          ${closePriceSub}
        </td>
        <td>
          <span class="zt-outcome-tag ${outCls}">${escapeZtHtml(outLbl)}</span>
          ${s.verify_trade_date ? `<div class="sub-Zone" style="margin-top:3px">行情日: ${escapeZtHtml(s.verify_trade_date)}</div>` : ""}
        </td>
      </tr>`;
    })
    .join("");
}

async function loadLimitUpSnapshotDetail(snapshotId = "") {
  try {
    const q = snapshotId ? `?snapshot_id=${encodeURIComponent(snapshotId)}` : "";
    const res = await fetch(`/api/limit-up/snapshots/detail${q}`, { cache: "no-store" });
    if (res.ok) {
      const detail = await res.json();
      renderZtArchiveVerifyDetail(detail);
    }
  } catch (_) {}
}

async function loadLimitUpSnapshotsOverview(preferredSnapshotId = null) {
  try {
    const res = await fetch("/api/limit-up/snapshots", { cache: "no-store" });
    if (!res.ok) return;
    const overview = await res.json();
    updateZtSnapshotsOverviewUi(overview, preferredSnapshotId);
    const sel = document.getElementById("ztSnapshotSelect");
    const chosenId = preferredSnapshotId || (sel ? sel.value : "");
    if (chosenId) {
      await loadLimitUpSnapshotDetail(chosenId);
    } else {
      renderZtArchiveVerifyDetail({ found: false });
    }
  } catch (_) {}
}

async function saveCurrentLimitUpSnapshot(triggerBtn) {
  const mainBtn = document.getElementById("btnSaveLimitUpSnapshot");
  const arcBtn = document.getElementById("btnSaveFromArchiveTab");
  const noteEl = document.getElementById("ztSaveNoteInput");
  const noteVal = noteEl ? (noteEl.value || "").trim() : "";

  const activeBtn = triggerBtn || mainBtn;
  const origText = activeBtn ? activeBtn.textContent : "";
  if (activeBtn) activeBtn.textContent = "⏳ 正在持久化写入本地 Parquet/CSV/MD...";

  try {
    const q = noteVal ? `?note=${encodeURIComponent(noteVal)}` : "";
    const res = await fetch(`/api/limit-up/snapshots/save${q}`, { method: "POST" });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const saved = await res.json();
    if (saved.snapshots_overview) {
      updateZtSnapshotsOverviewUi(saved.snapshots_overview, saved.snapshot_id);
    }
    await loadLimitUpSnapshotDetail(saved.snapshot_id);

    const banner = document.getElementById("ztSaveConfirmBanner");
    const bannerTxt = document.getElementById("ztSaveConfirmText");
    if (banner && bannerTxt) {
      const csvRel = saved.files?.csv_path || `data/limit_up/daily/${saved.trade_date}_limit_up_snapshot.csv`;
      const mdRel = saved.files?.markdown_path || `data/limit_up/daily/${saved.trade_date}_limit_up_review.md`;
      const pqRel = saved.files?.parquet_path || `data/limit_up/limit_up_snapshots.parquet`;
      bannerTxt.innerHTML =
        `✅ <strong>已成功持久化保存涨停快照！</strong> 批次 <code>${escapeZtHtml(saved.snapshot_id)}</code>（共 <strong>${saved.stock_count}</strong> 只封板涨停股 / <strong>${saved.sector_count}</strong> 个板块）已写入本地：` +
        `<code>${escapeZtHtml(csvRel)}</code> 、 <code>${escapeZtHtml(mdRel)}</code> 及 <code>${escapeZtHtml(pqRel)}</code>，第二天可随时点击对比验证！`;
      banner.style.display = "flex";
    }

    if (activeBtn) {
      activeBtn.textContent = `✅ 已保存本地 (${saved.stock_count}只涨停)`;
      setTimeout(() => {
        activeBtn.textContent = origText;
      }, 3200);
    }
    if (mainBtn && activeBtn !== mainBtn) {
      const mOrig = mainBtn.textContent;
      mainBtn.textContent = `✅ 已保存本地 (${saved.stock_count}只)`;
      setTimeout(() => {
        mainBtn.textContent = mOrig;
      }, 3000);
    }
    if (arcBtn && activeBtn !== arcBtn) {
      const aOrig = arcBtn.textContent;
      arcBtn.textContent = `✅ 已保存本地 (${saved.stock_count}只)`;
      setTimeout(() => {
        arcBtn.textContent = aOrig;
      }, 3000);
    }
  } catch (_) {
    if (activeBtn) {
      activeBtn.textContent = "⚠️ 保存失败，请确认 ./quant.sh start 服务已启动";
      setTimeout(() => {
        activeBtn.textContent = origText;
      }, 3200);
    }
  }
}

async function verifySelectedLimitUpSnapshot() {
  const sel = document.getElementById("ztSnapshotSelect");
  const snapId = sel ? sel.value : "";
  const btn = document.getElementById("btnVerifyLimitUpSnapshot");
  const origText = btn ? btn.textContent : "🔍 拉取最新行情对比验证";
  if (btn) btn.textContent = "⏳ 正在拉取最新盘口/日K线核验次日表现...";
  try {
    const q = snapId ? `?snapshot_id=${encodeURIComponent(snapId)}` : "";
    const res = await fetch(`/api/limit-up/snapshots/verify${q}`, { method: "POST" });
    if (res.ok) {
      const rep = await res.json();
      if (rep.snapshots_overview) {
        updateZtSnapshotsOverviewUi(rep.snapshots_overview, rep.snapshot_meta?.snapshot_id || snapId);
      }
      renderZtArchiveVerifyDetail(rep);
      fetchZtAdaptiveStrategyState();
      if (btn) {
        const isV = rep.snapshot_meta?.verify_status === "VERIFIED_NEXT_DAY" || rep.snapshot_meta?.verify_status === "VERIFIED_T1";
        const autoNote = rep.strategy_auto_updated ? ` · 🧬策略已进化至${rep.strategy_version || ""}` : "";
        btn.textContent = (isV ? "✅ T+1对比验证完成" : "✅ 已更新当日盘口跟踪") + autoNote;
        setTimeout(() => {
          btn.textContent = origText;
        }, 3400);
      }
    }
  } catch (_) {
    if (btn) {
      btn.textContent = "⚠️ 验证请求失败，请检查后端连接";
      setTimeout(() => {
        btn.textContent = origText;
      }, 3000);
    }
  }
}

const btnSaveLimitUpSnapshot = document.getElementById("btnSaveLimitUpSnapshot");
if (btnSaveLimitUpSnapshot) {
  btnSaveLimitUpSnapshot.addEventListener("click", () => saveCurrentLimitUpSnapshot(btnSaveLimitUpSnapshot));
}

const btnSaveFromArchiveTab = document.getElementById("btnSaveFromArchiveTab");
if (btnSaveFromArchiveTab) {
  btnSaveFromArchiveTab.addEventListener("click", () => saveCurrentLimitUpSnapshot(btnSaveFromArchiveTab));
}

const btnJumpToZtArchive = document.getElementById("btnJumpToZtArchive");
if (btnJumpToZtArchive) {
  btnJumpToZtArchive.addEventListener("click", () => {
    switchZtSubtab("archive");
  });
}

const ztSnapshotSelect = document.getElementById("ztSnapshotSelect");
if (ztSnapshotSelect) {
  ztSnapshotSelect.addEventListener("change", (e) => {
    if (e.target.value) {
      loadLimitUpSnapshotDetail(e.target.value);
    }
  });
}

const btnVerifyLimitUpSnapshot = document.getElementById("btnVerifyLimitUpSnapshot");
if (btnVerifyLimitUpSnapshot) {
  btnVerifyLimitUpSnapshot.addEventListener("click", verifySelectedLimitUpSnapshot);
}

const btnExportLimitUpCsv = document.getElementById("btnExportLimitUpCsv");
if (btnExportLimitUpCsv) {
  btnExportLimitUpCsv.addEventListener("click", () => {
    const sel = document.getElementById("ztSnapshotSelect");
    const snapId = sel && sel.value ? `?snapshot_id=${encodeURIComponent(sel.value)}` : "";
    window.open(`/api/limit-up/snapshots/export.csv${snapId}`, "_blank");
  });
}

const btnDeleteLimitUpSnapshot = document.getElementById("btnDeleteLimitUpSnapshot");
if (btnDeleteLimitUpSnapshot) {
  btnDeleteLimitUpSnapshot.addEventListener("click", async () => {
    const sel = document.getElementById("ztSnapshotSelect");
    const snapId = sel ? sel.value : "";
    if (!snapId) return;
    try {
      const res = await fetch(`/api/limit-up/snapshots/${encodeURIComponent(snapId)}`, { method: "DELETE" });
      if (res.ok) {
        const out = await res.json();
        updateZtSnapshotsOverviewUi(out.snapshots_overview || { snapshots: [], total_snapshots: 0 });
        const nextId = document.getElementById("ztSnapshotSelect")?.value || "";
        if (nextId) {
          await loadLimitUpSnapshotDetail(nextId);
        } else {
          renderZtArchiveVerifyDetail({ found: false });
        }
      }
    } catch (_) {}
  });
}

const ztVerifyTierFilterEl = document.getElementById("ztVerifyTierFilter");
if (ztVerifyTierFilterEl) {
  ztVerifyTierFilterEl.addEventListener("change", (e) => {
    activeZtVerifyTierFilter = e.target.value || "ALL";
    const rows = latestZtArchiveDetail?.rows || latestZtArchiveDetail?.stocks;
    if (rows) renderZtArchiveStocksRows(rows);
  });
}

const ztVerifySectorFilterEl = document.getElementById("ztVerifySectorFilter");
if (ztVerifySectorFilterEl) {
  ztVerifySectorFilterEl.addEventListener("change", (e) => {
    activeZtVerifySectorFilter = e.target.value || "ALL";
    const rows = latestZtArchiveDetail?.rows || latestZtArchiveDetail?.stocks;
    if (rows) renderZtArchiveStocksRows(rows);
    document.querySelectorAll("#ztVerifySectorPills [data-zt-vsec]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-zt-vsec") === activeZtVerifySectorFilter);
    });
  });
}

// ==================== 8C. LIMIT-UP REVIEW ANALYSIS & 7 AUTO-UPDATING SCORING STRATEGIES ====================
function renderZtAdaptiveStrategyCenter(stateInput) {
  const st = stateInput || latestAdaptiveStrategyState || DEFAULT_ADAPTIVE_STRATEGY_STATE;
  latestAdaptiveStrategyState = st;

  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el && val !== undefined && val !== null) el.textContent = String(val);
  };

  const ver = st.version || "v1.0";
  const autoOn = st.auto_update_enabled !== false;
  const sampleCnt = Number(st.verified_sample_count || 0);
  const snapCnt = Number(st.verified_snapshot_count || 0);
  const strategies = Array.isArray(st.strategies) && st.strategies.length
    ? st.strategies
    : DEFAULT_ADAPTIVE_STRATEGY_STATE.strategies;

  setTxt("ztStrategyVersionBadge", `${ver} · ${autoOn ? "自动更新" : "手动锁定"}`);
  setTxt("cntZtStrategies", `${strategies.length}策略 · ${ver}`);
  setTxt("ztStratStateVersion", `${ver} (${st.active_regime_mode || "均衡模式"})`);

  const autoModeEl = document.getElementById("ztStratStateAutoMode");
  if (autoModeEl) {
    autoModeEl.className = autoOn ? "pos" : "neg";
    autoModeEl.textContent = autoOn ? "✅ 开启自动进化" : "⏸️ 已暂停自动更新";
  }

  const toggleBtn = document.getElementById("btnToggleZtAutoStrategy");
  if (toggleBtn) {
    toggleBtn.textContent = autoOn ? "🔄 自动更新：已开启" : "⏸️ 自动更新：已暂停";
  }

  setTxt("ztStratStateSamples", `${sampleCnt} 股 (${snapCnt} 批已核验快照)`);
  setTxt(
    "ztStratStateTurnoverBand",
    `${Number(st.optimal_turnover_low_pct ?? 6.0).toFixed(1)}% ~ ${Number(st.optimal_turnover_high_pct ?? 16.5).toFixed(1)}%`
  );
  setTxt(
    "ztStratStateThresholds",
    `≥${Number(st.high_prob_threshold ?? 77.0).toFixed(1)} / ≥${Number(st.good_premium_threshold ?? 66.0).toFixed(1)} / <${Number(st.neutral_watch_threshold ?? 53.0).toFixed(1)}`
  );
  setTxt(
    "ztStratStateBonuses",
    `20cm +${Number(st.cm20_bonus_pts ?? 10.0).toFixed(1)} · 炸板 -${Number(st.broken_board_penalty_pts ?? 13.0).toFixed(1)} · 偷袭≤${Number(st.late_sneak_cap_score ?? 52.0).toFixed(1)}`
  );

  // Render 7 Auto-Updating Strategy Cards
  const grid = document.getElementById("ztAdaptiveStrategiesGrid");
  if (grid) {
    grid.innerHTML = strategies
      .map((s) => {
        const hasWeight = s.current_weight_pct !== null && s.current_weight_pct !== undefined;
        const baseW = Number(s.base_weight_pct || 0);
        const currW = Number(s.current_weight_pct || 0);
        const deltaW = Number(s.weight_delta_pct || 0);
        const deltaSign = deltaW > 0 ? "+" : "";
        const deltaCls = deltaW > 0.05 ? "pos" : deltaW < -0.05 ? "neg" : "";
        const barPct = hasWeight ? Math.min(100, Math.max(8, currW * 2.8)) : 100;

        const weightBlock = hasWeight
          ? `
            <div class="zt-strat-weight-row">
              <span>基准 <code>${baseW.toFixed(1)}%</code> → 当前动态权重 <strong style="color:#38bdf8;font-family:var(--mono)">${currW.toFixed(1)}%</strong></span>
              <span class="zt-delta-pill ${deltaCls}">${deltaSign}${deltaW.toFixed(1)}%</span>
            </div>
            <div class="zt-strat-bar-track"><div class="zt-strat-bar-fill" style="width:${barPct.toFixed(0)}%"></div></div>
          `
          : `
            <div class="zt-strat-weight-row">
              <span>动态风控与分层门控引擎</span>
              <span class="zt-delta-pill">一票封顶 + 动态阈值</span>
            </div>
          `;

        const icTxt =
          s.empirical_ic !== null && s.empirical_ic !== undefined
            ? `RankIC: <strong>${Number(s.empirical_ic) >= 0 ? "+" : ""}${Number(s.empirical_ic).toFixed(3)}</strong> · 高低分组收益差: <strong>${Number(s.empirical_spread_pct || 0) >= 0 ? "+" : ""}${Number(s.empirical_spread_pct || 0).toFixed(2)}%</strong>`
            : `实证状态：${escapeZtHtml(s.effectiveness_label || "先验基准运行")}`;

        return `
          <div class="zt-adaptive-card">
            <div class="zt-adaptive-card-head">
              <div>
                <span class="zt-strat-code-badge">${escapeZtHtml(s.code)}</span>
                <strong class="zt-strat-card-title">${escapeZtHtml(s.name)}</strong>
              </div>
              <span class="zt-strat-cat-tag">${escapeZtHtml(s.category || "自动进化策略")}</span>
            </div>
            ${weightBlock}
            <div class="zt-strat-param-chip">⚙️ ${escapeZtHtml(s.active_params_text || "")}</div>
            <div class="zt-strat-ic-line">📈 ${icTxt}</div>
            <div class="zt-strat-desc">
              <strong style="color:#fda4af">🎯 打分规则：</strong>${escapeZtHtml(s.scoring_logic || "")}
            </div>
            <div class="zt-strat-desc">
              <strong style="color:#38bdf8">🔄 自动更新逻辑：</strong>${escapeZtHtml(s.auto_update_logic || "")}
            </div>
            <div class="zt-strat-note">
              📌 <strong>最新校准说明：</strong>${escapeZtHtml(s.last_update_note || st.update_summary || "基准先验运行")}
            </div>
          </div>
        `;
      })
      .join("");
  }

  // Render Strategy Evolution History Table
  const histBody = document.getElementById("ztStrategyHistoryBody");
  if (histBody) {
    const history = Array.isArray(st.evolution_history) ? st.evolution_history.slice().reverse() : [];
    if (!history.length) {
      histBody.innerHTML = `
        <tr>
          <td><code>${escapeZtHtml(st.updated_at || "初始加载")}</code></td>
          <td><strong style="color:#38bdf8">${escapeZtHtml(ver)}</strong></td>
          <td>系统先验基准初始化</td>
          <td>${sampleCnt} 股</td>
          <td>${escapeZtHtml(st.active_regime_mode || "均衡标准模式")}</td>
          <td>${escapeZtHtml(st.update_summary || "7大自动更新打分策略已就绪，完成次日T+1快照核验或点击上方按钮即可记录权重进化轨迹。")}</td>
        </tr>
      `;
    } else {
      histBody.innerHTML = history
        .slice(0, 12)
        .map((h) => {
          const wSummary = h.weights_pct
            ? Object.entries(h.weights_pct)
                .map(([k, v]) => `${k}:${Number(v).toFixed(1)}%`)
                .join(" | ")
            : "";
          return `
            <tr>
              <td style="font-family:var(--mono);font-size:0.78rem">${escapeZtHtml(h.updated_at || "--")}</td>
              <td><strong style="color:#38bdf8;font-family:var(--mono)">${escapeZtHtml(h.version || "--")}</strong></td>
              <td>${escapeZtHtml(h.trigger || "--")}</td>
              <td style="font-family:var(--mono)">${Number(h.verified_samples || 0)} 股</td>
              <td>${escapeZtHtml(h.regime_label || "--")}</td>
              <td style="font-size:0.79rem;line-height:1.45">
                <div>${escapeZtHtml(h.summary || "")}</div>
                ${wSummary ? `<div style="color:var(--text-muted);font-family:var(--mono);font-size:0.73rem;margin-top:2px">${escapeZtHtml(wSummary)}</div>` : ""}
              </td>
            </tr>
          `;
        })
        .join("");
    }
  }
}

async function fetchZtAdaptiveStrategyState() {
  try {
    const res = await fetch("/api/limit-up/strategy", { cache: "no-store" });
    if (res.ok) {
      const state = await res.json();
      renderZtAdaptiveStrategyCenter(state);
    }
  } catch (_) {}
}

function renderZtReviewBoardCards(containerId, items, mode) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!Array.isArray(items) || !items.length) {
    const emptyMsg =
      mode === "strong"
        ? "今日暂无满足早盘零炸板高分条件的铁板标杆"
        : mode === "div"
        ? "今日暂无分歧开板后强力回封的高分换手标的"
        : "今日涨停池整体封板健康，暂无显著一日游高危黑名单";
    el.innerHTML = `<div style="color:var(--text-muted);font-size:0.81rem;padding:6px 0">${emptyMsg}</div>`;
    return;
  }

  el.innerHTML = items
    .map((b) => {
      if (mode === "strong") {
        return `
          <div class="zt-rev-board-item">
            <div class="top-row">
              <strong>${escapeZtHtml(b.name)} <span class="mono-dim">(${escapeZtHtml(b.symbol)})</span></strong>
              <span class="zt-outcome-tag surge">${Number(b.continuation_score || 0).toFixed(1)}分</span>
            </div>
            <div class="sub-row">
              板块：${escapeZtHtml(b.sector || "--")} · ${escapeZtHtml(b.zt_stats_label || "首板")} · 首封 <code>${escapeZtHtml((b.first_seal_time || "").slice(0, 8))}</code> · 封单 ${formatZtMoneyCnyMn(b.seal_funds_cny_mn)} (封成比 ${Number(b.seal_to_turnover_pct || 0).toFixed(1)}%)
            </div>
          </div>
        `;
      }
      if (mode === "div") {
        return `
          <div class="zt-rev-board-item">
            <div class="top-row">
              <strong>${escapeZtHtml(b.name)} <span class="mono-dim">(${escapeZtHtml(b.symbol)})</span></strong>
              <span class="zt-outcome-tag gain">${Number(b.continuation_score || 0).toFixed(1)}分 · 换手${Number(b.turnover_rate_pct || 0).toFixed(1)}%</span>
            </div>
            <div class="sub-row">
              ${escapeZtHtml(b.sector || "--")} · ${escapeZtHtml(b.board_shape || "换手回封")} · ${escapeZtHtml(b.note || "")}
            </div>
          </div>
        `;
      }
      return `
        <div class="zt-rev-board-item">
          <div class="top-row">
            <strong>${escapeZtHtml(b.name)} <span class="mono-dim">(${escapeZtHtml(b.symbol)})</span></strong>
            <span class="zt-outcome-tag trap">${Number(b.continuation_score || 0).toFixed(1)}分 · 排雷</span>
          </div>
          <div class="sub-row">
            ${escapeZtHtml(b.sector || "--")} · 首封 <code>${escapeZtHtml((b.first_seal_time || "").slice(0, 8))}</code> · 换手 ${Number(b.turnover_rate_pct || 0).toFixed(1)}% · ⚠️ ${escapeZtHtml(b.risk_reason || "防次日冲高回落")}
          </div>
        </div>
      `;
    })
    .join("");
}

function renderZtReviewReport(rep) {
  if (!rep) return;
  latestZtReviewReport = rep;

  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el && val !== undefined && val !== null) el.textContent = String(val);
  };

  setTxt("cntZtReviewBadge", `${rep.trade_date ? rep.trade_date.slice(5) : "最新"}已复盘`);
  setTxt("ztRevValCycle", `${rep.emotion_cycle_stage || "--"} (${Number(rep.emotion_score || 50).toFixed(0)}℃)`);
  setTxt(
    "ztRevSubCycle",
    `封死 ${rep.total_sealed_count || 0} 只 / 炸板 ${rep.total_broken_count || 0} 只 · 封板率 ${Number(rep.market_seal_rate_pct || 0).toFixed(1)}%`
  );

  const maxLeaders = Array.isArray(rep.max_streak_stocks) && rep.max_streak_stocks.length
    ? rep.max_streak_stocks.join("、")
    : "首板轮动";
  setTxt("ztRevValLadder", `最高 ${rep.max_streak_count || 1} 连板`);
  setTxt("ztRevSubLadder", `空间标杆: ${maxLeaders} · 20cm封板 ${rep.board_20cm_count || 0} 只`);

  const t1 = rep.t1_verification_summary || {};
  const t1ValEl = document.getElementById("ztRevValT1");
  if (t1.has_verified_data) {
    const hp = t1.high_prob_stats || {};
    const tr = t1.trap_tier_stats || {};
    const hpCl = Number(hp.avg_close_pct || 0);
    if (t1ValEl) {
      t1ValEl.className = `us-idx-val ${hpCl >= 0 ? "pos" : "neg"}`;
      t1ValEl.style.fontSize = "1.18rem";
      t1ValEl.textContent = `精选组均收 ${hpCl >= 0 ? "+" : ""}${hpCl.toFixed(2)}% (胜率 ${Number(hp.win_rate_pct || 0).toFixed(0)}%)`;
    }
    setTxt(
      "ztRevSubT1",
      `累计核验 ${t1.verified_stock_count || 0} 股 (${t1.verified_snapshot_count || 0}批) · 排雷组避坑命中率 ${Number(tr.avoid_loss_hit_rate_pct || 0).toFixed(0)}%`
    );
  } else {
    if (t1ValEl) {
      t1ValEl.className = "us-idx-val";
      t1ValEl.style.fontSize = "1.12rem";
      t1ValEl.textContent = "今日快照已存 · 待次日T+1核验";
    }
    setTxt("ztRevSubT1", t1.message || "次日开盘/收盘后自动输出高分组 vs 排雷组真实收益归因");
  }

  const strat = rep.adaptive_strategy || latestAdaptiveStrategyState || DEFAULT_ADAPTIVE_STRATEGY_STATE;
  setTxt(
    "ztRevValStrategy",
    `${strat.version || rep.strategy_version || "v1.0"}${rep.strategy_auto_updated ? " (本次已进化)" : ""}`
  );
  setTxt(
    "ztRevSubStrategy",
    `极高概率门槛 ≥${Number(strat.high_prob_threshold ?? 77).toFixed(1)}分 · 黄金换手 ${Number(strat.optimal_turnover_low_pct ?? 6).toFixed(1)}%-${Number(strat.optimal_turnover_high_pct ?? 16.5).toFixed(1)}%`
  );

  const headEl = document.getElementById("ztReviewHeadlineText");
  if (headEl) {
    headEl.innerHTML = `<strong>📊 ${escapeZtHtml(rep.headline_verdict || "")}</strong><br/><span style="color:#cbd5e1;font-size:0.83rem">${escapeZtHtml(rep.emotion_diagnosis || "")}</span>`;
  }

  const filesBox = document.getElementById("ztReviewFilesBox");
  if (filesBox && rep.saved_files) {
    const sf = rep.saved_files;
    filesBox.innerHTML = `📁 <strong>本次复盘与涨停快照已本地持久化保存：</strong> Markdown 报告 <code>${escapeZtHtml(sf.review_markdown_path || "data/limit_up/reviews/")}</code> ｜ JSON 结构化归档 <code>${escapeZtHtml(sf.review_json_path || "")}</code> ｜ 策略状态 <code>data/limit_up/adaptive_strategy_state.json</code>`;
  }

  // 1. Ladder Table
  const ladderBody = document.getElementById("ztReviewLadderBody");
  if (ladderBody) {
    const rows = Array.isArray(rep.streak_ladder) ? rep.streak_ladder : [];
    ladderBody.innerHTML = rows.length
      ? rows
          .map(
            (r) => `
          <tr>
            <td><strong style="color:#fbbf24">${escapeZtHtml(r.streak_level)}</strong></td>
            <td style="font-family:var(--mono)">${r.stock_count} 只 (${Number(r.share_pct || 0).toFixed(1)}%)</td>
            <td style="font-family:var(--mono);font-weight:700;color:#38bdf8">${Number(r.avg_continuation_score || 0).toFixed(1)} 分</td>
            <td style="font-size:0.8rem;line-height:1.45">
              <div><strong>代表股：</strong>${escapeZtHtml((r.representative_stocks || []).join("、") || "--")}</div>
              <div style="color:var(--text-muted)">${escapeZtHtml(r.diagnosis || "")}</div>
            </td>
          </tr>
        `
          )
          .join("")
      : `<tr><td colspan="4" style="text-align:center;color:var(--text-muted)">暂无连板梯队数据</td></tr>`;
  }

  // 2. Mainline Sectors Review Table
  const secBody = document.getElementById("ztReviewSectorBody");
  if (secBody) {
    const secs = Array.isArray(rep.sector_reviews) ? rep.sector_reviews : [];
    secBody.innerHTML = secs.length
      ? secs
          .map(
            (s) => `
          <tr>
            <td>
              <strong style="color:#f8fafc">${escapeZtHtml(s.sector)}</strong>
              <div style="font-size:0.73rem;color:#38bdf8">${escapeZtHtml(s.echelon_status || "")}</div>
            </td>
            <td style="font-family:var(--mono)">
              封死 <strong>${s.sealed_count}</strong> / 炸 ${s.broken_count}
              <div style="font-size:0.73rem;color:var(--text-muted)">封板率 ${Number(s.seal_rate_pct || 0).toFixed(0)}% · 均分 ${Number(s.avg_score || 0).toFixed(1)}</div>
            </td>
            <td style="font-family:var(--mono);color:#fda4af">${formatZtMoneyCnyMn(s.total_seal_funds_mn)}</td>
            <td style="font-size:0.79rem;line-height:1.45">
              <div>🐉 龙头: <strong>${escapeZtHtml(s.dragon_name)}</strong> ｜ ⚡ 先锋: ${escapeZtHtml(s.vanguard_name)}</div>
              <div style="color:var(--text-muted)">${escapeZtHtml(s.review_comment || "")}</div>
            </td>
          </tr>
        `
          )
          .join("")
      : `<tr><td colspan="4" style="text-align:center;color:var(--text-muted)">暂无板块复盘数据</td></tr>`;
  }

  // 3. Strong / Divergence / Trap Boards
  renderZtReviewBoardCards("ztReviewStrongList", rep.early_strong_boards, "strong");
  renderZtReviewBoardCards("ztReviewDivergenceList", rep.divergence_reseal_boards, "div");
  renderZtReviewBoardCards("ztReviewTrapList", rep.trap_warning_boards, "trap");

  // 4. 7 Auto-Updating Scoring Strategies Table inside Review
  const stratBody = document.getElementById("ztReviewStrategiesBody");
  if (stratBody) {
    const sList = Array.isArray(strat.strategies) && strat.strategies.length
      ? strat.strategies
      : DEFAULT_ADAPTIVE_STRATEGY_STATE.strategies;
    stratBody.innerHTML = sList
      .map((s) => {
        const hasW = s.current_weight_pct !== null && s.current_weight_pct !== undefined;
        const delta = Number(s.weight_delta_pct || 0);
        const wHtml = hasW
          ? `<code>${Number(s.base_weight_pct || 0).toFixed(1)}%</code> → <strong style="color:#38bdf8">${Number(s.current_weight_pct).toFixed(1)}%</strong> (${delta >= 0 ? "+" : ""}${delta.toFixed(1)}%)`
          : `<span style="color:#fbbf24">${escapeZtHtml(s.active_params_text || "动态阈值门控")}</span>`;
        const icHtml =
          s.empirical_ic !== null && s.empirical_ic !== undefined
            ? `<span style="font-family:var(--mono)">IC ${Number(s.empirical_ic) >= 0 ? "+" : ""}${Number(s.empirical_ic).toFixed(3)} / 溢价差 ${Number(s.empirical_spread_pct || 0) >= 0 ? "+" : ""}${Number(s.empirical_spread_pct || 0).toFixed(2)}%</span>`
            : `<span style="color:var(--text-muted)">${escapeZtHtml(s.effectiveness_label || "先验基准")}</span>`;
        return `
          <tr>
            <td>
              <span class="zt-strat-code-badge">${escapeZtHtml(s.code)}</span>
              <strong style="color:#f8fafc">${escapeZtHtml(s.name)}</strong>
            </td>
            <td style="font-size:0.79rem;color:#cbd5e1">${escapeZtHtml(s.scoring_logic || "")}</td>
            <td style="font-family:var(--mono);font-size:0.8rem">${wHtml}</td>
            <td style="font-size:0.79rem">${icHtml}</td>
            <td style="font-size:0.79rem;color:#bae6fd">${escapeZtHtml(s.auto_update_logic || "")}</td>
            <td style="font-size:0.78rem;color:#a7f3d0">${escapeZtHtml(s.last_update_note || "基准生效中")}</td>
          </tr>
        `;
      })
      .join("");
  }

  // 5. Tomorrow Playbook & Markdown Report
  const pbList = document.getElementById("ztReviewPlaybookList");
  if (pbList && Array.isArray(rep.tomorrow_playbook) && rep.tomorrow_playbook.length) {
    pbList.innerHTML = rep.tomorrow_playbook.map((line) => `<li>${escapeZtHtml(line)}</li>`).join("");
  }

  setTxt("ztReviewGeneratedTime", `生成时间: ${rep.generated_at || "--"}`);
  setTxt("ztReviewMarkdownPre", rep.markdown_report || "");

  if (rep.adaptive_strategy) {
    renderZtAdaptiveStrategyCenter(rep.adaptive_strategy);
  }
}

async function loadLatestLimitUpReview(options = {}) {
  try {
    const res = await fetch("/api/limit-up/review", { cache: "no-store" });
    if (res.ok) {
      const rep = await res.json();
      renderZtReviewReport(rep);
    }
  } catch (_) {
    if (!options.silent) {
      renderZtAdaptiveStrategyCenter(latestAdaptiveStrategyState || DEFAULT_ADAPTIVE_STRATEGY_STATE);
    }
  }
}

async function runLimitUpReviewAnalysis(triggerBtn) {
  switchZtSubtab("review");
  const btnTop = document.getElementById("btnRunLimitUpReview");
  const btnSub = document.getElementById("btnRegenerateZtReview");
  const activeBtn = triggerBtn || btnTop;
  const origTop = btnTop ? btnTop.textContent : "📊 复盘分析";
  const origSub = btnSub ? btnSub.textContent : "📊 生成 / 更新最新复盘分析";

  if (btnTop) btnTop.textContent = "⏳ 正在执行全市场涨停复盘 & 策略校准...";
  if (btnSub) btnSub.textContent = "⏳ 正在生成深度复盘报告...";

  try {
    const sel = document.getElementById("ztSnapshotSelect");
    const snapQuery = sel && sel.value ? `&snapshot_id=${encodeURIComponent(sel.value)}` : "";
    const res = await fetch(`/api/limit-up/review?auto_calibrate=true${snapQuery}`, { method: "POST" });
    if (res.ok) {
      const rep = await res.json();
      renderZtReviewReport(rep);
      loadLimitUpSnapshotsOverview();
      if (btnTop) {
        btnTop.textContent = "✅ 复盘已输出并保存本地";
        setTimeout(() => {
          btnTop.textContent = origTop;
        }, 2800);
      }
      if (btnSub) {
        btnSub.textContent = "✅ 已更新最新复盘报告";
        setTimeout(() => {
          btnSub.textContent = origSub;
        }, 2800);
      }
      return;
    }
  } catch (_) {}

  if (activeBtn) {
    activeBtn.textContent = "⚠️ 请确认 ./quant.sh start 后端已运行";
    setTimeout(() => {
      if (btnTop) btnTop.textContent = origTop;
      if (btnSub) btnSub.textContent = origSub;
    }, 3000);
  }
}

const btnRunLimitUpReview = document.getElementById("btnRunLimitUpReview");
if (btnRunLimitUpReview) {
  btnRunLimitUpReview.addEventListener("click", () => runLimitUpReviewAnalysis(btnRunLimitUpReview));
}

const btnRegenerateZtReview = document.getElementById("btnRegenerateZtReview");
if (btnRegenerateZtReview) {
  btnRegenerateZtReview.addEventListener("click", () => runLimitUpReviewAnalysis(btnRegenerateZtReview));
}

const btnCopyZtReviewMd = document.getElementById("btnCopyZtReviewMd");
if (btnCopyZtReviewMd) {
  btnCopyZtReviewMd.addEventListener("click", async () => {
    const md = latestZtReviewReport?.markdown_report || document.getElementById("ztReviewMarkdownPre")?.textContent || "";
    if (!md) return;
    try {
      await navigator.clipboard.writeText(md);
      const orig = btnCopyZtReviewMd.textContent;
      btnCopyZtReviewMd.textContent = "✅ 已复制 Markdown";
      setTimeout(() => {
        btnCopyZtReviewMd.textContent = orig;
      }, 2200);
    } catch (_) {}
  });
}

const btnDownloadZtReviewMd = document.getElementById("btnDownloadZtReviewMd");
if (btnDownloadZtReviewMd) {
  btnDownloadZtReviewMd.addEventListener("click", () => {
    const md = latestZtReviewReport?.markdown_report || document.getElementById("ztReviewMarkdownPre")?.textContent || "";
    if (!md) return;
    const tDate = latestZtReviewReport?.trade_date || "latest";
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${tDate}_limit_up_review_analysis.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });
}

const btnJumpReviewToStrategy = document.getElementById("btnJumpReviewToStrategy");
if (btnJumpReviewToStrategy) {
  btnJumpReviewToStrategy.addEventListener("click", () => switchZtSubtab("strategy"));
}

const btnCalibrateZtStrategy = document.getElementById("btnCalibrateZtStrategy");
if (btnCalibrateZtStrategy) {
  btnCalibrateZtStrategy.addEventListener("click", async () => {
    const orig = btnCalibrateZtStrategy.textContent;
    btnCalibrateZtStrategy.textContent = "⏳ 正在根据T+1数据与情绪校准7大策略...";
    try {
      const res = await fetch("/api/limit-up/strategy/update", { method: "POST" });
      if (res.ok) {
        const out = await res.json();
        if (out.dashboard) applyLimitUpPayload(out.dashboard);
        if (out.strategy) renderZtAdaptiveStrategyCenter(out.strategy);
        btnCalibrateZtStrategy.textContent = `✅ 已校准至 ${out.strategy?.version || "新版本"}`;
        setTimeout(() => {
          btnCalibrateZtStrategy.textContent = orig;
        }, 2800);
        return;
      }
    } catch (_) {}
    btnCalibrateZtStrategy.textContent = "⚠️ 校准请求失败，请检查后端";
    setTimeout(() => {
      btnCalibrateZtStrategy.textContent = orig;
    }, 2800);
  });
}

const btnToggleZtAutoStrategy = document.getElementById("btnToggleZtAutoStrategy");
if (btnToggleZtAutoStrategy) {
  btnToggleZtAutoStrategy.addEventListener("click", async () => {
    const currentOn = (latestAdaptiveStrategyState?.auto_update_enabled ?? true) !== false;
    const nextEnabled = !currentOn;
    try {
      const res = await fetch(`/api/limit-up/strategy/toggle?enabled=${nextEnabled}`, { method: "POST" });
      if (res.ok) {
        const st = await res.json();
        renderZtAdaptiveStrategyCenter(st);
      }
    } catch (_) {}
  });
}

const btnResetZtStrategy = document.getElementById("btnResetZtStrategy");
if (btnResetZtStrategy) {
  btnResetZtStrategy.addEventListener("click", async () => {
    const orig = btnResetZtStrategy.textContent;
    btnResetZtStrategy.textContent = "⏳ 正在恢复先验基准...";
    try {
      const res = await fetch("/api/limit-up/strategy/reset", { method: "POST" });
      if (res.ok) {
        const out = await res.json();
        if (out.dashboard) applyLimitUpPayload(out.dashboard);
        if (out.strategy) renderZtAdaptiveStrategyCenter(out.strategy);
        btnResetZtStrategy.textContent = "✅ 已恢复 v1.0 基准权重";
        setTimeout(() => {
          btnResetZtStrategy.textContent = orig;
        }, 2500);
        return;
      }
    } catch (_) {}
    btnResetZtStrategy.textContent = orig;
  });
}

renderZtStrategyPillars(DEFAULT_STRATEGY_PILLARS);
renderZtAdaptiveStrategyCenter(DEFAULT_ADAPTIVE_STRATEGY_STATE);
startZtAutoRefreshLoop();

function syncViewFromHash() {
  if (LIMITUP_HASHES.has(window.location.hash)) {
    if (currentActiveView !== "limit-up") {
      switchView("limit-up", { updateHash: false, scrollTop: false });
    }
  } else if (ANALYTICS_HASHES.has(window.location.hash)) {
    if (currentActiveView !== "analytics") {
      switchView("analytics", { updateHash: false, scrollTop: false });
    }
  } else if (US_HASHES.has(window.location.hash)) {
    if (currentActiveView !== "us-trading") {
      switchView("us-trading", { updateHash: false, scrollTop: false });
    }
  } else if (TRADING_HASHES.has(window.location.hash)) {
    if (currentActiveView !== "trading") {
      switchView("trading", { updateHash: false, scrollTop: false });
    }
  } else if (window.location.hash === "#overview" || window.location.hash === "") {
    if (currentActiveView !== "overview") {
      switchView("overview", { updateHash: false, scrollTop: false });
    }
  }
}

if (LIMITUP_HASHES.has(window.location.hash)) {
  switchView("limit-up", { updateHash: false, scrollTop: false });
} else if (ANALYTICS_HASHES.has(window.location.hash)) {
  switchView("analytics", { updateHash: false, scrollTop: false });
} else if (US_HASHES.has(window.location.hash)) {
  switchView("us-trading", { updateHash: false, scrollTop: false });
} else if (TRADING_HASHES.has(window.location.hash)) {
  switchView("trading", { updateHash: false, scrollTop: false });
} else {
  switchView("overview", { updateHash: false, scrollTop: false });
}
window.addEventListener("hashchange", syncViewFromHash);

syncWithBackend();
syncLimitUpWithBackend({ force: false });
loadLimitUpSnapshotsOverview();
syncUsMarketWithBackend();
syncAnalyticsWithBackend();
