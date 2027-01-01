# HALVETH Zero-Layer

[HALVETH und LUCINETA · Einordnung der Softwarefreigabe](https://github.com/Juri-Halveth/halveth-forschungslabor/blob/main/SYSTEME.md)

Ein Release-Team möchte genau **ein Paket für ein bestimmtes Ziel** freigeben. Dieser kleine Forschungsprototyp prüft zwei Signaturen über dieselbe Nachricht und legt nur die genehmigten Bytes in einer lokalen Station ab. Er funktioniert ohne Blockchain, Wallet oder laufende Node.

**Die Regel** verlangt eine gültige ML-DSA-87-Signatur **und** eine gültige SLH-DSA-SHA2-256s-Signatur. Außerdem müssen Ziel, Policy, Auftrags-ID, Version und der SHA-256 der Paketbytes zu den Regeln der Station passen. `installed` bezeichnet eine geprüfte Datei und den abgeschlossenen SQLite-Eintrag. Der Pilot entpackt, startet und ersetzt keinen Dienst.

> **Laborbetrieb.** Die Beispiele erzeugen beide Signaturen mit öffentlichen, reproduzierbaren Testschlüsseln in einem Prozess. Jede Person kann dieselben Schlüssel erzeugen. Das Beispiel belegt weder zwei unabhängige Freigebende noch eine Herstellerfreigabe.

## In einer neuen Station ausprobieren

Vorausgesetzt sind Python ab 3.11 mit SQLite, eine Rust-Toolchain mit Cargo (getestet mit 1.97.0) und ein lokales Dateisystem. Python nutzt die Standardbibliothek. Cargo verwendet [ml-dsa 0.1.2 und slh-dsa 0.2.0](Cargo.toml) mit [gesperrten Abhängigkeiten](Cargo.lock). Die Python-Skripte erwarten den normalen Cargo-Ausgabeordner `target/release` im Projekt.

Im Projektverzeichnis, mit `python3` anstelle von `python`, falls nötig. `cargo fetch --locked` benötigt beim ersten Abruf Netz. Bei gefülltem Cache kann die erste Zeile entfallen.

```sh
cargo fetch --locked
cargo test --release --locked --offline --test build_approval -- --nocapture
cargo build --locked --offline --release --bin verify_update --example update_fixture
python -B pilot/test_node_update.py
python -B pilot/demo.py ../demo-station
python -B pilot/node_update.py status ../demo-station
```

Das Stationsverzeichnis darf noch nicht existieren. Die Demo schreibt 35 inerte Bytes. `first` und `retry` müssen gleich sein. `status` zeigt Version `1.0.0`, `"pending": null` und `"completed": 1`. Die Zeiten im Rust-Test sind Einzelwerte des jeweiligen Rechners. Durchsatz und Laufzeit auf einem Raspberry Pi sind offen.

## Ein echtes Quantus-Archiv als Testdaten

```sh
bash demo.sh
```

Alternativ unter PowerShell mit `python -B pilot/quantus_release_demo.py`. Die Demo lädt das fest ausgewählte [Linux-ARM64-Archiv v1.0.5](https://github.com/Quantus-Network/chain/releases/expanded_assets/v1.0.5), baut die Werkzeuge und meldet den Pfad zur Quittung. Mit vorhandenem Archiv und Cargo-Cache geht es auch offline.

```sh
bash demo.sh --offline --archive ../quantus-node-v1.0.5-aarch64-unknown-linux-gnu.tar.gz --station ../quantus-station
python -B pilot/node_update.py status ../quantus-station
```

Der [Adapter](pilot/quantus_release_demo.py) prüft Größe und veröffentlichten SHA-256, lässt das Manifest für das **komprimierte Archiv** lokal signieren und liest die enthaltene Datei nach der Ablage zum Hashen als Datenstrom. Drei Gegenproben, Original und Wiederholung stehen in der [Referenzquittung](web/receipt.json). Öffne nach dem Klonen [web/index.html](web/index.html) lokal im Browser. Das interaktive Modell illustriert die Schritte. Die kryptografische Prüfung läuft in Rust.

[Quantus-Vergleich mit PR #746 und exakten Grenzen](QUANTUS.md) · Die Paketfreigabe arbeitet außerhalb der Chain. Der verglichene PR wählt pro Transaktionssignatur ein Verfahren. Quantus ist der technische Bezug des Versuchs. Eine Kooperation oder Übernahme wird nicht vorausgesetzt.

## Welche Bytes zählen

Der [Rust-Kern](src/lib.rs) verwendet zwei getrennte v1-Nachrichten. Jede beginnt mit den angegebenen ASCII-Bytes samt abschließendem Nullbyte. Darauf folgen ausschließlich feste Felder in der angegebenen Reihenfolge.

| Zweck | Präfix einschließlich `\0` | Felder in Byte |
|---|---|---|
| Build | `HALVETH/approve-build/v1/ML-DSA-87+SLH-DSA-SHA2-256s\0` | Netz 32, Policy 32, ID 16, SHA-256 32 |
| Installation | `HALVETH/install/quantus-node/v1/ML-DSA-87+SLH-DSA-SHA2-256s\0` | Ziel 32, Policy 32, ID 16, Version 3 × u32 Big-Endian, SHA-256 32 |

Die Build-Nachricht misst 165 Byte, die Installationsnachricht 184 Byte einschließlich des 124-Byte-Manifests (`>32s32s16sIII32s`). Der [Prüfer](src/bin/verify_update.rs) erwartet auf stdin exakt 37.199 Byte. Zuerst kommen die beiden öffentlichen Schlüssel (2.592 und 64 Byte), dann das Manifest und die beiden Signaturen (4.627 und 29.792 Byte). ML steht jeweils vor SLH. Fehler in einem Verfahren beenden die Freigabe. Die 34.419 Signaturbytes sagen nichts über eine Addition von Sicherheitsbits aus.

Die Bibliothek prüft die ihr übergebene Nachricht mit den übergebenen Schlüsseln. Der [Installer](pilot/node_update.py) setzt die Betreiberregeln durch. Für eigene vorbereitete Labordaten gibt es folgende Aufrufe.

```text
python -B pilot/node_update.py init ROOT TARGET_HEX POLICY_HEX KEYS
python -B pilot/node_update.py apply ROOT MANIFEST SIGNATURES IMAGE
python -B pilot/node_update.py recover ROOT
python -B pilot/node_update.py status ROOT
```

- `init` bindet Ziel und Policy (je 32 Byte in Hex) sowie die binäre Schlüsseldatei in `state.db`. `apply` nimmt keine Schlüssel an. Der Betreiber muss die Herkunft der Schlüssel vorab prüfen.
- [Test](tests/build_approval.rs) und [Beispiel](examples/update_fixture.rs) verwenden für ML 32-mal den Bytewert 1 und für SLH drei getrennte 32-Byte-Blöcke mit 2, 3 und 4. Varianten ersetzen 1 durch 21 oder 2 durch 22. Die vier bekannten öffentlichen Schlüssel erfordern bei `init` ausdrücklich `--allow-test-keys`. Beide Demos erlauben sie absichtlich. Das erkennt weder beliebige weitere Testschlüssel noch überprüft es bereits eingerichtete Stationen.
- `IMAGE` muss eine reguläre Datei mit 1 Byte bis 64 MiB sein. Der Installer vergleicht den Hash der eingelesenen Bytes mit dem Manifest. Für neue IDs muss die numerische Version strikt steigen. Dieselbe ID mit anderem Manifest wird zurückgewiesen. Eine gültige Wiederholung liefert die frühere Quittung und reaktiviert keine überholte Version.
- SQLite serialisiert die Schreibphasen und lässt höchstens einen offenen Auftrag zu. `recover` nutzt die bei der Annahme gespeicherten Bytes. Erst nach erneuter Prüfung und bytegleichem Zurücklesen aus `packages/<sha256>` wird `installed` eingetragen. Bei widersprüchlicher Ablage bleibt der Auftrag offen. `status` prüft die Datei der höchsten abgeschlossenen Version. Eine Wiederholung prüft die Datei des betreffenden Auftrags.

## Wiederanlauf und Geltungsbereich der Freigabe

Eine neue Station entsteht zunächst in einem privaten Nachbarverzeichnis. Schema und Policy werden gemeinsam in einer SQLite-Transaktion geschrieben. Erst danach erhält die Station ihren Namen. Ein vorhandenes Ziel bleibt erhalten, auch wenn es noch leer ist. Linux benötigt dafür `renameat2` mit `RENAME_NOREPLACE`, Windows nutzt `os.rename`, macOS `renamex_np` mit `RENAME_EXCL`. Fehlt die passende Betriebssystemfunktion, stoppt die Anlage.

Nach einem Abbruch bei `init` zuerst den Zielpfad prüfen. Ist er noch frei, kann `init` erneut laufen. Ein zurückgebliebenes Verzeichnis `.halveth-init-*` ist keine Station am Zielpfad. Seine Herkunft und eine mögliche laufende Initialisierung müssen vor einer manuellen Bereinigung geklärt sein. Eine beschädigte Altstation bleibt erhalten. Bei fehlender, mehrfacher oder strukturell ungültiger Policy stoppen `status`, `recover` und `apply`. Die Prüfung bindet Datentyp und Länge der drei Felder. Für die Vertrauenswürdigkeit ihres Inhalts bleibt der Betreiber verantwortlich.

Für den offenen Auftrag ist unter der SQLite-Schreibsperre genau ein Arbeitsname reserviert, `packages/.halveth-<sha256>.part`. Beim erneuten Versuch entfernt der Installer dort nur eine reguläre Datei mit genau einem Dateilink, deren Inhalt ein Präfix des erneut geprüften Pakets ist. Andere Inhalte bleiben zur Prüfung liegen. Alte zufällig benannte Dateien lassen sich keinem Auftrag sicher zuordnen und werden nicht pauschal gelöscht.

**Dauerhaftigkeit beim Wiederanlauf (ZL-006).** Auf POSIX wird das Paketverzeichnis nach dem bytegleichen Zurücklesen und vor dem SQLite-Abschluss synchronisiert, auch wenn der Dateiersatz bereits bei einem früheren Versuch gelungen ist. Scheitert das Öffnen oder `fsync` des Verzeichnisses, bleibt der Auftrag offen; die vorherige aktive Version und die geprüfte Paketkopie in der Datenbank bleiben erhalten. `recover` holt die Synchronisierung nach, ohne vorhandene korrekte Paketbytes erneut zu schreiben. Bereits abgeschlossene Aufträge werden weiterhin nur geprüft. Diese Korrektur nutzt die bestehende Annahme eines zuvor synchronisierten Paketdateiinhalts und kontrollierter Pfade. Sie ergänzt keine Verzeichnis-Synchronisierung unter Windows und ist kein Nachweis für physische Stromausfallfestigkeit.

Beim Einlesen prüft der Installer die geöffnete Datei. Er weist symbolische Links in der letzten Pfadkomponente zurück, unter Windows auch andere Reparse Points. Verzeichnisse und übergeordnete Pfadkomponenten müssen unter Betreiberkontrolle bleiben. Der Paketvergleich und beide Signaturprüfungen bleiben erforderlich.

### Entscheidungen für einen späteren Betrieb

- **Mindestversion.** Jede Station führt ihre eigene Historie. Eine frische Station mit gleichem Ziel, gleicher Policy und gleichen Schlüsseln kann eine früher signierte Version annehmen. Für eine gemeinsame Untergrenze brauchen die Stationen einen authentisierten Mindeststand mit definiertem Geltungsbereich, Schutz vor Rückspielen und einer Regel für fehlende oder veraltete Informationen.
- **Widerruf.** Eine höhere Version hebt eine bereits angenommene Freigabe nicht auf. `recover` setzt den offenen Auftrag fort. Ist die Freigabe strittig, die Wiederaufnahme bis zur Entscheidung aussetzen. Ein künftiger Widerruf braucht eine eigene authentisierte Entscheidung für die konkrete Freigabe, dauerhaft gespeicherten Sperrstatus und eine eindeutige Reihenfolge gegenüber der Aktivierung. Bereits aktivierte Pakete benötigen eine eigene Regel.

## Wie weit die Prüfung trägt

Die [Integrationstests](pilot/test_node_update.py) beenden Kindprozesse mit `os._exit(79)` vor dem Eintragen der Policy, nach Annahme, vor dem Schreiben, unmittelbar vor dem Dateiersatz, nach der Ablage vor dem Datenbankabschluss und nach Abschluss vor der Antwort. Separate Speichertests simulieren eine ausgebliebene Ablage sowie Fehler beim Öffnen und Synchronisieren des Paketverzeichnisses nach dem Dateiersatz. Die Tests umfassen parallele Aufrufe, Wiederaufnahme, ungültige Policys, Dateitypen, Änderungen an abgelegten Dateien und die beiden Betriebsentscheidungen. Sie simulieren keinen Stromausfall.

Der Betreiber muss Verzeichnisse, Pfadkomponenten, SQLite samt Versionshistorie, Schlüsselkonfiguration und Prüfer kontrollieren. Die Station setzt funktionierende SQLite-Sperren und atomaren Dateiersatz voraus. Auf POSIX wird auch das Paketverzeichnis synchronisiert. Die Versionsgrenze gilt innerhalb der erhaltenen Datenbank. Getrennte Schlüsselverwahrung, Schutz vor Rückspielen der gesamten Station, Stromausfallfestigkeit und Dienstumschaltung brauchen eigene Nachweise.

[Apache-2.0](LICENSE) · [Herkunft der Projektionen](NOTICE) · [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final)
