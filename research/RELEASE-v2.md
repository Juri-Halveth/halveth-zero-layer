# HALVETH Zero-Layer v2 · Release-Vorbereitung

**Lokaler Forschungsstand vom 12. Dezember 2026** auf
`codex/zero-layer-v2-integration`. Die einzige Entwicklungsbasis ist
`45fd1710c62d287b084dc8d357644594c63e6cc8`. Installer, Rust-Code, Cargo-Dateien,
Quantus-Adapter, Migrationslogik und bestehende Tests blieben unverändert.
Der [Integrationsbericht](INTEGRATION-v2-PRUEFBERICHT.md) bezieht sich auf den
früheren Lauf mit Inklusion in Block 122. Diese Seite dokumentiert die
zusätzlichen Messungen und zwei neue DevNet-Läufe.

[English demo guide](devnet/README.md) · [Scan cost](devnet/COST.md)
· [Measurements](devnet/samples.json) · [CI configuration](../.github/workflows/check.yml)

## Prüfumfang

| Prüfung | Lokaler Nachweis |
| --- | --- |
| Windows x64, Python 3.14.6, Rust 1.97.0 | Git-Historie, 8/8 Prüfkommandos und lokale Demo mit Status |
| Windows x64, Python 3.11.15, Rust 1.97.0 | Frisches Quellverzeichnis ohne Git, 8/8 und Demo mit Status |
| WSL2 Linux x64, Python 3.14.4, Rust 1.98.0-nightly vom 2. Juni 2026 | Separate Testdateien, 8/8 und Demo mit Status |
| Linux ARM64 unter QEMU 10.2.1 auf WSL2 x64 | 5/5 Rust-Tests und 3/3 Verifier mit gespeicherten echten Signaturen |
| GitHub Actions | Lokale Prüfung mit actionlint 1.7.12 bestanden. Lauf auf GitHub ausstehend |
| Quantus DevNet auf WSL2 x64 | Zwei isolierte Läufe mit jeweils 16 protokollierten Schritten und sechs Zeitmessungen |

Die [CI-Einstiegsroutine](ci.py) ruft die vorhandene [Suite](run_full_suite.py)
auf. Sie prüft Rust (5 Tests), baut alle Programme und Beispiele und prüft
Station, Widerruf (6), Integration (7), Offline-Modell (13), Migration von
Ablage 2 auf 3 sowie Migration von 3 auf 4 inklusive der Gesamtkette
(5 Prüfpunkte). Die Stationsregressionen ergaben auf Linux 39/39 und auf
Windows jeweils 34 bestandene Tests mit fünf plattformbedingten Auslassungen.
Jeder Teillauf muss Exit-Code 0 liefern. Die CI führt anschließend die lokale
Demo und die Statusabfrage aus. Ein eigener Linux-Job baut die Werkzeuge und
startet den isolierten DevNet-Versuch.

Die Migration benötigt die zwei historischen Installer und das damals
verwendete Rust-Bibliotheksmodul als Testdaten. Die Routine liest genau
diese drei Dateien aus der bestehenden Historie oder dem mitgelieferten
Verzeichnis `migration-fixtures`. Sie prüft deren fest hinterlegte SHA-256-Werte
vor dem Import und Bau. Die beiden Altablagen hatten identische Rust-Quellen,
daher verwenden sie Kopien desselben frisch gebauten historischen Prüfers.
Der integrierte v4-Prüfer wird aus dem aktuellen Quellbaum gebaut. Die
Kopierproben laufen in temporären Stationsverzeichnissen.

Der ARM64-Lauf verwendete das Rust-Ziel `aarch64-unknown-linux-gnu`, einen
lokal entpackten Cross-Linker und QEMU im isolierten Linux-Namensraum.
Die drei AArch64-Programme prüften jeweils einen 37.295-Byte-Datensatz aus
dem archivierten Integrationsversuch für Installation, Widerruf und
Mindestversion. Alle lieferten Exit-Code 0. Die Python-Station und die
Devchain liefen auf x64. Der vollständige ARM64-Job ist in der CI vorgesehen.
Ein physischer Pi und seine Leistung wurden nicht geprüft.

