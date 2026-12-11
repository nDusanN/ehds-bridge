# EHDS Bridge – pitch (HTEC MED AI FirstAid hakaton, izazov: interoperabilnost)

> Pravilo za sve brojke: koristimo samo ono što stoji ovde. ✅ = činjenica ili naše izmereno; 📐 = naša procena iz ROI modela (`benchmark/roi.py`), uvek je izgovaramo kao procenu.
> Proizvod predstavljamo kao proizvod, ali **ne izmišljamo kupce, pilote ni prihode**. Žiri to proveri jednim pitanjem.

---

## 0. Iskrena procena: da li je ovo jako za pitch?

**Da, jako je, ako se ispriča kao biznis, a ne kao tehnika.** Imamo četiri adute koje retko koji tim ima zajedno:
1. **Rok iz zakona** (EHDS, 26. 3. 2029.). Problem nije izmišljen, i ima datum.
2. **Kupac sa novcem**, koji nije bolnica ni država.
3. **Brojke na stvarnim podacima** (MIMIC-III), a ne samo na demo podacima.
4. **„Money shot“ uživo:** 18 LLM poziva → 0. „Model koji sam sebe čini nepotrebnim.“

Najveći rizik je da zvuči kao „još jedan FHIR konverter“. Zato u svakoj rečenici guramo **proizvođača softvera, rok i pravila koja putuju od bolnice do bolnice**.

---

## 1. Format nastupa (preporuka)

| Deo | Vreme | Kako |
|---|---|---|
| Otvaranje (problem i rok) | 0:00–0:45 | Jedan slajd: kalendar sa datumom **26. 3. 2029.** |
| Ko plaća i zašto | 0:45–1:30 | Jedan slajd: proizvođač sa 30 bolnica |
| **Proizvod uživo** | 1:30–4:00 | Live, uz **snimak kao rezervu** |
| Dokaz na stvarnim podacima | 4:00–4:40 | Jedan slajd sa tabelom benchmarka |
| ROI i model naplate | 4:40–5:30 | Jedan slajd |
| Zašto mi, zašto sad, šta tražimo | 5:30–6:00 | Jedan slajd |

**Snimak: DA.** Snimite ceo tok demoa (90–120 s, 1080p, sa glasom) kao rezervu i za žiri koji gleda prijave posle.
- Alat: **Screen Studio** (Mac, automatski zoom na klikove, najprofesionalnije) ili **OBS** / QuickTime + iMovie.
- Pravila: veći font u browseru (zoom 125 %), zoom na ključne trenutke, bez ijednog čekanja duže od 1 s (iseći), tihi muzički podložak i titlovi.
- Uživo pustite demo na lokalnom računaru u **mock režimu** (brzo i bez rizika od mreže). Na slajdu sa benchmarkom kažite da su brojke sa pravog modela na GPU-u.

### Scenario snimka, kadar po kadar
1. **(0–8 s)** Tabela `terapija`: „2×1“, „tbl“, „po potrebi“. Zoom na srpske kolone. Natpis: *„Ovako izgledaju podaci u 2026.“*
2. **(8–20 s)** Klik na **Analyze** → Mapping board: zelene, plave i žute stavke. Natpis: *„38 vrednosti analizirano, 21 odmah pokriveno pravilima.“*
3. **(20–45 s)** Review queue → **Confirm HBA1C**. Zoom na poruku *„Rule saved … HBA1C → LOINC 4548-4“*.
4. **(45–60 s)** Brufen: crvena linija *„LLM code discarded: not among terminology candidates“*. Natpis: *„AI ne sme da izmisli kod. Nikad.“*
5. **(60–75 s)** Alergija sa žutim citatom *„alergičan na penicilin“*. Natpis: *„Svaki nalaz ima dokaz iz izvora.“*
6. **(75–95 s)** **Run again** → veliki zeleni broj **18 → 0**. Natpis: *„U produkciji AI ne vidi nijednog pacijenta.“*
7. **(95–110 s)** Output: zelene oznake „valid“ i otvoren FHIR Bundle → conformity report. Natpis: *„Spremno za CE tehnički fajl.“*

---

## 2. Narativ (izgovoriti skoro doslovno)

### Otvaranje – problem
> „26. marta 2029. desiće se nešto što većina bolničkih softvera u Evropi neće dočekati spremno.
> Od tog dana, po EU regulativi o evropskom prostoru zdravstvenih podataka (EHDS, Uredba 2025/327), **nijedan sistem elektronskog zdravstvenog kartona ne sme da se prodaje na tržištu EU** ako ne ume da izveze karton pacijenta i e-recept u evropskom formatu, baziranom na HL7 FHIR-u. ✅
> Danas podaci pacijenta ostaju zarobljeni: kad pređete iz jedne bolnice u drugu, vaša alergija na penicilin često ne pređe sa vama.“

