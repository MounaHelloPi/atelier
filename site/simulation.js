/* Écran de la simulation : saisies, bouton « Replanifier », plan proposé puis validé ou refusé. */
"use strict";

const $ = (id) => document.getElementById(id);
const TODAY = DONNEES.at.slice(0, 10);
const COLORS = { BLEU: "Bleu", NOIR: "Noir", NUIT: "Nuit", BLANC: "Blanc" };
const colorOf = (sku) => sku.split("-")[2];
const sizeOf = (sku) => sku.split("-")[3];

let atelier; // photo de l'atelier, modifiée par les saisies
let valide; // plan suivi
let propose; // plan à valider, ou null
let machines; // opérations dont la machine est en panne

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "onclick") node.addEventListener("click", value);
    else if (value !== false) node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children);
  return node;
}

function toggle(label, pressed, action) {
  return el("button", { type: "button", "aria-pressed": String(pressed), onclick: action }, label);
}

// Atelier ---------------------------------------------------------------------------------

const operationName = (code) => (code ? DONNEES.operations[code].name : "Coupe");
const articleOf = (sku) => DONNEES.articles.find((a) => a.skus.includes(sku));
const running = (card) =>
  atelier.workers.some((w) => w.present && w.current_card_id === card.id);

/* Une panne bloque les cartes de l'opération ; la matière manquante, la coupe de la commande. */
function snapshot() {
  const cards = atelier.cards.map((card) => ({
    ...card,
    blocked: card.blocked ?? (machines.has(card.operation) ? "machine" : null),
  }));
  return { ...atelier, cards };
}

function plan() {
  return buildPlan(snapshot(), DONNEES.ranking, DONNEES.at);
}

function setPresence(worker) {
  worker.present = !worker.present;
  if (!worker.present && worker.current_card_id !== null) {
    // Un départ met la carte en cours en pause ; elle reste à cette ouvrière si elle revient.
    const card = atelier.cards.find((c) => c.id === worker.current_card_id);
    card.status = "paused";
    card.held_by = worker.code;
    worker.current_card_id = null;
  }
  changed(`${worker.code} est ${worker.present ? "présente" : "absente"}.`);
}

function addOrder(skus, quantity, dueDate, urgent) {
  const orderId = Math.max(...atelier.cards.map((c) => c.order_id)) + 1;
  let id = Math.max(...atelier.cards.map((c) => c.id));
  const next = articleOf(skus[0]).steps.map((operation) => ({
    operation,
    minutes: Math.ceil((DONNEES.operations[operation].seconds * quantity) / 60),
  }));
  for (const variant of skus) {
    atelier.cards.push({
      id: ++id,
      kind: "cutting",
      order_id: orderId,
      urgent,
      due_date: dueDate,
      variant,
      operation: null,
      step: null,
      batch_number: null,
      quantity,
      status: "todo",
      estimated_minutes: null,
      held_by: null,
      blocked: null,
      next,
    });
  }
  return orderId;
}

// Affichage ---------------------------------------------------------------------------------

function changed(message) {
  propose = null;
  render();
  $("etat").textContent = `${message} Cliquez sur « Replanifier » pour en tenir compte.`;
}

function render() {
  renderTeam();
  renderOrders();
  renderMachines();
  renderPlan();
}

function renderTeam() {
  $("equipe").replaceChildren(
    ...atelier.workers.map((w) => {
      const skills = [...(w.can_cut ? ["Coupe"] : []), ...w.operations.map(operationName)];
      return el(
        "li",
        {},
        el("span", {}, el("strong", {}, w.code), el("small", {}, skills.join(", "))),
        toggle(w.present ? "Présente" : "Absente", w.present, () => setPresence(w)),
      );
    }),
  );
}

function renderOrders() {
  const orders = new Map();
  for (const card of atelier.cards) {
    if (!orders.has(card.order_id)) orders.set(card.order_id, []);
    orders.get(card.order_id).push(card);
  }
  const sorted = [...orders].sort((a, b) => b[0] - a[0]);
  $("commandes").replaceChildren(
    ...sorted.map(([id, cards]) => {
      const { urgent, due_date: due, variant } = cards[0];
      const cuts = cards.filter((c) => c.kind === "cutting" && !running(c));
      const missing = cuts.some((c) => c.blocked === "material");
      const buttons = [
        toggle("Urgente", urgent, () => {
          cards.forEach((c) => (c.urgent = !urgent));
          changed(`Commande n° ${id} : ${urgent ? "urgence retirée" : "urgente"}.`);
        }),
      ];
      if (cuts.length) {
        buttons.push(
          toggle("Matière manquante", missing, () => {
            cuts.forEach((c) => (c.blocked = missing ? null : "material"));
            changed(`Commande n° ${id} : matière ${missing ? "arrivée" : "manquante"}.`);
          }),
        );
      }
      const count = `${cards.length} carte${cards.length > 1 ? "s" : ""}`;
      return el(
        "li",
        {},
        el(
          "span",
          {},
          el("strong", {}, `N° ${id} · ${articleOf(variant).name}`),
          el("small", {}, `Pour le ${frenchDate(due)} · ${count}`),
        ),
        el("span", { class: "boutons" }, ...buttons),
      );
    }),
  );
}

