/* Interface locale de pronostics — données en direct, navigation par date,
   consultation d'un match ou de plusieurs. */

const pctFormat = new Intl.NumberFormat("fr-FR", {
  style: "percent",
  maximumFractionDigits: 1,
});
const numberFormat = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const intFormat = new Intl.NumberFormat("fr-FR");
const dateFormat = new Intl.DateTimeFormat("fr-FR", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});
const timeFormat = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
const shortDateFormat = new Intl.DateTimeFormat("fr-FR", { day: "2-digit", month: "2-digit" });

/* L'interface ne lit aucun fichier : toutes les données viennent de l'API
   locale de l'IA (http://127.0.0.1:8001). */
const API_BASE =
  new URLSearchParams(window.location.search).get("api") ||
  window.localStorage.getItem("pronostic-api") ||
  `${window.location.protocol}//${window.location.hostname}:8001`;

function api(path) {
  return `${API_BASE.replace(/\/$/, "")}${path}`;
}

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = {
  matches: [],
  live: [],
  nba: [],
  badges: { football: {}, nba: {} },
  dates: [],
  selectedDay: null,
  selected: -1,
  selectedIds: new Set(),
  selectMode: false,
  multi: false,
  meta: null,
  status: null,
  changes: [],
  showAllChanges: false,
  league: "",
  query: "",
  leagues: [],
  flags: {},
  view: "football",
  initialized: false,
  busy: false,
};

let lastListIndex = 0;
let pollTimer = null;
let clockTimer = null;

const detail = document.getElementById("detail");
const list = document.getElementById("list");
const empty = document.getElementById("empty");
const count = document.getElementById("count");
const today = document.getElementById("today");
const modelStatus = document.getElementById("model-status");
const modelVersion = document.getElementById("model-version");
const footMeta = document.getElementById("foot-meta");
const announcer = document.getElementById("announcer");

const liveDot = document.getElementById("live-dot");
const liveText = document.getElementById("live-text");
const liveDetail = document.getElementById("live-detail");
const refreshCountdown = document.getElementById("refresh-countdown");
const refreshButton = document.getElementById("refresh-now");

const dayPicker = document.getElementById("day-picker");
const dayChips = document.getElementById("day-chips");
const leagueFilter = document.getElementById("league-filter");
const searchInput = document.getElementById("search");
const toggleSelect = document.getElementById("toggle-select");
const bulkBar = document.getElementById("bulk-bar");
const bulkCount = document.getElementById("bulk-count");
const changesList = document.getElementById("changes-list");
const changesToggle = document.getElementById("changes-toggle");
const liveSection = document.getElementById("live-section");
const liveList = document.getElementById("live-list");
const liveCount = document.getElementById("live-count");
const nbaSection = document.getElementById("nba-section");
const nbaList = document.getElementById("nba-list");
const nbaCount = document.getElementById("nba-count");
const tabFootball = document.getElementById("tab-football");
const tabNba = document.getElementById("tab-nba");
const changesPanel = document.querySelector(".changes-panel");

const dialog = document.getElementById("sim-dialog");
const form = document.getElementById("sim-form");
const formError = document.getElementById("sim-error");
const leagueSelect = document.getElementById("sim-league");
const teamList = document.getElementById("team-list");
const submitButton = form.querySelector('button[type="submit"]');

/* ------------------------------------------------------------------ */
/* Utilitaires                                                         */
/* ------------------------------------------------------------------ */

function el(tag, options = {}) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text != null) node.textContent = options.text;
  if (options.attrs) {
    for (const [key, value] of Object.entries(options.attrs)) node.setAttribute(key, value);
  }
  if (options.style) {
    for (const [key, value] of Object.entries(options.style)) node.style.setProperty(key, value);
  }
  return node;
}

function percent(value) {
  return pctFormat.format(Number.isFinite(value) ? value : 0);
}

/** Intl insère une virgule décimale, refusée par CSS : on force le point. */
function widthPercent(value) {
  const safe = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  return `${(safe * 100).toFixed(2)}%`;
}

function scoreText(score) {
  return Array.isArray(score) ? `${score[0]} – ${score[1]}` : "—";
}

function shortLeague(name) {
  return String(name || "Compétition").split(" - ")[0];
}

function parseDay(iso) {
  const date = new Date(`${iso}T12:00:00`);
  return Number.isNaN(date.getTime()) ? new Date() : date;
}

function matchId(match) {
  return `${match.date}|${match.home_team}|${match.away_team}`;
}

/** Blason du club (ou drapeau national en repli), image locale. */
function badgeNode(team, kind = "football") {
  const groups = state.badges || {};
  const info = (groups[kind] || {})[team];
  if (info && info.file) {
    return el("img", {
      className: "badge",
      attrs: {
        src: info.file,
        alt: "",
        width: "20",
        height: "20",
        loading: "lazy",
        title: team,
      },
    });
  }
  if (kind === "football") {
    const country = state.flags[team] || {};
    const code = String(country.code || "");
    if (/^[A-Z]{2}$/.test(code)) {
      return el("img", {
        className: "flag",
        attrs: {
          src: `flags/${code.toLowerCase()}.svg`,
          alt: "",
          width: "18",
          height: "13",
          loading: "lazy",
          title: country.country || code,
        },
      });
    }
  }
  return null;
}

function teamNode(team, className = "", kind = "football") {
  const span = el("span", { className });
  const badge = badgeNode(team, kind);
  if (badge) span.append(badge, document.createTextNode(" "));
  span.append(document.createTextNode(team));
  return span;
}

function whenText(iso) {
  if (!iso || iso === "importé") return iso || "—";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : timeFormat.format(date);
}

function relativeText(iso) {
  if (!iso || iso === "importé") return "";
  const date = new Date(iso).getTime();
  if (!Number.isFinite(date)) return "";
  const minutes = Math.max(0, Math.round((Date.now() - date) / 60000));
  if (minutes < 1) return "à l’instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  const hours = Math.round(minutes / 60);
  return `il y a ${hours} h`;
}

function outcomeLabel(match, compact = false) {
  if (match.predicted_outcome === "draw") return "Match nul";
  if (match.predicted_outcome === "away_win") {
    return compact ? "Victoire extérieur" : `Victoire ${match.away_team}`;
  }
  return compact ? "Victoire domicile" : `Victoire ${match.home_team}`;
}

function topProbability(match) {
  return Math.max(match.home_win || 0, match.draw || 0, match.away_win || 0);
}

function recentlyChanged(match) {
  const threshold = Date.now() - 24 * 3600 * 1000;
  return state.changes.some((event) => {
    if (event.home !== match.home_team || event.away !== match.away_team) return false;
    const time = new Date(event.at).getTime();
    return Number.isFinite(time) && time >= threshold;
  });
}

/* ------------------------------------------------------------------ */
/* Bandeau de mise à jour automatique                                  */
/* ------------------------------------------------------------------ */

function renderLiveBar() {
  const status = state.status;
  if (!status) return;

  const lastReport = status.refresh && status.refresh.last_report;
  const liveProblem =
    !status.live_count && Boolean(status.live_error || status.live_stale);
  const failed =
    liveProblem || Boolean(lastReport && lastReport.ok === false && !status.live_count);
  liveDot.className = "live-dot " + (failed ? "is-error" : status.generated_at ? "is-live" : "is-stale");

  if (failed) {
    liveText.textContent = "Dernière vérification en échec";
  } else if (status.refresh && !status.refresh.enabled) {
    liveText.textContent = "Mise à jour manuelle";
  } else {
    liveText.textContent = "Mise à jour automatique active";
  }

  const pieces = [];
  if (status.live_count) {
    pieces.push(`${status.live_count} en direct (${whenText(status.live_updated_at)})`);
  }
  if (!status.live_count && (status.live_error || status.live_stale)) {
    pieces.push("flux direct indisponible");
  }
  if (status.nba_count) pieces.push(`${status.nba_count} NBA`);
  if (status.scout) {
    pieces.push(`${status.scout.teams_discovered} équipes découvertes`);
    if (status.scout.learned_games) pieces.push(`${status.scout.learned_games} résultats appris`);
  }
  if (status.generated_at) pieces.push(`données ${relativeText(status.generated_at)}`);
  if (status.last_check_at) pieces.push(`vérifié à ${whenText(status.last_check_at)}`);
  if (status.revision) pieces.push(`révision ${status.revision}`);
  pieces.push(`${intFormat.format(status.count || 0)} matchs à venir`);
  liveDetail.textContent = pieces.join(" · ");

  tickCountdown();
}

function tickCountdown() {
  const refresh = state.status && state.status.refresh;
  if (!refresh || !refresh.enabled || !refresh.next_run_at) {
    refreshCountdown.textContent = "";
    return;
  }
  const target = new Date(refresh.next_run_at).getTime();
  if (!Number.isFinite(target)) return;
  const seconds = Math.round((target - Date.now()) / 1000);
  if (seconds <= 0) {
    refreshCountdown.textContent = "vérification en cours…";
    return;
  }
  const minutes = Math.ceil(seconds / 60);
  refreshCountdown.textContent = `prochain contrôle dans ${minutes} min`;
}

/* ------------------------------------------------------------------ */
/* Matchs en direct                                                    */
/* ------------------------------------------------------------------ */

function signedDelta(value, before) {
  if (!Number.isFinite(value) || !Number.isFinite(before)) return "";
  const delta = (value - before) * 100;
  if (Math.abs(delta) < 0.05) return "≈ 0 pt";
  return `${delta > 0 ? "+" : ""}${delta.toFixed(1)} pt`;
}

function liveKey(match) {
  return `${match.date}|${match.home_team}|${match.away_team}`;
}

function findLiveFor(match) {
  return state.live.find((live) => liveKey(live) === liveKey(match)) || null;
}

function nbaStatus(game) {
  if (game.status === "LIVE") {
    const q = game.period ? `Q${game.period}` : "";
    return q + (game.clock ? ` ${game.clock}` : "");
  }
  if (game.status === "FINISHED") return "Final";
  const time = game.start_time ? new Date(game.start_time) : null;
  return time && !Number.isNaN(time.getTime()) ? timeFormat.format(time) : "À venir";
}

