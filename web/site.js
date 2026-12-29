/* Le menu, le thème et les phrases datées : la même chose sur toutes les pages. Sans ce fichier, le site se lit encore. */
(function () {
  "use strict";
  var racine = document.documentElement, tete = document.querySelector(".tete");

  var theme = document.querySelector(".theme");
  if (theme) theme.addEventListener("click", function () {
    var sombre = racine.getAttribute("data-theme") || (window.matchMedia && matchMedia("(prefers-color-scheme:dark)").matches ? "dark" : "light");
    var neuf = sombre === "dark" ? "light" : "dark";
    racine.setAttribute("data-theme", neuf);
    try { localStorage.setItem("nex-theme", neuf); } catch (e) { /* navigation privée : le choix vaut pour cette page */ }
  });

  var menu = document.querySelector(".menu");
  function ouvrir(oui) { tete.classList.toggle("ouverte", oui); menu.setAttribute("aria-expanded", oui ? "true" : "false"); }
  if (menu && tete) {
    menu.addEventListener("click", function () { ouvrir(!tete.classList.contains("ouverte")); });
    document.getElementById("onglets").addEventListener("click", function (e) { if (e.target.tagName === "A") ouvrir(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && tete.classList.contains("ouverte")) { ouvrir(false); menu.focus(); } });
    document.addEventListener("click", function (e) { if (!tete.contains(e.target)) ouvrir(false); });
  }

  /* `data-jusquau="2027-03-01"` : l'élément disparaît le lendemain. Date locale, champ par champ : toISOString() rend celle de Londres. */
  var d = new Date(), ici = d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
  document.querySelectorAll("[data-jusquau]").forEach(function (x) { if (ici > x.getAttribute("data-jusquau")) x.hidden = true; });
})();
