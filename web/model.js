/* SPDX-License-Identifier: Apache-2.0
   Projection formulas adapted from HALVETH Perspektivkorridor 0.1.0.
   Copyright 2026 Juri Janovski. See NOTICE.
   Modified to draw the five stages of a local release approval. */
"use strict";
(() => {
  const layers = ["Paket", "Sollwert", "Signaturen", "Ablage", "Quittung"];
  const views = ["eye", "vortex", "corridor", "thrust"];
  const descriptions = [
    "Das ausgewählte Release ist Quantus v1.0.5 für Linux auf ARM64.",
    "Der Prüfer vergleicht den SHA-256 der Paketbytes mit dem gebundenen Sollwert.",
    "ML-DSA-87 und SLH-DSA-SHA2-256s bestätigen dasselbe Manifest für dasselbe Zielprofil.",
    "Die Teststation legt das geprüfte Archiv unter seinem SHA-256 ab.",
    "Die gespeicherten Bytes stimmen. Ein abgeschlossener Auftrag trägt Version, ID und SHA-256."
  ];
  function state(scenario, time) {
    const stop = {tamper:1, noSlh:2, noMl:2}[scenario];
    if (stop !== undefined && time >= stop) {
      const why = {tamper:"Ein Byte wurde nach der Freigabe geändert. Der Paketdigest weicht ab.",
        noSlh:"Der Auftrag enthält nur ML-DSA-87. Die zweite Signatur fehlt.",
        noMl:"Der Auftrag enthält nur SLH-DSA-SHA2-256s. Die erste Signatur fehlt."};
      return {index:stop, blocked:true, title:"Stopp · " + layers[stop], detail:why[scenario] + " Die Station hat 0 abgeschlossene Aufträge."};
    }
    if (scenario === "retry" && time >= 3) {
      return {index:time, blocked:false, title:time === 3 ? "Ablage bereits vorhanden" : "Frühere Quittung gefunden",
        detail:"Die Station erkennt dieselbe Auftrags-ID, prüft die gespeicherten Bytes und gibt dieselbe Quittung zurück. Der Zähler bleibt bei 1."};
    }
    return {index:time, blocked:false, title:layers[time], detail:descriptions[time]};
  }
  function point(layer, x, z, offset=0) {return {x,y:-0.98+layer*0.49+offset,z};}
  function corners(layer, offset=0) {
    return [[-1.11,-.63],[1.11,-.63],[1.11,.63],[-1.11,.63]].map(([x,z])=>point(layer,x,z,offset));
  }
  function project(p, view) {
    const {x,y,z}=p;
    switch(view) {
      case "eye": return [x,y,z];
      case "thrust": return [z,y,x];
      case "corridor": {const s=1.2/(2.6-z); return [x*s,y*s,z];}
      case "vortex": return [.82*x+.57*z,.32*x-.46*z+.83*y,-.47*x+.69*z+.55*y];
      default: throw new Error("unknown projection");
    }
  }
  globalThis.ReleaseModel = {layers, views, state, point, corners, project};
})();