function renderNbaList() {
  nbaSection.hidden = state.view !== "nba" || state.nba.length === 0;
  nbaList.replaceChildren();
  if (state.nba.length === 0) return;

  const live = state.nba.filter((g) => g.status === "LIVE").length;
  nbaCount.textContent = `· ${state.nba.length}${live ? ` · ${live} en direct` : ""}`;

  for (const game of state.nba) {
    const card = el("button", {
      className: "live-card nba-card",
      attrs: { type: "button", "data-id": game.game_id || "" },
    });
    const top = el("span", { className: "live-card-top" });
    top.append(
      el("span", { className: "live-tag", text: "NBA" }),
      el("span", {
        className: `nba-status ${game.status === "LIVE" ? "is-live" : ""}`,
        text: nbaStatus(game),
      })
    );
    card.append(top);

    const teams = el("span", { className: "live-teams" });
    teams.append(
      teamNode(game.away_team, "", "nba"),
      el("span", {
        className: "live-score nba-score",
        text: ` ${game.away_score} – ${game.home_score} `,
      }),
      teamNode(game.home_team, "", "nba")
    );
    card.append(teams);
    card.append(
      el("span", {
        className: "match-comp",
        text: `${shortDateFormat.format(parseDay(game.date))} · ${game.venue || "NBA"}`,
      })
    );
    if (game.prediction) {
      const pred = game.prediction;
      card.append(
        el("span", {
          className: "match-inline",
          text: `Pronostic ${pred.predicted_winner} · ${pred.home_score} – ${pred.away_score} · ${percent(pred.home_win)} / ${percent(pred.away_win)}`,
        })
      );
    }

    card.addEventListener("click", () => {
      clearSelection();
      renderNbaDetail(game);
      detail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      announcer.textContent = `Match NBA : ${game.away_team} contre ${game.home_team}.`;
    });
    nbaList.append(card);
  }
}

function renderNbaDetail(game) {
  detail.replaceChildren();
  state.multi = false;
  state.nbaDetail = game.game_id;
  for (const item of list.children) {
    item.querySelector("button.match").setAttribute("aria-current", "false");
  }

  const head = el("header", { className: "detail-head" });
  head.append(
    el("p", { className: "comp", text: `NBA · ${dateFormat.format(parseDay(game.date))}` })
  );
  const title = el("h2", { className: "teams", attrs: { id: "detail-title" } });
  title.append(teamNode(game.away_team, "team away", "nba"));
  title.append(
    el("span", { className: "versus", text: "@", attrs: { "aria-hidden": "true" } }),
    el("span", { className: "sr-only", text: "chez" }),
    teamNode(game.home_team, "team home", "nba")
  );
  head.append(title);
  head.append(
    el("p", {
      className: "live-head",
    })
  );
  const line = head.querySelector(".live-head");
  line.append(
    el("span", {
      className: `live-badge ${game.status === "LIVE" ? "" : "nba-final"}`,
      text: game.status === "LIVE" ? "EN DIRECT" : game.status === "FINISHED" ? "TERMINÉ" : "À VENIR",
    }),
    el("span", { className: "live-detail-score", text: `${game.away_score} – ${game.home_score}` }),
    el("span", { className: "kickoff mono", text: nbaStatus(game) })
  );
  detail.append(head);

  if (game.prediction) {
    const pred = game.prediction;
    const predBlock = el("section", { className: "block" });
    predBlock.append(
      el("h3", {
        className: "block-title",
        text: pred.live ? "Projection en direct" : "Pronostic NBA",
      })
    );
    const predFacts = el("div", { className: "facts" });
    predFacts.append(
      fact("Score projeté", `${pred.home_score} – ${pred.away_score}`),
      fact("Vainqueur prédit", pred.predicted_winner),
      fact("Écart / total", `${pred.spread > 0 ? "+" : ""}${pred.spread} · ${pred.total_points} pts`),
      confidenceFact(pred)
    );
    predBlock.append(predFacts);

    const bar = el("div", {
      className: "stack",
      attrs: {
        role: "img",
        "aria-label": `Victoire ${game.home_team} ${percent(pred.home_win)}, victoire ${game.away_team} ${percent(pred.away_win)}`,
      },
      style: { marginTop: "14px" },
    });
    bar.append(
      el("i", { className: "seg-home", style: { width: widthPercent(pred.home_win) } }),
      el("i", { className: "seg-away", style: { width: widthPercent(pred.away_win) } })
    );
    predBlock.append(bar);
    const legend = el("dl", { className: "legend" });
    for (const [label, value] of [
      [`${game.home_team} gagne`, pred.home_win],
      [`${game.away_team} gagne`, pred.away_win],
    ]) {
      const box = el("div");
      box.append(el("dt", { text: label }), el("dd", { text: percent(value) }));
      legend.append(box);
    }
    legend.style.gridTemplateColumns = "repeat(2, minmax(0, 1fr))";
    predBlock.append(legend);
    predBlock.append(
      el("p", {
        className: "guidance",
        text: "Modèle distinct, entraîné sur les résultats NBA historiques. Pas de match nul au basketball : les probabilités se partagent entre les deux équipes.",
      })
    );
    detail.append(predBlock);
  }

  const block = el("section", { className: "block" });
  block.append(el("h3", { className: "block-title", text: "Évolution par quart-temps" }));
  const table = el("table", { className: "features-table" });
  const headRow = el("tr");
  for (const label of ["Équipe", "Q1", "Q2", "Q3", "Q4", "Total"]) {
    headRow.append(el("th", { attrs: { scope: "col" }, text: label }));
  }
  const thead = el("thead");
  thead.append(headRow);
  table.append(thead);
  const body = el("tbody");
  for (const [name, scores, total, badgeKind] of [
    [game.away_team, game.away_linescores || [], game.away_score, "nba"],
    [game.home_team, game.home_linescores || [], game.home_score, "nba"],
  ]) {
    const row = el("tr");
    const cell = el("td");
    cell.append(teamNode(name, "", badgeKind));
    row.append(cell);
    for (let i = 0; i < 4; i += 1) {
      row.append(el("td", { className: "mono", text: scores[i] != null ? String(scores[i]) : "–" }));
    }
    row.append(el("td", { className: "mono", text: String(total) }));
    body.append(row);
  }
  table.append(body);
  const wrap = el("div", { className: "table-wrap" });
  wrap.append(table);
  block.append(wrap);
  detail.append(block);

  const info = el("section", { className: "block" });
  info.append(el("h3", { className: "block-title", text: "Informations" }));
  const facts = el("div", { className: "facts" });
  facts.append(
    fact("Statut", game.status === "LIVE" ? nbaStatus(game) : game.status === "FINISHED" ? "Terminé" : "À venir"),
    fact("Salle", game.venue || "—"),
    fact("Bilan extérieur", game.away_record || "—"),
    fact("Bilan domicile", game.home_record || "—")
  );
  info.append(facts);
  info.append(
    el("p", {
      className: "nba-note",
      text: "Le pronostic NBA provient d'un modèle distinct, entraîné sur l'historique des résultats NBA. Il est indépendant du modèle football.",
    })
  );
  detail.append(info);
}

/** Matchs encore en direct : on écarte les terminés et les flux figés. */
function ongoingLive() {
  const cutoff = Date.now() - 5 * 60 * 1000;
  return state.live.filter((match) => {
    const live = match.live || {};
    if (live.finished || live.status === "FINISHED") return false;
    const updated = new Date(live.updated_at).getTime();
    return Number.isFinite(updated) && updated >= cutoff;
  });
}

function renderLiveList() {
  const ongoing = ongoingLive();
  liveSection.hidden = state.view !== "football" || ongoing.length === 0;
  liveList.replaceChildren();
  if (ongoing.length === 0) return;

  liveCount.textContent = `· ${ongoing.length}`;
  for (const match of ongoing) {
    const live = match.live || {};
    const score = live.score || [0, 0];
    const card = el("button", {
      className: "live-card",
      attrs: { type: "button", "data-id": match.fixture_id || "" },
    });

    const top = el("span", { className: "live-card-top" });
    top.append(
      el("span", { className: "live-tag", text: "● EN DIRECT" }),
      el("span", {
        className: "live-minute",
        text: `${live.minute || 0}' · ${whenText(live.updated_at)}`,
      })
    );
    card.append(top);

    const teams = el("span", { className: "live-teams" });
    teams.append(
      teamNode(match.home_team),
      el("span", { className: "live-score", text: ` ${score[0]} – ${score[1]}` }),
      teamNode(match.away_team)
    );
    card.append(teams);

    const probs = el("span", { className: "live-probs" });
    probs.append(
      el("span", { text: "1X2 " }),
      el("b", { text: percent(match.home_win) }),
      el("span", { text: "/" }),
      el("b", { text: percent(match.draw) }),
      el("span", { text: "/" }),
      el("b", { text: percent(match.away_win) })
    );
    card.append(probs);

    card.addEventListener("click", () => {
      clearSelection();
      for (const item of list.children) {
        item.querySelector("button.match").setAttribute("aria-current", "false");
      }
      renderLiveDetail(match);
      detail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      announcer.textContent = `Match en direct : ${match.home_team} contre ${match.away_team}.`;
    });
    liveList.append(card);
  }
}

async function loadLive() {
  try {
    const response = await fetch(api("/ui/live"));
    if (!response.ok) return;
    const payload = await readJson(response);
    state.live = payload.matches || [];
    renderLiveList();
    const before = state.status && (state.status.generated_at || state.status.revision);
    await loadStatus();
    const after = state.status && (state.status.generated_at || state.status.revision);
    const liveChanged = payload.updated_at && payload.updated_at !== window.lastLiveAt;
    window.lastLiveAt = payload.updated_at;

    if (state.selected >= 0 && !state.multi) {
      const selected = state.matches[state.selected];
      const live = selected ? findLiveFor(selected) : null;
      if (live) renderLiveDetail(live);
    }

    if (liveChanged && (!before || before === after)) {
      announcer.textContent = "Scores et statistiques en direct mis à jour.";
    }
  } catch {
    /* silencieux */
  }
}

