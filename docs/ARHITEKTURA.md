# EHDS Bridge – detaljna arhitektura, GDPR, rezultati i ROI

## 1. Tok podataka: odakle ulaz, gde se čuva, kuda ide izlaz

```
 BOLNICA (on-prem, kod proizvođača softvera)                         DOBIJA IZLAZ
 ┌────────────────────────────────────────────────────────┐
 │ Postojeća baza bolničkog softvera                      │
 │ (MSSQL/Oracle/Postgres; u demou legacy_his.sqlite)     │
 │        │  pristup SAMO ZA ČITANJE (replika ili export) │
 │        ▼                                               │
 │ EHDS Bridge runtime ──► FHIR IPS Bundle ───────────────┼──► druga bolnica / nacionalni čvor /
 │   │  (samo pravila, bez LLM-a)  GET /Patient/{id}/$summary   prekogranični NCPeH / portal za pacijente
 │   ▼                                                    │
 │ Kontrolna baza EHDS Bridge-a (mala, naša):             │
 │ pravila, runovi, audit, poreklo                        │
 └────────────────────────────────────────────────────────┘
```

- **Ulaz:** postojeća baza proizvođača u bolnici, sa pristupom samo za čitanje. Najbolje je raditi preko replike ili noćnog exporta, da se ne opterećuje produkcija. Uz bazu idu i beleške o šemi koje proizvođač ionako ima.
- **Ne pravimo novu kliničku bazu, ne kopiramo kliničke podatke i ne pišemo nazad u njihovu bazu.**
- **Naša baza je samo kontrolna:** pravila, istorija runova, audit log i poreklo. U MVP-u je SQLite (`bridge.sqlite`), u produkciji bi bio Postgres.
- **Izlaz:** FHIR Bundle se pravi kad ga neko zatraži i šalje se onome ko ga je tražio (drugoj bolnici, nacionalnoj infrastrukturi, portalu za pacijente). Ako bolnica ima svoj FHIR server (npr. HAPI), Bundle može da se upiše tamo.
- **Iskreno o MVP-u:** Bundle-ovi se zasad čuvaju u tabeli runova, da bi se prikazali u UI-ju. U produkciji se ne čuvaju (vidi GDPR, deo 8). FHIR endpoint `$summary` još nije napravljen.

## 2. LLM, alati, MCP

| Šta | Izbor | Zašto |
|---|---|---|
| LLM | **Qwen2.5-32B-Instruct** (Q4), preko Ollame, na RunPodu (A40, 48 GB, $0.59/h); mock režim za demo | Otvorene težine (Apache 2.0), pa može da radi kod kupca, bez slanja podataka u SAD. Dobar strukturisan JSON izlaz i dobar sa srpskim i hrvatskim. Manji modeli (7B, 3B) su na testu birali pogrešan kod. |
| Način rada | temperatura 0, odgovor po JSON šemi: `{chosen_code, confidence, reasoning, needs_human}` | Odgovori su ponovljivi i mašinski proverljivi |
| Uloga LLM-a | samo **bira** među kandidatima ili kaže „ne znam“; iz slobodnog teksta vadi **doslovan citat** | LLM nikad ne smišlja kod |
| Alati (`backend/tools.py`) | `inspect_schema`, `sample_rows`, `search_terminology`, `lookup_code`, `translate_local_code`, `convert_unit`, `parse_dosage`, `validate_fhir`, `propose_rule` | Jedna implementacija; orkestrator ih zove direktno |
| MCP | **naš jedini MCP server** `ehds-bridge` (`backend/mcp_server.py`), sa istim alatima | Agenti kupca (MCP Inspector, Claude, IDE) mogu da koriste naše alate. `confirm_rule` namerno nije izložen. Tuđe MCP servere u proizvodu ne koristimo. |

Orkestrator je **kontrolisan pipeline, a ne slobodan agent**: za svaku vrednost redosled je uvek isti (pravilo → alat → LLM → čovek). To je predvidivo i lako za audit, a slobodan agent bi bio rizičniji.

## 3. Šifarnici i standardi

