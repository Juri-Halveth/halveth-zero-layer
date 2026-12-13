# HALVETH Zero-Layer v2 · lokaler Integrationskandidat

Stand: 12. Dezember 2026, isolierte Laborprüfung. Dieser Bericht gehört zum
Branch `codex/zero-layer-v2-integration` im bestehenden Repository
`Juri-Halveth/halveth-zero-layer`. Der unveränderte öffentliche `main` stand
bei der letzten Lesekontrolle auf `448f8b972d9e9eb372e52c4ca1b1537af1aa5aec`.
Der lokale Merge `1ae3282` vereint den Widerruf `644a81df` mit der
Migrationsforschung `7b54a101`; beide führen auf denselben ZL-007-Quellstand
zurück. ZL-001 bis ZL-007 bleiben im Quellbaum und in den Regressionen.

## Integrierter Vertrag

**Eine Ablagerevision:** `PRAGMA user_version=4`. Das signierte Installationsprofil
bleibt v2. Eine neue Station besitzt `policy`, `jobs` und `revocations` sowie
auftragsadressierte Paketdateien. Ein Widerruf bindet exakt denselben 220-Byte-
Installationsbody mit einer getrennten Signaturdomäne und beiden
Policy-Signaturen. Die lokale SQLite-Schreibsperre ordnet Widerruf und
Abschluss. Ein historisch installiertes, später widerrufenes Paket wird nicht
gelöscht oder als früherer Stand reaktiviert.

**Seitenmigration:** Die historische, unveränderte 2→3-Forschung prüft
Speichergrenzen, Schema, echte Signaturen, beide vollständigen Paket-Hashes,
Dateiinventar und einen zweiten Quellsnapshot. Die neue 3→4-Stufe prüft den
gleichen Eingangsvertrag für v3, übernimmt IDs, Versionen, Bodies, Proofs,
offene Images und installierte Bytes in eine neue v4-Station und beginnt mit
einer leeren Widerrufstabelle. Die neuen Auftragsdateinamen bleiben erhalten.
Beide Schritte benötigen eine vom Betreiber **tatsächlich ruhiggestellte**
Quelle und ein freies Ziel. Das Quellverzeichnis wird nicht beschrieben;
Cutover oder Auswahl der neuen Station erfolgen nicht automatisch.

**Mindestversion:** Ein ZL-004-Zertifikat hat 220 feste Bytes:

| Feld | Länge |
| --- | ---: |
| `HZL4MIN\0` | 8 |
| Quantus-Genesis, Stationsgruppe, Ziel, Policy | je 32 |
| Sequenz | 8, Big-Endian |
| Mindestversion | 3 × 4, Big-Endian |
| SHA-512 des vorherigen vollständigen Zertifikats | 64 |

Die getrennte Domäne lautet
`HALVETH/min-version/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0`.
Der Rust-Prüfer verlangt über genau diesem Body eine gültige ML-DSA-87- **und**
eine gültige SLH-DSA-SHA2-256s-Signatur unter den lokal gebundenen
Policy-Schlüsseln. Die Zertifikatsfolge beginnt bei Sequenz 1 mit 64 Nullbytes
als Vorgänger und darf den Mindeststand nicht senken. Ein Upgrade- oder
Widerrufsproof ist wegen der unterschiedlichen Domänen kein Floor-Proof.

Quantus gibt keine HALVETH-Freigabe. Der gebundene Herausgeber veröffentlicht
`HALVETH-ZL004-V1:` plus SHA-512 des vollständigen Zertifikats als signierten
`System.remark_with_event`-Aufruf. Die DevNet stellt damit die signierte
Herkunft des Ereignisses und seine Reihenfolge auf ihrer Chain bereit. Der
Adapter verlangt die gepinnte Genesis, `Quantus DevNet`, Runtime-Spec 153 und
Transaction-Version 6 in jedem gelesenen Block, die lokale Node-Gesundheit,
beobachteten Fortschritt des besten Blocks, eine lückenlose Elternhash-Kette
vom Genesisblock bis zum besten Block und die Finalität jedes
Herausgeber-Ereignisses. Er liest alle Blockzustände im beobachteten Bereich.
Ein unbekanntes `System.Remarked`-Ereignis desselben Herausgebers, ein fehlendes
oder zusätzliches Zertifikat, eine Sequenzlücke, falsche Signatur oder
abweichende Policy führt zu `HOLD`. Noch nicht finalisierte Herausgeber-
Ereignisse führen ebenfalls zu `HOLD`.