function buildLiveGrid(match) {
  const grid = (match.live && match.live.score_grid) || [];
  if (!grid.length) return null;
  let max = 0;
  for (const row of grid) for (const value of row) max = Math.max(max, value);

  const wrap = el("div", { className: "grid-wrap" });
  const table = el("table", { className: "score-grid" });
  table.append(
    el("caption", {
      text: `Probabilité en % du score final. Lignes : buts de ${match.home_team}. Colonnes : buts de ${match.away_team}. Score actuel inclus.`,
    })
  );
  const head = el("thead");
  const headRow = el("tr");
  headRow.append(el("th", { attrs: { scope: "col" }, text: "" }));
  for (let j = 0; j < 6; j += 1) {
    headRow.append(el("th", { attrs: { scope: "col" }, text: String(j) }));
  }
  head.append(headRow);
  table.append(head);

  const body = el("tbody");
  grid.forEach((row, i) => {
    const tr = el("tr");
    tr.append(el("th", { attrs: { scope: "row" }, text: String(i) }));
    row.forEach((value, j) => {
      const ink = pickCellInk(max > 0 ? value / max : 0);
      const cell = el("td", {
        text: value.toFixed(1),
        attrs: { title: `${i} – ${j} : ${value.toFixed(1)} %` },
      });
      cell.style.backgroundColor = ink.background;
      cell.style.color = ink.color;
      if (i === j) cell.classList.add("draw-cell");
      tr.append(cell);
    });
    body.append(tr);
  });
  table.append(body);
  wrap.append(table);
  return wrap;
}

function liveMetrics(match) {
  const stats = (match.live && match.live.stats) || {};
  const rows = [
    ["Possession", "Ball Possession", "%"],
    ["Tirs", "Shots Total", ""],
    ["Tirs cadrés", "Shots On Goal", ""],
    ["Attaques dangereuses", "Dangerous Attacks", ""],
    ["Corners", "Corners", ""],
  ];
  const wrap = el("div", { className: "live-metrics" });
  for (const [label, key, suffix] of rows) {
    const values = stats[key];
    if (!values) continue;
    const home = Number(values[0]) || 0;
    const away = Number(values[1]) || 0;
    const total = home + away || 1;
    const box = el("div");
    const head = el("div", { className: "live-metric-head" });
    head.append(
      el("span", { text: label }),
      el("span", {
        text: `${home.toFixed(0)}${suffix} – ${away.toFixed(0)}${suffix}`,
      })
    );
    const bar = el("div", { className: "live-metric-bar", attrs: { "aria-hidden": "true" } });
    bar.append(
      el("i", { style: { width: widthPercent(home / total) } }),
      el("i", { style: { width: widthPercent(away / total) } })
    );
    box.append(head, bar);
    wrap.append(box);
  }
  return wrap;
}

function renderLiveDetail(match) {
  detail.replaceChildren();
  state.multi = false;
  state.nbaDetail = null;
  const live = match.live || {};
  const prematch = live.prematch || {};
  const score = live.score || [0, 0];

  const head = el("header", { className: "detail-head" });
  head.append(el("p", { className: "comp", text: match.league || "Compétition" }));

  const title = el("h2", { className: "teams", attrs: { id: "detail-title" } });
  title.append(
    teamNode(match.home_team, "team home"),
    el("span", { className: "versus", text: "vs", attrs: { "aria-hidden": "true" } }),
    el("span", { className: "sr-only", text: "contre" }),
    teamNode(match.away_team, "team away")
  );
  head.append(title);

  const liveLine = el("p", { className: "live-head" });
  liveLine.append(
    el("span", { className: "live-badge", text: live.finished ? "TERMINÉ" : "EN DIRECT" }),
    el("span", { className: "live-detail-score", text: `${score[0]} – ${score[1]}` }),
    el("span", {
      className: "kickoff mono",
      text: `${live.minute || 0}' · ${live.period || ""} · données ${whenText(live.updated_at)}`,
    })
  );
  head.append(liveLine);
  detail.append(head);

  /* Probabilités en direct vs avant-match */
  const block = el("section", { className: "block" });
  block.append(el("h3", { className: "block-title", text: "Probabilités en direct" }));

  const compare = el("div", { className: "live-compare" });
  const entries = [
    ["Victoire domicile", match.home_win, prematch.home_win],
    ["Match nul", match.draw, prematch.draw],
    ["Victoire extérieur", match.away_win, prematch.away_win],
  ];
  for (const [label, value, before] of entries) {
    const box = el("div");
    const delta = signedDelta(value, before);
    box.append(
      el("span", { text: label }),
      el("strong", { text: percent(value) }),
      el("small", {
        className: delta.startsWith("+") ? "delta-pos" : delta.startsWith("-") ? "delta-neg" : "",
        text: `${delta} vs avant-match`,
      })
    );
    compare.append(box);
  }
  block.append(compare);

  const stack = el("div", {
    className: "stack",
    attrs: { role: "img", "aria-label": `Probabilités en direct : ${percent(match.home_win)}, ${percent(match.draw)}, ${percent(match.away_win)}` },
    style: { marginTop: "14px" },
  });
  stack.append(
    el("i", { className: "seg-home", style: { width: widthPercent(match.home_win) } }),
    el("i", { className: "seg-draw", style: { width: widthPercent(match.draw) } }),
    el("i", { className: "seg-away", style: { width: widthPercent(match.away_win) } })
  );
  block.append(stack);
  detail.append(block);

  /* Lecture en direct */
  const factsBlock = el("section", { className: "block" });
  factsBlock.append(el("h3", { className: "block-title", text: "Lecture en direct" }));
  const facts = el("div", { className: "facts" });
  const goals = live.goals_remaining || [0, 0];
  const projected = live.projected_score || [0, 0];
  facts.append(
    fact("Score projeté", `${projected[0].toFixed(2)} – ${projected[1].toFixed(2)}`),
    fact("Buts restants attendus", `${goals[0].toFixed(2)} – ${goals[1].toFixed(2)}`),
    fact("Résultat prédit", outcomeLabel(match)),
    confidenceFact(match)
  );
  factsBlock.append(facts);
  factsBlock.append(
    el("p", {
      className: "guidance",
      text: "Calcul en direct : buts attendus avant coup d’envoi ramenés au temps restant, ajustés par les tirs et attaques dangereuses observés, puis score actuel intégré. Ce n’est pas un modèle entraîné sur du live.",
    })
  );
  detail.append(factsBlock);
  detail.append(buildReportBlock(match));
  detail.append(buildBettingBlock(match));

  /* Statistiques du match */
  const statsBlock = el("section", { className: "block" });
  statsBlock.append(el("h3", { className: "block-title", text: "Statistiques du match" }));
  statsBlock.append(liveMetrics(match));
  detail.append(statsBlock);

  /* Grille des scores finaux */
  const grid = buildLiveGrid(match);
  if (grid) {
    const gridBlock = el("section", { className: "block" });
    gridBlock.append(el("h3", { className: "block-title", text: "Probabilité du score final" }));
    gridBlock.append(grid);
    detail.append(gridBlock);
  }

  /* Événements */
  const events = live.events || [];
  if (events.length) {
    const eventsBlock = el("section", { className: "block" });
    eventsBlock.append(el("h3", { className: "block-title", text: "Faits de match" }));
    const ul = el("ul", { className: "live-events" });
    for (const event of events) {
      const li = el("li");
      li.append(
        el("span", { className: "minute", text: `${event.minute ?? "–"}'` }),
        el("span", {
          text: `${event.type || "ÉVÉNEMENT"}${event.player ? ` · ${event.player}` : ""}${event.team ? ` (${event.team === "home" ? match.home_team : match.away_team})` : ""}${event.score ? ` · ${event.score}` : ""}`,
        })
      );
      ul.append(li);
    }
    eventsBlock.append(ul);
    detail.append(eventsBlock);
  }

  /* Retour au pronostic d'avant-match */
  const backBlock = el("section", { className: "block" });
  const back = el("button", {
    className: "btn btn-inline",
    attrs: { type: "button" },
    text: "Voir le pronostic avant coup d’envoi",
  });
  back.addEventListener("click", () => {
    const index = state.matches.findIndex((m) => liveKey(m) === liveKey(match));
    if (index >= 0) selectMatch(index);
    else renderDetail(match);
  });
  backBlock.append(back);
  detail.append(backBlock);
}

async function manualRefresh() {
  if (state.busy) return;
  state.busy = true;
  refreshButton.disabled = true;
  refreshButton.textContent = "Vérification…";
  liveText.textContent = "Vérification des données en cours…";
  try {
    const response = await fetch(api("/ui/refresh"), { method: "POST" });
    const payload = await readJson(response);
    if (!response.ok) {
      liveText.textContent = payload.error || "Échec de la vérification.";
      return;
    }
    if (payload.changed) {
      announcer.textContent = `Pronostics mis à jour : ${payload.revised_matches || 0} matchs révisés, ${payload.new_matches || 0} nouveaux.`;
    } else {
      announcer.textContent = "Aucun changement détecté.";
    }
    await Promise.all([
      loadStatus(),
      loadChanges(),
      loadLive(),
      loadNba(),
      loadMatches({ keepSelection: true }),
    ]);
  } catch (error) {
    liveText.textContent = `Serveur injoignable : ${error.message}`;
  } finally {
    state.busy = false;
    refreshButton.disabled = false;
    refreshButton.textContent = "Actualiser maintenant";
  }
}

/* ------------------------------------------------------------------ */
/* Dates et filtres                                                    */
/* ------------------------------------------------------------------ */

function chipLabel(day, index, dates) {
  const todayIso = new Date().toLocaleDateString("sv-SE");
  const tomorrow = new Date(Date.now() + 86400000).toLocaleDateString("sv-SE");
  if (day === todayIso) return "Aujourd’hui";
  if (day === tomorrow) return "Demain";
  if (index === dates.length - 1) return `J+${dates.length - 1}`;
  return shortDateFormat.format(parseDay(day));
}

