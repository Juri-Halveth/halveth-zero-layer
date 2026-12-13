# ZL-005: isolierter Widerrufsprototyp

Der [Integrationsstand](INTEGRATION-v2-PRUEFBERICHT.md) enthält den lokalen Widerruf in Ablage 4 und die [Migration aus Ablage 3](migration_v3_to_v4/README.md). Dieser Text dokumentiert den vorangegangenen Prototyp. Die Verteilung von Widerrufen zwischen Geräten bleibt offen.

Damals verwendeter Forschungsbranch `codex/zero-layer-zl005-revocation`. Die
Widerrufsänderungen wurden auf den geprüften ZL-007-Quellstand
`4534d371e924108c3a9d0b52d368598ab062790e` portiert. Der Branch enthält
auch die getrennte ZL-004-Analyse. Die Teststationen und Freigaben sind
synthetisch. Produktive Dienste, Nodes und Wallets wurden nicht verändert.

## Vertrag und Mathematik

Die Update-v2-Nachricht bleibt bytegenau erhalten. Der neue Widerruf signiert
denselben festen 220-Byte-Body in der getrennten Domäne
`HALVETH/revoke/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0`.
Der Body enthält Ziel (32 Byte), Policy-ID (32), Request-ID (16), drei
Big-Endian-u32-Versionsteile (12) und beide vollständigen Artefakt-Digests
(je 64). Der originale Rust-Verifier prüft beide echten Signaturfamilien gegen
die lokalen vertrauenswürdigen öffentlichen Schlüssel. Eine Update-Signatur
ist keine Widerrufssignatur und umgekehrt. Der Domänentest prüft diese Aussage
mit tatsächlich erzeugten Signaturen, zusätzlich Body-Mutationen und getrennt
beschädigten ML-DSA- und SLH-DSA-Signaturen.

Ein höheres Release oder eine neue `version` kann einen bereits angenommenen
Body nicht widerrufen: eine Versionsordnung ordnet Releases, aber erteilt keine
gegensinnige Autorität zu einem bestehenden Auftrag. Das Forschungsmodell
führt daher eine persistente Menge `R` aus exakt gebundenen
`(request ID, update body, revocation proof)`-Tombstones ein. Jeder gültige
Widerruf bewirkt nur `R -> R ∪ {r}`; Wiederholung desselben `r` ist idempotent.
Ein abweichender Body unter derselben Request-ID ist ein Konflikt und wird
abgelehnt. Ohne Unwiderruf brauchen diese unabhängigen Einträge keine globale
Sequenznummer. Die SQLite-Transaktion liefert nur eine **lokale** Reihenfolge
von Widerruf und Installationsabschluss. Die Weitergabe an mehrere Stationen,
ein gemeinsamer Sequenzdienst und Schutz gegen vollständigen Datenbank-Rollback
sind damit nicht gelöst.

Zustandsregeln einer frischen lokalen Station:

| Eingabe / Reihenfolge | Persistierter Zustand | Folge |
| --- | --- | --- |
| gültiger Widerruf vor `accept` | Tombstone ohne Job | derselbe oder ein anderer Body unter der Request-ID wird nicht angenommen |
| Widerruf nach `accept`, vor `finish` | Job `revoked`, Tombstone | kein Abschluss dieses Jobs; nächster höherer Auftrag kann angenommen werden |
| Widerruf zwischen den beiden `finish`-Transaktionen | Job `revoked`, Tombstone | zweite `finish`-Transaktion prüft erneut und verwirft den Abschluss |
| `finish`-Commit vor Widerruf | Job `installed` bleibt historisch, Tombstone zusätzlich | Datei bleibt bestehen; `status().active` ist `None`, `last_installed` bleibt sichtbar |
| identischer Widerruf erneut | derselbe Tombstone | keine zweite Wirkung |

