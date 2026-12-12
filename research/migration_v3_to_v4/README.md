# v2-Ablage: Seitenmigration 3 → 4

`migrate_v3_storage.py` kopiert eine ruhige, kontrollierte Ablageversion 3
in ein **neues** Verzeichnis mit Ablageversion 4. Die ursprüngliche Station
wird nicht beschrieben und nicht als produktive Quelle abgelöst. Die
signierten Installationsbytes bleiben v2. Eine neue leere `revocations`-
Tabelle ist Bestandteil des v4-Schemas.

Vor der Zielanlage prüft das Skript die exakte v3-Struktur, SQLite-Integrität,
Policy-Kardinalität, jede Body- und Zeilenbindung, beide echten Rust-
Signaturen, beide vollständigen Paket-Hashes, das vollständige Datei-
inventar, Pfadtypen und konfigurierbare Größen- und Zeilenbudgets. Bereits
installierte Pakete behalten ihre `req-<ID>`-Dateiadresse. Der eine erlaubte
offene Auftrag behält seine gespeicherten Bytes und wird **nicht** automatisch
abgeschlossen. Ein zweiter Quellsnapshot muss zum ersten passen, bevor das
neue Verzeichnis ohne Ersetzung veröffentlicht wird. Ein vorhandener
`migration.json`-Marker der v3-Quelle wird gehasht, aber nicht als
unabhängiger Vertrauensanker behandelt.

`test_migration.py` nimmt mit `--v3` den bei
`7b54a101066e692deed54f62e9e846a9aa93dc66` gepinnten v3-Checkout.
Mit `--v2-source` kann der alte, hashgebundene Installer separat übergeben
werden, wenn der Git-Worktree unter WSL nicht direkt lesbar ist. Der Test
prüft auch die vollständige Kette 2→3→4 mit der historischen
`migration_v2_to_v3`-Stufe und echten, bereits gebauten Rust-Verifiern.

Die Quelle muss vom Betreiber tatsächlich ruhiggestellt sein. Der Code
erkennt nicht jede Zwischenmutation und schützt nicht gegen einen
gleichberechtigten lokalen Angreifer oder vollständigen Stations-Rollback.
Ein Prozessabbruch vor dem Ziel-Rename kann ein privates Staging-Verzeichnis
hinterlassen; das Skript räumt es nicht blind ab. Ein Abbruch danach kann
ein sichtbares Ziel vor dem Parent-Verzeichnis-`fsync` hinterlassen. Windows
hat hier keinen gleichwertigen Verzeichnis-Sync-Beleg. Physische
Stromausfallfestigkeit, Auswahl genau einer autoritativen Station und
produktiver Cutover bleiben offen.