function renderDates() {
  dayChips.replaceChildren();
  const dates = state.dates;
  const todayIso = new Date().toLocaleDateString("sv-SE");

  dates.forEach((entry, index) => {
    const chip = el("button", {
      className: "chip",
      attrs: {
        type: "button",
        "aria-pressed": String(entry.date === state.selectedDay),
        title: `${entry.count} match${entry.count > 1 ? "s" : ""} le ${dateFormat.format(parseDay(entry.date))}`,
      },
      text: `${chipLabel(entry.date, index, dates)} (${entry.count})`,
    });
    chip.addEventListener("click", () => setDay(entry.date));
    dayChips.append(chip);
  });

  const all = el("button", {
    className: "chip",
    attrs: { type: "button", "aria-pressed": String(!state.selectedDay) },
    text: `Tous les jours (${dates.reduce((sum, d) => sum + d.count, 0)})`,
  });
  all.addEventListener("click", () => setDay(""));
  dayChips.append(all);

  dayPicker.value = state.selectedDay || todayIso;
}

function setDay(day) {
  state.selectedDay = day || null;
  state.selected = -1;
  state.multi = false;
  updateUrl();
  loadMatches();
}

function shiftDay(direction) {
  const days = state.dates.map((d) => d.date);
  const current = days.indexOf(state.selectedDay);
  let next = current + direction;
  if (next < 0) next = 0;
  if (next >= days.length) next = days.length - 1;
  if (days[next]) setDay(days[next]);
}

function renderLeagueOptions() {
  const current = leagueFilter.value;
  leagueFilter.replaceChildren(el("option", { text: "Toutes les compétitions", attrs: { value: "" } }));
  const leagues = new Set(state.leagues || []);
  for (const league of Array.from(leagues).sort()) {
    leagueFilter.append(el("option", { text: league, attrs: { value: league } }));
  }
  if (leagueFilter.querySelector(`option[value="${CSS.escape(current)}"]`)) {
    leagueFilter.value = current;
  }

  const selectedLeague = leagueSelect.value;
  leagueSelect.replaceChildren(el("option", { text: "Déduire du modèle", attrs: { value: "" } }));
  for (const league of Array.from(leagues).sort()) {
    leagueSelect.append(el("option", { text: league, attrs: { value: league } }));
  }
  leagueSelect.value = selectedLeague;
}

/* ------------------------------------------------------------------ */
/* Liste des matchs                                                    */
/* ------------------------------------------------------------------ */

function buildMatchRow(match, index) {
  const id = matchId(match);
  const isSelected = state.selectedIds.has(id);

  const item = el("li", { className: "match-item" });
  if (isSelected) item.classList.add("is-selected");

  const check = el("button", {
    className: "match-check",
    attrs: {
      type: "button",
      role: "checkbox",
      "aria-checked": String(isSelected),
      "aria-label": `Sélectionner ${match.home_team} contre ${match.away_team}`,
      "data-id": id,
    },
  });
  check.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleMatchSelection(id);
  });

  const button = el("button", {
    className: "match",
    attrs: {
      type: "button",
      "data-index": String(index),
      "aria-label": `${match.home_team} contre ${match.away_team}, ${shortLeague(
        match.league
      )}, ${outcomeLabel(match, true)} ${percent(topProbability(match))}, buts attendus ${
        numberFormat.format(match.expected_home_goals || 0)
      } à ${numberFormat.format(match.expected_away_goals || 0)}`,
    },
  });

  button.append(el("span", { className: "match-comp", text: shortLeague(match.league) }));

  const teams = el("span", { className: "match-teams" });
  teams.append(teamNode(match.home_team, "t"), teamNode(match.away_team, "t"));
  button.append(teams);

  const outcome = el("span", { className: "match-out" });
  outcome.append(
    el("span", { className: `dot seg-${String(match.predicted_outcome).replace("_win", "")}` }),
    el("span", { text: outcomeLabel(match, true) }),
    el("span", { className: "mono", text: percent(topProbability(match)) })
  );
  button.append(outcome);

  const inline = el("span", { className: "match-inline" });
  inline.append(
    el("span", {
      className: "mono",
      text: `λ ${numberFormat.format(match.expected_home_goals || 0)} – ${numberFormat.format(
        match.expected_away_goals || 0
      )}`,
    }),
    el("span", {
      className: `dot ${match.confidence_level === "élevée" ? "conf-good-dot" : ""}`,
      attrs: {
        title: `Confiance ${match.confidence_level || "inconnue"}`,
        "aria-label": `Confiance ${match.confidence_level || "inconnue"}`,
      },
    })
  );
  if (match.revision > 1 || recentlyChanged(match)) {
    inline.append(el("span", { className: "match-flag", text: "modifié" }));
  }
  button.append(inline);

  const bar = el("span", { className: "match-bar", attrs: { "aria-hidden": "true" } });
  bar.append(
    el("i", { className: "seg-home", style: { width: widthPercent(match.home_win) } }),
    el("i", { className: "seg-draw", style: { width: widthPercent(match.draw) } }),
    el("i", { className: "seg-away", style: { width: widthPercent(match.away_win) } })
  );
  button.append(bar);

  item.append(check, button);
  return item;
}

function setView(view, options = {}) {
  state.view = view === "nba" ? "nba" : "football";
  tabFootball.setAttribute("aria-pressed", String(state.view === "football"));
  tabNba.setAttribute("aria-pressed", String(state.view === "nba"));
  document.getElementById("rail-title").textContent =
    state.view === "nba" ? "Matchs NBA" : "Matchs";

  liveSection.hidden = state.view !== "football" || ongoingLive().length === 0;
  list.hidden = state.view !== "football";
  empty.hidden = state.view !== "football";
  nbaSection.hidden = state.view !== "nba";
  if (changesPanel) changesPanel.hidden = state.view !== "football";

  const url = new URL(window.location.href);
  if (state.view === "nba") {
    url.searchParams.set("view", "nba");
    url.searchParams.delete("home");
    url.searchParams.delete("away");
  } else {
    url.searchParams.delete("view");
  }
  window.history.replaceState({}, "", url);

  if (options.render !== false) {
    if (state.view === "nba") {
      if (state.nba.length) renderNbaDetail(state.nba[0]);
      else renderDetail(null);
    } else if (state.matches.length) {
      selectMatch(lastListIndex >= 0 ? lastListIndex : 0);
    }
  }
  announcer.textContent =
    state.view === "nba" ? "Vue NBA affichée." : "Vue football affichée.";
}

function renderList() {
  list.replaceChildren();
  state.matches.forEach((match, index) => list.append(buildMatchRow(match, index)));

  const n = state.matches.length;
  count.textContent = n === 0 ? "aucun match" : `${n} match${n > 1 ? "s" : ""}`;
  empty.hidden = state.view !== "football" || n > 0;
  liveSection.hidden = state.view !== "football" || ongoingLive().length === 0;
  list.hidden = state.view !== "football" || n === 0;
  renderBulkBar();
}

/* ------------------------------------------------------------------ */
/* Sélection multiple                                                  */
/* ------------------------------------------------------------------ */

function toggleMatchSelection(id) {
  if (state.selectedIds.has(id)) state.selectedIds.delete(id);
  else state.selectedIds.add(id);
  renderList();
}

function renderBulkBar() {
  const n = state.selectedIds.size;
  bulkBar.hidden = !state.selectMode;
  bulkCount.textContent = `${n} sélectionné${n > 1 ? "s" : ""}`;
  toggleSelect.setAttribute("aria-pressed", String(state.selectMode));
  toggleSelect.textContent = state.selectMode ? "Mode sélection activé" : "Sélectionner";
}

function toggleSelectMode() {
  state.selectMode = !state.selectMode;
  document.body.classList.toggle("select-mode", state.selectMode);
  if (!state.selectMode) {
    state.selectedIds.clear();
    state.multi = false;
  }
  renderList();
  if (state.multi) renderMultiDetail();
  else if (state.selected >= 0) selectMatch(state.selected);
}

function clearSelection() {
  state.selectedIds.clear();
  state.multi = false;
  document.body.classList.remove("select-mode");
  state.selectMode = false;
  for (const item of list.children) {
    const button = item.querySelector("button.match");
    if (button) button.setAttribute("aria-current", "false");
  }
  state.selected = -1;
  renderBulkBar();
}

/* ------------------------------------------------------------------ */
/* Détail d'un match                                                   */
/* ------------------------------------------------------------------ */

function fact(label, value) {
  const box = el("div", { className: "fact" });
  box.append(
    el("span", { className: "fact-k", text: label }),
    el("span", { className: "fact-v mono", text: value })
  );
  return box;
}

function confidenceFact(match) {
  const score = Math.round((match.confidence_score || 0) * 100);
  const tone =
    match.confidence_level === "élevée"
      ? "conf-good"
      : match.confidence_level === "faible"
        ? "conf-bad"
        : "conf-warn";

  const box = el("div", { className: "fact" });
  box.append(el("span", { className: "fact-k", text: "Confiance des données" }));

  const value = el("span", { className: "fact-v" });
  value.append(
    el("span", { className: tone, text: match.confidence_level || "inconnue" }),
    el("span", { className: "mono", text: ` ${score}/100`, style: { fontSize: "0.78rem" } })
  );
  box.append(value);

  const meter = el("div", {
    className: "meter",
    attrs: {
      role: "img",
      "aria-label": `Confiance ${score} sur 100, niveau ${match.confidence_level || "inconnu"}`,
    },
  });
  meter.append(el("i", { style: { width: `${score}%` } }));
  box.append(meter);
  return box;
}

function poisson(k, lambda) {
  if (!Number.isFinite(lambda) || lambda <= 0) return k === 0 ? 1 : 0;
  let logFactorial = 0;
  for (let i = 2; i <= k; i += 1) logFactorial += Math.log(i);
  return Math.exp(-lambda + k * Math.log(lambda) - logFactorial);
}