function renderMachines() {
  $("machines").replaceChildren(
    ...Object.entries(DONNEES.operations).map(([code, { name }]) => {
      const down = machines.has(code);
      return el(
        "li",
        {},
        el("strong", {}, name),
        toggle("En panne", down, () => {
          if (down) machines.delete(code);
          else machines.add(code);
          changed(`${name} : machine ${down ? "réparée" : "en panne"}.`);
        }),
      );
    }),
  );
}

const cardOf = (id) => atelier.cards.find((c) => c.id === id);

function duration(minutes) {
  const hours = Math.floor(minutes / 60);
  const rest = String(minutes % 60).padStart(2, "0");
  return hours ? `${hours}\u00a0h\u00a0${rest}` : `${minutes}\u00a0min`;
}

function workOf(card) {
  return `${operationName(card.operation)}${card.batch_number ? `, lot ${card.batch_number}` : ""}`;
}

/* Une ligne pour une ou plusieurs cartes semblables (même commande, même opération). */
function cardItem(cards, isNew, reason) {
  const [card] = cards;
  const tags = [];
  if (running(card)) tags.push(el("span", { class: "tag" }, "En cours"));
  else if (card.status === "paused") tags.push(el("span", { class: "tag" }, "En pause"));
  if (card.urgent) tags.push(el("span", { class: "tag urgent" }, "Urgente"));
  if (isNew) tags.push(el("span", { class: "tag change" }, "Changement"));
  const many = cards.length > 1;
  let work = workOf(card);
  if (many) {
    const lots = cards.map((c) => c.batch_number).filter(Boolean);
    const detail = lots.length ? `lots ${lots.join(", ")}` : `${cards.length} cartes`;
    work = `${operationName(card.operation)}, ${detail}`;
  }
  const quantity = cards.reduce((sum, c) => sum + c.quantity, 0);
  const minutes = cards.reduce((sum, c) => sum + cardMinutes(c), 0);
  const variants = [...new Set(cards.map((c) => c.variant))].join(", ");
  return el(
    "li",
    {},
    el("strong", {}, `N° ${card.order_id} · ${work}`),
    " ",
    ...tags,
    el("small", {}, `${quantity} pièces · ${duration(minutes)} · ${variants}`),
    ...(reason ? [el("small", { class: "raison" }, reason)] : []),
  );
}

/* Cartes semblables qui se suivent : une seule ligne. */
function cardItems(ids, isNew, reasons = new Map()) {
  const groups = [];
  let last = null;
  for (const id of ids) {
    const card = cardOf(id);
    const state = running(card) ? "running" : card.status;
    const key = [card.order_id, card.operation, state, isNew(id), reasons.get(id)].join("|");
    if (key !== last) groups.push([]);
    groups.at(-1).push(card);
    last = key;
  }
  return groups.map((cards) => cardItem(cards, isNew(cards[0].id), reasons.get(cards[0].id)));
}

const workersByCard = (p) => new Map(p.assignments.map((a) => [a.card_id, a.worker_code]));

function queueOf(p, code) {
  return p.assignments.filter((a) => a.worker_code === code).map((a) => a.card_id);
}

/* Ce que le nouveau plan change, une ligne par commande, opération et déplacement. */
function effects(before, after) {
  const from = workersByCard(before);
  const to = workersByCard(after);
  const reasons = new Map(after.unassigned.map((u) => [u.card_id, u.reason]));
  const known = new Set([...from.keys(), ...before.unassigned.map((u) => u.card_id)]);
  const groups = new Map();
  for (const card of atelier.cards) {
    const [old, now] = [from.get(card.id), to.get(card.id)];
    if (known.has(card.id) && old === now) continue;
    let move = now ? `confiée à ${now}` : `sans ouvrière. ${reasons.get(card.id)}`;
    if (old && now) move = `passe de ${old} à ${now}`;
    else if (old) move = `retirée à ${old}. ${reasons.get(card.id)}`;
    const key = `${card.order_id}|${card.operation}|${move}`;
    const group = groups.get(key) ?? { card, move, count: 0 };
    group.count += 1;
    groups.set(key, group);
  }
  const lines = [...groups.values()].map(({ card, move, count }) => {
    const work = count > 1 ? `${operationName(card.operation)} (${count} cartes)` : workOf(card);
    return `N° ${card.order_id} · ${work} : ${move}`;
  });
  for (const { code } of atelier.workers) {
    const [old, now] = [queueOf(before, code), queueOf(after, code)];
    const kept = old.filter((id) => now.includes(id));
    if (kept.join() !== now.filter((id) => old.includes(id)).join()) {
      lines.push(`${code} : l'ordre de ses cartes change`);
    }
  }
  return lines;
}

