/* Interface locale de pronostics — logique d'affichage. */

const pctFormat = new Intl.NumberFormat("fr-FR", {
  style: "percent",
  maximumFractionDigits: 1,
});

const numberFormat = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const dateFormat = new Intl.DateTimeFormat("fr-FR", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = {
  matches: [],
  selected: -1,
  leagues: [],
  meta: null,
};

let lastListIndex = 0;

const detail = document.getElementById("detail");
const list = document.getElementById("list");
const empty = document.getElementById("empty");
const count = document.getElementById("count");
const today = document.getElementById("today");
const modelStatus = document.getElementById("model-status");
const modelVersion = document.getElementById("model-version");
const footMeta = document.getElementById("foot-meta");
const announcer = document.getElementById("announcer");

const dialog = document.getElementById("sim-dialog");
const form = document.getElementById("sim-form");
const formError = document.getElementById("sim-error");
const leagueSelect = document.getElementById("sim-league");
const teamList = document.getElementById("team-list");
const submitButton = form.querySelector('button[type="submit"]');

/* ------------------------------------------------------------------ */
/* Petits utilitaires DOM                                              */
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

/** Largeur CSS valide : Intl insère une virgule décimale, refusée par CSS. */
function widthPercent(value) {
  const safe = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  return `${(safe * 100).toFixed(2)}%`;
}

function scoreText(score) {
  return `${score[0]} – ${score[1]}`;
}

function shortLeague(name) {
  return String(name || "Compétition").split(" - ")[0];
}

function parseDay(iso) {
  // Midi local : évite tout décalage de fuseau sur la date affichée.
  const date = new Date(`${iso}T12:00:00`);
  return Number.isNaN(date.getTime()) ? new Date() : date;
}

/* ------------------------------------------------------------------ */
/* Liste des matchs                                                    */
/* ------------------------------------------------------------------ */

function outcomeLabel(match, compact = false) {
  if (match.predicted_outcome === "draw") return "Match nul";
  if (match.predicted_outcome === "away_win") {
    return compact ? "Victoire extérieur" : `Victoire ${match.away_team}`;
  }
  return compact ? "Victoire domicile" : `Victoire ${match.home_team}`;
}

function topProbability(match) {
  return Math.max(match.home_win, match.draw, match.away_win);
}

function buildMatchRow(match, index) {
  const button = el("button", {
    className: "match",
    attrs: {
      type: "button",
      "data-index": String(index),
      "aria-label": `${match.home_team} contre ${match.away_team}, ${shortLeague(
        match.league
      )}, ${outcomeLabel(match, true)} ${percent(topProbability(match))}`,
    },
  });

  button.append(el("span", { className: "match-comp", text: shortLeague(match.league) }));

  const teams = el("span", { className: "match-teams" });
  teams.append(
    el("span", { className: "t", text: match.home_team }),
    el("span", { className: "t", text: match.away_team })
  );
  button.append(teams);

  const outcome = el("span", { className: "match-out" });
  outcome.append(
    el("span", { className: `dot seg-${match.predicted_outcome.replace("_win", "")}` }),
    el("span", { text: outcomeLabel(match, true) }),
    el("span", { className: "mono", text: percent(topProbability(match)) })
  );
  button.append(outcome);

  const bar = el("span", { className: "match-bar", attrs: { "aria-hidden": "true" } });
  bar.append(
    el("i", { className: "seg-home", style: { width: widthPercent(match.home_win) } }),
    el("i", { className: "seg-draw", style: { width: widthPercent(match.draw) } }),
    el("i", { className: "seg-away", style: { width: widthPercent(match.away_win) } })
  );
  button.append(bar);

  const item = el("li");
  item.append(button);
  return item;
}

function renderList() {
  list.replaceChildren();
  state.matches.forEach((match, index) => list.append(buildMatchRow(match, index)));

  const n = state.matches.length;
  count.textContent = n === 0 ? "aucun match" : `${n} match${n > 1 ? "s" : ""}`;
  empty.hidden = n > 0;
  list.hidden = n === 0;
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
  const score = Math.round(match.confidence_score * 100);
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
    el("span", { className: tone, text: match.confidence_level }),
    el("span", { className: "mono", text: ` ${score}/100`, style: { fontSize: "0.78rem" } })
  );
  box.append(value);

  const meter = el("div", {
    className: "meter",
    attrs: {
      role: "img",
      "aria-label": `Confiance ${score} sur 100, niveau ${match.confidence_level}`,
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
  const home = match.home_stats;
  const away = match.away_stats;

  const table = el("table", { className: "compare" });
  table.append(
    el("caption", {
      text: `Statistiques utilisées : ${home.played} matchs pour ${match.home_team}, ${away.played} pour ${match.away_team}.`,
    })
  );

  const head = el("thead");
  const headRow = el("tr");
  headRow.append(
    el("th", { attrs: { scope: "col" }, text: "" }),
    el("th", { attrs: { scope: "col" }, text: match.home_team }),
    el("th", { attrs: { scope: "col" }, text: match.away_team })
  );
  head.append(headRow);
  table.append(head);

  const formPoints = (stats) => (stats.form ? stats.form.points : 0);
  const split = (scored, conceded) => `${numberFormat.format(scored)} / ${numberFormat.format(conceded)}`;

  const rows = [
    ["Matchs joués", String(home.played), String(away.played)],
    ["Classement Elo", String(Math.round(home.elo)), String(Math.round(away.elo))],
    ["Buts marqués / match", numberFormat.format(home.avg_scored), numberFormat.format(away.avg_scored)],
    [
      "Buts encaissés / match",
      numberFormat.format(home.avg_conceded),
      numberFormat.format(away.avg_conceded),
    ],
    ["Forme (5 derniers)", `${numberFormat.format(formPoints(home))} pt`, `${numberFormat.format(formPoints(away))} pt`],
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

function renderDetail(match, options = {}) {
  detail.replaceChildren();

  if (!match) {
    detail.append(
      el("h2", { className: "sr-only", text: "Aucun match", attrs: { id: "detail-title" } }),
      el("p", {
        className: "placeholder",
        text: "Aucun match à afficher. Génère les pronostics du jour avec auto_today.bat.",
      })
    );
    return;
  }

  if (options.simulated) {
    const banner = el("div", { className: "sim-banner" });
    banner.append(el("span", { text: "Match simulé à la demande." }));
    const back = el("button", { className: "btn btn-inline", attrs: { type: "button" }, text: "Revenir aux matchs du jour" });
    back.addEventListener("click", () => selectMatch(lastListIndex));
    banner.append(back);
    detail.append(banner);
  }

  const head = el("header", { className: "detail-head" });
  head.append(el("p", { className: "comp", text: match.league || "Compétition" }));

  const title = el("h2", { className: "teams", attrs: { id: "detail-title" } });
  title.append(
    el("span", { className: "team home", text: match.home_team }),
    el("span", { className: "versus", text: "vs", attrs: { "aria-hidden": "true" } }),
    el("span", { className: "sr-only", text: "contre" }),
    el("span", { className: "team away", text: match.away_team })
  );
  head.append(title);

  const kickoff = el("p", { className: "kickoff mono" });
  kickoff.append(
    el("span", { text: match.date ? dateFormat.format(parseDay(match.date)) : "Match simulé" }),
    el("span", { text: " · score probable " }),
    el("span", { text: scoreText(match.most_likely_score) })
  );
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
      `${numberFormat.format(match.expected_home_goals)} – ${numberFormat.format(match.expected_away_goals)}`
    ),
    fact("Résultat prédit", outcomeLabel(match)),
    fact("Score si ce résultat", scoreText(match.conditional_score)),
    confidenceFact(match)
  );
  factsBlock.append(facts);
  detail.append(factsBlock);

  /* Statistiques */
  const statsBlock = el("section", { className: "block" });
  statsBlock.append(el("h3", { className: "block-title", text: "Statistiques comparées" }));
  statsBlock.append(buildCompareTable(match));
  detail.append(statsBlock);
}

/* ------------------------------------------------------------------ */
/* Sélection et URL                                                    */
/* ------------------------------------------------------------------ */

function clearSelection() {
  for (const item of list.children) {
    item.querySelector("button").setAttribute("aria-current", "false");
  }
  state.selected = -1;
}

function syncUrl(match) {
  const url = new URL(window.location.href);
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
  lastListIndex = index;

  for (const item of list.children) {
    const button = item.querySelector("button");
    button.setAttribute("aria-current", String(Number(button.dataset.index) === index));
  }

  const match = state.matches[index];
  renderDetail(match, options);

  if (options.simulated) {
    syncUrl(null);
    announcer.textContent = `Match simulé : ${match.home_team} contre ${match.away_team}.`;
  } else {
    syncUrl(match);
    announcer.textContent = `Match sélectionné : ${match.home_team} contre ${match.away_team}.`;
  }

  if (options.scroll && window.matchMedia("(max-width: 920px)").matches) {
    detail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }
}

/* ------------------------------------------------------------------ */
/* Chargement                                                          */
/* ------------------------------------------------------------------ */

function applyMeta(meta) {
  if (!meta) return;
  state.meta = meta;
  const matchesUsed = meta.matches_used ? `${new Intl.NumberFormat("fr-FR").format(meta.matches_used)} matchs` : "";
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

async function boot() {
  const metaPromise = fetch("/api/meta")
    .then((response) => (response.ok ? readJson(response) : null))
    .then(applyMeta)
    .catch(() => {});

  try {
    const response = await fetch("/api/matches");
    const payload = await readJson(response);

    if (!response.ok) {
      empty.hidden = false;
      empty.textContent = payload.error || "Pronostics indisponibles.";
      list.hidden = true;
      count.textContent = "indisponible";
      detail.replaceChildren(
        el("p", { className: "placeholder", text: payload.fix || "Lance auto_today.bat." })
      );
      today.textContent = dateFormat.format(new Date());
      await metaPromise;
      return;
    }

    state.matches = payload.matches || [];
    state.leagues = payload.leagues || [];
    today.textContent = dateFormat.format(parseDay(payload.date));
    document.title = `pronostic — ${dateFormat.format(parseDay(payload.date))}`;

    renderList();

    const params = new URLSearchParams(window.location.search);
    const wantedHome = params.get("home");
    const wantedAway = params.get("away");
    let index = 0;
    if (wantedHome && wantedAway) {
      const found = state.matches.findIndex(
        (match) => match.home_team === wantedHome && match.away_team === wantedAway
      );
      if (found >= 0) index = found;
    }
    if (state.matches.length === 0) {
      renderDetail(null);
    } else {
      selectMatch(index);
    }

    for (const league of state.leagues) {
      leagueSelect.append(el("option", { text: league, attrs: { value: league } }));
    }

    fetch("/api/teams")
      .then((response) => (response.ok ? readJson(response) : null))
      .then((data) => {
        if (!data || !data.teams) return;
        for (const team of data.teams) {
          teamList.append(el("option", { attrs: { value: team } }));
        }
      })
      .catch(() => {});
  } catch (error) {
    empty.hidden = false;
    empty.textContent = "Serveur injoignable. Relance python web/server.py.";
    detail.replaceChildren(
      el("p", { className: "placeholder", text: `Erreur réseau : ${error.message}` })
    );
  }

  await metaPromise;
}

/* ------------------------------------------------------------------ */
/* Navigation clavier dans la liste                                    */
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

  const target = list.children[next]?.querySelector("button");
  if (target) {
    target.focus();
    selectMatch(next);
  }
});

/* ------------------------------------------------------------------ */
/* Fenêtre de simulation                                               */
/* ------------------------------------------------------------------ */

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
    const response = await fetch(`/api/predict?${params.toString()}`);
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
    syncUrl(null);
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

boot();