/** Choisit la couleur de texte la plus lisible sur la teinte calculée. */
function pickCellInk(intensity) {
  const alpha = Math.max(0, Math.min(1, intensity)) * 0.85;
  const channel = (paper, ink) => paper * (1 - alpha) + ink * alpha;
  const toLinear = (value) => {
    const c = value / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const luminance =
    0.2126 * toLinear(channel(238, 13)) +
    0.7152 * toLinear(channel(241, 21)) +
    0.0722 * toLinear(channel(236, 18));
  const contrastWhite = 1.05 / (luminance + 0.05);
  const contrastInk = (luminance + 0.05) / 0.058;
  return {
    background: `rgba(13, 21, 18, ${alpha.toFixed(3)})`,
    color: contrastWhite > contrastInk ? "#ffffff" : "#0d1512",
  };
}

function buildScoreGrid(match) {
  const maxGoals = 5;
  const matrix = [];
  let maxProbability = 0;

  for (let i = 0; i <= maxGoals; i += 1) {
    matrix[i] = [];
    for (let j = 0; j <= maxGoals; j += 1) {
      const p = poisson(i, match.expected_home_goals) * poisson(j, match.expected_away_goals);
      matrix[i][j] = p;
      if (p > maxProbability) maxProbability = p;
    }
  }

  const wrap = el("div", { className: "grid-wrap" });
  const table = el("table", { className: "score-grid" });
  table.append(
    el("caption", {
      text: `Probabilité en % de chaque score. Lignes : buts de ${match.home_team}. Colonnes : buts de ${match.away_team}.`,
    })
  );

  const head = el("thead");
  const headRow = el("tr");
  headRow.append(el("th", { attrs: { scope: "col" }, text: "" }));
  for (let j = 0; j <= maxGoals; j += 1) {
    headRow.append(el("th", { attrs: { scope: "col" }, text: String(j) }));
  }
  head.append(headRow);
  table.append(head);

  const body = el("tbody");
  for (let i = 0; i <= maxGoals; i += 1) {
    const row = el("tr");
    row.append(el("th", { attrs: { scope: "row" }, text: String(i) }));
    for (let j = 0; j <= maxGoals; j += 1) {
      const probability = matrix[i][j];
      const intensity = maxProbability > 0 ? probability / maxProbability : 0;
      const ink = pickCellInk(intensity);
      const cell = el("td", {
        text: (probability * 100).toFixed(1),
        attrs: { title: `${i} – ${j} : ${percent(probability)}` },
      });
      cell.style.backgroundColor = ink.background;
      cell.style.color = ink.color;
      if (i === j) cell.classList.add("draw-cell");
      row.append(cell);
    }
    body.append(row);
  }
  table.append(body);
  wrap.append(table);
  return wrap;
}

function buildCompareTable(match) {
  const home = match.home_stats || {};
  const away = match.away_stats || {};
  const table = el("table", { className: "compare" });
  table.append(
    el("caption", {
      text: `Statistiques utilisées : ${home.played || 0} matchs pour ${match.home_team}, ${away.played || 0} pour ${match.away_team}.`,
    })
  );

  const head = el("thead");
  const headRow = el("tr");
  headRow.append(el("th", { attrs: { scope: "col" }, text: "" }));
  for (const team of [match.home_team, match.away_team]) {
    const th = el("th", { attrs: { scope: "col" } });
    th.append(teamNode(team));
    headRow.append(th);
  }
  head.append(headRow);
  table.append(head);

  const formPoints = (stats) => (stats.form ? stats.form.points : 0);
  const split = (scored, conceded) =>
    `${numberFormat.format(scored || 0)} / ${numberFormat.format(conceded || 0)}`;

  const rows = [
    ["Matchs joués", String(home.played || 0), String(away.played || 0)],
    ["Classement Elo", String(Math.round(home.elo || 0)), String(Math.round(away.elo || 0))],
    [
      "Buts marqués / match",
      numberFormat.format(home.avg_scored || 0),
      numberFormat.format(away.avg_scored || 0),
    ],
    [
      "Buts encaissés / match",
      numberFormat.format(home.avg_conceded || 0),
      numberFormat.format(away.avg_conceded || 0),
    ],
    [
      "Forme (5 derniers)",
      `${numberFormat.format(formPoints(home))} pt`,
      `${numberFormat.format(formPoints(away))} pt`,
    ],
    [
      "À domicile (pour / contre)",
      split(home.home_avg_scored, home.home_avg_conceded),
      split(away.home_avg_scored, away.home_avg_conceded),
    ],
    [
      "À l’extérieur (pour / contre)",
      split(home.away_avg_scored, home.away_avg_conceded),
      split(away.away_avg_scored, away.away_avg_conceded),
    ],
  ];

  const body = el("tbody");
  for (const [label, homeValue, awayValue] of rows) {
    const row = el("tr");
    row.append(
      el("td", { text: label }),
      el("td", { className: "mono", text: homeValue }),
      el("td", { className: "mono", text: awayValue })
    );
    body.append(row);
  }
  table.append(body);
  return table;
}

function buildBreakdownTable(match) {
  const table = el("table", { className: "features-table" });
  table.append(el("caption", { text: "Trois lectures des probabilités, puis leur pondération finale." }));
  const head = el("thead");
  const headRow = el("tr");
  for (const label of ["Méthode", "Victoire domicile", "Match nul", "Victoire extérieur"]) {
    headRow.append(el("th", { attrs: { scope: "col" }, text: label }));
  }
  head.append(headRow);
  table.append(head);

  const rows = [
    ["Poisson", match.poisson_home_win, match.poisson_draw, match.poisson_away_win],
    ["Forêt calibrée", match.classifier_home_win, match.classifier_draw, match.classifier_away_win],
    ["Probabilité finale", match.home_win, match.draw, match.away_win],
  ];
  const body = el("tbody");
  for (const [label, a, b, c] of rows) {
    const row = el("tr");
    row.append(
      el("td", { text: label }),
      el("td", { className: "mono", text: percent(a) }),
      el("td", { className: "mono", text: percent(b) }),
      el("td", { className: "mono", text: percent(c) })
    );
    body.append(row);
  }
  table.append(body);
  const wrap = el("div", { className: "table-wrap" });
  wrap.append(table);
  return wrap;
}

function buildFeaturesTable(match) {
  const names = match.feature_names;
  const home = match.features_home;
  const away = match.features_away;
  if (!Array.isArray(names) || !Array.isArray(home) || !Array.isArray(away)) {
    const note = el("p", {
      className: "guidance",
      text: "Les valeurs détaillées des variables ne sont pas présentes dans cette sauvegarde. Relance un rafraîchissement pour les obtenir.",
    });
    return note;
  }

  const table = el("table", { className: "features-table" });
  table.append(
    el("caption", {
      text: `Les ${names.length} variables du modèle V2, calculées pour ${match.home_team} (attaque) et ${match.away_team}. Les lignes 1 à 26 s'inversent pour la prédiction de l'équipe extérieure.`,
    })
  );
  const head = el("thead");
  const headRow = el("tr");
  headRow.append(
    el("th", { attrs: { scope: "col" }, text: "#" }),
    el("th", { attrs: { scope: "col" }, text: "Variable" }),
    el("th", { attrs: { scope: "col" }, text: match.home_team }),
    el("th", { attrs: { scope: "col" }, text: match.away_team })
  );
  head.append(headRow);
  table.append(head);

  const body = el("tbody");
  names.forEach((name, index) => {
    const row = el("tr");
    row.append(
      el("td", { className: "mono", text: String(index) }),
      el("td", { text: name }),
      el("td", { className: "mono", text: numberFormat.format(home[index] || 0) }),
      el("td", { className: "mono", text: numberFormat.format(away[index] || 0) })
    );
    body.append(row);
  });
  table.append(body);
  const wrap = el("div", { className: "table-wrap" });
  wrap.append(table);
  return wrap;
}

function deltaText(change) {
  const before = change.before;
  const after = change.after;
  if (typeof before === "number" && typeof after === "number") {
    const digits = Math.abs(after) >= 1 ? 2 : 3;
    return `${before.toFixed(digits)} → ${after.toFixed(digits)}`;
  }
  return `${before} → ${after}`;
}

function buildRevisionPanel(match, events = []) {
  if (!Array.isArray(events) || events.length === 0) return null;

  const block = el("section", { className: "block" });
  block.append(el("h3", { className: "block-title", text: "Historique des révisions" }));
  const listEl = el("ul", { className: "revision-list" });
  for (const event of events.slice(0, 8)) {
    const li = el("li");
    li.append(
      el("span", { className: "revision-when", text: `${whenText(event.at)} · ${event.type}` })
    );
    if (event.changes && event.changes.length) {
      const changes = el("ul", { className: "revision-changes" });
      for (const change of event.changes.slice(0, 6)) {
        changes.append(el("li", { text: `${change.label} : ${deltaText(change)}` }));
      }
      li.append(changes);
    } else {
      li.append(el("p", { className: "guidance", text: "Nouveau match ajouté au calendrier." }));
    }
    listEl.append(li);
  }
  block.append(listEl);
  return block;
}

function bettingParams(match, odds = {}) {
  const params = new URLSearchParams({ home: match.home_team, away: match.away_team });
  if (match.league) params.set("league", match.league);
  for (const [key, value] of Object.entries(odds)) {
    if (value && Number(value) > 1) params.set(`odds_${key}`, value);
  }
  return params;
}

function renderBettingPayload(container, payload) {
  container.replaceChildren();
  if (!payload || !payload.markets) {
    container.textContent = "Analyse indisponible.";
    return;
  }

  const table = el("table", { className: "betting-table" });
  table.append(
    el("caption", {
      text: "Cote équitable = 1 / probabilité du modèle. Compare-la avec la cote affichée par ton bookmaker.",
    })
  );
  const head = el("tr");
  for (const label of ["Marché", "Probabilité", "Cote équitable", "Cote saisie", "Écart", "Mise Kelly"]) {
    head.append(el("th", { attrs: { scope: "col" }, text: label }));
  }
  const thead = el("thead");
  thead.append(head);
  table.append(thead);

  const evaluated = new Map((payload.evaluated || []).map((item) => [item.key, item]));
  const body = el("tbody");
  for (const item of payload.markets.slice(0, 16)) {
    const row = el("tr");
    const offer = evaluated.get(item.key);
    row.append(
      el("td", { text: item.label }),
      el("td", { className: "mono", text: percent(item.probability) }),
      el("td", { className: "mono", text: item.fair_odds ? item.fair_odds.toFixed(2) : "—" }),
      el("td", {
        className: "mono",
        text: offer ? offer.offered_odds.toFixed(2) : "—",
      })
    );
    const edgeCell = el("td", { className: "mono" });
    if (offer) {
      edgeCell.textContent = `${offer.edge > 0 ? "+" : ""}${(offer.edge * 100).toFixed(1)} %`;
      edgeCell.classList.add(offer.edge > 0.02 ? "value-pos" : "value-neg");
    } else {
      edgeCell.textContent = "—";
    }
    row.append(edgeCell);
    row.append(
      el("td", {
        className: "mono",
        text: offer ? `${(offer.kelly_fraction * 100).toFixed(1)} %` : "—",
      })
    );
    body.append(row);
  }
  table.append(body);
  container.append(table);

  if (payload.bookmaker_margin != null) {
    container.append(
      el("p", {
        className: "grid-hint",
        text: `Marge du bookmaker sur le 1X2 : ${payload.bookmaker_margin.toFixed(1)} %. Plus elle est élevée, moins les cotes sont avantageuses.`,
      })
    );
  }

  const reasons = el("ul", { className: "betting-reason" });
  for (const factor of payload.reasoning || []) {
    const li = el("li");
    li.append(
      el("b", { text: factor.factor }),
      el("span", { text: factor.reading }),
      el("i", { text: `${factor.direction} · ${(factor.weight * 100).toFixed(0)}%` })
    );
    reasons.append(li);
  }
  container.append(el("h4", { className: "block-title", text: "Raisonnement de l'IA", style: { marginTop: "18px" } }), reasons);
  container.append(el("p", { className: "betting-note", text: payload.disclaimer || "" }));
}

function renderReportPayload(container, report) {
  container.replaceChildren();
  if (!report) {
    container.textContent = "Analyse indisponible.";
    return;
  }

  container.append(el("p", { className: "report-summary", text: report.summary }));

  const grid = el("div", { className: "report-grid" });
  const cards = [];

  const keyCard = el("div", { className: "report-card" });
  keyCard.append(el("h4", { text: "Points clés" }));
  const keyList = el("ul");
  for (const item of report.key_points || []) {
    keyList.append(
      el("li", { text: `${item.factor} : ${item.reading} (${item.direction})` })
    );
  }
  keyCard.append(keyList);
  cards.push(keyCard);

  const strengthCard = el("div", { className: "report-card" });
  strengthCard.append(el("h4", { text: "Forces et faiblesses" }));
  const strengthList = el("ul");
  for (const [label, values] of [
    [`Forces ${report.home_team}`, (report.strengths?.home || []).map((v) => `${v} (domicile)`)],
    [`Forces ${report.away_team}`, (report.strengths?.away || []).map((v) => `${v} (extérieur)`)],
    ["Points de vigilance", report.weaknesses || []],
  ]) {
    if (values.length) strengthList.append(el("li", { text: `${label} : ${values.join(", ")}` }));
  }
  strengthCard.append(strengthList);
  cards.push(strengthCard);

  const momentum = report.momentum || {};
  if (momentum.available) {
    const momentumCard = el("div", { className: "report-card" });
    momentumCard.append(el("h4", { text: `Momentum — ${momentum.label}` }));
    const ul = el("ul", { className: "event-list" });
    for (const signal of momentum.signals || []) {
      const li = el("li");
      li.append(
        el("span", { className: "event-time", text: signal.label }),
        el("span", { text: `${signal.home.toFixed(0)} % / ${signal.away.toFixed(0)} %` })
      );
      ul.append(li);
    }
    momentumCard.append(ul);
    cards.push(momentumCard);
  }

  const scenarioCard = el("div", { className: "report-card" });
  scenarioCard.append(el("h4", { text: "Scénarios" }));
  const scenarioList = el("ol");
  for (const scenario of report.scenarios || []) {
    scenarioList.append(
      el("li", { text: `${scenario.title} : ${scenario.reading}` })
    );
  }
  scenarioCard.append(scenarioList);
  cards.push(scenarioCard);

  if ((report.events || []).length) {
    const eventsCard = el("div", { className: "report-card" });
    eventsCard.append(el("h4", { text: "Événements du match" }));
    const eventsList = el("ul", { className: "event-list" });
    for (const event of report.events) {
      const li = el("li");
      li.append(
        el("span", { className: "event-time", text: event.minute != null ? `${event.minute}'` : "—" }),
        el("span", {
          text: `${event.type}${event.team ? " · " + event.team : ""}${event.detail ? " · " + event.detail : ""}${event.score ? " · " + event.score : ""}`,
        })
      );
      eventsList.append(li);
    }
    eventsCard.append(eventsList);
    cards.push(eventsCard);
  }

  for (const card of cards) grid.append(card);
  container.append(grid);
  container.append(el("p", { className: "report-note", text: report.note || "" }));
}

function buildReportBlock(match) {
  const section = el("section", { className: "block" });
  section.append(el("h3", { className: "block-title", text: "Analyse Events IA" }));
  const details = el("details", { className: "report-details" });
  details.append(
    el("summary", {
      text: "Récit, points clés, momentum, événements et scénarios",
    })
  );
  const content = el("div", { className: "report-content", text: "Analyse en cours…" });
  details.append(content);
  section.append(details);

  const params = bettingParams(match);
  fetch(api(`/ui/report?${params.toString()}`))
    .then((response) => (response.ok ? response.json() : null))
    .then((report) => {
      if (report) renderReportPayload(content, report);
      else content.textContent = "Analyse indisponible.";
    })
    .catch(() => {
      content.textContent = "API IA injoignable.";
    });

  return section;
}

function buildBettingBlock(match) {
  const section = el("section", { className: "block" });
  section.append(el("h3", { className: "block-title", text: "Lecture paris & raisonnement" }));

  const details = el("details", { className: "betting-details" });
  details.append(
    el("summary", { text: "Voir les marchés, les cotes équitables et le raisonnement" })
  );
  const content = el("div", { className: "betting-content" });
  const form = el("form", { className: "betting-form" });
  const inputs = {};
  for (const [key, label] of [["1", "Cote 1"], ["X", "Cote X"], ["2", "Cote 2"]]) {
    const field = el("div");
    const input = el("input", {
      attrs: {
        type: "number",
        step: "0.01",
        min: "1.01",
        inputmode: "decimal",
        placeholder: "—",
        "aria-label": label,
      },
    });
    inputs[key] = input;
    field.append(el("label", { text: label }), input);
    form.append(field);
  }
  const button = el("button", {
    className: "btn btn-inline",
    attrs: { type: "submit" },
    text: "Évaluer les cotes",
  });
  const buttonField = el("div");
  buttonField.style.alignSelf = "end";
  buttonField.append(button);
  form.append(buttonField);

  const results = el("div", { className: "betting-results", text: "Analyse en cours…" });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const params = bettingParams(match, {
      "1": inputs["1"].value,
      X: inputs.X.value,
      "2": inputs["2"].value,
    });
    try {
      const response = await fetch(api(`/ui/betting?${params.toString()}`));
      const payload = await readJson(response);
      if (!response.ok) {
        results.textContent = payload.error || "Analyse indisponible.";
        return;
      }
      renderBettingPayload(results, payload);
    } catch {
      results.textContent = "API IA injoignable.";
    }
  });

  content.append(form, results);
  details.append(content);
  section.append(details);

  const params = bettingParams(match);
  fetch(api(`/ui/betting?${params.toString()}`))
    .then((response) => (response.ok ? response.json() : null))
    .then((payload) => {
      if (payload) renderBettingPayload(results, payload);
    })
    .catch(() => {
      results.textContent = "Analyse indisponible.";
    });

  return section;
}

