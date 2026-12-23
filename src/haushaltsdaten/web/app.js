"use strict";
const $ = (id) => document.getElementById(id);
const HOECHSTENS = 100; // so viele Bereiche je Gruppe auf einmal
const ZOOM = [100, 150, 200, 300];
let uebersicht = null, bereichId = null, bereich = null, auswahl = null, gewaehlteZelle = null;
let zoom = 2, fundbox = null; // 200 %: Die Zahl an der Fundstelle ist sofort lesbar
const offen = new Set(), alleZeigen = new Set();

function el(tag, text, attribute) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = text;
  for (const [k, v] of Object.entries(attribute || {})) e.setAttribute(k, v);
  return e;
}

function zeichen(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  svg.setAttribute("class", "zeichen " + name);
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#z-" + name);
  svg.append(use);
  return svg;
}

// Interne Kürzel in lesbare Wörter übersetzen. Unbekanntes bleibt, wie es ist.
const EBENE = {
  gesamt: ["Gesamtplan", "Gesamtplan"], produktbereich: ["Produktbereich", "Produktbereiche"],
  produkt: ["Produkt", "Produkte"], amt: ["Amt", "Ämter"], eigenbetrieb: ["Eigenbetrieb", "Eigenbetriebe"],
  sonderhaushalt: ["Sonderhaushalt", "Sonderhaushalte"], psp_element: ["Vorhaben", "Vorhaben"],
  bezirk: ["Bezirk", "Bezirke"],
};
const ART = {
  ergebnis: "Ergebnis", vorl_ergebnis: "vorläufiges Ergebnis", ansatz: "Ansatz", plan: "Planung",
  entwurf: "Entwurf",
};
const STATUS = { ok: "Summe stimmt", abweichung: "Abweichung", ungeprueft: "ungeprüft", korrigiert: "korrigiert" };
const ebeneWort = (e, viele) => (EBENE[e] || [e, e])[viele ? 1 : 0];
const zahl = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const anzahl = (n, eins, viele) => `${zahl(n)} ${n === 1 ? eins : viele}`;

// Deutsche Schreibweise ohne Umweg über Gleitkommazahlen.
function deutsch(text) {
  const minus = text.startsWith("-");
  const [ganz, rest] = (minus ? text.slice(1) : text).split(".");
  return (minus ? "-" : "") + zahl(ganz) + (rest ? "," + rest : "");
}

function stoerung(text) {
  $("stoerung").replaceChildren(zeichen("abweichung"), text);
  $("stoerung").hidden = !text;
}

async function hole(url, optionen) {
  let antwort;
  try {
    antwort = await fetch(url, optionen);
  } catch {
    stoerung("Das Programm antwortet nicht mehr. Starte es neu und lade diese Seite danach neu.");
    throw new Error("keine Verbindung");
  }
  stoerung("");
  return antwort;
}

async function holeJson(url) {
  const antwort = await hole(url);
  if (!antwort.ok) {
    stoerung(`Die Daten konnten nicht geladen werden (Fehler ${antwort.status}). Lade die Seite neu.`);
    throw new Error(url + ": " + antwort.status);
  }
  return antwort.json();
}

// Auf schmalen Bildschirmen steht immer nur ein Schritt da: Bereiche, Tabelle oder Beleg.
function schritt(name) {
  $("ansicht").dataset.schritt = name;
  if (!matchMedia("(max-width: 1099px)").matches) return;
  scrollTo(0, 0);
  // Der bisherige Knopf ist jetzt ausgeblendet, sonst fängt die Tab-Taste wieder ganz oben an.
  const ziel = { tabelle: $("bereich-titel"), beleg: $("rechts").querySelector("[data-zu]") }[name] ||
    $("bereiche").querySelector('[aria-current="true"]') || $("suche");
  ziel.focus({ preventScroll: name !== "bereiche" });
}

// ---- Bereiche ----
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
  const b = bereichId === null ? null : uebersicht.bereiche[bereichId];
  $("csv-auswahl-text").textContent = (b ? bereichsname(b) : "Alle Bereiche") +
    (nur ? `, nur ${nur.replace("abweichung", "Abweichungen").replace("ungeprueft", "ungeprüfte").replace(",", " und ")}` : "");
}