Die integrierte Stationsschnittstelle legt `chain-policy.json` bei Anlage
neben der v4-Datenbank ab. Der Kern verweigert bei dieser Bindung seine
ungeprüften `apply`-, `recover`-, `accept`- und `finish`-Pfade. Der Adapter
prüft den Chain-Stand vor der Annahme und vor beiden Abschluss-Transaktionen.
Sein `status` trennt den historisch installierten Stand von
`active_eligible`. Er stoppt keinen laufenden Dienst und löscht keine Datei.
Die Policydatei, die übergeordneten Pfade, der lokale Full-Node-Prozess und
die Prüfer müssen unter Kontrolle des Betreibers bleiben.

## Tatsächlich ausgeführte Prüfungen

Die maschinenlesbaren Laufbelege enthalten pro Kommando Exit-Code, Start,
Dauer, Loggröße und SHA-256. Die folgenden Resultate beziehen sich auf
synthetische Stationsverzeichnisse und öffentliche, reproduzierbare Testschlüssel:

| Prüfung | Windows x86-64 | WSL Ubuntu x86-64 |
| --- | ---: | ---: |
| `cargo test --frozen --release` mit echten Rust-Verifiern | 5/5 Rust-Tests | 5/5 Rust-Tests |
| Rust-Binaries und Signatur-Fixtures bauen | bestanden | bestanden |
| vorhandene Stationsregressionen | 34 bestanden, 5 plattformbedingte Skips | 39/39 |
| ZL-005-Widerruf | 6/6 | 6/6 |
| neue Integrations- und Gate-Tests | 7/7 | 7/7 |
| historisches ZL-004-Offline-Modell | 13/13 | 13/13 |
| ursprüngliche 2→3-Migration | bestanden | bestanden |
| neue 3→4- und kombinierte 2→3→4-Migration | 5/5 Prüfpunkte | 5/5 Prüfpunkte |

Die kombinierte Migration erhielt einen installierten und einen offenen
Auftrag; die Ursprungsdatenbanken blieben bytegleich. Die historische
2→3-Suite prüfte zusätzlich deduplizierte Altdateien, Quoten,
Abbruchpunkte, Prozessabbrüche, besetzte Zielpfade und eine erzwungene
Altadresskollision. Die 3→4-Suite prüfte insbesondere den neuen
Widerrufsspeicher, offenen Auftrag, Zielkonflikt und beschädigtes Quellpaket.
Ein ARM64-`cargo check --frozen --target aarch64-unknown-linux-gnu --all-targets`
bestand. Es gab keinen ARM64-Lauf, keinen Pi-Lauf und keinen physischen
Stromausfalltest.

## Gemeinsamer Devchain-Nachweis

Die isolierte Quantus-Node war die offizielle Linux-x86-64-Binärdatei
`v1.0.10-156772db039`, gestartet mit `--dev`, eigenem temporärem Base-Path,
Loopback-RPC und ohne Telemetrie, Prometheus oder MDNS. Der Herausgeber war
das öffentliche DevNet-Testkonto `crystal_alice`. Die offizielle Quantus CLI
v2.3.0 erhielt **nur im lokalen Werkzeugbau** den fehlenden Aufruf für
`System.remark_with_event`; die HALVETH-Rust-Kryptografie und die Quantus-Node
wurden dafür nicht geändert. Die CLI und ihre Testwallet lagen in einem
isolierten `bwrap`-Home. Keine produktive Wallet, Node oder Mainnet-Chain
wurde angesprochen.