## Wiederholung mit isolierter Devchain

| Lauf | Inklusion | Erste im Szenario protokollierte Finalhöhe nach Inklusion | Finalhöhe im späteren RPC-Beleg |
| --- | ---: | ---: | ---: |
| Vorhandenes lokales Publikationswerkzeug | 12 | 38 | 63 |
| Werkzeuge mit `prepare.sh` neu aufgebaut | 16 | 28 | 28 |

Beide Läufe verwendeten die gepinnte DevNet-Genesis, das öffentliche
Entwicklungskonto und dasselbe doppelt signierte Zertifikat für 1.0.1.
Beide Stationsmodelle installierten 1.0.0, lehnten sie nach dem neuen
Mindeststand ab und installierten 1.0.1. Die Haltepunkte für ausstehende
Finalisierung, frische Station mit alter Version, alten offenen Auftrag,
lokal widerrufenen Auftrag und fehlende Verbindung wurden jeweils erreicht.
Die Testnetze verwendeten getrennte temporäre Verzeichnisse und jeweils
nur Loopback. Die beiden Stationsmodelle teilen sich pro Lauf den Knoten
und den lokalen Zertifikatskatalog.

Der Neuaufbau benutzte Rust 1.93.0 und den vorhandenen CLI-Patch. Alle drei
Archiv-Hashes stimmten bei erneutem Abruf. Der Testbau verwendete die lokal
vorliegenden Archive und den Cargo-Cache. Der neue Patch für das CLI-Lockfile
fixiert die bereits benutzte OpenSSL-Bauabhängigkeit. Cargo.toml, Cargo.lock
und der geänderte CLI-Quelltext waren in beiden Werkzeugbäumen bytegleich.
Die zwei Publisher-Binärdateien haben verschiedene SHA-256-Werte, die in den
[Messdaten](devnet/samples.json) stehen. Reproduziert wurde das Verhalten.
Die Ursache der Binärdifferenz ist offen. Die CLI meldete die bereits bekannte
Warnung zu Runtime 153 oberhalb ihrer getesteten Liste bis 149.

Bei der Vorbereitung endete ein erster isolierter Node-Start wegen des
fehlenden CA-Bündels. Das Startskript bindet nun genau das System-CA-Bündel
lesend ein. Das Netzwerk bleibt auf Loopback beschränkt. Der erste direkte
WSL-Aufruf von Git konnte den Windows-Pfad des verknüpften Worktrees nicht
auflösen. Der erfolgreiche Linux-Lauf verwendete die geprüften Testdateien.
Diese beiden abgebrochenen Vorläufe zählen nicht als erfolgreiche Läufe.

## Skalierungsgrenze und verbleibende Annahmen

Alle zwölf Live-Messungen erfüllten die Formel `4N + 7 + P` für die direkten
HTTP-Aufrufe pro erfolgreicher Sicht mit N Blöcken und P Fortschrittsabfragen.
Drei vollständige Durchläufe bei jeweils 600.000 Blöcken und einer Abfrage
pro Durchlauf benötigten im speicherinternen Modell 7.200.024 Methodenaufrufe.
Die Messung der großen Historie hatte keine Netzwerkverbindung und keine
Zertifikate. Die [Herleitung und Zeitmessungen](devnet/COST.md) trennen
Modell, echte DevNet-Zugriffe und weitere CLI-Arbeit.

Ein fortschreitender Einzelknoten belegt keine globale Aktualität. Die Station
vertraut ihrem lokalen Knoten, der CLI und den betreiberkontrollierten Pfaden.
Die vollständigen Zertifikate müssen beide Stationen außerhalb der Chain
erreichen. Ungeklärt bleiben die verteilte Reihenfolge von Widerruf, Installation
und Mindestversionsänderung sowie Rollback und produktiver Cutover.
Dieser Kandidat enthält keine Mainnet-Freigabe. Eine Veröffentlichung oder
Kontaktaufnahme ist eine gesonderte Entscheidung.