const bereichsname = (b) => b.produkt_name || b.produkt_nr || "Gesamtplan";

// Bezirke heißen „Aachen - Brand – Arbeitssicherheit“: Der Ort wird zur Gruppe, der Rest zum Eintrag.
function gliedere(b) {
  const trenner = b.ebene === "bezirk" ? b.produkt_name.indexOf(" – ") : -1;
  if (trenner < 0) return { gruppe: ebeneWort(b.ebene, true), name: bereichsname(b), nummer: b.produkt_name ? b.produkt_nr : "" };
  const ort = b.produkt_name.slice(0, trenner);
  return {
    gruppe: "Bezirk " + ort, name: b.produkt_name.slice(trenner + 3),
    nummer: b.produkt_nr.startsWith(ort + "/") ? b.produkt_nr.slice(ort.length + 1) : b.produkt_nr,
  };
}

function bereichsknopf(b, teil) {
  const knopf = el("button", teil.name, { type: "button", tabindex: "-1", "data-id": b.id });
  const unten = el("small");
  if (teil.nummer) unten.append(el("span", teil.nummer));
  for (const [status, n, eins, viele] of [["abweichung", b.abweichungen, "Abweichung", "Abweichungen"],
    ["ungeprueft", b.ungeprueft, "ungeprüft", "ungeprüft"]]) {
    if (!n) continue;
    const teil2 = el("span", null, { class: status });
    teil2.append(zeichen(status), anzahl(n, eins, viele));
    unten.append(teil2);
  }
  if (unten.childNodes.length) knopf.append(unten);
  if (b.id === bereichId) knopf.setAttribute("aria-current", "true");
  knopf.onclick = () => { schritt("tabelle"); waehleBereich(b.id); };
  return knopf;
}

function zeigeBereiche() {
  const worte = $("suche").value.toLowerCase().split(/\s+/).filter(Boolean);
  const eng = worte.length > 0 || filterAb() || filterUn();
  const gruppen = new Map();
  let treffer = 0;
  for (const b of uebersicht.bereiche) {
    const text = `${ebeneWort(b.ebene)} ${b.produkt_nr} ${b.produkt_name}`.toLowerCase();
    if (!worte.every((w) => text.includes(w))) continue;
    if ((filterAb() || filterUn()) && !((filterAb() && b.abweichungen) || (filterUn() && b.ungeprueft))) continue;
    const teil = gliedere(b);
    if (!gruppen.has(teil.gruppe)) gruppen.set(teil.gruppe, []);
    gruppen.get(teil.gruppe).push([b, teil]);
    treffer += 1;
  }
  const kaesten = [...gruppen].map(([name, eintraege]) => {
    const kasten = el("details");
    const kopf = el("summary", name + " ");
    kopf.append(el("span", zahl(eintraege.length)));
    const liste = el("ul");
    kasten.append(kopf, liste);
    // Erst beim Aufklappen füllen: Manche Pläne haben weit über tausend Bereiche.
    const fuelle = () => {
      const zeige = alleZeigen.has(name) ? eintraege : eintraege.slice(0, HOECHSTENS);
      liste.replaceChildren(...zeige.map(([b, teil]) => {
        const punkt = el("li");
        punkt.append(bereichsknopf(b, teil));
        return punkt;
      }));
      if (zeige.length < eintraege.length) {
        const mehr = el("button", `Weitere ${zahl(eintraege.length - zeige.length)} zeigen`, { type: "button", tabindex: "-1" });
        mehr.onclick = () => { alleZeigen.add(name); fuelle(); liste.children[HOECHSTENS].firstChild.focus(); };
        const punkt = el("li");
        punkt.append(mehr);
        liste.append(punkt);
      }
      einTabstopp();
    };
    kasten.ontoggle = () => {
      if (kasten.open && !liste.children.length) fuelle();
      if (!eng) offen[kasten.open ? "add" : "delete"](name);
    };
    if (offen.has(name) || (eng && gruppen.size <= 3)) { kasten.open = true; fuelle(); }
    return kasten;
  });
  $("bereiche").replaceChildren(...kaesten);
  $("treffer").textContent = !treffer ? "Kein Bereich passt zu Suche und Filter."
    : eng ? anzahl(treffer, "Bereich gefunden", "Bereiche gefunden") : "";
  einTabstopp();
  csvLink();
}

