// Petits gestes en plus (ADR 0042). Sans ce fichier, tous les écrans marchent : il ne fait que
// remplir les formulaires que la page contient déjà.
"use strict";
document.documentElement.classList.add("js");

// − et + à côté d'un nombre. L'événement « input » prévient l'aperçu des lots.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-step]");
  if (!button) return;
  const input = button.parentElement.querySelector("input");
  const min = Number(input.min) || 0;
  const value = Number(input.value.replace(",", ".")) || 0;
  input.value = String(Math.max(min, value + Number(button.dataset.step))).replace(".", ",");
  input.dispatchEvent(new Event("input", { bubbles: true }));
});

// « Ajouter une étape » : chaque clic pose une seule ligne vide à la suite des autres. La dernière de
// la réserve est d'abord recopiée avec le numéro suivant : on peut toujours en ajouter une.
document.addEventListener("click", (event) => {
  const summary = event.target.closest("[data-adds-to] > summary");
  if (!summary) return;
  event.preventDefault();
  const row = summary.nextElementSibling;
  if (!row.nextElementSibling) {
    const next = row.cloneNode(true);
    const rank = next.querySelector(".rank");
    const [now, after] = [rank.textContent, String(Number(rank.textContent) + 1)];
    rank.textContent = after;
    next.querySelectorAll("[aria-label]").forEach((control) => {
      control.setAttribute("aria-label", control.getAttribute("aria-label").replace(now, after));
    });
    row.after(next);
  }
  document.getElementById(summary.parentElement.dataset.addsTo).append(row);
  row.querySelector("select").focus();
});

// Pavé tactile du pointage : chaque touche ajoute son signe, la touche vide efface le dernier. Le
// clavier de la tablette reste fermé quand le pavé a tout ce qu'il faut.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-key]");
  if (!button) return;
  const input = button.form.elements[button.parentElement.dataset.keys];
  input.value = button.dataset.key ? input.value + button.dataset.key : input.value.slice(0, -1);
});
document.addEventListener("DOMContentLoaded", () => {
  const pad = document.querySelector("[data-keys][data-letters]");
  if (pad) pad.closest("form").elements[pad.dataset.keys].inputMode = "none";
});

// Glisser-déposer à la souris. `data-drag` : ce qu'on prend ; `data-drop` : où on le pose ;
// `data-ranked` : l'ordre compte ; `data-item` : ce qui compte dans l'ordre ; `data-can` : les seuls
// endroits permis. Au lâcher, le formulaire `data-drop-form` part, comme au clic.
// Au doigt, on garde le défilement de la page et les boutons.
let drag = null;

function endDrag() {
  if (!drag) return;
  if (drag.ghost) drag.ghost.remove();
  drag.item.classList.remove("dragged");
  document.documentElement.classList.remove("dragging");
  document.querySelectorAll("[data-drop]").forEach((zone) => {
    zone.classList.remove("over");
    zone.removeAttribute("data-closed");
  });
  drag = null;
}

function zoneAt(event) {
  const under = document.elementFromPoint(event.clientX, event.clientY);
  const zone = under && under.closest("[data-drop]");
  return zone && !zone.hasAttribute("data-closed") ? zone : null;
}

document.addEventListener("pointerdown", (event) => {
  if (event.pointerType === "touch" || event.button !== 0) return;
  const item = event.target.closest("[data-drag]");
  const control = event.target.closest("a, button, input, select, summary");
  if (!item || (control && control !== item)) return;
  drag = { item, x: event.clientX, y: event.clientY, ghost: null };
});

document.addEventListener("pointermove", (event) => {
  if (!drag) return;
  if (!drag.ghost) {
    if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
    drag.ghost = document.createElement("div");
    drag.ghost.className = "ghost";
    drag.ghost.textContent = drag.item.dataset.name;
    document.body.append(drag.ghost);
    drag.item.classList.add("dragged");
    document.documentElement.classList.add("dragging");
    const allowed = drag.item.dataset.can?.split(" ");
    document.querySelectorAll("[data-drop]").forEach((zone) => {
      zone.toggleAttribute("data-closed", Boolean(allowed) && !allowed.includes(zone.dataset.drop));
    });
  }
  event.preventDefault();
  drag.ghost.style.translate = `${event.clientX}px ${event.clientY}px`;
  const over = zoneAt(event);
  document.querySelectorAll("[data-drop]").forEach((z) => z.classList.toggle("over", z === over));
});

document.addEventListener("pointerup", (event) => {
  if (!drag) return;
  const { item, ghost } = drag;
  const zone = ghost && zoneAt(event);
  endDrag();
  // Une carte du plan est aussi un lien : la lâcher n'est pas cliquer dessus.
  if (ghost) {
    const stop = (click) => click.preventDefault() || click.stopPropagation();
    document.addEventListener("click", stop, { capture: true, once: true });
    setTimeout(() => document.removeEventListener("click", stop, { capture: true }));
  }
  const form = document.querySelector("[data-drop-form]");
  if (!zone || !form) return;
  const ranked = zone.hasAttribute("data-ranked");
  if (!ranked && zone.contains(item)) return;
  const others = [...zone.querySelectorAll("[data-item]")].filter((other) => other !== item);
  // Une carte repliée n'a pas de hauteur : elle reste après l'endroit du lâcher.
  const before = others.filter((other) => {
    const box = other.getBoundingClientRect();
    return box.height > 0 && box.top + box.height / 2 < event.clientY;
  });
  const fill = (name, value) => {
    const input = form.querySelector(`[data-fill="${name}"]`);
    if (input) input.value = value;
  };
  fill("what", item.dataset.drag);
  fill("where", zone.dataset.drop);
  fill("rank", ranked ? before.length : "");
  form.requestSubmit();
});

