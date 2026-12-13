# Welche zusätzliche Bindung bringt v2?

**Laborstand vom 12. Dezember 2026** · [Vergleichsbasis v1 mit ZL-006](https://github.com/Juri-Halveth/halveth-zero-layer/commit/448f8b972d9e9eb372e52c4ca1b1537af1aa5aec) · [Drahtformat](../README.md#welche-bytes-zählen)

Die Freigabe in v2 verpflichtet beide Signaturen auf dieselben zwei vollständigen Hashwerte. Wer ein bereits festgelegtes Paket durch andere Bytes ersetzen will und dabei das signierte Manifest unverändert lässt, müsste für diese Bytes **beide** Vergleiche erfüllen. Die größte gemessene Mehrarbeit entsteht bei der Berechnung der Hashwerte.

## Was aus der Konstruktion folgt

Sei `x` eine unveränderte Folge von 1 bis 67.108.864 Byte. v1 verwendet `H(x) = SHA-256(x)`. Für v2 sei `F(x) = SHA-512(x)`, `G(x) = SHA3-512(x)` und `C(x) = F(x) || G(x)`. Beide Felder sind genau 64 Byte lang. Sie werden ungekürzt und in fester Reihenfolge gespeichert.

Für zwei verschiedene Folgen `x` und `y` gilt wegen der eindeutigen Feldgrenzen

```text
C(x) = C(y)  genau dann, wenn  F(x) = F(y) und G(x) = G(y).
Coll(C) = Coll(F) ∩ Coll(G).
```

Ein Verfahren, das eine solche Kollision ausgibt, liefert mit demselben Paar eine Kollision jeder Komponente. Für dasselbe Experiment ist die Wahrscheinlichkeit des gemeinsamen Ereignisses höchstens das Minimum der beiden Einzelwahrscheinlichkeiten. Auch bei einer Schwäche einer Komponente muss die andere weiter erfüllt sein. Dafür braucht die Argumentation keine Unabhängigkeit. Sie setzt eine korrekte Implementierung auf denselben Bytes voraus. Die Aussage liefert keinen Beweis für einen strikten Sicherheitsgewinn gegenüber einer einzelnen intakten 512-Bit-Funktion. Siehe auch [Fischlin, Lehmann und Peters zu Hash-Combinern](https://www.cryptoplexity.informatik.tu-darmstadt.de/media/crypt/publications_1/fischlinmulti-revisited2008.pdf).

| Fragestellung | Aussage und Grenze |
|---|---|
| Zwei frei wählbare verschiedene Pakete | [NIST](https://csrc.nist.gov/projects/hash-functions) nennt für klassische Kollisionsresistenz 128 Bit bei SHA-256 sowie je 256 Bit bei SHA-512 und SHA3-512. Für die Kombination wird hier keine neue Sicherheitsstufe vergeben. |
| Bereits feststehendes Paket | Der Austausch bei unverändertem Manifest ist eine Suche nach einem zweiten Urbild. Die gleiche Schnittmengenbeziehung gilt bei festem `x`. Die Geburtstagsgrenze für beliebige Paare beschreibt diese Frage nicht. |
| Verändertes Manifest | Beide Signaturen müssen für die neue Nachricht gültig sein. Die Kollisionseigenschaft allein authentisiert keinen Schlüssel und keine Freigabe. |
| Zwei unabhängige ideale Zufallsfunktionen | Für ein festes verschiedenes Paar wäre die Trefferwahrscheinlichkeit `2^-1024`. Für `q` verschiedene Anfragen ergibt die Vereinigungsabschätzung höchstens `min(1, q(q−1)/2^1025)`. Die Größenordnung `2^512` für die erste Kollision gilt ausschließlich in diesem Modell. |
| Konkretes Verfahren | SHA-512 hat eine iterierte Struktur. Die Literatur zu Multikollisionen zeigt, warum sich das Idealmodell für die Konkatenation auch bei verschiedenen Familien nicht einfach übertragen lässt. Siehe die Diskussion des Resultats von Joux in [Dinur, Abschnitt 1, S. 2](https://eprint.iacr.org/2016/131.pdf#page=2). Weder 512 Bit reale Kollisionsresistenz noch eine Addition der Signaturstärken folgt aus der Ausgabelänge. |

Der Zählversuch verwendet 8.192 eindeutige Eingaben mit derselben festen Kennung und unterschiedlichen 32-Bit-Zählern. Auf jeder Plattform gab es bei SHA-256, SHA-512, SHA3-512 und dem Paar jeweils 0 wiederholte Ausgaben. Die Plattformen verwenden dieselbe Stichprobe. Die Zählung kann die theoretischen Sicherheitsniveaus nicht unterscheiden.

## Gemeinsame Abhängigkeiten

- [FIPS 180-4](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.180-4.pdf) beschreibt SHA-256 und SHA-512. [FIPS 202](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.202.pdf) beschreibt SHA3-512 und SHAKE auf Keccak-Basis. Die Verfahren verwenden unterschiedliche Konstruktionen.
- [SLH-DSA-SHA2-256s](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.205.pdf#page=55) nutzt intern SHA-2 einschließlich SHA-512. [ML-DSA-87](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.204.pdf#page=24) nutzt SHAKE. Damit gibt es Verwandtschaft zwischen den Bausteinen der Artefakt- und Signaturprüfung. Eine gemeinsame Familie allein beweist weder einen gemeinsamen Ausfall noch statistische Unabhängigkeit.
- Beide Hashwerte entstehen mit Python `hashlib` auf demselben Rechner aus demselben Puffer. Gemeinsame Fehlerquellen sind unter anderem die eingelesenen Bytes, die Feldzuordnung, die Schlüsselkonfiguration, die SQLite-Historie und die Auswahl des Rust-Prüfers. Das Labor signiert mit zwei reproduzierbaren öffentlichen Testschlüsseln im selben Prozess. Getrennte Freigabeverantwortung bleibt offen.
- Der Rust-Kern prüft die Nachricht. Die Zuordnung der Paketbytes zum Manifest prüft der Installer. Für die Build-API liefert der Aufrufer beide Hashwerte. Eine bloße erfolgreiche Signaturprüfung belegt die Zuordnung zum externen Paket noch nicht.

## Bindung, Format und Rückstufung

| Eigenschaft | v1 | v2 |
|---|---:|---:|
| Hashfelder in Byte | 32 | 64 + 64 |
| Build-Nachricht einschließlich Präfix | 165 | 278 |
| Update-Manifest | 124 | 220 |
| Signierte Update-Nachricht einschließlich Präfix | 184 | 297 |
| Signaturen zusammen | 34.419 | 34.419 |
| Prüfer-Eingabe mit öffentlichen Schlüsseln | 37.199 | 37.295 |

Beide Signaturen binden den Zweck, die Profilversion, beide Signaturverfahren, in v2 zusätzlich die feste Hashreihenfolge und sämtliche Felder des jeweiligen Formats. Das Update bindet Ziel, Policy, Auftrags-ID, drei Versionswerte, SHA-512 an den Bytepositionen 92 bis 155 und SHA3-512 an 156 bis 219, gezählt ab null. Der Präfix kommt aus dem Prüfer. Der Einsender kann keinen Algorithmus auswählen.

Die Rust-Tests prüfen veränderte Präfixe bei unverändertem Körper, auch mit gemischten Signaturen. Das [Vergleichsprogramm](compare.py) reicht echte v1- und v2-Nachrichten wechselseitig ein. Beide Prüfer akzeptierten das jeweils eigene Format und verwarfen fremde Länge, fremdes Signaturpaar und beide Varianten mit nur einer fremden Signatur. Der Installer wies auch gültig doppelt signierte Manifeste mit einem falschen Wert, vertauschten oder verdoppelten Feldern zurück.

**Historischer Messstand vor ZL-007.** Die folgenden Aussagen zur Ablage betreffen den ursprünglichen v2-Stand `3325efd`. ZL-007 führte in Revision 3 signierte Auftrags-IDs als Dateiadressen ein. Die integrierte Revision 4 behält diese Adressen und ergänzt den lokalen Widerruf, siehe [README](../README.md#welche-bytes-zählen). Die Hash- und Signaturmessungen bleiben historische Messwerte.

`state-v2.db` und `user_version=2` trennen neue v2-Stationen von v1. Die v2-Software lehnt einen vorhandenen v1-Datenbanknamen ab. Der unveränderte v1-Installer findet in einer reinen v2-Station keine v1-Datenbank. Beide Richtungen wurden für `status`, `recover` und `apply` erprobt. Diese Formattrennung setzt vertrauenswürdige lokale Pfade und Software voraus. Sie verhindert weder das Zurückspielen des vollständigen Verzeichnisses noch den Austausch des Prüfers oder die Wahl einer neuen Station.

Die 64 Hexzeichen des Dateinamens bestehen aus je 16 Präfixbytes. Für die signierte Bindung und den Vergleich gelten alle 128 Hashbytes. Eine Namenskollision mit abweichenden Bytes würde die Ablage blockieren. Suffixänderungen bei identischem Dateinamen wurden separat geprüft. Der kontrollierte Datenbankzustand ist wie in v1 Teil der Vertrauensbasis. `status` liest die aktive Datei und prüft die Hashwerte, ohne die Historie erneut zu authentisieren.

**Historischer Stand dieses Vergleichs:** ZL-004 und ZL-005 waren hier offen. Der spätere v2-Integrationskandidat ergänzt einen DevNet-Mindestversionsadapter, lokalen Widerruf und getrennte Seitenmigrationen; sein [Prüfbericht](INTEGRATION-v2-PRUEFBERICHT.md) ist für den aktuellen Branch maßgeblich. Dieser ursprüngliche Vergleich und seine Messwerte bleiben als damalige Belege erhalten.

## Welche Arbeit anfällt

Bei `n` vollständigen Eingabebytes zählt SHA-256 einschließlich Padding `ceil((n+9)/64)` Kompressionsblöcke. SHA-512 zählt `ceil((n+17)/128)`. SHA3-512 hat eine Rate von 72 Byte und benötigt für die 64-Byte-Ausgabe hier `floor(n/72)+1` Keccak-Permutationen einschließlich des letzten gepolsterten Blocks. Grundlage sind [FIPS 180-4, Abschnitt 5](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.180-4.pdf#page=17) und [FIPS 202, Abschnitt 6](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.202.pdf#page=28).

Für 1 MiB ergibt sich pro Hashprüfung in v1 eine Folge von 16.385 SHA-256-Blöcken. In v2 fallen 8.193 SHA-512-Blöcke und 14.564 Keccak-Permutationen an. Die Operationen kosten unterschiedlich viel. Bei der ersten erfolgreichen Ablage prüft der Installer das Paket bei der Annahme und vor der Aktivierung jeweils vollständig. Der anschließende byteweise Dateivergleich bleibt erhalten.

### Gemessene Zeit pro Aufruf in Millisekunden

Die Spalten zeigen Mediane. Die [Einzelmessungen und Quartile](messwerte.json) enthalten Zeiten in Nanosekunden. Die Rohwerte sind Summen je Messblock. Die Zusammenfassung teilt sie durch die Anzahl der Aufrufe. `delta_ns` ist der Median der paarweisen Differenzen. `ratio` ist der Quotient der beiden Mediane. Die Testdaten lagen im Speicher. Die Ablage nutzte unter Windows lokale temporäre Verzeichnisse und unter WSL ein isoliertes temporäres Speicherdateisystem. Vergleiche zwischen v1 und v2 gelten innerhalb derselben Umgebung.

| Messung | Paare | Windows v1 | Windows v2 | WSL v1 | WSL v2 |
|---|---:|---:|---:|---:|---:|
| Hash, 4 KiB | 12 | 0,00234 | 0,01970 | 0,00182 | 0,01358 |
| Hash, 1 MiB | 12 | 0,407 | 4,506 | 0,412 | 3,260 |
| Hash, 16 MiB | 12 | 6,514 | 75,668 | 6,486 | 51,341 |
| Hash, 64 MiB | 12 | 26,058 | 286,506 | 26,015 | 206,885 |
| Rust `verify_update` im Prozess | 20 | 0,498 | 0,506 | 0,394 | 0,405 |
| `check_proof` mit Prozessstart | 30 | 9,927 | 9,735 | 6,137 | 6,322 |
| Testschlüssel erzeugen, 1 MiB hashen und signieren, mit Prozessstart | 8 | 270,790 | 271,455 | 227,345 | 227,045 |
| `apply` mit 1 MiB | 16 | 62,918 | 69,753 | 19,172 | 24,455 |

Für 1 MiB betrugen die getrennten Medianzeiten für SHA-512 und SHA3-512 unter Windows 0,969 und 3,558 ms, unter WSL 0,721 und 2,551 ms. Der Anteil von SHA3-512 war jeweils größer. Die Quotienten der Ablagemediane entsprechen Mehrzeiten von 10,9 % unter Windows und 27,6 % unter WSL. Die mittleren 50 % der Messwerte des Rust-Kerns überlappten je Plattform. Kleine Abweichungen sind kein verlässlicher Geschwindigkeitsvorteil einer Version. Die Ergebnisse sind Momentaufnahmen eines Rechners.

### Reproduktion im isolierten Labor

Zwei geprüfte Quellverzeichnisse desselben Projekts verwenden, v1 exakt bei `448f8b972d9e9eb372e52c4ca1b1537af1aa5aec` und v2 bei diesem Branchstand. In beiden mit gefülltem Cache `cargo build --frozen --release --bin verify_update --example update_fixture --test build_approval` ausführen. Die folgenden Befehle setzen zwei bereits gebaute Bäume `../v1` und `../v2` mit zur Plattform passenden Binärdateien unter `target/release` voraus.

```sh
python -B research/compare.py --v1 ../v1 --v2 ../v2
python -B research/core.py --v1 ../v1 --v2 ../v2 --core1 ../core-v1 --core2 ../core-v2
```

Der zweite Befehl setzt voraus, dass derselbe [Messcode](verify_core.rs) gegen beide Release-Bibliotheken übersetzt wurde. Dazu dieses Python-Beispiel aus dem v2-Verzeichnis mit einer passenden nativen Rust-Toolchain ausführen. Die Pfade der Bibliotheken müssen je Baum eindeutig sein. Unter Windows die beiden Programmdateien im zweiten Befehl mit der Endung `.exe` angeben.

```python
from pathlib import Path
import os
import subprocess

for profile in ("v1", "v2"):
    deps = Path("..") / profile / "target/release/deps"
    output = Path("..") / ("core-" + profile + (".exe" if os.name == "nt" else ""))
    cmd = ["rustc", "--edition=2024", "-O", "research/verify_core.rs",
           "-L", "dependency=" + str(deps), "-o", output]
    for name in ("halveth_zero_layer", "ml_dsa", "slh_dsa"):
        library, = deps.glob("lib" + name + "-*.rlib")
        cmd.extend(["--extern", name + "=" + str(library)])
    subprocess.run(cmd, check=True)
```

Im dokumentierten Lauf entstanden die Linux-Binärdateien unter Windows mit dem Rust-Ziel `x86_64-unknown-linux-musl`, `rust-lld` und dem zusätzlichen Suchpfad für die Host-Abhängigkeiten. Sie liefen anschließend in WSL unter Ubuntu. Die Rust-Version war 1.97.0. Der Windows-Lauf verwendete Python 3.14.6 und der WSL-Lauf Python 3.14.4.

Die Programme wechseln die Reihenfolge v1/v2 und v2/v1 ab. Das erste verwirft zwei Aufwärmpaare und misst mit `perf_counter_ns`. Die 4-KiB-Messung umfasst 256 Aufrufe je Einzelwert, alle größeren Pakete einen. `apply` beginnt in einer neuen, bereits initialisierten Station. Signierung und anschließende Statuskontrolle liegen außerhalb des Zeitfensters. Das zweite Programm prüft zunächst die Ablehnung einer veränderten Signatur, liest dann je Messprozess die Schlüssel ein und misst mit `Instant` nach acht Aufwärmprüfungen jeweils 128 echte Doppelprüfungen derselben Nachricht. Die Zahlen betreffen Laufzeit auf diesem System. Aussagen über andere Geräte, Energiebedarf, Stromausfallfestigkeit oder Betriebsfreigabe bleiben offen.
