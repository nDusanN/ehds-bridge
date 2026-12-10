# Legacy HIS – schema notes (from vendor)

System: "BolnicaSoft" HIS, in production since 2004. SQL database, Serbian column names.

- `pacijent` – patient master. `jmbg` = national ID (13 digits), sometimes empty for foreigners/newborns. `pol`: `M` male, `Ž` female.
- `dijagnoza` – diagnoses. `sifra_mkb` = ICD-10 code (MKB-10). Older screens stored it without the dot (`E119`).
- `lab_nalaz` – lab results. `lokalna_sifra` = the lab's own test code (not LOINC). `jedinica` = unit as typed by the lab analyser interface. Glucose comes from two analysers, one reports mg/dL.
- `terapija` – current medication. `lek_naziv` = drug or brand name, `jacina` = strength, `doziranje_tekst` = free-text dosing as written by the doctor (e.g. `2x1`, `1-0-1`, `po potrebi` = as needed).
- `anamneza` – free-text history in Serbian. Allergies are only ever recorded here, in free text.