### Zašto to niko još nije rešio
> „Nije problem standard: FHIR postoji. Problem je ono što je **ispod**: baze stare 20 godina, kolone `doziranje_tekst`, lab kod `HBA1C` koji svaka bolnica piše drugačije, „2×1“ umesto strukture.
> Danas to inženjeri mapiraju **ručno, vrednost po vrednost**. Jedna bolnica ima oko **750 lokalnih lab testova** ✅ (MIMIC-III rečnik ima 753) i hiljade lekova.
> I ono najgore: **svaka bolnica istog proizvođača ima svoje lokalne kodove**. Proizvođač sa 30 bolnica radi isti posao 30 puta.“

### Ko plaća
> „Ne prodajemo bolnicama: one imaju male marže. Ne prodajemo državi: nema tendera.
> **Prodajemo proizvođačima bolničkog softvera**, firmama koje bez ovoga 2029. gube EU tržište.
> Prvo tržište nam je **Hrvatska**: članica EU, isti jezik, nekoliko proizvođača do kojih stižemo direktno. Zatim srednja i istočna Evropa, gde dominiraju srednje firme sa starim bazama.“

### Proizvod
> „EHDS Bridge povežemo na postojeću bazu, samo za čitanje. Ne pravimo novu bazu i ne diramo njihov sistem.
> **AI predlaže, čovek potvrđuje, potvrda postaje pravilo.**
> AI nikad ne izmišlja kod: bira samo među kandidatima iz zvaničnih šifarnika (LOINC, SNOMED CT, ICD-10, ATC). Ako izabere nešto van liste, čuvar to odbaci.
> Posle podešavanja sistem radi **samo na pravilima**: AI u produkciji ne vidi nijednog pacijenta. Svaka vrednost ima trag odakle je došla i ko ju je potvrdio, a izveštaj ide direktno u CE dokumentaciju.“
> *(Ovde ide demo.)*

### Dokaz
> „Testirali smo na **stvarnom laboratorijskom rečniku bolnice**, MIMIC-III, sa 585 testova čije su LOINC kodove dodelili stručnjaci.
> Kad AI odgovori, tačan je u **93 %** slučajeva ✅. Kad je ispravan kod među kandidatima, pogađa u **90 %** ✅. Nijednom nije izmislio kod ✅.
> Hibridna pretraga stavlja ispravan kod među kandidate u **93,5 %** slučajeva ✅.
> A za onih 6–7 % gde i dobar model greši, tu je čovek. Zato smo ga i ugradili.“

### ROI
> „Proizvođač sa 30 bolnica, horizont 3 godine 📐:
> ručno oko **13.500 inženjer-sati, €607k**; sa nama oko **2.300 sati** i **€171k** licence.
> **Neto ušteda €333k, povraćaj ≈ 1,9x.** Nova bolnica se uvodi za **oko 8 dana umesto oko 45**.
> Ali pravi razlog za kupovinu nije ušteda: to je **pravo da prodaju u EU posle 2029.**“

### Model naplate 📐
- Platforma €15.000 godišnje po proizvođaču.
- Uvođenje €1.500 po bolnici.
- Runtime €900 godišnje po bolnici.
- Cena je namerno oko 1/3 uštede: kupac zadržava 2/3.

### Rast
> „Počinjemo uskim: **Patient Summary, proizvođači sa 20+ instalacija, Hrvatska.**
> Zatim e-recept, pa laboratorija, otpusne liste i snimanja, gde je drugi EHDS rok **26. 3. 2031.** ✅
> Zatim Poljska, Rumunija i ostatak regiona. I svaka nova bolnica čini naša pravila bogatijim.“

### Zatvaranje
> „Za 2,5 godine ovo postaje obaveza. Mi danas dajemo alat koji taj posao sa meseci spušta na dane, i koji AI drži pod kontrolom čoveka.
> **EHDS Bridge: AI koji uči, pa se povuče.**“

---

## 3. Slajdovi (8 komada, minimalistički)
1. Naslov: „EHDS Bridge – AI koji uči, pa se povuče“
2. Kalendar: 26. 3. 2029. i rečenica „bez ovoga nema prodaje u EU“
3. Problem: tri primera (`HBA1C`, `2×1`, `E119`) i „×30 bolnica“
4. Kupac: proizvođač bolničkog softvera; prvo tržište Hrvatska; bez države i bez tendera
5. Kako radi: 5 koraka (pravila → alati → AI bira → čovek → pravilo)
6. Demo (ili snimak)
7. Dokaz: tabela benchmarka (93 % / 90 % / 0 izmišljenih / 93,5 %)
8. ROI i naplata; put rasta; „šta tražimo“ (npr. 2 proizvođača za pilot)

---

## 4. Pitanja i odgovori

**„Zašto to ne bi uradio sam proizvođač?“**
> Može, i danas to radi ručno: mesecima, pa ponovo za svaku bolnicu. Mi smo alat koji taj posao skraćuje 5 puta, a pravila naučena u jednoj bolnici se prenose na drugu.

