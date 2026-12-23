"use strict";
const $ = (id) => document.getElementById(id);
let uebersicht = null, bereichId = null, bereich = null, auswahl = null;

function el(tag, text, attribute) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = text;
  for (const [k, v] of Object.entries(attribute || {})) e.setAttribute(k, v);
  return e;
}

// Deutsche Schreibweise ohne Umweg über Gleitkommazahlen.
function deutsch(text) {
  const minus = text.startsWith("-");
  const [ganz, rest] = (minus ? text.slice(1) : text).split(".");
  return (minus ? "-" : "") + ganz.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (rest ? "," + rest : "");
}

async function hole(url) {
  const antwort = await fetch(url);
  if (!antwort.ok) throw new Error(url + ": " + antwort.status);
  return antwort.json();
}

const filterAb = () => $("nur-abweichung").checked;
const filterUn = () => $("nur-ungeprueft").checked;
const passt = (status) => (!filterAb() && !filterUn()) ||
  (filterAb() && status === "abweichung") || (filterUn() && status === "ungeprueft");

function csvLink() {
  const teile = new URLSearchParams();
  if (bereichId !== null) teile.set("bereich", bereichId);
  const nur = [filterAb() && "abweichung", filterUn() && "ungeprueft"].filter(Boolean).join(",");
  if (nur) teile.set("nur", nur);
  $("csv-auswahl").href = "/api/csv" + (teile.size ? "?" + teile : "");
}

function zeigeBereiche() {
  const worte = $("suche").value.toLowerCase().split(/\s+/).filter(Boolean);
  const liste = $("bereiche");
  liste.replaceChildren();
  for (const b of uebersicht.bereiche) {
    const text = `${b.ebene} ${b.produkt_nr} ${b.produkt_name}`.toLowerCase();
    if (!worte.every((w) => text.includes(w))) continue;
    if ((filterAb() || filterUn()) && !((filterAb() && b.abweichungen) || (filterUn() && b.ungeprueft))) continue;
    const knopf = el("button", b.produkt_name || b.produkt_nr || "Gesamtplan", { type: "button" });
    if (b.produkt_name && b.produkt_nr) knopf.append(el("small", b.produkt_nr));
    knopf.append(el("small", `${wort(b.ebene)}, ${b.betraege} Beträge, ${b.abweichungen} Abweichungen, ${b.ungeprueft} ungeprüft`));
    if (b.id === bereichId) knopf.setAttribute("aria-current", "true");
    knopf.onclick = () => waehleBereich(b.id);
    const punkt = el("li");
    punkt.append(knopf);
    liste.append(punkt);
  }
  if (!liste.children.length) liste.append(el("li", "Kein Bereich passt zu Suche und Filter."));
  csvLink();
}

async function waehleBereich(id) {
  bereichId = id;
  bereich = await hole("/api/bereich/" + id);
  auswahl = null;
  $("detail").hidden = true;
  zeigeBereiche();
  zeigeTabelle();
  const aktuell = document.querySelector('#bereiche [aria-current="true"]');
  if (aktuell) aktuell.focus();
}

function zeigeTabelle() {
  if (!bereich) return;
  $("bereich-titel").textContent = `${bereich.ebene === "gesamt" ? "" : wort(bereich.ebene) + ": "}${bereich.produkt_name || "Gesamtplan"}${bereich.produkt_nr ? ` (${bereich.produkt_nr})` : ""}`;
  const tabelle = el("table"), kopf = el("tr"), rumpf = el("tbody");
  kopf.append(el("th", "Zeile", { scope: "col" }));
  for (const j of bereich.jahre) kopf.append(el("th", j, { scope: "col" }));
  const thead = el("thead");
  thead.append(kopf);
  for (const z of bereich.zeilen) {
    if (!Object.values(z.werte).some((w) => passt(w.status))) continue;
    const tr = el("tr");
    const name = el("th", zeilenname(z), { scope: "row" });
    if (z.konto_name_gedruckt) name.append(el("small", "im PDF: " + z.konto_name_gedruckt));
    tr.append(name);
    for (const j of bereich.jahre) {
      const td = el("td"), w = z.werte[j];
      if (w) {
        const zeichen = w.korrigiert ? "* " : w.status === "abweichung" ? "! " : w.status === "ungeprueft" ? "? " : "";
        const knopf = el("button", zeichen + deutsch(w.betrag), {
          type: "button", "data-id": w.id, "aria-pressed": "false",
          class: w.korrigiert ? "korrigiert" : w.status,
          title: `${z.konto_name} ${j}: ${w.korrigiert ? "korrigiert" : w.status}`,
        });
        knopf.onclick = () => waehleBetrag(knopf, z, j, w);
        td.append(knopf);
      }
      tr.append(td);
    }
    rumpf.append(tr);
  }
  tabelle.append(thead, rumpf);
  $("tabelle").replaceChildren(tabelle);
}

function zeigeSeite(seite, box) {
  if (!uebersicht.hat_pdf || !seite) {
    $("seite-titel").textContent = "Keine PDF-Seite zu dieser Quelle";
    $("blatt").hidden = true;
    return;
  }
  $("seite-titel").textContent = "PDF-Seite " + seite;
  const bild = $("bild"), marke = $("marke");
  const markiere = () => {
    marke.hidden = !box;
    if (!box) return;
    const [x0, oben, x1, unten] = box;
    marke.style.left = `calc(${x0 * 100}% - 4px)`;
    marke.style.top = `calc(${oben * 100}% - 3px)`;
    marke.style.width = `calc(${(x1 - x0) * 100}% + 8px)`;
    marke.style.height = `calc(${(unten - oben) * 100}% + 6px)`;
    const rahmen = $("blatt-rahmen");
    rahmen.scrollTop = oben * bild.clientHeight - rahmen.clientHeight / 2;
  };
  $("blatt").hidden = false;
  const adresse = `/api/seite/${seite}.png`;
  if (bild.getAttribute("src") === adresse && bild.complete) return markiere();
  marke.hidden = true;
  bild.onload = markiere;
  bild.src = adresse;
}

