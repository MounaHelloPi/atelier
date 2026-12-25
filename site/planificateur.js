/* Copie en JavaScript de src/atelier/planning/planner.py : mêmes entrées, même plan.
   tests/test_site_simulation.py compare les deux sur des centaines d'ateliers tirés au hasard.
   Toute modification de planner.py se reporte ici, sinon ce test échoue. */
"use strict";

const CUT_MINUTES_PER_PIECE = 2;
const MINUTE = 60000;
const DAY = 24 * 60 * MINUTE;
const CAUSES = { machine: "Machine", material: "Matière", instruction: "Consigne", other: "Autre" };

function cardMinutes(card) {
  return card.estimated_minutes ?? CUT_MINUTES_PER_PIECE * card.quantity;
}

function competent(worker, card) {
  return card.kind === "cutting" ? worker.can_cut : worker.operations.includes(card.operation);
}

/* Machines (ADR 0056) : une ouvrière placée ne fait que le travail de sa machine, et ce travail ne
   va qu'à celles qui y sont placées. `null` est la coupe. */
function duties(present) {
  const taken = new Set(present.filter((w) => w.machine).map((w) => w.machine.operation));
  const allowed = (worker, operation) =>
    worker.machine ? worker.machine.operation === operation : !taken.has(operation);
  const canTake = (worker, card) =>
    competent(worker, card) && allowed(worker, card.kind === "cutting" ? null : card.operation);
  return { allowed, canTake };
}

function compare(a, b) {
  for (let i = 0; i < a.length; i++) {
    if (a[i] < b[i]) return -1;
    if (a[i] > b[i]) return 1;
  }
  return 0;
}

/* `ranking` : « urgent » et « due_date », dans l'ordre de regles.txt.
   `localAt` : heure de l'atelier, « 2027-01-15T09:00 ». */