| Standard | U MVP-u | Šta fali za produkciju |
|---|---|---|
| HL7 FHIR R4 | ✅ resursi se proveravaju modelima `fhir.resources` R4B | — |
| IPS (`hl7.fhir.uv.ips`) | ✅ Composition, obavezne sekcije, „no information“ kodovi | Pokretanje zvaničnog HL7 validatora (CLI je integrisan, ali nije pušten) |
| HL7 Europe Patient Summary (EEHRxF) | ❌ | Pravi cilj od 2029.; profil je sličan IPS-u |
| LOINC (laboratorija) | ✅ 25 kodova; benchmark radi sa 584 | Ceo LOINC (>100.000) preko terminološkog servera |
| SNOMED CT (alergije, stanja) | ✅ 15 kodova | Snowstorm, nacionalna licenca |
| ICD-10 (dijagnoze) | ✅ 14 kodova i normalizator `E119→E11.9` | Ceo šifarnik i nacionalna verzija (MKB-10) |
| ATC (lekovi) | ✅ 33 leka | Nacionalni registar lekova (HZZO, ALIMS) sa ATC kodovima |
| UCUM (jedinice) | ✅ mala tabela i konverzije | Potpun UCUM |
| EDQM (doze, putevi primene) | ❌ | Potreban za EU PS i ePrescription |
| HL7 terminologije (statusi, kategorije, razlozi odsustva) | ✅ | — |

**Kako su ugrađeni:** CSV podskupovi u `backend/data/terminology/`. Sav pristup ide kroz dve funkcije, `search_terminology` i `lookup_code`. Zamena za pravi terminološki server (`$lookup`, `$translate`) zato menja jedan fajl.

## 4. Slojevi provere

| # | Sloj | Šta hvata |
|---|---|---|
| 1 | Pravila pre svega | Već odlučene vrednosti nikad ne idu LLM-u |
| 2 | Deterministički alati | Normalizacija kodova, parser doziranja, konverzija jedinica |
| 3 | Čuvar protiv izmišljenih kodova | Kod mora biti među kandidatima i mora postojati (`lookup_code`) |
| 4 | Provera citata | Nalaz iz slobodnog teksta važi samo uz doslovan citat |
| 5 | Provera jedinica | LOINC svojstvo (masa ili mol) mora odgovarati jedinicama izvora. Ovaj sloj je uhvatio stvarnu grešku 32B modela. |
| 6 | Prag sigurnosti | Ispod 0.9 ili uz `needs_human` stavka ide čoveku |
| 7 | **Čovek** | Potvrdi / Izmeni / Odbij; klinički tekst uvek ide čoveku |
| 8 | Strukturna FHIR validacija | Ispravnost resursa i Bundle-a |
| 9 | Naše IPS/EHDS provere | Obavezne sekcije, reference, dozvoljeni sistemi kodova, kod postoji, poznata jedinica, alergija ima dokaz, nedostaje JMBG (upozorenje) |
| 10 | HL7 FHIR Validator CLI | Profil (IPS, kasnije EU PS). **Opciono, nije pokrenut.** |
| + | Poreklo i audit | Za svaku vrednost: izvor, pravilo, ko je potvrdio i kada |

## 5. Čovek u petlji i život pravila

1. Za vrednost koju nijedno pravilo ne pokriva pravi se **predlog** (`status=proposed`), sa kandidatima, sigurnošću, obrazloženjem i porukom čuvara.
2. U review queue-u čovek vidi: sirovu vrednost, citat iz izvora, predlog, kandidate, sigurnost, obrazloženje i upozorenje čuvara. Zatim bira:
   - **Confirm** – predlog postaje pravilo (`confirmed`, `confirmed_by`, `confirmed_at`).
   - **Edit** – bira drugog kandidata, popunjava doziranje ili menja naučeni regex, pa sprema.
   - **Reject** – trajna odluka „ne mapira se“; vrednost se više nikad ne šalje LLM-u.