async function waehleBetrag(knopf, zeile, jahr, wert) {
  for (const k of document.querySelectorAll('td button[aria-pressed="true"]')) k.setAttribute("aria-pressed", "false");
  knopf.setAttribute("aria-pressed", "true");
  auswahl = wert;
  $("detail").hidden = false;
  $("d-titel").textContent = `${zeilenname(zeile)}, ${jahr} (${wort(wert.art)})`;
  let text = `Betrag: ${deutsch(wert.betrag)}. Im PDF gedruckt: ${deutsch(wert.gedruckt)}. Status: ${wert.status}.`;
  if (wert.seite) text += ` Seite ${wert.seite}.`;
  if (wert.korrigiert) text += ` Von Hand korrigiert, gelesen war ${deutsch(wert.original)}. Grund: ${wert.begruendung}`;
  if (wert.status === "ungeprueft") text += " Keine Summenregel deckt diesen Betrag ab.";
  $("d-text").textContent = text;
  $("d-abweichungen").replaceChildren(...wert.abweichungen.map((a) => el("li", a)));
  $("k-betrag").value = deutsch(wert.betrag);
  $("k-grund").value = "";
  $("k-meldung").textContent = "";
  const fund = await hole("/api/fundstelle/" + wert.id);
  if (auswahl === wert) zeigeSeite(fund.seite, fund.box);
}

$("korrektur").onsubmit = async (ereignis) => {
  ereignis.preventDefault();
  const id = auswahl.id;
  const antwort = await fetch("/api/korrektur", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, betrag: $("k-betrag").value, begruendung: $("k-grund").value }),
  });
  if (!antwort.ok) {
    const fehler = await antwort.json();
    $("k-meldung").textContent = typeof fehler.detail === "string" ? fehler.detail : "Eingabe unvollständig.";
    return;
  }
  bereich = await hole("/api/bereich/" + bereichId);
  zeigeTabelle();
  const knopf = document.querySelector(`td button[data-id="${id}"]`);
  if (knopf) { knopf.click(); knopf.focus(); }
  $("k-meldung").textContent = "Gespeichert.";
};

// Pfeiltasten bewegen den Fokus in Bereichsliste und Tabelle.
document.addEventListener("keydown", (e) => {
  const aktiv = document.activeElement;
  if (!e.key.startsWith("Arrow") || !aktiv || aktiv.tagName !== "BUTTON") return;
  const zelle = aktiv.closest("td");
  let ziel = null;
  if (zelle) {
    const reihe = zelle.parentElement;
    const quer = { ArrowLeft: zelle.previousElementSibling, ArrowRight: zelle.nextElementSibling }[e.key];
    const andere = { ArrowUp: reihe.previousElementSibling, ArrowDown: reihe.nextElementSibling }[e.key];
    ziel = (quer || (andere && andere.children[zelle.cellIndex]) || zelle).querySelector("button");
  } else if (aktiv.closest("#bereiche")) {
    const punkt = aktiv.parentElement;
    const naechster = { ArrowUp: punkt.previousElementSibling, ArrowDown: punkt.nextElementSibling }[e.key];
    ziel = naechster && naechster.querySelector("button");
  } else return;
  e.preventDefault();
  if (ziel) ziel.focus();
});

$("suche").oninput = zeigeBereiche;
for (const id of ["nur-abweichung", "nur-ungeprueft"]) {
  $(id).onchange = () => { zeigeBereiche(); zeigeTabelle(); };
}

(async () => {
  uebersicht = await hole("/api/bereiche");
  $("titel").textContent = `${uebersicht.kommune}, Haushaltsplan ${uebersicht.planjahr ?? ""}: Beträge prüfen`;
  if (uebersicht.meldungen.length) {
    const kasten = $("meldungen");
    kasten.hidden = false;
    kasten.querySelector("summary").textContent = `${uebersicht.meldungen.length} Meldungen aus dem Einlesen`;
    kasten.querySelector("ul").replaceChildren(...uebersicht.meldungen.map((m) => {
      const punkt = el("li");
      if (m.seite) {
        const knopf = el("button", "Seite " + m.seite, { type: "button" });
        knopf.onclick = () => zeigeSeite(m.seite, null);
        punkt.append(knopf, " ");
      }
      punkt.append(m.text);
      return punkt;
    }));
  }
  zeigeBereiche();
})();

// Interne Kürzel in lesbare Wörter übersetzen. Unbekanntes bleibt, wie es ist.
function wort(kuerzel) {
  return {
    gesamt: "Gesamtplan", produktbereich: "Produktbereich", produkt: "Produkt", amt: "Amt",
    eigenbetrieb: "Eigenbetrieb", sonderhaushalt: "Sonderhaushalt", psp_element: "Vorhaben",
    bezirk: "Bezirk", ergebnis: "Ergebnis", vorl_ergebnis: "vorläufiges Ergebnis", ansatz: "Ansatz",
    plan: "Mittelfristplanung", entwurf: "Entwurf",
  }[kuerzel] || kuerzel;
}

function zeilenname(z) {
  return z.konto.startsWith("summe_") ? `Summe ${z.konto_name}` : `${z.konto} ${z.konto_name}`;
}