// In der Liste und in der Tabelle hält die Tab-Taste nur einmal, die Pfeiltasten gehen weiter.
function einTabstopp() {
  const knoepfe = [...$("bereiche").querySelectorAll("li button")];
  const erster = knoepfe.find((k) => k.getAttribute("aria-current")) || knoepfe[0];
  for (const k of knoepfe) k.tabIndex = k === erster ? 0 : -1;
}

function zeigeMarkierung() {
  for (const k of $("bereiche").querySelectorAll("li button")) {
    if (k.dataset.id === String(bereichId)) k.setAttribute("aria-current", "true");
    else k.removeAttribute("aria-current");
  }
  einTabstopp();
}

async function waehleBereich(id) {
  bereichId = id;
  zeigeMarkierung();
  csvLink();
  const geladen = await holeJson("/api/bereich/" + id);
  if (bereichId !== id) return; // inzwischen wurde etwas anderes ausgewählt
  bereich = geladen;
  auswahl = gewaehlteZelle = null;
  $("detail").hidden = $("beleg").hidden = true;
  $("anleitung").hidden = false;
  zeigeTabelle();
  $("tabelle").scrollTo(0, 0);
}

// ---- Tabelle ----
function zeilenname(z) {
  return z.konto.startsWith("summe_") ? `Summe ${z.konto_name}` : `${z.konto} ${z.konto_name}`;
}

const zustand = (w) => (w.korrigiert ? "korrigiert" : w.status);

function zeigeTabelle() {
  if (!bereich) return;
  $("bereich-titel").textContent = bereichsname(bereich);
  $("bereich-text").textContent = bereich.ebene === "gesamt" ? "Alle Erträge und Aufwendungen der Stadt in Euro"
    : `${ebeneWort(bereich.ebene)}${bereich.produkt_nr && bereich.produkt_name ? " " + bereich.produkt_nr : ""}, Beträge in Euro`;
  const tabelle = el("table"), kopf = el("tr"), thead = el("thead"), rumpf = el("tbody");
  tabelle.setAttribute("aria-label", "Beträge je Zeile und Jahr");
  kopf.append(el("th", "Zeile", { scope: "col" }));
  for (const j of bereich.jahre) {
    const arten = new Set(bereich.zeilen.map((z) => z.werte[j] && z.werte[j].art).filter(Boolean));
    const th = el("th", j, { scope: "col" });
    if (arten.size === 1) { const [art] = arten; th.append(el("small", ART[art] || art)); }
    if (j === String(uebersicht.planjahr)) th.className = "planjahr";
    kopf.append(th);
  }
  thead.append(kopf);
  for (const z of bereich.zeilen) {
    if (!Object.values(z.werte).some((w) => passt(w.status))) continue;
    const tr = el("tr"), name = el("th", null, { scope: "row" });
    if (z.konto.startsWith("summe_")) { tr.className = "summe"; name.append(zeilenname(z)); }
    else name.append(el("span", z.konto, { class: "nr" }), " ", z.konto_name);
    if (z.konto_name_gedruckt) name.append(el("small", "im PDF: " + z.konto_name_gedruckt));
    tr.append(name);
    for (const j of bereich.jahre) {
      const td = el("td"), w = z.werte[j];
      if (w) {
        const stand = zustand(w);
        const knopf = el("button", null, {
          type: "button", tabindex: "-1", "data-id": w.id, "aria-pressed": "false", class: stand,
          title: stand === "ok" ? "" : STATUS[stand],
        });
        if (stand !== "ok") knopf.append(zeichen(stand), el("span", STATUS[stand] + ": ", { class: "nur-vorlesen" }));
        knopf.append(deutsch(w.betrag));
        knopf.onclick = () => waehleBetrag(knopf, z, j, w);
        td.append(knopf);
      }
      tr.append(td);
    }
    rumpf.append(tr);
  }
  tabelle.append(thead, rumpf);
  const leer = !rumpf.children.length;
  $("tabelle").replaceChildren(leer ? el("p", "In diesem Bereich passt kein Betrag zum Filter.", { class: "leer" }) : tabelle);
  const erste = rumpf.querySelector("button");
  if (erste) erste.tabIndex = 0;
}