`BEGIN IMMEDIATE` serialisiert die lokalen SQLite-Schreibtransaktionen;
[SQLite dokumentiert](https://www.sqlite.org/lang_transaction.html), dass
nur eine Schreibtransaktion gleichzeitig möglich ist. Der
Datei-Publish geschieht innerhalb der zweiten `finish`-Transaktion. Wenn diese
vor dem Widerruf committed, wird die installierte Datei weder gelöscht noch ein
laufender Dienst umgestellt. `active=None` ist hier ein **Stationsstatus des
Prototyps**, kein nachgewiesener Zustand eines laufenden Nodes. Eine ältere
installierte Version wird bei Widerruf des jüngsten Auftrags nicht wieder
aktiv. Die separate `revocation_status()`-Ansicht zeigt den letzten historisch
installierten Auftrag und alle widerrufenen IDs, während die bisherige
dreifeldrige `status()`-Antwort erhalten bleibt.

## Schema und Änderungsgrenze

`PRAGMA user_version=4` bindet das neue `revocations`-Schema und den neuen
Jobzustand `revoked`. Nur neue isolierte Stationen werden mit diesem Schema
initialisiert. Ein vorhandener v3-Speicher wird abgelehnt; Migration,
Rollback-Schutz und produktiver Cutover bleiben offen. Die Schlüsselhoheit
ist im Prototyp dieselbe Policy wie bei Updates. Eine gesonderte
Widerrufsrolle, Schlüsselwechsel und Veröffentlichung der Widerrufe an andere
Stationen sind keine getesteten Eigenschaften.

Geänderte Dateien relativ zu `source/`:

- `src/lib.rs`
- `pilot/node_update.py`
- `pilot/test_node_update.py` (nur explizite Schema-Versionsliste im Test)

Neue Dateien relativ zu `source/`:

- `src/bin/verify_revocation.rs`
- `examples/revoke_fixture.rs`
- `tests/revocation.rs`

Im ersten isolierten Experiment enthielt der Quellbaum 31 Dateien. Von den 28
Basisdateien waren genau die drei genannten geändert; 25 waren bytegenau
unverändert. `Cargo.toml`, `Cargo.lock`, der Update-Verifier und seine
Signatur-Fixture sind bytegenau gleich der ZL-007-Basis. Die ursprünglichen
SHA-256-Belege für die 31 Experimentdateien, Binaries und Testlogs liegen im
lokalen Forschungsarchiv. Dieser Branch ergänzt Integrationstests und diesen
Bericht; sein Git-Diff bindet den tatsächlich portierten Stand.

## Ausgeführte lokale Tests

Die folgenden Kommandos liefen nach dem letzten Experimentquellstand. Die
sechs nicht-nativen Läufe sind mit Start/Ende, Exit-Code und Log-SHA-256 im lokalen
Forschungsarchiv belegt; der native WSL-Cargo-Lauf hat einen eigenen Beleg:

| Ort | Kommando / Test | Ergebnis |
| --- | --- | --- |
| Windows | `cargo test --frozen --release --test build_approval --test revocation -- --nocapture` | 3 bestehende + 1 neuer echter Rust-Test bestanden |
| WSL Ubuntu | `sh run_rust_linux.sh` | dieselben 3 + 1 unter Windows für Linux cross-kompilierten Rust-Tests in WSL bestanden |
| WSL Ubuntu nativ | `cargo test --frozen --offline --release --test build_approval --test revocation -- --nocapture` | 3 bestehende + 1 neuer Rust-Test nativ gebaut und bestanden |
| Windows | `python -B -X utf8 test_zl005.py` | 6/6 gezielte Integrationstests bestanden |
| WSL Ubuntu | `sh run_linux.sh targeted` | 6/6 gezielte Integrationstests bestanden |
| Windows | `python -B -X utf8 source/pilot/test_node_update.py` | 39 ausgeführt, 34 bestanden, 5 plattformbedingt übersprungen |
| WSL Ubuntu | `sh run_linux.sh all` | 39/39 bestanden, 0 übersprungen |

Nach dem Port in diesen Branch wurden die vollständigen Rust-Suiten auf
Windows und nativ unter WSL mit je 3+1 Tests sowie Windows Python 6+39 und
WSL Python 6+39 erneut ausgeführt und bestanden. Die WSL-Python-Läufe
verwenden `research/zl005_linux_test.sh` mit netzisoliertem `bwrap` und den
aus diesem Branch für Linux gebauten echten Rust-Binaries. Auch die
cross-kompilierten Rust-Testbinaries aus diesem Branch wurden unter WSL
ausgeführt. Der native WSL-Cargo-Lauf auf diesem Branch prüfte zusätzlich
alle Rust-Testtargets und Doc-Tests.

Die sechs Integrationstests benutzen die echten Rust-Binaries und
synthetische, mit Rust erzeugte ML-DSA-87- und SLH-DSA-SHA2-256s-Signaturen.
Sie prüfen Domänentrennung und beide Signaturfehler, Widerruf vor Annahme mit
idempotenter Wiederholung, exakten Body-Konflikt bei derselben Request-ID,
Widerruf eines angenommenen Auftrags mit Folgeauftrag, Race zwischen beiden
`finish`-Transaktionen, Widerruf nach Installation ohne Rückfall auf eine
ältere Version sowie Policy- und Längenfehler. Der gezielte Race-Test setzt
einen kontrollierten Hook genau zwischen die beiden lokalen
`finish`-Transaktionen. Er ist ein deterministischer Interleaving-Test, keine
vollständige Modellprüfung aller Prozess- und Stromausfallfolgen.

WSL-Ausführung lief in einer `bwrap`-Sandbox ohne Netzwerk und mit
schreibbarem Testverzeichnis. Die Binärdateien wurden aus den vorhandenen
Cargo-Abhängigkeiten offline gebaut. Es gab keine simulierte Kryptografie.

## Claim-Grenze und nächste Entscheidung

**Belegt:** Ein getrennter, doppelt signierter Widerruf kann auf einer frischen
lokalen v4-Teststation einen noch nicht abgeschlossenen Auftrag blockieren,
ohne die Update-v2-Signatur zu ändern. Die geprüften Race-Reihenfolgen und
Replays erfüllen die oben angegebenen Zustandsregeln. Die bestehenden lokalen
Regressionstests bestehen weiterhin.

**Offen:** produktive Service-Stop-/Rollback-Semantik; Station-v3-zu-v4-Migration;
Verteilung und Frische von Widerrufen über Stationen; volle Crash- und
Filesystem-Fehler-Matrix; Wiederherstellung nach DB-Rollback; getrennte
Widerrufsautorität und Key-Rotation; Prüfung einer echten externen
Freigabe-Infrastruktur. Keine Sicherheitsbehauptung über produktive Nodes,
Wallets oder eine schon wirksame globale Sperre folgt aus diesen lokalen
Tests.

Der damalige Branch war ein lokaler Forschungskandidat. Eine Übernahme in eine
akzeptierte Version benötigt eine getrennte Architektur- und
Migrationsentscheidung. ZL-004 wurde in diesem Prototyp getrennt untersucht.