function renderDetail(match, options = {}) {
  detail.replaceChildren();
  state.multi = false;
  state.nbaDetail = null;

  if (!match) {
    detail.append(
      el("h2", { className: "sr-only", text: "Aucun match", attrs: { id: "detail-title" } }),
      el("p", {
        className: "placeholder",
        text: "Aucun match à afficher. Lance un rafraîchissement ou choisis une autre date.",
      })
    );
    return;
  }

  if (options.simulated) {
    const banner = el("div", { className: "sim-banner" });
    banner.append(el("span", { text: "Match simulé à la demande." }));
    const back = el("button", {
      className: "btn btn-inline",
      attrs: { type: "button" },
      text: "Revenir aux matchs du jour",
    });
    back.addEventListener("click", () => selectMatch(lastListIndex >= 0 ? lastListIndex : 0));
    banner.append(back);
    detail.append(banner);
  }

  const head = el("header", { className: "detail-head" });
  head.append(el("p", { className: "comp", text: match.league || "Compétition" }));

  const title = el("h2", { className: "teams", attrs: { id: "detail-title" } });
  title.append(
    teamNode(match.home_team, "team home"),
    el("span", { className: "versus", text: "vs", attrs: { "aria-hidden": "true" } }),
    el("span", { className: "sr-only", text: "contre" }),
    teamNode(match.away_team, "team away")
  );
  head.append(title);

  const kickoff = el("p", { className: "kickoff mono" });
  kickoff.append(
    el("span", { text: match.date ? dateFormat.format(parseDay(match.date)) : "Match simulé" }),
    el("span", { text: " · score probable " }),
    el("span", { text: scoreText(match.most_likely_score) })
  );
  if (match.updated_at) {
    kickoff.append(el("span", { text: ` · mis à jour à ${whenText(match.updated_at)}` }));
  }
  head.append(kickoff);
  detail.append(head);

  /* Probabilités 1X2 */
  const probs = el("section", { className: "block" });
  probs.append(el("h3", { className: "block-title", text: "Probabilités de résultat" }));
  const stack = el("div", {
    className: "stack",
    attrs: {
      role: "img",
      "aria-label": `Victoire ${match.home_team} ${percent(match.home_win)}, match nul ${percent(
        match.draw
      )}, victoire ${match.away_team} ${percent(match.away_win)}`,
    },
  });
  stack.append(
    el("i", { className: "seg-home", style: { width: widthPercent(match.home_win) } }),
    el("i", { className: "seg-draw", style: { width: widthPercent(match.draw) } }),
    el("i", { className: "seg-away", style: { width: widthPercent(match.away_win) } })
  );
  probs.append(stack);

  const legend = el("dl", { className: "legend" });
  const entries = [
    ["home", `Victoire ${match.home_team}`, match.home_win],
    ["draw", "Match nul", match.draw],
    ["away", `Victoire ${match.away_team}`, match.away_win],
  ];
  for (const [kind, label, value] of entries) {
    const box = el("div");
    const term = el("dt");
    term.append(
      el("span", { className: `dot seg-${kind}` }),
      el("span", { className: "legend-label", text: label })
    );
    box.append(term, el("dd", { text: percent(value) }));
    legend.append(box);
  }
  probs.append(legend);
  detail.append(probs);

  /* Grille des scores */
  const gridBlock = el("section", { className: "block" });
  gridBlock.append(el("h3", { className: "block-title", text: "Probabilité de chaque score" }));
  gridBlock.append(buildScoreGrid(match));
  gridBlock.append(
    el("p", {
      className: "grid-hint",
      text: "Le score 1 – 1 est souvent le plus probable : c’est le sommet mathématique de la distribution, pas une prédiction ferme.",
    })
  );
  detail.append(gridBlock);

  /* Chiffres clés */
  const factsBlock = el("section", { className: "block" });
  factsBlock.append(el("h3", { className: "block-title", text: "Lecture du match" }));
  const facts = el("div", { className: "facts" });
  facts.append(
    fact(
      "Buts attendus",
      `${numberFormat.format(match.expected_home_goals)} – ${numberFormat.format(
        match.expected_away_goals
      )}`
    ),
    fact("Résultat prédit", outcomeLabel(match)),
    fact("Score si ce résultat", scoreText(match.conditional_score)),
    confidenceFact(match)
  );
  factsBlock.append(facts);
  detail.append(factsBlock);
  detail.append(buildReportBlock(match));
  detail.append(buildBettingBlock(match));

  /* Décomposition du modèle */
  const breakdown = el("section", { className: "block" });
  breakdown.append(el("h3", { className: "block-title", text: "Décomposition du modèle" }));
  breakdown.append(buildBreakdownTable(match));
  detail.append(breakdown);

  /* Toutes les variables */
  const featuresBlock = el("section", { className: "block" });
  featuresBlock.append(el("h3", { className: "block-title", text: "Toutes les variables utilisées" }));
  featuresBlock.append(buildFeaturesTable(match));
  detail.append(featuresBlock);

  /* Statistiques comparées */
  const statsBlock = el("section", { className: "block" });
  statsBlock.append(el("h3", { className: "block-title", text: "Statistiques comparées" }));
  statsBlock.append(buildCompareTable(match));
  detail.append(statsBlock);

  /* Révisions : l'historique précis de cette affiche, chargé à la demande. */
  const params = new URLSearchParams({
    home: match.home_team,
    away: match.away_team,
  });
  fetch(api(`/ui/history?${params.toString()}`))
    .then((response) => (response.ok ? response.json() : null))
    .then((payload) => {
      if (!payload || !payload.events || payload.events.length === 0) return;
      if (state.multi || state.selected < 0) return;
      const current = state.matches[state.selected];
      if (!current || matchId(current) !== matchId(match)) return;
      const revisions = buildRevisionPanel(match, payload.events);
      if (revisions) {
        revisions.classList.add("revisions-panel");
        detail.append(revisions);
      }
    })
    .catch(() => {});
}