function renderPlan() {
  const shown = propose ?? valide;
  const old = workersByCard(valide);
  $("t-plan").textContent = propose ? "Plan proposé" : "Plan validé";
  $("effets").replaceChildren(...(propose ? proposalBox() : shown.alerts.map(alertLine)));
  const columns = atelier.workers.map((w) => {
    const ids = queueOf(shown, w.code);
    const items = cardItems(ids, (id) => propose !== null && old.get(id) !== w.code);
    const empty = w.present ? "Aucune carte." : "Absente.";
    return el(
      "article",
      { class: w.present ? false : "absente" },
      el("h3", {}, w.code),
      items.length ? el("ol", {}, ...items) : el("p", { class: "doux" }, empty),
    );
  });
  // Sans ouvrière, l'ordre ne compte pas : les cartes d'une même opération sont réunies.
  const sorted = shown.unassigned
    .map((u) => [cardOf(u.card_id), u.reason])
    .sort(([a], [b]) =>
      compare([a.order_id, a.operation ?? "", a.id], [b.order_id, b.operation ?? "", b.id]),
    );
  const waiting = cardItems(
    sorted.map(([card]) => card.id),
    (id) => propose !== null && old.has(id),
    new Map(sorted.map(([card, reason]) => [card.id, reason])),
  );
  if (waiting.length) {
    columns.push(
      el("article", { class: "attente" }, el("h3", {}, "Sans ouvrière"), el("ul", {}, ...waiting)),
    );
  }
  $("plan").replaceChildren(...columns);
}

const alertLine = (text) => el("p", { class: "alerte" }, text);

function proposalBox() {
  const lines = effects(valide, propose);
  const list = lines.length
    ? el("ul", {}, ...lines.map((line) => el("li", {}, line)))
    : el("p", {}, "Rien : le plan reste le même.");
  const accept = el("button", { type: "button", class: "primaire" }, "Valider ce plan");
  accept.addEventListener("click", () => {
    valide = propose;
    finish("Plan validé : c'est celui que l'atelier suit.");
  });
  const refuse = el("button", { type: "button" }, "Refuser");
  refuse.addEventListener("click", () =>
    finish("Plan refusé : l'ancien plan est gardé. Changez une saisie, puis replanifiez."),
  );
  return [
    ...propose.alerts.map(alertLine),
    el(
      "div",
      { class: "effets" },
      el("h3", {}, "Ce qui change"),
      list,
      el("div", { class: "boutons" }, accept, refuse),
    ),
  ];
}

function finish(message) {
  propose = null;
  render();
  $("etat").textContent = message;
  $("t-plan").focus();
}

// Formulaire --------------------------------------------------------------------------------

function renderVariants() {
  const { skus } = DONNEES.articles[$("article").value];
  const boxes = (values, label) =>
    values.map((value) =>
      el("label", { class: "case" }, el("input", { type: "checkbox", value, checked: true }), label(value)),
    );
  $("couleurs").replaceChildren(...boxes([...new Set(skus.map(colorOf))], (c) => COLORS[c] ?? c));
  $("tailles").replaceChildren(...boxes([...new Set(skus.map(sizeOf))], (s) => s));
}

const checkedIn = (id) => [...$(id).querySelectorAll("input:checked")].map((i) => i.value);

function submitOrder(event) {
  event.preventDefault();
  const [colors, sizes] = [checkedIn("couleurs"), checkedIn("tailles")];
  const article = DONNEES.articles[$("article").value];
  const skus = article.skus.filter((s) => colors.includes(colorOf(s)) && sizes.includes(sizeOf(s)));
  $("erreur").hidden = skus.length > 0;
  $("erreur").textContent = skus.length ? "" : "Choisissez au moins une couleur et une taille.";
  if (!skus.length) return;
  const id = addOrder(skus, $("quantite").valueAsNumber, $("echeance").value, $("urgente").checked);
  $("ajout").open = false;
  changed(`Commande n° ${id} ajoutée : ${article.name}, ${skus.length} variante(s).`);
}

function reset() {
  atelier = structuredClone(DONNEES.snapshot);
  machines = new Set();
  propose = null;
  valide = plan();
  $("form").reset();
  $("article").value = String(DONNEES.articles.length - 1);
  $("echeance").min = TODAY;
  $("echeance").value = "2027-01-22";
  $("ajout").open = false;
  renderVariants();
  render();
  $("etat").textContent =
    "Changez l'équipe, une commande ou une machine, puis cliquez sur « Replanifier ».";
}

$("article").append(...DONNEES.articles.map((a, i) => el("option", { value: i }, a.name)));
$("article").addEventListener("change", renderVariants);
$("form").addEventListener("submit", submitOrder);
$("recommencer").addEventListener("click", reset);
$("replanifier").addEventListener("click", () => {
  propose = plan();
  render();
  $("etat").textContent = "Plan proposé : rien ne change tant que vous ne le validez pas.";
  $("t-plan").focus();
});
reset();
