// Affiche sur le portfolio les articles collectés automatiquement (data/veille.json).
(function () {
  const bloc = document.getElementById("veille-auto");
  if (!bloc) return;
  const liste = bloc.querySelector(".veille-liste");
  const maj = bloc.querySelector(".veille-maj");

  const formatDate = (iso) =>
    new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

  function message(texte) {
    liste.classList.add("veille-vide");
    liste.textContent = texte;
  }

  function afficher(donnees) {
    const articles = donnees.articles || [];
    if (articles.length === 0) return message("Aucun article pour le moment.");
    if (donnees.updated) maj.textContent = "Mise à jour automatique : " + formatDate(donnees.updated);

    liste.textContent = "";
    for (const a of articles) {
      if (!/^https?:\/\//.test(a.link)) continue;        // on n'accepte que de vrais liens web
      const carte = document.createElement("a");
      carte.className = "veille-card";
      carte.href = a.link;
      carte.target = "_blank";
      carte.rel = "noopener noreferrer";

      const source = document.createElement("span");
      source.className = "veille-source";
      source.textContent = a.source;                      // textContent : jamais de HTML injecté

      const titre = document.createElement("span");
      titre.className = "veille-titre-article";
      titre.textContent = a.title;

      const date = document.createElement("span");
      date.className = "veille-date";
      date.textContent = formatDate(a.date);

      carte.append(source, titre, date);
      liste.append(carte);
    }
  }

  fetch("data/veille.json", { cache: "no-cache" })
    .then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    })
    .then(afficher)
    .catch(() => message("Impossible de charger la veille pour le moment."));
})();