function buildPlan(snapshot, ranking, localAt) {
  const present = snapshot.workers.filter((w) => w.present);
  const { canTake } = duties(present);
  const runner = new Map(
    present.filter((w) => w.current_card_id !== null).map((w) => [w.current_card_id, w.code]),
  );
  const busy = new Map(present.map((w) => [w.code, 0]));
  const queue = new Map(present.map((w) => [w.code, 0]));

  function keptBy(card) {
    if (runner.has(card.id)) return runner.get(card.id);
    return card.status === "paused" && busy.has(card.held_by) ? card.held_by : null;
  }

  function rank(card) {
    const state = runner.has(card.id) ? 0 : keptBy(card) !== null ? 1 : 2;
    const keys = { urgent: card.urgent ? 0 : 1, due_date: card.due_date };
    return [
      state,
      ...ranking.map((criterion) => keys[criterion]),
      card.kind === "cutting" ? 0 : 1,
      card.order_id,
      card.batch_number ?? 0,
      card.variant,
      card.step ?? 0,
      card.id,
    ];
  }

  const assignments = [];
  const unassigned = [];
  const stuck = new Set();
  const lotReady = new Map();
  const ends = new Map();
  const lotOf = (card) => JSON.stringify([card.order_id, card.variant, card.batch_number]);

  /* Celle qui peut commencer le plus tôt, puis la plus prioritaire : `left` est trié. */
  function nextCard(left) {
    if (keptBy(left[0]) !== null) return left[0];
    const first = new Map(); // première étape de chaque lot encore à placer
    for (const card of left.filter((c) => c.kind === "batch")) {
      const known = first.get(lotOf(card));
      if (!known || (card.step ?? 0) < (known.step ?? 0)) first.set(lotOf(card), card);
    }
    let best = null;
    let bestStart = Infinity;
    for (const card of left) {
      const isBatch = card.kind === "batch";
      if (isBatch && first.get(lotOf(card)) !== card) continue;
      const free = present.filter((w) => canTake(w, card)).map((w) => busy.get(w.code));
      const after = isBatch ? (lotReady.get(lotOf(card)) ?? 0) : 0;
      const start = Math.max(free.length ? Math.min(...free) : 0, after);
      if (start < bestStart) [best, bestStart] = [card, start];
    }
    return best;
  }

  const left = snapshot.cards
    .map((card) => [rank(card), card])
    .sort((a, b) => compare(a[0], b[0]))
    .map(([, card]) => card);
  while (left.length) {
    const card = nextCard(left);
    left.splice(left.indexOf(card), 1);
    const lot = lotOf(card);
    const isBatch = card.kind === "batch";
    const running = runner.has(card.id);
    const able = present.filter((w) => canTake(w, card)).map((w) => w.code);
    const blocked = card.blocked !== null && !running;
    const waiting = isBatch && stuck.has(lot);
    let worker = keptBy(card);
    if (blocked || (waiting && !running)) {
      worker = null;
    } else if (worker === null && able.length) {
      const after = isBatch ? (lotReady.get(lot) ?? 0) : 0;
      const key = (code) => [Math.max(busy.get(code), after), busy.get(code), code];
      worker = able.reduce((best, code) => (compare(key(code), key(best)) < 0 ? code : best));
    }
    if (worker === null) {
      let reason = "Personne de présent ne sait la faire.";
      if (blocked) reason = `Bloquée : ${CAUSES[card.blocked]}.`;
      else if (waiting && able.length) reason = "Attend l'étape d'avant, qui n'a pas d'ouvrière.";
      else if (present.some((w) => competent(w, card)))
        reason = "Attend une machine : personne n'est libre pour ce travail.";
      if (isBatch) stuck.add(lot);
      unassigned.push({ card_id: card.id, reason });
      continue;
    }
    const start = Math.max(busy.get(worker), isBatch ? (lotReady.get(lot) ?? 0) : 0);
    const end = start + cardMinutes(card);
    busy.set(worker, end);
    ends.set(card.id, end);
    if (isBatch) lotReady.set(lot, end);
    assignments.push({ card_id: card.id, worker_code: worker, position: queue.get(worker) });
    queue.set(worker, queue.get(worker) + 1);
  }
  return { assignments, unassigned, alerts: delayAlerts(snapshot, ends, localAt) };
}

function delayAlerts(snapshot, ends, localAt) {
  const able = new Map();
  const present = snapshot.workers.filter((w) => w.present);
  const { allowed } = duties(present);
  for (const worker of present) {
    for (const operation of worker.operations.filter((o) => allowed(worker, o)))
      able.set(operation, (able.get(operation) ?? 0) + 1);
  }
  const finish = new Map();
  const dueDates = new Map();
  for (const card of snapshot.cards) {
    dueDates.set(card.order_id, card.due_date);
    if (!ends.has(card.id)) continue;
    const after = card.next
      .filter((s) => able.has(s.operation))
      .map((s) => Math.ceil(s.minutes / able.get(s.operation)));
    const end = ends.get(card.id) + Math.max(0, ...after);
    finish.set(card.order_id, Math.max(finish.get(card.order_id) ?? 0, end));
  }
  // Heure de l'atelier lue comme de l'UTC : le fuseau du navigateur ne change rien.
  const now = Date.parse(`${localAt}Z`);
  const alerts = [];
  for (const [order, minutes] of [...finish].sort((a, b) => a[0] - b[0])) {
    const due = dueDates.get(order);
    const end = now + minutes * MINUTE;
    if (end <= Date.parse(`${due}T00:00Z`) + DAY) continue;
    const iso = new Date(end).toISOString();
    alerts.push(
      `Ordre n° ${order} : délai impossible. Même sans pause, il finirait le ` +
        `${frenchDate(iso)} à ${iso.slice(11, 16)}, après son échéance du ${frenchDate(due)}.`,
    );
  }
  return alerts;
}

function frenchDate(iso) {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}

if (typeof module !== "undefined") module.exports = { buildPlan };
