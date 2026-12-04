# HALVETH Zero-Layer

Dieser lokale Rust-Versuch prüft eine mögliche Freigaberegel für einen Software-Build. Zwei hinterlegte öffentliche Schlüssel müssen denselben Auftrag bestätigen. ML-DSA-87 verwendet gitterbasierte Mathematik. SLH-DSA-SHA2-256s verwendet Hashbäume. Beide sind Signaturverfahren. Sie halten die Daten des Auftrags im Klartext.

Der Auftrag bindet einen festen Protokollnamen samt Version und Verfahren, das Netz, die Regel, eine Auftragskennung und den SHA-256 des Artefakts. Netzwerk, Regel und erwartete Schlüssel kommen von der prüfenden Seite. Das feste Format ist ein experimentelles HALVETH-Format. Die Testschlüssel sind veröffentlichte Beispielwerte und ausschließlich für diesen Versuch gedacht.

## Selbst ausführen

Mit Rust 1.97 im Projektverzeichnis:

```bash
cargo test --release --locked --test build_approval -- --nocapture
```

Nach dem ersten Abruf der Bibliotheken funktioniert derselbe Befehl mit `--offline`. Der Test generiert beide Signaturen, prüft den Originalauftrag und neun Gegenproben. Dazu gehören die beiden Einzelsignaturen, Änderungen an jedem der vier Auftragsfelder, die Beschädigung je einer Signatur und ein zusätzlich angehängtes Byte.

## Gemessener Stand

| Größe | Ergebnis eines lokalen Release-Laufs am 4. Dezember 2026 |
|---|---:|
| ML-DSA-87 | 4.627 Signaturbytes |
| SLH-DSA-SHA2-256s | 29.792 Signaturbytes |
| Beide zusammen | 34.419 Signaturbytes |
| Signieren auf dem Windows-Entwicklungsrechner | 1,51 ms bzw. 211,80 ms |
| Beide Signaturen auf demselben Rechner prüfen | 0,45 ms |

Die Zeiten sind Einzelmessungen. Die Bibliothek verwendet `#![no_std]`. Der zusätzliche Compilercheck für `thumbv7em-none-eabi` bestand. Speichernutzung, Laufzeit auf dem Raspberry Pi, Constant-Time-Eigenschaften und Widerstand bei gemeinsam kompromittierter Schlüsselverwaltung sind offen. Der Prüfer erkennt eine unverändert wiederholte gültige Freigabe weiterhin als gültig. Für einmalige Ausführung müsste die ausführende Anwendung den Verbrauch der Auftragskennung dauerhaft festhalten. Die geprüfte Eigenschaft endet bei der lokalen Signaturentscheidung.

Ein möglicher Pilot für Wallet- oder Release-Teams ist die Doppelfreigabe seltener Schlüsselwechsel oder Softwarefreigaben. Zur Abnahme müsste eine unabhängige Implementierung dasselbe Format dekodieren, beide Signaturen prüfen und Änderungen an Auftrag, Regel oder Schlüsseln ablehnen. Der vorliegende Test beinhaltet weder einen Hardware-Signer noch einen Blockchain-Adapter.

[ML-DSA / FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [SLH-DSA / FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) · [Verwandter Quantus-PR zu SLH-DSA](https://github.com/Quantus-Network/chain/pull/746)

## Ein Testpaket installieren und den Zustand wiederfinden

Der lokale Pilot verwendet eine eigene Nachricht für die Installation von Quantus-Node-Paketen. Sie bindet Zielumgebung, Regelkennung, Auftrags-ID, eine dreiteilige numerische Releaseversion und den SHA-256 der Paketbytes. Bei der Einrichtung werden Ziel, Regel und beide öffentlichen Schlüssel im getrennten Betreiberverzeichnis festgelegt. Bei jeder Annahme prüft der Installer beide Signaturen, die tatsächlichen Paketbytes und die steigende Version. Mit einer Freigabe für einen gewöhnlichen Software-Build lässt sich die Installationsnachricht nicht ersetzen.

Mit Cargo und Python 3.11 oder neuer im Projektverzeichnis:

```bash
cargo build --locked --release --bin verify_update --example update_fixture
python -B pilot/test_node_update.py
python -B pilot/demo.py demo-station
python -B pilot/node_update.py status demo-station
```

`demo-station` muss bei der ersten Einrichtung neu sein. Die Demo speichert echte, inerte Testbytes unter `packages/<sha256>`. Die aktive Version ergibt sich aus dem jüngsten abgeschlossenen Auftrag in `state.db`. Die Statusabfrage prüft die installierte Datei. Nach einem Prozessabbruch setzt `python -B pilot/node_update.py recover demo-station` einen offenen Auftrag mit den bei der Annahme gesicherten Bytes fort. Ein erneuter Aufruf für eine verbrauchte ID liefert die frühere Quittung. Bereits überholte Versionen werden dadurch nicht erneut aktiv.

Für vorbereitete Laboraufträge stehen `init ROOT TARGET_HEX POLICY_HEX KEYS` und `apply ROOT MANIFEST SIGNATURES IMAGE` zur Verfügung. KEYS enthält 2.592 ML-Public-Key-Bytes und danach 64 SLH-Public-Key-Bytes. MANIFEST nutzt die feste Reihenfolge `>32s32s16sIII32s` (Big-Endian). SIGNATURES enthält zuerst ML-DSA-87, dann SLH-DSA-SHA2-256s. IMAGE ist eine einzelne Datei bis 64 MiB. Der Rust-Prüfer setzt zusätzlich die feste Installationsdomäne vor das Manifest. Für die Demo signieren veröffentlichte Testschlüssel auf einem Rechner.

Die elf Integrationstests prüfen auch fremde Schlüssel, fehlende Signaturen, geänderte Bytes, andere Ziele und Regeln, Versionsrückschritte, ID-Konflikte, fünf parallele Aufrufe und vier gezielte Prozessabbrüche. Ein Dateisystemobjekt allein gilt erst dann als aktiv, wenn die Datenbank den Auftrag als abgeschlossen führt. Geschützt ist dieser Installationspfad innerhalb eines vom Betreiber kontrollierten Verzeichnisses. Die Erstinstallation setzt dieses neue Verzeichnis voraus. Ein privilegierter Schreiber kann Dateien, Schlüssel, Versionshistorie oder den Prüfer ersetzen. Stromausfall, physisch getrennte Freigabegeräte, Austausch einer laufenden ARM64-Node, Dienstneustart und Betriebsprüfung sind eigene Abnahmen.