document.addEventListener("pointercancel", endDrag);
document.addEventListener("dragstart", (event) => {
  if (event.target.closest("[data-drag]")) event.preventDefault();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") endDrag();
});

// Assistant : le bouton rond, en bas à droite, l'ouvre à droite sans quitter la page, ni perdre un
// formulaire en cours. Il reste ouvert d'une page à l'autre. Sans ce script, le lien ouvre la page
// de l'assistant.
const assistant = document.getElementById("assistant");
if (assistant?.showPopover) {
  const memory = { key: "assistant", open: "ouvert" };
  const link = document.querySelector('[data-opens="assistant"]');
  link?.setAttribute("aria-expanded", "false");
  assistant.addEventListener("toggle", (event) => {
    const open = event.newState === "open";
    link?.setAttribute("aria-expanded", String(open));
    if (open) sessionStorage.setItem(memory.key, memory.open);
    else sessionStorage.removeItem(memory.key);
  });
  link?.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    assistant.togglePopover();
    if (assistant.matches(":popover-open")) assistant.querySelector("textarea")?.focus();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !assistant.contains(document.activeElement)) return;
    assistant.hidePopover();
    link?.focus();
  });
  // Sur téléphone il couvre tout : on ne le rouvre pas par-dessus la page demandée.
  const wide = window.matchMedia("(min-width: 1100px)").matches;
  if (wide && sessionStorage.getItem(memory.key) === memory.open) assistant.showPopover();
}

// Zone de saisie de l'assistant : Entrée envoie, Maj+Entrée va à la ligne. Le clic sur le bouton garde
// ses protections : rien ne part si le message est vide ou si une réponse est en cours.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  if (!event.target.matches?.(".chat-compose textarea")) return;
  event.preventDefault();
  event.target.form.querySelector(".chat-send").click();
});

// Compteur de l'assistant : relu chaque seconde pendant que l'agent répond. L'en-tête dit au serveur
// que ce n'est pas une action de la propriétaire : la session n'en est pas prolongée.
let metering = null;
document.addEventListener("htmx:beforeRequest", (event) => {
  const path = event.detail.pathInfo?.requestPath;
  if (metering || !document.getElementById("chat-meter") || !/^\/chat(\/reessayer)?$/.test(path)) return;
  metering = setInterval(async () => {
    try {
      const answer = await fetch("/assistant/compteur", { headers: { "HX-Request": "true" } });
      const html = answer.ok ? await answer.text() : "";
      const meter = document.getElementById("chat-meter");
      if (html && meter && metering) meter.outerHTML = html;
    } catch {
      // Réseau coupé : les chiffres reviennent avec la réponse.
    }
  }, 1000);
});
document.addEventListener("htmx:afterRequest", (event) => {
  if (!/^\/chat(\/reessayer)?$/.test(event.detail.pathInfo?.requestPath)) return;
  clearInterval(metering);
  metering = null;
});

// Réponse de l'assistant au fil de l'eau : le message envoyé s'affiche tout de suite, puis le texte
// à mesure que le modèle l'écrit. La réponse du formulaire remplace ensuite toute la conversation.
let answering = null;

function endAnswer() {
  answering?.source.close();
  const ended = answering;
  answering = null;
  return ended;
}

document.addEventListener("htmx:beforeRequest", (event) => {
  const path = event.detail.pathInfo?.requestPath;
  const live = document.getElementById("chat-live");
  if (!live || !/^\/chat(\/reessayer)?$/.test(path)) return;
  endAnswer();
  const [owner, agent] = live.content.cloneNode(true).querySelectorAll(".bubble");
  const write = (bubble, text) => {
    bubble.querySelector("[data-text]").textContent = text;
    // La conversation peut avoir été relue entre-temps : la bulle y revient.
    if (!bubble.isConnected) document.getElementById("chat-log")?.append(bubble);
  };
  const input = event.detail.elt.elements?.text;
  const text = input?.value ?? "";
  if (text.trim()) {
    write(owner, text.trim());
    input.value = "";
  }
  const source = new EventSource("/assistant/direct");
  source.onmessage = (message) => write(agent, JSON.parse(message.data));
  // Suivi coupé : la réponse entière arrive quand même avec le formulaire.
  source.onerror = () => source.close();
  answering = { source, owner, agent, input, text };
});
document.addEventListener("htmx:afterRequest", (event) => {
  if (!/^\/chat(\/reessayer)?$/.test(event.detail.pathInfo?.requestPath)) return;
  const ended = endAnswer();
  // Serveur injoignable ou en erreur : rien n'est remplacé, le message revient dans la saisie.
  if (!ended?.owner || event.detail.successful || event.detail.xhr?.status === 422) return;
  ended.owner.remove();
  ended.agent.remove();
  if (ended.input && !ended.input.value) ended.input.value = ended.text;
});
