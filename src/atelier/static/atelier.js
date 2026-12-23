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