/* ------------------------------------------------------------------ */
/* Comparaison de plusieurs matchs                                     */
/* ------------------------------------------------------------------ */

function renderMultiDetail() {
  const selected = state.matches.filter((m) => state.selectedIds.has(matchId(m)));
  if (selected.length === 0) {
    state.multi = false;
    selectMatch(lastListIndex >= 0 ? lastListIndex : 0);
    return;
  }

  detail.replaceChildren();
  state.multi = true;
  for (const item of list.children) {
    item.querySelector("button.match").setAttribute("aria-current", "false");
  }
  state.selected = -1;

  const head = el("header", { className: "detail-head" });
  head.append(
    el("p", { className: "comp", text: "Consultation multiple" }),
    el("h2", {
      className: "teams",
      attrs: { id: "detail-title" },
      text: `${selected.length} matchs sélectionnés`,
    })
  );
  detail.append(head);

  const banner = el("div", { className: "sim-banner" });
  banner.append(
    el("span", {
      text: "Chaque match est recalculé dès que les données changent. Le détail reste accessible pour chacun.",
    })
  );
  const back = el("button", {
    className: "btn btn-inline",
    attrs: { type: "button" },
    text: "Retour au match détaillé",
  });
  back.addEventListener("click", () => {
    state.multi = false;
    selectMatch(lastListIndex >= 0 ? lastListIndex : 0);
  });
  banner.append(back);
  detail.append(banner);

  const section = el("section", { className: "block" });
  section.append(el("h3", { className: "block-title", text: "Comparaison" }));
  const grid = el("div", { className: "multi-grid" });

  for (const match of selected) {
    const card = el("div", { className: "multi-card" });
    const cardTitle = el("h4");
    cardTitle.append(
      teamNode(match.home_team),
      document.createTextNode(" — "),
      teamNode(match.away_team)
    );
    card.append(
      cardTitle,
      el("span", { className: "comp", text: `${shortLeague(match.league)} · ${match.date || "—"}` })
    );

    const bar = el("span", { className: "match-bar", attrs: { "aria-hidden": "true" } });
    bar.append(
      el("i", { className: "seg-home", style: { width: widthPercent(match.home_win) } }),
      el("i", { className: "seg-draw", style: { width: widthPercent(match.draw) } }),
      el("i", { className: "seg-away", style: { width: widthPercent(match.away_win) } })
    );
    card.append(bar);

    const dl = el("dl");
    const rows = [
      ["1", percent(match.home_win)],
      ["X", percent(match.draw)],
      ["2", percent(match.away_win)],
      ["Buts attendus", `${numberFormat.format(match.expected_home_goals)} – ${numberFormat.format(match.expected_away_goals)}`],
      ["Résultat", outcomeLabel(match, true)],
      ["Score", scoreText(match.conditional_score)],
      ["Confiance", match.confidence_level || "—"],
    ];
    for (const [label, value] of rows) {
      dl.append(el("dt", { text: label }), el("dd", { text: value }));
    }
    card.append(dl);

    const open = el("button", {
      className: "btn btn-inline",
      attrs: { type: "button" },
      text: "Voir le détail",
      style: { marginTop: "12px" },
    });
    const index = state.matches.findIndex((m) => matchId(m) === matchId(match));
    open.addEventListener("click", () => selectMatch(index));
    card.append(open);
    grid.append(card);
  }

  section.append(grid);
  detail.append(section);
  announcer.textContent = `${selected.length} matchs affichés en comparaison.`;
}

/* ------------------------------------------------------------------ */
/* Sélection et URL                                                    */
/* ------------------------------------------------------------------ */

function updateUrl(match = null) {
  const url = new URL(window.location.href);
  if (state.selectedDay) url.searchParams.set("date", state.selectedDay);
  else url.searchParams.delete("date");
  if (match) {
    url.searchParams.set("home", match.home_team);
    url.searchParams.set("away", match.away_team);
  } else {
    url.searchParams.delete("home");
    url.searchParams.delete("away");
  }
  window.history.replaceState({}, "", url);
}

function selectMatch(index, options = {}) {
  if (index < 0 || index >= state.matches.length) return;
  state.selected = index;
  state.multi = false;
  lastListIndex = index;

  for (const item of list.children) {
    const button = item.querySelector("button.match");
    button.setAttribute("aria-current", String(Number(button.dataset.index) === index));
  }

  state.nbaDetail = null;
  const match = state.matches[index];
  const live = options.simulated ? null : findLiveFor(match);
  if (live) renderLiveDetail(live);
  else renderDetail(match, options);
  updateUrl(options.simulated ? null : match);
  announcer.textContent = `Match sélectionné : ${match.home_team} contre ${match.away_team}.`;

  if (options.scroll && window.matchMedia("(max-width: 920px)").matches) {
    detail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }
}

/* ------------------------------------------------------------------ */
/* Journal des modifications                                           */
/* ------------------------------------------------------------------ */

function renderChanges() {
  changesList.replaceChildren();
  const events = state.showAllChanges ? state.changes : state.changes.slice(0, 4);
  if (events.length === 0) {
    changesList.append(
      el("li", { text: "Aucune modification depuis la dernière vérification." })
    );
  }
  for (const event of events) {
    const li = el("li");
    const summary = el("span", { className: "change-team" });
    summary.textContent = `${event.home} — ${event.away}`;
    li.append(summary, el("span", { className: "change-when", text: `${whenText(event.at)} · ${event.type}` }));

    if (event.changes && event.changes.length) {
      const change = event.changes[0];
      li.append(el("span", { text: `${change.label} : ${deltaText(change)}` }));
      if (event.changes.length > 1) {
        li.append(el("span", { text: ` +${event.changes.length - 1} autre(s)` }));
      }
    }
    changesList.append(li);
  }
  changesToggle.textContent = state.showAllChanges ? "Réduire" : "Voir tout";
  changesToggle.setAttribute("aria-expanded", String(state.showAllChanges));
}

/* ------------------------------------------------------------------ */
/* Chargement des données                                              */
/* ------------------------------------------------------------------ */

