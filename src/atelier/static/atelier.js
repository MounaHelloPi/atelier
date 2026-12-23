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
  input.value = Math.max(min, (Number(input.value) || 0) + Number(button.dataset.step));
  input.dispatchEvent(new Event("input", { bubbles: true }));
});

// Glisser-déposer à la souris. `data-drag` : ce qu'on prend ; `data-drop` : où on le pose ;
// `data-ranked` : l'ordre compte. Au lâcher, le formulaire `data-drop-form` part, comme au clic.
// Au doigt, on garde le défilement de la page et les boutons.
let drag = null;

function endDrag() {
  if (!drag) return;
  if (drag.ghost) drag.ghost.remove();
  drag.item.classList.remove("dragged");
  document.documentElement.classList.remove("dragging");
  document.querySelectorAll(".over").forEach((zone) => zone.classList.remove("over"));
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
  if (!item || event.target.closest("a, button, input, select, summary")) return;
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
    document.dispatchEvent(new CustomEvent("atelier:drag", { detail: drag.item }));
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
  const form = document.querySelector("[data-drop-form]");
  if (!zone || !form) return;
  const ranked = zone.hasAttribute("data-ranked");
  if (!ranked && zone.contains(item)) return;
  const others = [...zone.querySelectorAll("[data-drag]")].filter((other) => other !== item);
  const middle = (box) => box.top + box.height / 2;
  const before = others.filter((o) => middle(o.getBoundingClientRect()) < event.clientY);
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
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") endDrag();
});