**„Šta je sa Epic, Oracle i velikim igračima?“**
> Oni imaju svoje timove. Naše tržište je dugi rep: srednje firme u srednjoj i istočnoj Evropi sa starim bazama i 10 inženjera.

**„AI u zdravstvu greši. Ko odgovara?“**
> AI nikad nije u produkciji. Bira samo između zvaničnih kodova, svaki predlog potvrđuje čovek, i svaka vrednost ima trag ko je potvrdio i kada. Na stvarnim podacima nije izmislio nijedan kod.

**„GDPR?“**
> Radimo kod kupca, samo za čitanje, bez nove kopije podataka. U produkciji AI ne vidi pacijente. Model je open source i radi u EU ili kod kupca, bez slanja podataka američkim AI firmama. Pravni osnov je zakonska obaveza i pružanje zdravstvene zaštite (GDPR čl. 6 i 9).

**„Zašto Hrvatska, a ne Srbija?“**
> Obaveza važi za tržište EU. Hrvatska je najbliža članica, sa istim jezikom. Srpski proizvođači koji prodaju u EU su naš drugi segment, a Srbija kao kandidat usklađuje regulativu.

**„Da li je ovo „kodiranje“, drugi izazov?“**
> Ne. Ne kodiramo lekarske beleške za naplatu. Prevodimo već postojeće strukturisane podatke iz starog formata u evropski standard.

**„Koliko je tačno?“**
> 93 % kad odgovori, 90 % kad je ispravan kod među kandidatima, na stvarnom bolničkom rečniku. Ostatak hvata čovek kroz review queue.

**„Šta ako se pojavi novi lek ili lab kod?“**
> Ide u dnevni red za pregled: 5 minuta dnevno. Sve ostalo radi automatski na pravilima.

**„Koliko košta i zašto bi platili?“**
> Oko €170k za 3 godine za proizvođača sa 30 bolnica, uz uštedu od oko €500k u inženjerskom radu 📐. Glavni razlog je da posle 2029. smeju da prodaju u EU.

**„Imate li kupce?“** *(odgovoriti iskreno)*
> Sledeći korak su razgovori sa 2–3 proizvođača za pilot. Tražimo upravo kontakte.

**„Šta je najteže i šta još gradite?“**
> Mapiranje šeme kod proizvođača sa stotinama tabela. Na tome radimo sledeće, istim principom: AI predlaže, čovek potvrđuje.

---

## 5. Verzija za 3 minuta (deck „EHDS Bridge – pitch“, 9 slajdova, tekst je u beleškama govornika)

| Slajd | Vreme | Šta |
|---|---|---|
| 1 Naslov | 0:00–0:08 | Pauza, bez predstavljanja |
| 2 26. 3. 2029. | 0:08–0:25 | Rok iz uredbe |
| 3 Problem | 0:25–0:45 | HBA1C / 2×1 / E119, puta svaka bolnica |
| 4 Kupac | 0:45–1:05 | Proizvođač softvera, Hrvatska |
| 5 Kako radi | 1:05–1:25 | 5 koraka |
| 6 **18 → 0** | 1:25–2:15 | **Snimak proizvoda, 50 s** (kadrovi 2–6 iz scenarija gore) |
| 7 Dokaz | 2:15–2:35 | 93 % / 90 % / 0 / 93,5 % |
| 8 ROI | 2:35–2:50 | 83 %, 8 dana, €333k |
| 9 Zatvaranje | 2:50–3:00 | „AI koji uči, pa se povuče.“ |

**Format:** prezentacija uživo, sa **snimkom proizvoda ugrađenim na slajdu 6**. Ceo pitch kao video ne preporučujem: žiri boduje vas, a uživo deluje jače. Snimak je ujedno osiguranje ako demo uživo zakaže.

---

## 6. Tačne brojke za pitanja (benchmark/results/mimic_ollama_150_summary.json)

- Skup: **MIMIC-III Clinical Database Demo v1.4** (otvoren pristup, bez DUA), samo rečnik `D_LABITEMS`, **bez podataka pacijenata**.
- Qwen2.5-32B, 150 nasumičnih stavki, leksička pretraga: model odgovara u **80,7 %** slučajeva (u **19 %** kaže „ne znam“ → čovek), tačno kad odgovori **93,4 %**, tačno ukupno **75,3 %**, izmišljenih kodova **0**.
- Hibridna (bge-m3) pretraga podigla je pronalaženje kandidata sa 83 % na **93,5 %** (na svih 585). Procena ukupno: 93,5 % × 90,4 % ≈ **84 %**. Kombinacija hibrid + LLM nije izmerena od početka do kraja.
- Lekovi i dijagnoze nisu izmereni; srpski podaci nisu izmereni → „zato tražimo pilot“.
