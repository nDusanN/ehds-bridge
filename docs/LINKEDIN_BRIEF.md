# EHDS Bridge – brifing za LinkedIn objavu

**Rezultat:** prvo mesto na HTEC MED AI FirstAid hakatonu, izazov Interoperabilnost zdravstvenih sistema.

## Problem

- Evropska uredba o prostoru za zdravstvene podatke (EHDS, Uredba (EU) 2025/327) kaže da od **26. marta 2029.** proizvođač bolničkog softvera sme da ga prodaje u EU samo ako sistem izvozi **sažetak pacijenta i e-recept** u evropskom formatu EEHRxF, zasnovanom na HL7 FHIR-u. Drugi talas (lab nalazi, otpusne liste, snimanja) stiže 2031.
- FHIR format nije težak deo. Težak deo su **lokalne šifre**: svaka bolnica ima svoje šifre lab testova, nazive lekova, doziranje kao tekst („2×1“) i alergije zapisane samo u anamnezi. Lab rečnik jedne bolnice koju smo testirali ima 753 različita testa.
- Danas to inženjeri mapiraju ručno, šifru po šifru, i ponavljaju posao za svaku bolnicu. Proizvođač sa 30 instalacija radi isti posao 30 puta.

## Rešenje: EHDS Bridge

Integracioni sloj koji se priključi na postojeću bazu bolničkog softvera (samo za čitanje), nauči kako se njene lokalne šifre prevode u standardne i izdaje validan **HL7 FHIR sažetak pacijenta (IPS)**.

Princip je **„AI predlaže, čovek potvrđuje, sistem pamti“**, kao prevodilačka memorija, samo za medicinske šifre:

1. **Pravila prvo:** svaka potvrđena odluka postaje determinističko pravilo i važi na svakoj sledećoj instalaciji.
2. **Deterministički alati:** normalizacija MKB-10 (E119 → E11.9), parser doziranja, UCUM jedinice i konverzija.
3. **AI samo za ostatak:** hibridna pretraga šifrarnika (leksička + vektorska bge-m3, spojene RRF metodom) nađe kandidate, a otvoren model **Qwen2.5-32B** bira jedan kod sa liste ili kaže „ne znam“. Iz slobodnog teksta izvlači alergije, uvek uz doslovan citat iz izvora.
4. **Čovek u petlji:** inženjer potvrdi, izmeni ili odbije predlog, a potvrda postaje pravilo.
5. **Izlaz:** validan FHIR IPS dokument preko standardne operacije `$summary`, trag porekla svake vrednosti i izveštaj o usklađenosti za CE tehnički fajl.

Posle podešavanja sistem radi **samo na pravilima**: u produkciji AI ne vidi nijednog pacijenta.

## Tehnologija

- **AI:** Qwen2.5-32B-Instruct (open source) preko Ollame, kod kupca ili na GPU-u u EU; temperatura 0, odgovor po JSON šemi.
- **Pretraga šifrarnika:** bge-m3 embedinzi + leksička pretraga, spojene RRF metodom.
- **Šifrarnici:** LOINC (lab), SNOMED CT (alergije), MKB-10 (dijagnoze), ATC (lekovi), UCUM (jedinice), IPS kodovi za „nema podataka“.
- **Standardi:** HL7 FHIR R4, profil IPS 2.0 (osnova EEHRxF); izvoz u FHIR ConceptMap i StructureMap, pa proizvođač nije vezan za nas.
- **5 slojeva provere:** čuvar kandidata (AI ne može da ubaci kod van liste), provera postojanja koda, provera jedinica, FHIR struktura, IPS/EHDS pravila. Za slobodan tekst važi i pravilo doslovnog citata, a na kraju je čovek.
- **MCP server** sa 9 alata (pretraga šifrarnika, provera koda, parser doziranja, FHIR validacija…), da inženjer proizvođača može da mapira nove tabele preko svog AI asistenta, sa istim čuvarima. Potvrdu pravila daje samo čovek.
- **Stack:** Python, FastAPI, SQLite, fhir.resources, numpy, Ollama.

## Biznis

