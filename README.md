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