// ---- Beleg im PDF ----
function setzeZoom(stufe, zurFundstelle) {
  zoom = Math.max(0, Math.min(ZOOM.length - 1, stufe));
  const rahmen = $("blatt-rahmen"), bild = $("bild");
  const mitte = bild.clientHeight ? (rahmen.scrollTop + rahmen.clientHeight / 2) / bild.clientHeight : 0;
  $("blatt").style.width = ZOOM[zoom] + "%";
  $("zoom-wert").textContent = ZOOM[zoom] + " %";
  $("zoom-minus").disabled = zoom === 0;
  $("zoom-plus").disabled = zoom === ZOOM.length - 1;
  if (fundbox) {
    const [x0, oben, x1, unten] = fundbox;
    rahmen.scrollTop = (oben + unten) / 2 * bild.clientHeight - rahmen.clientHeight / 2;
    rahmen.scrollLeft = (x0 + x1) / 2 * bild.clientWidth - rahmen.clientWidth / 2;
    // In schmalen Fenstern rollt die ganze Seite statt des Rahmens.
    const blatt = bild.getBoundingClientRect(), hoehe = blatt.top + (oben + unten) / 2 * blatt.height;
    if (hoehe < 0 || hoehe > innerHeight) scrollBy(0, hoehe - innerHeight / 2);
  } else if (!zurFundstelle) rahmen.scrollTop = mitte * bild.clientHeight - rahmen.clientHeight / 2;
}

const PDF_FEHLT = "Die PDF zum Haushaltsplan wurde nicht gefunden, deshalb fehlen hier die Belege. " +
  "Beende das Programm und starte es mit der PDF neu:";
const PDF_BEFEHL = "haushaltsdaten ansicht <ordner> --pdf DATEI";
const ausPdf = () => uebersicht.datei.toLowerCase().endsWith(".pdf");

function belegMeldung(text) {
  $("blatt-meldung").textContent = text;
  if (text === PDF_FEHLT) $("blatt-meldung").append(el("code", PDF_BEFEHL));
  $("blatt").hidden = !!text;
  $("zoom").hidden = !!text;
}

function zeigeSeite(seite, box) {
  $("anleitung").hidden = true;
  $("beleg").hidden = false;
  fundbox = box;
  $("seite-titel").textContent = seite ? "PDF-Seite " + seite : "PDF-Seite";
  if (!uebersicht.hat_pdf || !seite) {
    belegMeldung(uebersicht.hat_pdf ? "Zu diesem Betrag ist keine PDF-Seite bekannt."
      : ausPdf() ? PDF_FEHLT : `Diese Beträge kommen aus ${uebersicht.datei}, dazu gibt es keine PDF-Seite.`);
    return;
  }
  const bild = $("bild"), marke = $("marke"), adresse = `/api/seite/${seite}.png`;
  const fertig = () => {
    belegMeldung("");
    marke.hidden = !box;
    if (box) {
      const [x0, oben, x1, unten] = box;
      marke.style.left = `calc(${x0 * 100}% - 4px)`;
      marke.style.top = `calc(${oben * 100}% - 3px)`;
      marke.style.width = `calc(${(x1 - x0) * 100}% + 8px)`;
      marke.style.height = `calc(${(unten - oben) * 100}% + 6px)`;
    }
    setzeZoom(box ? zoom : 0, true);
  };
  if (bild.getAttribute("src") === adresse && bild.complete && bild.naturalWidth) return fertig();
  belegMeldung(`Seite ${seite} wird geladen …`);
  bild.onload = fertig;
  bild.onerror = () => { bild.removeAttribute("src"); belegMeldung(`Seite ${seite} konnte nicht geladen werden.`); };
  bild.src = adresse;
}