function applyMeta(meta) {
  if (!meta) return;
  state.meta = meta;
  const matchesUsed = meta.matches_used
    ? `${intFormat.format(meta.matches_used)} matchs`
    : "";
  const teams = meta.teams ? `${meta.teams} équipes` : "";
  modelStatus.textContent = [matchesUsed, teams].filter(Boolean).join(" · ") || "modèle chargé";
  modelVersion.textContent = `v${meta.version || "?"}`;
  footMeta.textContent = [
    `modèle v${meta.version || "?"}`,
    matchesUsed,
    teams,
    meta.calibrated ? "probabilités calibrées" : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

async function loadMeta() {
  try {
    const response = await fetch(api("/ui/meta"));
    if (response.ok) applyMeta(await readJson(response));
  } catch {
    /* silencieux : la page reste utilisable sans méta */
  }
}

async function loadFlags() {
  try {
    const response = await fetch(api("/ui/flags"));
    if (!response.ok) return;
    state.flags = (await readJson(response)).flags || {};
  } catch {
    state.flags = {};
  }
}

async function loadBadges() {
  try {
    const response = await fetch(api("/ui/badges"));
    if (!response.ok) return;
    state.badges = (await readJson(response)).badges || { football: {}, nba: {} };
  } catch {
    /* les drapeaux servent de repli */
  }
}

async function loadNba() {
  try {
    const response = await fetch(api("/ui/nba"));
    if (!response.ok) return;
    const payload = await readJson(response);
    const previous = window.lastNbaAt;
    state.nba = payload.games || [];
    window.lastNbaAt = payload.updated_at;
    renderNbaList();
    if (state.nbaDetail && previous && previous !== payload.updated_at) {
      const game = state.nba.find((g) => g.game_id === state.nbaDetail);
      if (game) renderNbaDetail(game);
    }
  } catch {
    /* silencieux */
  }
}

async function loadTeams() {
  try {
    const response = await fetch(api("/ui/teams"));
    if (!response.ok) return;
    const payload = await readJson(response);
    for (const team of payload.teams || []) {
      teamList.append(el("option", { attrs: { value: team } }));
    }
  } catch {
    /* silencieux */
  }
}

async function loadStatus() {
  try {
    const response = await fetch(api("/ui/status"));
    if (!response.ok) return;
    state.status = await readJson(response);
    renderLiveBar();
  } catch {
    liveText.textContent = "API IA injoignable — lance lancer_api.bat (port 8001)";
    liveDot.className = "live-dot is-error";
  }
}

async function loadChanges() {
  try {
    const response = await fetch(api("/ui/changes?limit=60"));
    if (!response.ok) return;
    state.changes = (await readJson(response)).changes || [];
    renderChanges();
  } catch {
    /* silencieux */
  }
}

async function loadMatches(options = {}) {
  const params = new URLSearchParams();
  if (state.selectedDay) params.set("date", state.selectedDay);
  else if (state.initialized) params.set("date", "all");
  if (state.league) params.set("league", state.league);
  if (state.query) params.set("q", state.query);

  try {
    const response = await fetch(api(`/ui/matches?${params.toString()}`));
    const payload = await readJson(response);

    if (!response.ok) {
      empty.hidden = false;
      empty.textContent = payload.error || "Pronostics indisponibles.";
      list.hidden = true;
      count.textContent = "indisponible";
      detail.replaceChildren(
        el("p", { className: "placeholder", text: payload.fix || "Lance un rafraîchissement." })
      );
      return;
    }

    state.matches = payload.matches || [];
    state.dates = payload.dates || [];
    state.leagues = payload.leagues || state.leagues;
    if (!state.initialized) {
      if (!state.selectedDay && payload.date) state.selectedDay = payload.date;
      state.initialized = true;
    }
    renderDates();
    renderLeagueOptions();
    renderList();

    const wanted = new URLSearchParams(window.location.search);
    if (state.multi) {
      renderMultiDetail();
      return;
    }

    if (options.keepSelection && state.selected >= 0 && state.selected < state.matches.length) {
      selectMatch(state.selected);
      return;
    }

    let index = 0;
    const home = wanted.get("home");
    const away = wanted.get("away");
    if (home && away) {
      const found = state.matches.findIndex(
        (m) => m.home_team === home && m.away_team === away
      );
      if (found >= 0) index = found;
    }
    if (state.matches.length === 0) renderDetail(null);
    else selectMatch(index);
  } catch (error) {
    empty.hidden = false;
    empty.textContent = "API IA injoignable : lance lancer_api.bat (port 8001).";
    detail.replaceChildren(
      el("p", {
        className: "placeholder",
        text: "L'interface attend l'API locale. Elle se reconnectera automatiquement dès qu'elle répond.",
      })
    );
  }
}

async function poll() {
  if (state.busy) {
    schedulePoll();
    return;
  }
  const before = state.status && (state.status.generated_at || state.status.revision);
  await Promise.all([loadLive(), loadNba()]);
  const after = state.status && (state.status.generated_at || state.status.revision);
  if (before && after && before !== after) {
    await loadChanges();
    await loadMatches({ keepSelection: true });
    announcer.textContent = "Les pronostics ont été mis à jour automatiquement.";
  }
  schedulePoll();
}

function schedulePoll() {
  window.clearTimeout(pollTimer);
  pollTimer = window.setTimeout(poll, state.live.length > 0 ? 15000 : 60000);
}

/* ------------------------------------------------------------------ */
/* Événements                                                          */
/* ------------------------------------------------------------------ */

list.addEventListener("click", (event) => {
  const button = event.target.closest("button.match");
  if (!button) return;
  selectMatch(Number(button.dataset.index), { scroll: true });
});

list.addEventListener("keydown", (event) => {
  const keys = ["ArrowDown", "ArrowUp", "Home", "End"];
  if (!keys.includes(event.key) || state.matches.length === 0) return;
  event.preventDefault();

  let next = state.selected;
  if (event.key === "ArrowDown") next = Math.min(state.selected + 1, state.matches.length - 1);
  if (event.key === "ArrowUp") next = Math.max(state.selected - 1, 0);
  if (event.key === "Home") next = 0;
  if (event.key === "End") next = state.matches.length - 1;

  const target = list.children[next]?.querySelector("button.match");
  if (target) {
    target.focus();
    selectMatch(next);
  }
});

dayPicker.addEventListener("change", () => setDay(dayPicker.value));
document.getElementById("day-prev").addEventListener("click", () => shiftDay(-1));
document.getElementById("day-next").addEventListener("click", () => shiftDay(1));
refreshButton.addEventListener("click", manualRefresh);
toggleSelect.addEventListener("click", toggleSelectMode);
tabFootball.addEventListener("click", () => setView("football"));
tabNba.addEventListener("click", () => setView("nba"));

document.getElementById("bulk-compare").addEventListener("click", renderMultiDetail);
document.getElementById("bulk-clear").addEventListener("click", () => {
  clearSelection();
  selectMatch(lastListIndex >= 0 ? lastListIndex : 0);
});

changesToggle.addEventListener("click", () => {
  state.showAllChanges = !state.showAllChanges;
  renderChanges();
});

let searchTimer = null;
searchInput.addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    state.query = searchInput.value.trim();
    state.selected = -1;
    loadMatches();
  }, 250);
});

leagueFilter.addEventListener("change", () => {
  state.league = leagueFilter.value;
  state.selected = -1;
  loadMatches();
});

document.getElementById("open-sim").addEventListener("click", () => {
  formError.hidden = true;
  dialog.showModal();
  document.getElementById("sim-home").focus();
});

for (const id of ["close-sim", "cancel-sim"]) {
  document.getElementById(id).addEventListener("click", () => dialog.close());
}

dialog.addEventListener("click", (event) => {
  if (event.target === dialog) dialog.close();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  formError.hidden = true;

  const home = form.elements.home.value.trim();
  const away = form.elements.away.value.trim();
  const league = form.elements.league.value;

  if (!home || !away) {
    formError.textContent = "Renseigne les deux équipes avant de lancer la prédiction.";
    formError.hidden = false;
    return;
  }

  submitButton.disabled = true;
  submitButton.textContent = "Calcul…";
  const params = new URLSearchParams({ home, away });
  if (league) params.set("league", league);

  try {
    const response = await fetch(api(`/ui/predict?${params.toString()}`));
    const payload = await readJson(response);

    if (!response.ok) {
      let message = payload.error || "Prédiction impossible.";
      if (payload.suggestions) {
        const hints = Object.entries(payload.suggestions)
          .filter(([, values]) => values.length > 0)
          .map(([name, values]) => `${name} → ${values.join(", ")}`);
        if (hints.length > 0) message += ` Essaye : ${hints.join(" ; ")}.`;
      }
      if (payload.fix) message += ` ${payload.fix}`;
      formError.textContent = message;
      formError.hidden = false;
      return;
    }

    dialog.close();
    clearSelection();
    renderDetail(payload, { simulated: true });
    updateUrl(null);
    announcer.textContent = `Match simulé : ${payload.home_team} contre ${payload.away_team}.`;
    detail.focus({ preventScroll: true });
    if (window.matchMedia("(max-width: 920px)").matches) {
      detail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
    }
  } catch (error) {
    formError.textContent = `Serveur injoignable : ${error.message}.`;
    formError.hidden = false;
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Prédire";
  }
});

/* ------------------------------------------------------------------ */
/* Démarrage                                                           */
/* ------------------------------------------------------------------ */

async function boot() {
  const params = new URLSearchParams(window.location.search);
  const dateParam = params.get("date");
  if (dateParam && dateParam !== "all") state.selectedDay = dateParam;
  else if (dateParam === "all") state.initialized = true;
  if (params.get("view") === "nba") state.view = "nba";

  await Promise.all([
    loadStatus(),
    loadMeta(),
    loadFlags(),
    loadBadges(),
    loadChanges(),
    loadLive(),
    loadNba(),
  ]);
  await loadMatches();
  await loadTeams();
  setView(state.view, { render: false });

  today.textContent = dateFormat.format(new Date());
  clockTimer = window.setInterval(tickCountdown, 1000);
  schedulePoll();

  if (!state.status) {
    let tries = 0;
    const retry = window.setInterval(async () => {
      tries += 1;
      await Promise.all([
        loadStatus(),
        loadMeta(),
        loadFlags(),
        loadBadges(),
        loadChanges(),
        loadLive(),
        loadNba(),
      ]);
      await loadMatches();
      if (state.status || tries >= 8) window.clearInterval(retry);
    }, 4000);
  }
}

boot();
