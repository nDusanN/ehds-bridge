"""Creates the synthetic legacy HIS database (legacy_his.sqlite). Synthetic data only."""
import sqlite3
from config import LEGACY_DB

SCHEMA = """
CREATE TABLE pacijent(id INTEGER PRIMARY KEY, jmbg TEXT, ime TEXT, prezime TEXT, datum_rodjenja TEXT, pol TEXT);
CREATE TABLE dijagnoza(id INTEGER PRIMARY KEY, pacijent_id INTEGER, sifra_mkb TEXT, opis TEXT, datum TEXT);
CREATE TABLE lab_nalaz(id INTEGER PRIMARY KEY, pacijent_id INTEGER, lokalna_sifra TEXT, naziv TEXT, vrednost REAL, jedinica TEXT, datum TEXT);
CREATE TABLE terapija(id INTEGER PRIMARY KEY, pacijent_id INTEGER, lek_naziv TEXT, jacina TEXT, doziranje_tekst TEXT);
CREATE TABLE anamneza(id INTEGER PRIMARY KEY, pacijent_id INTEGER, tekst TEXT);
"""

PACIJENT = [
    (1, "0101965710018", "Marko", "Petrović", "1965-01-01", "M"),
    (2, "", "Jelena", "Jovanović", "1972-05-14", "Ž"),          # missing JMBG
    (3, "2306958780025", "Dragan", "Nikolić", "1958-06-23", "M"),
    (4, "1103990715036", "Ana", "Marković", "1990-03-11", "Ž"),
    (5, "0809949710047", "Milan", "Stojanović", "1949-09-08", "M"),
]
DIJAGNOZA = [
    (1, 1, "E11.9", "Dijabetes melitus tip 2", "2019-04-02"),
    (2, 1, "I10", "Hipertenzija", "2015-10-20"),
    (3, 2, "E119", "DM tip 2", "2021-02-11"),                 # local format without dot
    (4, 2, "E78.0", "Hiperholesterolemija", "2021-02-11"),
    (5, 3, "I10", "Esencijalna hipertenzija", "2009-01-15"),
    (6, 3, "N18.3", "HBI stadijum 3", "2022-08-30"),
    (7, 4, "J45.9", "Astma", "2001-05-05"),
    (8, 5, "E119", "Šećerna bolest tip 2", "2012-07-01"),
    (9, 5, "I25.1", "Koronarna bolest", "2015-03-12"),
]
LAB = [
    (1, 1, "HBA1C", "HbA1c", 7.2, "%", "2024-11-05"),
    (2, 1, "GLU", "Glukoza", 8.4, "mmol/L", "2024-11-05"),
    (3, 1, "KREA", "Kreatinin", 98, "µmol/L", "2024-11-05"),
    (4, 2, "GLU", "Glukoza", 160, "mg/dL", "2024-10-21"),     # other unit
    (5, 2, "HBA1C", "HbA1c", 6.8, "%", "2024-10-21"),
    (6, 3, "KREA", "Kreatinin", 156, "µmol/L", "2024-09-14"),
    (7, 3, "XYZ12", "Spec. test 12", 3.4, "jed.", "2024-09-14"),  # unknown local code
    (8, 4, "GLU", "Glukoza", 5.1, "mmol/L", "2024-12-01"),
    (9, 5, "HbA1c ", "HbA1c", 8.1, "%", "2024-11-28"),        # case/space variant
    (10, 5, "GLU", "Glukoza", 11.2, "mmol/L", "2024-11-28"),
    (11, 5, "KREA", "Kreatinin", 110, "µmol/L", "2024-11-28"),
]
TERAPIJA = [
    (1, 1, "Metformin", "1000 mg", "2×1"),
    (2, 1, "Enalapril", "10 mg", "1-0-1"),
    (3, 2, "Metformin", "850 mg", "3x1 tbl"),
    (4, 2, "Atorvastatin", "20 mg", "0-0-1"),
    (5, 3, "Amlodipin", "5 mg", "1x1"),
    (6, 3, "Paracetamol", "500 mg", "po potrebi"),
    (7, 4, "Pantoprazol", "40 mg", "tbl"),                     # unparseable
    (8, 4, "Salbutamol", "100 mcg", "po potrebi"),
    (9, 5, "Gliklazid (Diaprel MR)", "60 mg", "1x1"),
    (10, 5, "Bisoprolol", "5 mg", "1-0-0"),
    (11, 5, "Brufen", "400 mg", "2x1"),
]
ANAMNEZA = [
    (1, 1, "Pacijent navodi da je alergičan na penicilin (osip 2010). Nepušač. Otac imao infarkt."),
    (2, 2, "Bez tegoba, dolazi na redovnu kontrolu. Majka dijabetičar. Fizički aktivna."),  # no allergy mention
    (3, 3, "Hipertenzija 15 godina, redovno pije terapiju. Negira alergije na lekove."),
    (4, 4, "Astma od detinjstva, koristi inhalator po potrebi. Povremeno gorušica."),
    (5, 5, "Infarkt 2015, ugrađen stent. Bivši pušač, prestao 2015."),
]


def seed(path=LEGACY_DB):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO pacijent VALUES (?,?,?,?,?,?)", PACIJENT)
    con.executemany("INSERT INTO dijagnoza VALUES (?,?,?,?,?)", DIJAGNOZA)
    con.executemany("INSERT INTO lab_nalaz VALUES (?,?,?,?,?,?,?)", LAB)
    con.executemany("INSERT INTO terapija VALUES (?,?,?,?,?)", TERAPIJA)
    con.executemany("INSERT INTO anamneza VALUES (?,?,?)", ANAMNEZA)
    con.commit()
    con.close()
    print(f"Seeded {path}")


if __name__ == "__main__":
    seed()