async function waehleBetrag(knopf, zeile, jahr, wert) {
  if (gewaehlteZelle) gewaehlteZelle.setAttribute("aria-pressed", "false");
  for (const k of $("tabelle").querySelectorAll('button[tabindex="0"]')) k.tabIndex = -1;
  gewaehlteZelle = knopf;
  knopf.setAttribute("aria-pressed", "true");
  knopf.tabIndex = 0;
  const neu = !auswahl || auswahl.id !== wert.id;
  auswahl = wert;
  schritt("beleg");
  $("anleitung").hidden = true;
  $("detail").hidden = false;
  $("d-titel").textContent = `${zeilenname(zeile)}, ${jahr} (${ART[wert.art] || wert.art})`;
  const stand = zustand(wert), schild = el("span", null, { class: "schild " + stand });
  schild.append(zeichen(stand), STATUS[stand]);
  $("d-betrag").replaceChildren(deutsch(wert.betrag) + " €", schild);
  const saetze = {
    ok: "Eine Summenregel des Plans deckt diesen Betrag ab.",
    ungeprueft: "Keine Summenregel deckt diesen Betrag ab. Vergleiche ihn selbst mit dem PDF.",
    abweichung: "Eine Summe, zu der dieser Betrag gehört, stimmt nicht:",
    korrigiert: `Gelesen war ${deutsch(wert.original)}. Grund: ${wert.begruendung} Trägst du den gelesenen Betrag wieder ein, ist die Korrektur aufgehoben.`,
  };
  $("d-text").textContent = `${saetze[stand]}${stand === "ok" || stand === "ungeprueft" ? ` Im PDF gedruckt: ${deutsch(wert.gedruckt)}.` : ""}`;
  $("d-abweichungen").replaceChildren(...wert.abweichungen.map((a) => el("li", a)));
  if (neu) {
    $("korrektur-kasten").open = false;
    $("k-betrag").value = deutsch(wert.betrag);
    $("k-grund").value = "";
    meldeKorrektur("");
  }
  const fund = await holeJson("/api/fundstelle/" + wert.id);
  if (auswahl === wert) zeigeSeite(fund.seite, fund.box);
}

// ---- Korrektur ----
function meldeKorrektur(text, fehler) {
  $("k-meldung").textContent = text;
  $("k-meldung").className = fehler ? "fehler" : "";
}

$("korrektur").onsubmit = async (ereignis) => {
  ereignis.preventDefault();
  for (const [feld, text] of [["k-betrag", "Bitte den richtigen Betrag eintragen."], ["k-grund", "Bitte eine Begründung eintragen."]]) {
    if ($(feld).value.trim()) continue;
    meldeKorrektur(text, true);
    $(feld).focus();
    return;
  }
  const id = auswahl.id;
  const antwort = await hole("/api/korrektur", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, betrag: $("k-betrag").value, begruendung: $("k-grund").value }),
  });
  if (!antwort.ok) {
    const fehler = await antwort.json();
    meldeKorrektur(typeof fehler.detail === "string" ? fehler.detail : "Eingabe unvollständig.", true);
    return;
  }
  bereich = await holeJson("/api/bereich/" + bereichId);
  zeigeTabelle();
  const knopf = $("tabelle").querySelector(`button[data-id="${id}"]`);
  if (knopf) { auswahl = null; knopf.click(); knopf.focus({ preventScroll: true }); }
  meldeKorrektur("Korrektur gespeichert.");
};

// ---- Tastatur und Bedienelemente ----
document.addEventListener("keydown", (e) => {
  const aktiv = document.activeElement;
  if (e.key === "Escape" && $("herunterladen").open) {
    $("herunterladen").open = false;
    $("herunterladen").querySelector("summary").focus();
    return;
  }
  if (aktiv === $("blatt-rahmen") && !$("zoom").hidden && "+-0".includes(e.key)) {
    e.preventDefault();
    setzeZoom(e.key === "0" ? 0 : zoom + (e.key === "+" ? 1 : -1));
    return;
  }
  if (!e.key.startsWith("Arrow") || !aktiv || aktiv.tagName !== "BUTTON") return;
  const zelle = aktiv.closest("td");
  let ziel = null;
  if (zelle) {
    const reihe = zelle.parentElement;
    const quer = { ArrowLeft: zelle.previousElementSibling, ArrowRight: zelle.nextElementSibling }[e.key];
    const andere = { ArrowUp: reihe.previousElementSibling, ArrowDown: reihe.nextElementSibling }[e.key];
    ziel = (quer || (andere && andere.children[zelle.cellIndex]) || zelle).querySelector("button");
  } else if (aktiv.closest("#bereiche li")) {
    const alle = [...$("bereiche").querySelectorAll("details[open] li button")];
    ziel = alle[alle.indexOf(aktiv) + ({ ArrowUp: -1, ArrowDown: 1 }[e.key] || 0)];
  } else return;
  e.preventDefault();
  if (!ziel) return;
  aktiv.tabIndex = -1;
  ziel.tabIndex = 0;
  ziel.focus();
});