3. Pravilo je red u tabeli `rules`: izvor (tabela, kolona, vrednost), tip podudaranja (`exact`, `normalized`, `regex`), cilj (resurs, putanja, sistem, kod), transformacija jedinice, status, ko ga je napravio i ko potvrdio, dokazi.
4. U sledećem runu: tačno podudaranje → normalizovano → regex. Pogodak znači nula LLM poziva.
5. Izvoz: FHIR `ConceptMap` po paru sistema, JSON fajl pravila i StructureMap. Pravila „putuju“ u sledeću bolnicu istog proizvođača.
6. **Fali za produkciju:** verzionisanje pravila, pravilo četiri oka za klinička pravila i uloge.

## 6. Šta vidi koja uloga

| Uloga | Ko je to | Šta vidi i radi | U MVP-u |
|---|---|---|---|
| **Kupac** | Direktor tehnike ili proizvoda kod proizvođača bolničkog softvera | Dashboard instalacija: % pokrivenosti pravilima, validni Bundle-ovi, status usklađenosti, izveštaj za CE, ROI | Delimično (Run comparison, izveštaj) |
| **Integrator** | Inženjer proizvođača ili partner koji uvodi sistem u bolnicu | Izvor i šema, Analyze, mapping board, review queue za tehničke stavke, izvoz pravila, runovi | ✅ ceo UI |
| **Operater** | Svakodnevni korisnik: podrška proizvođača ili lab tehnolog / farmaceut u bolnici | Mali dnevni red novih vrednosti (novi lek, novi lab kod) sa Confirm / Edit / Reject | ✅ review queue (bez posebne uloge) |

**Iskreno:** svi zasad vide isti UI i nema prijave ni uloga.

## 7. Test na stvarnim podacima