Im vorbereitenden Versuchsverlauf scheiterte ein Node-Start mit Base-Path auf
WSL-DrvFS (`/mnt/c`) an einem nicht unterstützten `renameat2`; der
erfolgreiche Lauf verwendete ein neues isoliertes Verzeichnis auf dem
Linux-Dateisystem. Eine erste Adapterfassung fragte einen falschen
`System.Events`-Storage-Key ab und hielt deshalb die Chain-Sicht an. Der Key
wurde anhand der Runtime korrigiert, bevor der unten dokumentierte E2E-Lauf
und die abschließenden Suiten ausgeführt wurden. Diese beiden fehlgeschlagenen
Vorbereitungsanläufe sind keine bestandenen Tests; ihre frühen Konsolenlogs
gehören nicht zum abschließenden Beweisarchiv.

Die SHA-256-Werte der geladenen Release-Archive lauten
`a54fdf7701c4e39e94c59fb14145bb2b50b42e662a1b2b516ec65d79a678ec8f`
für die [Quantus-Node v1.0.10](https://github.com/Quantus-Network/chain/releases/tag/v1.0.10)
und `165f0700af6d45823b97a09e743ea6e7856bad0942c018f3a3870283ed69d377`
für die [CLI v2.3.0](https://github.com/Quantus-Network/quantus-cli/releases/tag/v2.3.0).
Der CLI-Quellarchiv-Hash lautet
`d588c4f4e37b007d4aae090c2a1f0143b83153ef3ce5fbd6383677858f6ca2cf`;
der reproduzierbare [lokale Werkzeugpatch](quantus-cli-remark-with-event.patch)
beschränkt sich auf den Aufruf und eine vendored OpenSSL-Bauabhängigkeit.
Der im Lauf verwendete lokal gebaute CLI-Binary-Hash war
`ff76ec7111507811b0249512a0c63f3f865629a60da8982d7cbf8cc73ebbc9fa`.

Gebundene DevNet-Genesis:
`f4fb8ac3b04539983545f3fa7ca6ead1dd22093b6b9b0506ea3bfd25f3894cc3`.
Der signierte Floor 1.0.1 hatte SHA-512
`dbc8ab1b55945fc07f6de63b56b8d362683fcf437426325e739fe1f19ab018158ce3a05abc49444c6eb2e242fe74edcd74180b994d01ba983890b592ecda8ada`.
Der Quantus-Transaktionshash lautete
`0x8035b24665e6532000544090fed3cf7bc892f166e9014e960d2845369c106bd5`.
Das `System.Remarked`-Ereignis wurde in Block **122** aufgenommen. Der
Adapter hielt den noch nicht finalisierten Eintrag an. Später bestätigte
die lokale Node die Finalisierung über Block **122** hinaus; der gesicherte
Roh-RPC-Beleg erfasste finalisierten Block **179** und eine vollständig
geprüfte Sicht mit Floor **1.0.1**.

Zwei getrennte v4-Teststationen (`pc-model`, `pi-model`) installierten zuerst
1.0.0. Nach dem finalisierten Floor lehnten beide eine erneute 1.0.0-Freigabe
ab und installierten 1.0.1. Eine neu angelegte Station lehnte 1.0.0 ab.
Eine Station mit unerreichbarem Loopback-RPC hielt eine neue 1.0.1-Installation
an. Ein vor Veröffentlichung angenommener 1.0.0-Auftrag blieb nach dem Floor
offen und konnte nicht abgeschlossen werden. Ein danach angenommener 1.0.1-
Auftrag wurde lokal doppelt signiert widerrufen und konnte ebenfalls nicht
abgeschlossen werden. Die abschließend kopierten SQLite-Stände waren:
`pc-model` und `pi-model` je zwei installierte Jobs, `pending-model` ein
offener Job, `reset-model` ein widerrufener Job, `offline-model` leer; alle
mit `user_version=4`. Der Rohbeleg enthält Inklusionsheader, Blockextrinsics,
Event-Speicher, Zertifikatsbytes, Herausgeber-Ereignis, Runtime, Final- und
Best-Head sowie die vollständige beobachtete Floor-Sicht.

## Mathematische und empirische Grenze

Die injektive Abbildung `request -> "req-" + request.hex()` trennt zwei
verschiedene 16-Byte-Auftrags-IDs sicher in unterschiedliche Dateinamen.
Für ein akzeptiertes Zertifikat prüft der Rust-Code zwei Signaturen über
dieselben exakt kodierten Floor-Bytes. Bei vollständiger und korrekter
Chain-Sicht erzwingen Sequenz und Vorgängerdigest eine nicht sinkende
Mindestversionsfolge; der lokale Vergleich hält jede kleinere Paketversion
an. Der lokale SQLite-Lock und die erneute Widerrufsprüfung verhindern in den
geprüften Interleavings den Abschluss eines zuvor widerrufenen Jobs. Diese
Invarianten beruhen auf den benannten Kodierungen, Implementierungen und
Signatur- beziehungsweise Hashannahmen. Sie sind kein Beweis gegen einen
Bruch von ML-DSA, SLH-DSA, SHA-512, SHA3-512 oder des in Quantus vorhandenen
`blake2_256`-Ereignishashes. Aus zwei Hashes folgen keine addierten
Sicherheitsbits; die frühere Artefaktbindung ist in [VERGLEICH.md](VERGLEICH.md)
abgegrenzt.

Der DevNet-Lauf bestätigt **lokales gemeinsames Verhalten** unter einer
kontrollierten Chain und echten Signaturen. Er beweist weder aktuelle
globale Mainnet-Sicht noch eine atomare Transaktion zwischen Chain und zwei
Stationsdatenbanken. Insbesondere kann eine Veröffentlichung nach der letzten
Beobachtung, aber vor lokalem Commit entstehen; konkurrierende Installation,
Floor und Widerruf besitzen dann keine verteilte Gesamtordnung. Zwei
übereinstimmende RPC-Antworten würden diese Lücke nicht schließen. Der
Adapter verlangt beobachteten Blockfortschritt und hält bei fehlender Sicht,
aber ein isolierter DevNet-Full-Node ohne Peers belegt keine globale
Netzaktualität. ZL-004 bleibt für einen produktiven verteilten Einsatz eine
Architekturfrage. ZL-005 bleibt für verteilte Widerrufsweitergabe, sicheren
Dienst-Stopp, Gesamtspeicher-Rollback und Key-Rotation offen.
Die offizielle CLI v2.3.0 meldete selbst, dass Runtime-Spec 153 oberhalb ihrer
damals getesteten Liste bis Spec 149 liegt. Der lokale Aufruf und der konkrete
DevNet-Lauf ersetzen keine allgemeine CLI-Kompatibilitätsprüfung.

Migrationen sind nur auf ruhigen synthetischen Quellen gelaufen. Es erfolgte
kein Produktiv-Cutover, kein ARM64-Runtime-Test, keine produktive
Schlüsselprüfung, kein Mainnet-Transfer, kein Remote-Push und keine
Veröffentlichung. Ein physischer Crash, adversarische Änderungen derselben
Benutzerumgebung und ein zurückgespieltes komplettes Stationsverzeichnis
bleiben außerhalb der ausgeführten Coverage.

## Reproduktion und Belege

Die vollständigen nativen Suiten laufen mit
`python -B research/run_full_suite.py --output <neues Verzeichnis> --v2 <gepinntes v2-Verzeichnis> --v3 <gepinntes v3-Verzeichnis>`.
`research/migration_v3_to_v4/test_migration.py` bindet die historischen
Installer-SHA-256-Werte
`3ad2ec6ce152aeaf67e2fb74983f2cb906eb984b3eab7968ccc383987e831243`
und `d3d18df20d31a5c3a70118402b31c008bcd6d4228d74ed76ded5e3b69f309820`.
Für den isolierten Chain-Lauf dienen
`research/zl004_devchain_integration.py` und anschließend
`research/capture_devchain_evidence.py`. Der Lauf setzt eine **eigene**
DevNet-Node, die lokal gepatchte CLI und ausschließlich öffentliche
Testschlüssel voraus; er ist keine Mainnet-Anleitung. Das separate lokale
Beweisarchiv enthält die vollständigen Windows- und Linux-Logs mit
SHA-256-Receipts sowie Zertifikat, Stations-Snapshots, E2E-Ereignisfolge,
Roh-RPC-Beleg und Node-Log. Die genaue Archivdatei und ihr Hash stehen in der
abschließenden lokalen Übergabe; sie werden nicht in Git veröffentlicht.