document.addEventListener("click", (e) => {
  if (!$("herunterladen").contains(e.target) || e.target.closest("a")) $("herunterladen").open = false;
});
for (const knopf of document.querySelectorAll("[data-zu]")) knopf.onclick = () => schritt(knopf.dataset.zu);
$("zoom-minus").onclick = () => setzeZoom(zoom - 1);
$("zoom-plus").onclick = () => setzeZoom(zoom + 1);
$("suche").oninput = zeigeBereiche;
for (const id of ["nur-abweichung", "nur-ungeprueft"]) {
  $(id).onchange = () => { zeigeBereiche(); zeigeTabelle(); };
}

// Was den ganzen Plan betrifft, steht offen oben. Einzelheiten zu Seiten bleiben zum Aufklappen.
function zeigeMeldungen() {
  const nebenbei = /übersprungen|^Seite \d+ wiederholt|^Veraltete Korrektur/;
  const wichtig = uebersicht.meldungen.filter((m) => !m.seite && !nebenbei.test(m.text));
  const uebrig = uebersicht.meldungen.filter((m) => !wichtig.includes(m));
  const saetze = wichtig.map((m) => m.text);
  if (!uebersicht.hat_pdf && ausPdf()) saetze.push(PDF_FEHLT);
  $("hinweise").hidden = !saetze.length;
  $("hinweise").querySelector("ul").replaceChildren(...saetze.map((s) => {
    const punkt = el("li", s);
    if (s === PDF_FEHLT) punkt.append(el("code", PDF_BEFEHL));
    return punkt;
  }));
  if (!uebrig.length) return;
  const kasten = $("meldungen");
  kasten.hidden = false;
  kasten.querySelector("summary").textContent = anzahl(uebrig.length, "Meldung", "Meldungen") + " aus dem Einlesen";
  kasten.querySelector("ul").replaceChildren(...uebrig.map((m) => {
    const punkt = el("li");
    if (m.seite) {
      const knopf = el("button", "Seite " + m.seite, { type: "button" });
      knopf.onclick = () => { $("detail").hidden = true; schritt("beleg"); zeigeSeite(m.seite, null); };
      punkt.append(knopf, " ");
    }
    punkt.append(m.text);
    return punkt;
  }));
}

(async () => {
  uebersicht = await holeJson("/api/bereiche");
  const liste = uebersicht.bereiche;
  const summe = (feld) => liste.reduce((s, b) => s + b[feld], 0);
  const [betraege, abweichungen, ungeprueft] = ["betraege", "abweichungen", "ungeprueft"].map(summe);
  const titel = `${uebersicht.kommune}, Haushaltsplan ${uebersicht.planjahr ?? ""}`.trim();
  $("titel").textContent = titel;
  document.title = titel + ": Beträge prüfen";
  $("stand").textContent = `${anzahl(betraege, "Betrag", "Beträge")} aus ${uebersicht.datei}: ` +
    (abweichungen ? anzahl(abweichungen, "Abweichung", "Abweichungen") : "keine Abweichung") +
    (ungeprueft ? `, ${zahl(ungeprueft)} ungeprüft` : ", keiner ungeprüft") +
    (uebersicht.seiten_fehlen ? `. Nicht übernommen: ${anzahl(uebersicht.seiten_fehlen, "Seite", "Seiten")}` : "") +
    (uebersicht.zeilen_fehlen ? `. Nicht lesbar: ${anzahl(uebersicht.zeilen_fehlen, "Zeile", "Zeilen")}` : "");
  for (const [id, n] of [["nur-abweichung", abweichungen], ["nur-ungeprueft", ungeprueft]]) {
    $(id).disabled = !n;
    $(id).nextElementSibling.textContent += ` (${zahl(n)})`;
  }
  zeigeMeldungen();
  if (!liste.length) {
    $("bereich-titel").textContent = "In diesem Ausgabeordner stehen keine Beträge.";
    return;
  }
  offen.add(gliedere(liste[0]).gruppe);
  zeigeBereiche();
  await waehleBereich(liste[0].id);
})();