- **Kupac:** proizvođač bolničkog softvera sa 20+ instalacija. Bez usklađenosti gubi pravo da prodaje u EU posle 2029.
- **Model:** B2B licenca, bez tendera i bez prodaje državi.
- **Prvo tržište: Hrvatska.** Članica je EU, pa rok važi, i članica SNOMED International od 2023, pa SNOMED CT pokriva nacionalna licenca. Zatim srednja i istočna Evropa.
- **Vrednost:** uvođenje nove bolnice sa ~45 na ~9 dana (naša procena), uz pravila koja se ponovo koriste na svakoj sledećoj instalaciji.
- **Privatnost:** sve radi kod proizvođača; za mapiranje šifri nisu potrebni podaci pacijenata, nego samo spisak lokalnih šifri.

### Jedan motor, mnogo tržišta

Sistem je izuzetno svestran i univerzalan: bilo koji neujednačen medicinski zapis pretvara u standardan, validiran FHIR dokument, sa poreklom svake vrednosti. Migracija na EHDS standard je prvi slučaj upotrebe, ne jedini.

- **Zdravstveni turizam:** Turska je 2024. zaradila oko **3 milijarde dolara** od oko **1,5 miliona** stranih pacijenata (Ministarstvo trgovine Turske). Dokumentacija stiže iz desetina zemalja, u različitim formatima i šiframa. EHDS Bridge je jedan ulazni tok: svaki zapis postaje standardan sažetak pacijenta pre nego što pacijent stigne.
- **Turizam vantelesne oplodnje (VTO):** Španija i Češka su vodeće evropske destinacije. U Češkoj je oko **trećina VTO ciklusa** za strane parove, a globalno tržište je oko **1,6 milijardi dolara** (2024, Grand View Research). Klinici treba struktuirana istorija iz matične klinike pacijenta, na bilo kom jeziku i u bilo kom formatu.
- **Kliničke studije:** u studiji faze III u onkologiji prikupi se oko **10.000 podataka po pacijentu**, uglavnom ručnim prepisivanjem iz bolničkog kartona. **Više od polovine** podataka se duplira između bolničkog i istraživačkog sistema. Automatski prenos štedi procenjeno **oko 15.000 dolara po pacijentu** (Applied Clinical Trials). Kod nas svaka vrednost ima doslovan citat izvora, što je ugrađena provera izvornih podataka.
- **Putna osiguranja:** osiguravaču kod lečenja u inostranstvu treba istorija pacijenta iz matične bolnice, brzo i čitljivo. Model **plaćanja po izveštaju**: kodiran, validiran sažetak pacijenta iz matične bolnice, po slučaju.

## Testiranje

- **Stvarni bolnički podaci:** MIMIC-III (javni demo skup), lab rečnik bolnice: 585 lab testova sa LOINC kodovima koje su dodelili stručnjaci.
  - Hibridna pretraga pronalazi tačan kod među kandidatima u **93,5 %** slučajeva (leksička pretraga: 73 %).
  - Qwen2.5-32B na GPU-u, 150 nasumičnih testova: tačan u **93 %** slučajeva kad odgovori, **0 izmišljenih kodova**; procena od početka do kraja sa hibridnom pretragom je ~84 %, a ostatak ide čoveku.
- **Ceo tok od kraja do kraja:** prvo pokretanje 18 poziva AI-ju, drugo **0**; mapirano pravilima 55 % → 97 %; stavke za pregled 17 → 0; **5/5 validnih FHIR dokumenata**.
- **12 automatskih testova** za ključne slučajeve: kod se ne prihvata bez potvrde, nepoznata šifra se nikad ne mapira, alergija samo uz citat i nijedna izmišljena, nestruktuirano doziranje ide čoveku, prazan JMBG daje upozorenje, drugo pokretanje bez AI-ja.
- **Proces razvoja vođen merenjem:** vektorsku pretragu smo dodali kad je leksička promašivala, a proveru jedinica kad je pravi model pogrešio na glukozi (mmol/L naspram mg/dL).

## Sledeći korak

Pilot sa dva proizvođača u Hrvatskoj: merenje na njihovim stvarnim podacima (lab, lekovi, dijagnoze).
