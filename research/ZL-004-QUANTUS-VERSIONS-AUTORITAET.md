# ZL-004 – Quantus als Versionsautorität für HALVETH Zero-Layer

Stand: 2026-12-12. Quellengebundene Architekturprüfung des öffentlichen Quantus-Repositories bei `main` `46d728a69f604d18ad0f5870ba993d75435a50b2` und des vorhandenen Zero-Layer-v2-Quellstands. Keine Quantus-RPC-Abfrage, Transaktion, Wallet-Aktion, Änderung eines produktiven Nodes oder Behauptung über den aktuellen Zustand der Live-Chain.

## Einordnung des damaligen Entwurfs

Diese Untersuchung ging der [DevNet-Integration](INTEGRATION-v2-PRUEFBERICHT.md) voraus. Im aktuellen Versuch autorisiert HALVETH die Mindestversion mit beiden Signaturen. Quantus protokolliert die Zertifikatsreferenz. Die Grenzen der beobachteten Historie und des einzelnen Knotens bleiben bestehen.

## Entscheidung

**Der vorhandene öffentliche Quantus-Stand ist nicht unmittelbar eine bindende Versionsautorität für Zero-Layer.** Er enthält keinen beobachteten HALVETH-Floor-Registry-Vertrag, keine verbindliche Zuordnung von Quantus-Runtime- oder Binary-Versionen zu Zero-Layer-Paketen und keine vorhandene Zero-Layer-Annahmeregel. Ein Betreiber könnte einen kanonischen Floor-Record über einen signierten Quantus-`remark_with_event` verankern. Die Bindung entstünde dann durch eine ausdrücklich konfigurierte Autorität, eine verifizierte Chain-Beobachtung, vollständige Verarbeitung des relevanten Verlaufs und eine lokale Ablehnungsregel im Installer. Der Remark allein erzeugt diese Bindung nicht.

Das ist ohne eigene Blockchain und ohne Änderung produktiver Nodes **als lokaler Entwurf und mit synthetischen Belegen prüfbar**. Für eine wirksame globale Floor-Regel braucht jede Station zusätzlich eine vertrauenswürdige Sicht auf die zuständige Chain und eine geregelte Offline- und Bootstrap-Politik. Diese Infrastruktur und ihre Live-Wirkung sind hier nicht nachgewiesen.

## Aktuelle Quellbefunde