**Dataset:** [MIMIC-III demo v1.4](https://physionet.org/content/mimiciii-demo/1.4/) `D_LABITEMS.csv` je stvarni laboratorijski rečnik bolnice (753 stavke, od kojih 585 imaju LOINC kod koji su dodelili stručnjaci). To je baš naš problem: lokalni naziv testa → LOINC. Kandidati za pretragu: 584 LOINC koda sa zvaničnim nazivima sa tx.fhir.org (poslati su samo kodovi). Rezultati su u `benchmark/results/`.

| Metrika | Mock (samo poređenje stringova) | **Qwen2.5-32B na RunPodu** (150 nasumičnih stavki) |
|---|---|---|
| Tačan kod među kandidatima (top 20) | 73 % → 84 % posle popravke rangiranja → **93,5 % hibridno (bge-m3)** | 83 % (leksičko) |
| Odgovorio (nije rekao „ne znam“) | 11 % | 81 % |
| **Preciznost kad odgovori** | 24 % | **93 %** |
| Udeo sa sigurnošću ≥ 0.9 | 10 % | 79 % |
| Preciznost tog dela | 22 % | 94 % |
| Tačno kad je pravi kod među kandidatima | 4 % | **90 %** |
| Ukupno tačno (sve stavke) | 3 % | 75 % |
| Kodovi koje je čuvar odbacio | 0 | 0 (model nije izmišljao kodove) |

**Pouke:**
1. Usko grlo je **pronalaženje kandidata**, ne LLM. Kad je pravi kod među kandidatima, model pogodi u 90 % slučajeva. Hibridna pretraga podiže pokrivenost sa 83 % na 93,5 %, pa je očekivana ukupna tačnost oko 84 %. To je procena: run sa hibridnom pretragom i LLM-om nije urađen.
2. Čak i deo sa sigurnošću ≥ 0.9 ima **6 % grešaka**. Zato je čovek u petlji obavezan, a masovna potvrda treba da ide uz nasumičnu kontrolu.
3. Na 150 stavki model nijednom nije izmislio kod, a čuvar ostaje zaštita za slabije modele (mock je namerno izmislio kod za Brufen).

## 8. GDPR – šta zadovoljavamo, a šta ne

**Uloge:** bolnica je rukovalac podataka. Ako naš runtime radi kod bolnice i mi ne vidimo podatke, nismo ni obrađivač. Ako radimo podršku sa pristupom podacima, onda smo obrađivač i treba ugovor po čl. 28.
**Pravni osnov:** čl. 6(1)(c) (zakonska obaveza, EHDS) i čl. 9(2)(h) (pružanje zdravstvene zaštite).

| Zahtev | Status | Napomena |
|---|---|---|
| Minimizacija (čl. 5) | ✅ dobro | U produkciji samo pravila; LLM ne vidi pacijente |
| Ograničenje svrhe | ✅ | Samo izvoz za kontinuitet nege |
| Privacy by design (čl. 25) | ✅ arhitektura / ⚠️ implementacija | Pravila umesto modela, rad kod bolnice, pristup samo za čitanje |
| Faza podešavanja | ⚠️ **rizik** | LLM tada vidi uzorke vrednosti i **slobodan tekst anamneze**, a to su podaci o zdravlju. Rešenje: LLM kod kupca ili na GPU-u u EU uz ugovor o obradi, maskiranje imena pre slanja ili podešavanje na pseudonimizovanom uzorku. **RunPod u demou je u redu samo zato što su podaci sintetički.** |
| Bezbednost (čl. 32) | ❌ | Nema prijave, uloga ni enkripcije. Mora se dodati. |
| Čuvanje podataka | ❌ | MVP čuva Bundle-ove i sirove vrednosti u poreklu. U produkciji Bundle se ne čuva, a poreklo ide do nivoa pravila, sa rokom čuvanja. |
| Evidencija obrade (čl. 30) i DPIA (čl. 35) | ⚠️ | DPIA radi bolnica; mi dajemo šablon i audit log |
| Prava pacijenata (čl. 15–17) | ✅ | Ne pravimo novu kopiju kliničkih podataka, pa prava ostvaruje izvorni sistem |
| Automatizovane odluke (čl. 22) | ✅ ne važi | Ne odlučujemo ništa o osobi |
| Prenos van EU (čl. 44) | ⚠️ | Model mora da radi u EU ili kod kupca |
| EU AI Act | ⚠️ za proveru | Verovatno nije visokorizičan sistem (ne donosi kliničke odluke), ali vodimo evidenciju i transparentnost |

**Zaključak:** arhitektura je jedna od najprijateljskijih za privatnost, jer model ne radi u produkciji. Ali **ne zadovoljavamo „svaku vrstu GDPR-a“**: nedostaju bezbednost, rokovi čuvanja i podešavanje bez kliničkog teksta u oblaku.

## 9. ROI (`benchmark/roi.py`, sve pretpostavke se mogu menjati)

Pretpostavke: proizvođač sa 30 bolnica; po bolnici 750 lab stavki (MIMIC ima 753), 1.500 lekova i 300 ostalih vrednosti; ručno 4 min po stavci plus 1 min kontrole; trošak inženjera €45/h; održavanje 4 h po bolnici mesečno ručno, a 0,5 h sa nama; horizont 3 godine.

```
Horizon 3 y, 30 sites, maintenance included
Manual:       272 h/site, total    13495 h = EUR    607,275
With us:  site1    62 h, site2+    46 h, total     2301 h = EUR    103,530
Labour saved: 11,194 h = EUR 503,745  (83 %)
Our price over 3 years: EUR 171,000
Vendor net benefit: EUR 332,745; ROI = 1.9x; calendar time per new site ~8 days vs ~45 days (6 h/day)
```
Cena u ovom proračunu: platforma €15k godišnje, €1,5k uvođenje po bolnici, €900 godišnje po bolnici; udeo predloga sa sigurnošću ≥ 0.9 je 79 %, iz benchmarka.

**Pouke:**
- Po cenama koje sam prvo predložio (€30k platforma, €3k uvođenje, €2,4k godišnje po bolnici) neto korist je samo 0,2x, a bez održavanja čak negativna. **To ne bi niko platio.**
- Po fer ceni (oko 1/3 uštede) proizvođač sa 30 bolnica štedi oko €320k neto za 3 godine (ROI ≈ 1,9x), a nova bolnica se uvodi za oko 9 dana umesto oko 45.
- Za proizvođača sa 8 bolnica ROI je ≈ 0,9x, dakle slab. **Ciljni kupac je proizvođač sa 20+ instalacija.**
- Pravi razlog za kupovinu nije ušteda sati, nego **pristup EU tržištu posle 2029.** i gotov dokaz za CE. Ušteda sati je racionalizacija za CFO-a.
