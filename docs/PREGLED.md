# EHDS Bridge – pregled za tim i prezentaciju

## Problem u jednoj rečenici
Od 26. 3. 2029. bolnički softver u EU mora da izvozi podatke u evropskom FHIR formatu (EEHRxF).
Proizvođači sa starim bazama danas to mapiraju ručno, polje po polje. Mi to radimo poluautomatski:
**LLM predlaže, čovek potvrđuje, potvrda postaje pravilo, a u produkciji rade samo pravila.**

## Ulaz i izlaz

| | Šta je to |
|---|---|
| **Ulaz** | Stara relaciona baza proizvođača (kod nas `legacy_his.sqlite`: `pacijent`, `dijagnoza`, `lab_nalaz`, `terapija`, `anamneza`) i kratke beleške o šemi (`schema_notes.md`). |
| **Izlaz 1** | IPS Patient Summary: jedan FHIR Bundle (JSON) po pacijentu, sa rezultatom validacije. |
| **Izlaz 2** | Paket pravila: FHIR `ConceptMap` (lokalni kod → standardni kod), JSON fajl sa pravilima i StructureMap tekst. |
| **Izlaz 3** | Izveštaj o usklađenosti (HTML): validacija, poreklo svake vrednosti, ko je šta potvrdio i audit log. To je dokaz za CE tehnički fajl. |

## Ko je operater i šta radi
**Operater** je integracioni inženjer kod proizvođača bolničkog softvera ili kod njegovog integratora.
Kliničke mape (lab kodove, lekove, alergije) idealno potvrđuje i lekar ili terminolog.

1. Usmeri alat na staru bazu i klikne **Analyze** (jednom, u fazi podešavanja).
2. Otvori **Review queue** i za svaku stavku izabere **Confirm** (prihvata predlog), **Edit** (bira drugi kandidat ili popunjava doziranje) ili **Reject** (vrednost se ne mapira).
3. Pogleda **Output**. Ako ima grešaka u validaciji, ispravi ih kroz pravila.
4. Izveze paket pravila i izveštaj.
5. U produkciji pušta samo pravila. Nove nepoznate vrednosti ponovo idu u review queue.

## Arhitektura, jednostavno

```
  Stara baza ──► [1] PRAVILA? ──da──► koristi pravilo (bez LLM-a)
                       │ ne
                       ▼
                 [2] DETERMINISTIČKI ALATI
                     normalizator (E119→E11.9), parser doziranja (2×1),
                     konverzija jedinica (mg/dL→mmol/L), provera da kod postoji
                       │ i dalje nepokriveno
                       ▼
                 [3] LLM, ali samo bira
                     alat za terminologiju vraća kandidate ─► LLM bira jednog ili kaže "ne znam"
                     ČUVAR: kod mora biti među kandidatima i mora postojati, inače se odbacuje
                     slobodan tekst: LLM mora citirati izvor doslovno, inače se nalaz odbacuje
                       │
                       ▼
                 [4] ČOVEK (review queue) ── potvrda ──► NOVO PRAVILO u bazi pravila
                       │
                       ▼
                 [5] FHIR BUNDLE ─► VALIDACIJA ─► poreklo + audit ─► izveštaj
```

Isti alati postoje i kao **MCP server**, pa ih spoljni agent (npr. MCP Inspector) može zvati.
Potvrda pravila namerno **nije** izložena preko MCP-a: potvrđuje samo čovek.

Model radi na RunPodu (Qwen2.5 32B, A40 GPU, $0.59/h) ili lokalno preko Ollame. Postoji i mock režim, za demo bez modela.

## Kako testirati

```bash
make dev                      # app na http://localhost:8000, mock LLM
make test                     # 12 testova, uključujući checklist iz briefa
LLM_MODE=ollama OLLAMA_URL=<runpod url> OLLAMA_MODEL=qwen2.5:32b-instruct make dev   # pravi model
```
Benchmark na stvarnim bolničkim podacima: `benchmark/` (MIMIC-III demo lab rečnik → LOINC).

## Kako prezentovati (5 minuta)
1. **Problem** (30 s): rok iz 2029, ručno mapiranje, primer `HBA1C`, `2×1`, `E119`.
2. **Source** (30 s): srpske kolone, lokalni kodovi, prazan JMBG.
3. **Analyze → Mapping board** (60 s): zelene stavke su deterministične, plave predlaže LLM, žute čekaju čoveka.
4. **Review queue** (90 s): potvrdi HBA1C (pojavljuje se poruka „Rule saved…“). Pokaži Brufen, gde je čuvar odbacio izmišljen kod. Odbij XYZ12. Popuni `tbl`. Pokaži alergiju sa citatom.
5. **Run again → Run comparison** (45 s): **18 → 0 LLM poziva**. „Model u produkciji nikad ne vidi podatke pacijenata.“
6. **Output + izveštaj** (45 s): validni Bundle-ovi, upozorenje za JMBG, nema izmišljenih alergija, dokaz za CE.
7. **Brojke sa stvarnih podataka** (30 s): benchmark na MIMIC lab rečniku.

## Iskrena procena

**Šta je dobro i realno**
- Problem je stvaran i ima zakonski rok. Kupac (proizvođač bolničkog softvera) jasno postoji.
- Arhitektura je ispravna za zdravstvo: LLM nikad ne izmišlja kodove, postoji ljudska kontrola, svaka vrednost ima poreklo, a produkcija je deterministička i proverljiva. To regulatori i bolnice traže.
- Mapiranje vrednosti (lokalni lab kodovi, nazivi lekova, jedinice, doziranje) je stvarno velik deo ručnog posla, i to alat zaista ubrzava.
- Paket pravila (ConceptMap) je standardan FHIR artefakt i može se koristiti i van našeg alata.

**Šta je demo, a ne produkcija**
- Terminologije su male (~25 LOINC kodova, ~33 ATC). Stvarni LOINC ima više od 100.000 kodova, SNOMED više od 350.000. Na toj skali pronalaženje kandidata postaje usko grlo, pa treba pravi terminološki server (Snowstorm, HAPI) i bolja pretraga.
- **Mapiranje šeme (koja tabela ide u koji FHIR resurs) je ručno napisano.** Kod stvarnog proizvođača sa stotinama tabela to je najveći posao, a alat ga zasad ne uči. LLM predlog za mapiranje šeme je sledeći veliki korak.
- „18 → 0 LLM poziva“ važi za iste podatke. Na novim podacima uvek ima novih vrednosti (dugi rep), pa broj poziva pada vremenom, ali ne na nulu odmah.
- Izvlačenje alergija iz slobodnog teksta je jednostavno: filter po ključnim rečima plus LLM. Za stvarni srpski klinički tekst (negacije, skraćenice) treba više rada.
- Za sada pokrivamo samo Patient Summary, ne i ePrescription. Bundle-ovi su po IPS profilu, a pravi cilj je HL7 Europe profil. Zvanični HL7 validator još nije pokrenut.

**Upotrebljivost:** kao demo na hakatonu je jak i pošten. Kao proizvod je oko 15–20 % puta: jezgro (pravila, čuvar, pregled, poreklo) je dobro, a nedostaju skala terminologije, mapiranje šeme, konektori za stvarne baze i korisnici/uloge.