| Befund | Primärquelle | Grenze |
| --- | --- | --- |
| Quantus `v1.0.10` vom 2026-12-09 ist ausdrücklich ein Binary-Update ohne Runtime-Upgrade. Die Runtime trägt `spec_version=153`, `transaction_version=6`. | [Release v1.0.10](https://github.com/Quantus-Network/chain/releases/tag/v1.0.10), [Runtime bei gebundenem Commit](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/runtime/src/lib.rs) | `spec_version`, Binary-Version und Zero-Layer-Paketversion sind drei verschiedene Versionsräume. `spec_version=153` kann kein Zero-Layer-Mindeststand sein. |
| Die Quantus-Dokumentation trennt Binary-Release, Governance-Autorisierung eines Runtime-WASM-Hashes und dessen spätere Anwendung. Eine Binary-Verteilung geschieht nicht automatisch. | [RUNTIME_UPDATE.md](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/docs/RUNTIME_UPDATE.md), [Governance-Upgrade](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/docs/RUNTIME_UPGRADE_VIA_GOVERNANCE.md) | Runtime-Governance ist keine bestehende HALVETH-Paket-Governance. |
| `system.remark_with_event` verlangt einen signierten Origin, hasht die Remark-Bytes und emittiert `Remarked { sender, hash }`. | [Frame System](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/pallets/frame-system/src/lib.rs) | Event und Hash beweisen innerhalb einer vertrauenswürdigen Chain-Sicht nur, dass der signierte Sender diese Bytes veröffentlichte. Sie besagen nicht, dass die Bytes ein gültiger Zero-Layer-Floor sind. Ein `remark` ohne Event ist dafür ungeeignet. |
| Quantus-Multisig kann einen genehmigten Call ausführen. Maßgeblich ist das Ausführungsergebnis, nicht die bloße Zahl der Genehmigungen. | [Multisig-Pallet](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/pallets/multisig/src/lib.rs) | Ein vorgeschlagener 2-von-2-Sender benötigt Schlüsselhoheit, Recovery, Signer-Policy und einen wirklich erfolgreichen `ProposalExecuted.result`. Er ist hier nicht eingerichtet. |
| Die Runtime beschränkt High-Security-Accounts auf ReversibleTransfers und passende Batches. | [Runtime-Konfiguration](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/runtime/src/configs/mod.rs) | Eine Remark-Veröffentlichung darf nicht einfach für einen High-Security-Account angenommen werden. Ein regulärer autorisierter Origin ist gesondert zu definieren und zu prüfen. |
| Der Client finalisiert einen Block erst, wenn er 300 Sekunden auf der eigenen kanonischen Best Chain lag. Die Implementierung nennt ausdrücklich die verbleibende Eclipse-Grenze. | [Chain Management](https://github.com/Quantus-Network/chain/blob/46d728a69f604d18ad0f5870ba993d75435a50b2/client/consensus/qpow/src/chain_management.rs), [Release v1.0.10](https://github.com/Quantus-Network/chain/releases/tag/v1.0.10) | Ein `best`-Block ist kein finalisierter Floor. Auch lokale Finalität allein beweist keine globale Chain-Sicht, wenn die Beobachtung isoliert oder manipuliert ist. Nach Neustart pausiert die Finalisierung aufgrund des flüchtigen `CanonicalSince` erneut. |
| Der Vorschlag zur SLH-DSA-Integration in die Chain war am Prüfzeitpunkt noch offen. | [PR #746](https://github.com/Quantus-Network/chain/pull/746) | Die HALVETH-Doppelsignatur darf nicht als heute on-chain unterstützt behauptet werden. Quantus-Senderauthentisierung und Zero-Layer-ML-DSA/SLH-DSA-Prüfung bleiben getrennt. |

Die lokale Datei `QUANTUS.md` des v2-Quellstands beschreibt Quantus bereits als mögliche spätere Release-Autorität. Sie ist eine Entwurfsquelle, keine Beobachtung der Live-Chain. Die lokale `README.md` beschreibt bislang stationslokale Historie. Eine neue Station kann daher bei gültiger Signatur eine ältere Freigabe annehmen, sofern keine zusätzliche globale Floor-Regel implementiert wird.

## Zustandsmodell einer wirksamen Floor-Regel

Ein Floor-Record benötigt mindestens eine **kanonische Bytekodierung** und die Felder `domain`, `chainGenesis`, `artifactKind`, `target`, `policy`, `keyset`, `issuer`, `sequence`, `minVersion`, `previousRecordDigest` und einen expliziten Aktivierungsanker. `domain` trennt ihn von beliebigen Remarks. `target` und `policy` binden denselben Scope wie die Zero-Layer-Freigabe. `sequence` und `previousRecordDigest` erlauben eine lückenlose Reihenfolge. Die Identität des `issuer` muss vorab durch die HALVETH-Release-Policy bestimmt sein; die Tatsache, dass irgendein Quantus-Account signiert hat, genügt nicht. Zeitstempel allein können Frische und Vollständigkeit nicht belegen.

Für eine Station mit gebundenem Chain-Snapshot `H` ist der wirksame Floor `F(H, scope)` der höchste gültige, autorisierte und **finalisierte** Floor in diesem Scope bis `H`, nach lückenloser Verarbeitung des dafür vereinbarten Bereichs. Eine Installation von Paketversion `v` wäre nur zulässig, wenn die bestehenden ML-DSA-87- und SLH-DSA-SHA2-256s-Prüfungen bestehen, `v >= F(H, scope)` gilt, die stationslokale Anti-Rollback-Regel besteht und die Frischeanforderung für `H` erfüllt ist. Für `H` mit Scan-Lücke, unbekannter Chain, ungültigem Absender, widersprüchlicher Sequenz oder fehlender Frische lautet der sichere Kandidatenzustand `HOLD`, nicht eine stillschweigende Freigabe. Ein noch nicht finalisierter Eintrag erhöht `F` nicht.

Die Station muss atomar den benutzten Chain-Checkpoint, Floor-Record-Digest, Sequenz und Paketannahmezustand speichern. Das schützt eine intakte Datenbank gegen einfachen Rückschritt. Eine neu aufgesetzte oder zurückgesetzte Station benötigt einen authentisierten Bootstrap-Checkpoint; sonst lässt sich ein alter Chain-Präfix als vollständig ausgeben. Ein einzelner fremder RPC-Endpunkt kann Frische und Vollständigkeit nicht beweisen. Eigene volle Chain-Verifikation oder ein explizit vertrauenswürdiger, prüfbarer Belegkanal wären neue Betriebsabhängigkeiten und sind aktuell nicht vorhanden. Ein Offline-Installer kann nur den zuletzt gesicherten Floor verwenden und nach einer vorab festgelegten Frist bzw. bei nicht nachweisbarer Frische in `HOLD` gehen. Die Wahl der Frist ist eine Betreiberentscheidung mit Verfügbarkeitsfolge.

Ein späterer Floor-Anstieg unter ein bereits angenommenes, noch offenes Paket berührt ZL-005. Der Kandidat muss die Installation bis zur Klärung halten und den Auftrag samt Beleg erhalten. Er darf die frühere Freigabe nicht rückwirkend als nie erfolgt ausgeben und darf ein Paket nicht heimlich entfernen.

## Realistische Optionen

| Option | Möglicher Wert | Erforderliche neue Arbeit und Claim-Grenze |
| --- | --- | --- |
| A. Dual signiertes HALVETH-Floor-Zertifikat lokal | Klare Herausgeber- und Versionsregel ohne Chain-Abhängigkeit; lässt sich mit dem bestehenden Rust-Verifier verknüpfen. | Verteilung, Frische und Bootstrap sind zusätzlich zu lösen. Für sich allein kein global synchroner Floor. |
| B. A plus Quantus-Remark-Verankerung | Quantus könnte eine öffentlich geordnete, signierte und finalisierte Veröffentlichung liefern. Keine eigene Chain und keine Runtime-Änderung nötig. | Autorisierter Remark-Sender, kanonischer Record, verifizierte Finalität, vollständiger Scan, Endpoint-/Eclipse-Modell, lokale Annahmeregel und Offline-Policy fehlen. Ein Hash/Event ist nur Publication Receipt, keine Chain-erzwungene Paketregel. |
| C. Eigener Quantus-Pallet/Storage-Floor durch zuständige Governance | Eine Chain-Regel könnte Autorität und aktuellen Floor für Clients direkt typisieren. | Benötigt Quantus-Kooperation, Runtime-Governance und Deployment. Im vorhandenen öffentlichen Stand nicht vorhanden und für diesen Auftrag keine zulässige produktive Änderung. |

Option B ist der kleinste plausible Quantus-Pfad für einen Entwicklungsbranch. Option A ist der notwendige lokale Kern. C bleibt eine Kooperationsoption und darf nicht als vorhandene Funktion dargestellt werden.

## Kleinste isolierte Tests

Ein Offline-Modell kann synthetische Block- und Eventdaten verarbeiten, ohne Netzwerk, Signer oder Node. Es sollte dieselbe lokale Annahmefunktion verwenden, die später im Installer steht, aber die Eingaben ausdrücklich als `SYNTHETIC` markieren. Kontrollfälle: gültiger Floor 2 lehnt Paket 1 ab und lässt Paket 2 durch; falsche Genesis, `target`, `policy` oder Herausgeber werden ignoriert beziehungsweise lösen `HOLD` aus; gleicher `sequence` mit anderem Digest wird abgelehnt; fehlender Vorgänger und ausgelassenes Scanintervall ergeben `HOLD`; Remark in `best` ohne Finalitätsbeleg hebt den Floor nicht; Reorg entfernt nur unfinalisierte Kandidaten; alter finalisierter Checkpoint verletzt Frische; Offline-Fall wird nach definierter Policy gehalten; Neustart mit intakter Datenbank erhält den High-Water-Mark, DB-Reset erfordert Bootstrap. Ein weiterer Test muss einen später angehobenen Floor mit offenem Auftrag aus ZL-005 kombinieren und belegen, dass die Ablage erhalten bleibt und die Installation gehalten wird.

Ein späterer Integrationstest bräuchte eine isolierte lokale Quantus-Dev-Chain oder verifizierte historische öffentliche Belege, die echte Signatur, Event, Finalität und Vollständigkeit gesondert binden. Dieser Test ist hier nicht gelaufen. Produktive Nodes und Wallets wurden nicht berührt.

### Ausgeführtes Offline-Modell

Am 2026-12-12 um 14:50 MEZ wurde `python -B research/zl004_offline_model.py` mit Python 3.14.6 ausgeführt. Ergebnis: **13 Tests, 13 bestanden, Exitcode 0**. SHA-256 des ausgeführten Skripts: `8889095B51378E6A760C42F95EE62D7121DA74349B5A00B8C2C59C78236D97BE`. Das Skript liegt neben diesem Bericht und kann ohne weitere Abhängigkeiten erneut gestartet werden. Die Fälle decken gültigen Floor, gleiche Version, falschen Issuer, anderen Scope, Sequenzlücke, unfinalisierten Event, veralteten Checkpoint, unvollständigen Scan, unvertrauenswürdige Chain-Sicht, falsche Genesis, unpassenden Event-Hash, widersprüchliche Sequenz und sinkenden Floor ab.

**Exakte Testgrenze:** `Observation.authenticated_chain`, `Observation.complete_since_bootstrap`, `Observation.fresh_enough` und `FloorEvent.event_hash_matches_record` sind im Modell ausdrücklich *synthetische Eingabeannahmen*. Das Modell belegt nur, dass die kodierte lokale Entscheidungslogik diese Annahmen entsprechend verarbeitet. Es authentisiert keine Quantus-Transaktion, berechnet keinen echten Quantus-Event-Hash, prüft keine Finalität und beweist weder Live-Chain-Frische noch Vollständigkeit eines Event-Scans. Es ruft keine RPC-Schnittstelle auf und erzeugt keine Signatur. Ein grüner Test darf daher nicht als gelöster ZL-004 oder als Integration in den Zero-Layer-Installer bezeichnet werden.

## Beweisstand

- **OBSERVED in public source**: Quantus-Quellcode und Dokumentation am gebundenen Commit, Release v1.0.10, offener PR #746.
- **OBSERVED locally**: der vorhandene Zero-Layer-v2-Entwurf enthält keine gemeinsame Floor-Synchronisierung über Quantus.
- **MODEL / NOT PROVEN**: die vorgeschlagene Floor-Record-Struktur, vollständige Chain-Beobachtung, Frischegarantie, Issuer-Policy und Installer-Integration.
- **UNKNOWN**: aktueller Live-Chain-Head, Endpunktintegrität, tatsächlich autorisierte HALVETH-Quantus-Adresse, Chain-Event-Verlauf und Betrieb einer gemeinsamen Floor-Infrastruktur.

Eine spätere Umsetzung muss alle vier Nachweise getrennt liefern: authentische Veröffentlichung, finalisierte Chain-Position, vertrauenswürdig vollständige Beobachtung und lokale Anwendung der Floor-Regel.
