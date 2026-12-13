# HALVETH Zero-Layer · v2 Research Preview

**Forschungsstand für isolierte Tests.** Das Freigabeprotokoll ist v2. Neue Stationen verwenden Ablagerevision 4. Die produktive Nutzung, eine Mainnet-Anbindung und die Übernahme in den Hauptzweig sind nicht Gegenstand dieser Vorschau. Die [Testanleitung](#vollständige-lokale-tests-und-ci) verwendet öffentliche Testschlüssel.

**[Reproduce the Quantus DevNet demo in English](research/devnet/README.md)**
· [Messwerte und Skalierungsgrenze](research/devnet/COST.md)
· [Prüfstand für den Release](research/RELEASE-v2.md)

Die Release-Vorbereitung basiert auf `45fd1710c62d287b084dc8d357644594c63e6cc8`.
Sie ergänzt Tests, Messungen und Anleitungen. Das Demo-Netz hat einen einzelnen
lokalen Knoten. HALVETH signiert die Mindestversion. Quantus protokolliert
eine Referenz auf das Zertifikat. Beide Stationsmodelle lesen dasselbe lokale
Zertifikatsverzeichnis. Die Bereitstellung auf getrennten Geräten bleibt offen.

Dieser Branch integriert die ZL-001 bis ZL-007 Korrekturen, den doppelt
signierten ZL-005-Widerruf, eine Seitenmigration der Ablage 2 → 3 → 4 und den
ZL-004-Mindestversionsadapter für eine isolierte Quantus DevNet. Die einzige
aktuelle Ablagerevision ist **4**; das signierte Installationsprotokoll bleibt
**v2**. [Integrationsvertrag, Prüfung und Grenzen](research/INTEGRATION-v2-PRUEFBERICHT.md).

`pilot/node_update.py` bleibt der lokale Installationskern. Eine an Quantus
gebundene Laborstation wird mit `pilot/integrated_station.py` erstellt und
bedient. Sie prüft vor jeder Annahme und vor jedem Abschluss eine vollständige
aktuelle Devchain-Sicht. Ohne diese Sicht stoppt die Installation. Der
historische lokale Laborpfad und seine Tests bleiben für die Rückprüfung
erhalten; er ist keine netzgebundene Freigabe. Ein Mindeststand schaltet keinen
laufenden Dienst oder Node um.

Der [Vergleich mit der veröffentlichten v1](research/VERGLEICH.md) beschreibt die gemeinsame Artefaktbindung, den zusätzlichen Aufwand und die offenen Grenzen. Dieser Branch verwendet ein eigenes Nachrichtenformat und ausschließlich neue Laborstationen. Die öffentliche v1 bleibt separat.

Ein Release-Team möchte genau **ein Paket für ein bestimmtes Ziel** freigeben. Der lokale Kern prüft zwei Signaturen über dieselbe Nachricht und legt nur die genehmigten Bytes in einer Station ab. Dieser historische Laborpfad funktioniert ohne Blockchain, Wallet oder laufende Node. Die integrierte DevNet-Station verlangt zusätzlich die verifizierte Chain-Sicht.

**Die Regel** verlangt eine gültige ML-DSA-87-Signatur **und** eine gültige SLH-DSA-SHA2-256s-Signatur. Außerdem müssen Ziel, Policy, Auftrags-ID, Version und beide vollständigen Paketwerte SHA-512 und SHA3-512 zu den Regeln der Station passen. `installed` bezeichnet eine geprüfte Datei und den abgeschlossenen SQLite-Eintrag. Der Pilot entpackt, startet und ersetzt keinen Dienst.

> **Laborbetrieb.** Die Beispiele erzeugen beide Signaturen mit öffentlichen, reproduzierbaren Testschlüsseln in einem Prozess. Jede Person kann dieselben Schlüssel erzeugen. Das Beispiel belegt weder zwei unabhängige Freigebende noch eine Herstellerfreigabe.

## Integrierte Laborstation

`pilot/integrated_station.py` nimmt die Befehle `create`, `apply`, `recover`,
`status` und `revoke` an. Bei `create` folgen auf den neuen Stationspfad die
Hexwerte für Ziel und Policy, eine Schlüsseldatei und eine JSON-Policydatei.
Die JSON-Policy enthält exakt `schema="halveth-zl004-devchain-v1"`,
`genesis`, `group`, `issuer`, lokale `rpc`- und `ws`-Adressen sowie absolute
Pfade für `cli` und `certificates`. Der Katalog enthält nur binäre `.floor`-
Dateien mit dem 220-Byte-Body und 34.419 Signaturbytes. `--allow-test-keys`
ist ausschließlich für isolierte Beispiele vorgesehen. `status` meldet
den historischen Stationsstand und `active_eligible` für die aktuell
verifizierte DevNet-Sicht. Ohne erreichbare und fortschreitende gepinnte
Chain-Sicht wird keine neue Freigabe erteilt. Die vollständig ausgeführte
DevNet-Sequenz und ihre Eingaben stehen im
[Integrationsskript](research/zl004_devchain_integration.py).

## Vollständige lokale Tests und CI

Die [CI](.github/workflows/check.yml) nutzt die [gemeinsame Testsuite](research/run_full_suite.py)
unter Linux, Windows und Linux ARM64. Ein eigener Linux-x64-Job führt die
[isolierte DevNet-Demo](research/devnet/README.md) aus.
Für die lokalen Tests im vollständigen Git-Checkout genügen nach Einrichtung
von Rust und Python die folgenden Befehle mit einem freien Zielpfad.

```sh
cargo fetch --locked
python -B research/ci.py ../zero-layer-test
```

Für das Entwickler-ZIP zusätzlich `--fixtures ../migration-fixtures` an den
Python-Aufruf anhängen. Der Test liest drei festgelegte historische Dateien
für die Altablagen bytegenau ein und prüft ihre SHA-256-Werte vor Gebrauch.
Das Ergebnis steht in `../zero-layer-test/suite/receipt.json`. Im selben
Verzeichnis liegt pro Prüfkommando ein Log. Die abschließende lokale Demo
und die Statusabfrage erscheinen im Terminal.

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

## Optionales Archivbeispiel

Die Quittung und die Browserdarstellung unter `web/` sowie `QUANTUS.md` dokumentieren den ursprünglichen v1-Stand. Der angepasste Adapter nutzt die v2-Policy und den v2-Dateinamen. Das Archivbeispiel war kein Teil des v2-Versuchs.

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

Der [Rust-Kern](src/lib.rs) trennt vier v2-Nachrichten. Jede beginnt mit den angegebenen ASCII-Bytes samt abschließendem Nullbyte. Darauf folgen ausschließlich feste Felder in der angegebenen Reihenfolge.

| Zweck | Präfix einschließlich `\0` | Felder in Byte |
|---|---|---|
| Build | `HALVETH/approve-build/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0` | Netz 32, Policy 32, ID 16, SHA-512 64, SHA3-512 64 |
| Installation | `HALVETH/install/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0` | Ziel 32, Policy 32, ID 16, Version 3 × u32 Big-Endian, SHA-512 64, SHA3-512 64 |
| Widerruf | `HALVETH/revoke/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0` | Exakt dieselben 220 Bytes wie bei der betreffenden Installation |
| Mindestversion | `HALVETH/min-version/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0` | Kennung 8, Genesis 32, Gruppe 32, Ziel 32, Policy 32, Sequenz 8, Version 12, SHA-512 des Vorgängerzertifikats 64 |

Die Build-Nachricht misst 278 Byte, die Installationsnachricht 297 Byte einschließlich des 220-Byte-Manifests (`>32s32s16sIII64s64s`). Der [Prüfer](src/bin/verify_update.rs) erwartet auf stdin exakt 37.295 Byte. Zuerst kommen die beiden öffentlichen Schlüssel (2.592 und 64 Byte), dann das Manifest und die beiden Signaturen (4.627 und 29.792 Byte). ML steht jeweils vor SLH. Fehler in einem Verfahren beenden die Freigabe. Die 34.419 Signaturbytes sagen nichts über eine Addition von Sicherheitsbits aus.

Die Bibliothek prüft die ihr übergebene Nachricht mit den übergebenen Schlüsseln. Der [Installer](pilot/node_update.py) setzt die Betreiberregeln durch. Für eigene vorbereitete Labordaten gibt es folgende Aufrufe.

```text
python -B pilot/node_update.py init ROOT TARGET_HEX POLICY_HEX KEYS
python -B pilot/node_update.py apply ROOT MANIFEST SIGNATURES IMAGE
python -B pilot/node_update.py recover ROOT
python -B pilot/node_update.py status ROOT
```

- `init` bindet Ziel und Policy (je 32 Byte in Hex) sowie die binäre Schlüsseldatei in `state-v2.db` mit `user_version=4` (Ablagerevision, nicht Kryptografieprofil). Der Installer verweigert Verzeichnisse mit `state.db` und ältere v2-Ablagen. Eine automatische Migration im Installer ist ausgeschlossen; die gesondert geprüften Seitenmigrationen 2 → 3 und 3 → 4 schreiben nur neue Stationen. Bestehende Stationen nicht durch Neuinitialisierung oder manuelles Ändern der Kennung ersetzen. `apply` nimmt keine Schlüssel an. Der Betreiber muss die Herkunft der Schlüssel vorab prüfen.
- [Test](tests/build_approval.rs) und [Beispiel](examples/update_fixture.rs) verwenden für ML 32-mal den Bytewert 1 und für SLH drei getrennte 32-Byte-Blöcke mit 2, 3 und 4. Varianten ersetzen 1 durch 21 oder 2 durch 22. Die vier bekannten öffentlichen Schlüssel erfordern bei `init` ausdrücklich `--allow-test-keys`. Beide Demos erlauben sie absichtlich. Das erkennt weder beliebige weitere Testschlüssel noch überprüft es bereits eingerichtete Stationen.
- `IMAGE` muss eine reguläre Datei mit 1 Byte bis 64 MiB sein. Der Installer vergleicht beide vollständigen Hashwerte derselben eingelesenen Bytes mit dem Manifest. Für neue IDs muss die numerische Version strikt steigen. Dieselbe ID mit anderem Manifest wird zurückgewiesen. Eine gültige Wiederholung liefert die frühere Quittung und reaktiviert keine überholte Version.
- SQLite serialisiert die Schreibphasen und lässt höchstens einen offenen Auftrag zu. `recover` nutzt die bei der Annahme gespeicherten Bytes. Erst nach erneuter Prüfung und bytegleichem Zurücklesen aus `packages/<package_id>` wird `installed` eingetragen. Bei widersprüchlicher Ablage bleibt der Auftrag offen. `status` prüft die Datei der höchsten abgeschlossenen Version. Eine Wiederholung prüft die Datei des betreffenden Auftrags.

**ZL-007: Dateiadresse und Integrität sind getrennt.** Der Dateiname `package_id` ist jetzt `req-` gefolgt von allen 32 Hexzeichen der signierten 16-Byte-Auftrags-ID. Diese Kodierung ist injektiv; die SQLite-Primärschlüsselregel verhindert zwei verschiedene Manifeste unter derselben ID innerhalb einer intakten Station. Die beiden vollständigen 64-Byte-Hashwerte bleiben für die Paketprüfung verpflichtend. Verschiedene Aufträge erhalten auch bei identischen Paketbytes getrennte Dateien; die frühere inhaltsbasierte Deduplizierung entfällt.

Bei neuen Aufträgen prüft der Installer unter der Schreibsperre, dass weder der endgültige Pfad noch der Arbeitsname belegt ist. Ein Konflikt (auch identische, aber keinem Auftrag zugeordnete Bytes) führt zur Ablehnung **vor** der dauerhaften Annahme. Der Installer überschreibt keine fremden Dateien. Unabhängige spätere Aufträge bleiben zulässig, sofern ihre eigenen Prüfungen bestehen. Die Dateiveröffentlichung verwendet eine atomare Umbenennung ohne Ersetzung bestehender Ziele. Fehler oder Konflikte, die erst nach der Annahme auftreten, lassen den Auftrag weiterhin offen; die Paketkopie bleibt erhalten und der Betreiber muss den Konflikt vor `recover` klären. Ein authentisierter Widerruf kann den angenommenen Auftrag inzwischen sperren. Die übergeordneten Pfade und die SQLite-Historie müssen weiterhin vertrauenswürdig sein.

Das Feld `sha512` und das Feld `sha3_512` in der Quittung enthalten unverändert die vollständigen Hexwerte. `profile="v2"`, signierter Nachrichtenvertrag und Verifier bleiben unverändert. Die geänderte Bedeutung von `package_id` gilt nur für die neue Ablagerevision; frühere Web-Belege und Messungen dokumentieren ihre damaligen Stände.

## Wiederanlauf und Geltungsbereich der Freigabe

Eine neue Station entsteht zunächst in einem privaten Nachbarverzeichnis. Schema und Policy werden gemeinsam in einer SQLite-Transaktion geschrieben. Erst danach erhält die Station ihren Namen. Ein vorhandenes Ziel bleibt erhalten, auch wenn es noch leer ist. Linux benötigt dafür `renameat2` mit `RENAME_NOREPLACE`, Windows nutzt `os.rename`, macOS `renamex_np` mit `RENAME_EXCL`. Fehlt die passende Betriebssystemfunktion, stoppt die Anlage.

Nach einem Abbruch bei `init` zuerst den Zielpfad prüfen. Ist er noch frei, kann `init` erneut laufen. Ein zurückgebliebenes Verzeichnis `.halveth-init-*` ist keine Station am Zielpfad. Seine Herkunft und eine mögliche laufende Initialisierung müssen vor einer manuellen Bereinigung geklärt sein. Eine beschädigte Altstation bleibt erhalten. Bei fehlender, mehrfacher oder strukturell ungültiger Policy stoppen `status`, `recover` und `apply`. Die Prüfung bindet Datentyp und Länge der drei Felder. Für die Vertrauenswürdigkeit ihres Inhalts bleibt der Betreiber verantwortlich.

Für den offenen Auftrag ist unter der SQLite-Schreibsperre genau ein Arbeitsname reserviert, `packages/.halveth-<package_id>.part`. Beim erneuten Versuch entfernt der Installer dort nur eine reguläre Datei mit genau einem Dateilink, deren Inhalt ein Präfix des erneut geprüften Pakets ist. Andere Inhalte bleiben zur Prüfung liegen. Alte zufällig benannte Dateien lassen sich keinem Auftrag sicher zuordnen und werden nicht pauschal gelöscht.

**Dauerhaftigkeit beim Wiederanlauf (ZL-006).** Auf POSIX wird das Paketverzeichnis nach dem bytegleichen Zurücklesen und vor dem SQLite-Abschluss synchronisiert, auch wenn der Dateiersatz bereits bei einem früheren Versuch gelungen ist. Scheitert das Öffnen oder `fsync` des Verzeichnisses, bleibt der Auftrag offen; die vorherige aktive Version und die geprüfte Paketkopie in der Datenbank bleiben erhalten. `recover` holt die Synchronisierung nach, ohne vorhandene korrekte Paketbytes erneut zu schreiben. Bereits abgeschlossene Aufträge werden weiterhin nur geprüft. Diese Korrektur nutzt die bestehende Annahme eines zuvor synchronisierten Paketdateiinhalts und kontrollierter Pfade. Sie ergänzt keine Verzeichnis-Synchronisierung unter Windows und ist kein Nachweis für physische Stromausfallfestigkeit.

Beim Einlesen prüft der Installer die geöffnete Datei. Er weist symbolische Links in der letzten Pfadkomponente zurück, unter Windows auch andere Reparse Points. Verzeichnisse und übergeordnete Pfadkomponenten müssen unter Betreiberkontrolle bleiben. Der Paketvergleich und beide Signaturprüfungen bleiben erforderlich. Die neue Ablage nutzt dieselbe atomare No-Replace-Operation wie die Stationsinitialisierung auch für Paketdateien.

### Entscheidungen für einen späteren Betrieb

- **ZL-004 ist für die isolierte DevNet als Adapterkandidat implementiert.** Ein eigener HALVETH-Beschluss wird mit beiden Signaturen geprüft; ein signierter `System.remark_with_event`-Eintrag des gebundenen Herausgebers ordnet seine Veröffentlichung. Die Station verlangt die gebundene Genesis, vollständige Block- und Ereignishistorie, Finalisierung und beobachteten Blockfortschritt. Eine abgetrennte oder veraltete Sicht stoppt. Globale Aktualität auf einem verteilten Produktionsnetz und eine atomare Reihenfolge zwischen Veröffentlichung und lokalem Installations-Commit bleiben offen.
- **ZL-005 ist lokal in Ablage 4 implementiert.** Der eigene doppelt signierte Widerruf sperrt den exakt gebundenen Auftrag auch zwischen Annahme und Abschluss. Bereits abgelegte Paketbytes bleiben historisch vorhanden; die aktive Statusauskunft gibt einen widerrufenen letzten Auftrag nicht mehr frei. Verteilte Widerrufsweitergabe, Dienst-Stopp, Gesamtdatenbank-Rollback und produktiver Cutover bleiben offen.

## Wie weit die Prüfung trägt

Die [Integrationstests](pilot/test_node_update.py) beenden Kindprozesse mit `os._exit(79)` vor dem Eintragen der Policy, nach Annahme, vor dem Schreiben, unmittelbar vor dem Dateiersatz, nach der Ablage vor dem Datenbankabschluss und nach Abschluss vor der Antwort. Separate Speichertests simulieren eine ausgebliebene Ablage sowie Fehler beim Öffnen und Synchronisieren des Paketverzeichnisses nach dem Dateiersatz. Die Tests umfassen parallele Aufrufe, Wiederaufnahme, ungültige Policys, Dateitypen, Änderungen an abgelegten Dateien und die beiden Betriebsentscheidungen. Sie simulieren keinen Stromausfall.

Der Betreiber muss Verzeichnisse, Pfadkomponenten, SQLite samt Versionshistorie, Schlüsselkonfiguration und Prüfer kontrollieren. Die Station setzt funktionierende SQLite-Sperren und atomare Dateiveröffentlichung ohne Ersetzung voraus. Auf POSIX wird auch das Paketverzeichnis synchronisiert. Die Versionsgrenze gilt innerhalb der erhaltenen Datenbank. Getrennte Schlüsselverwahrung, Schutz vor Rückspielen der gesamten Station, Stromausfallfestigkeit und Dienstumschaltung brauchen eigene Nachweise.

[Apache-2.0](LICENSE) · [Herkunft der Projektionen](NOTICE) · [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final)
