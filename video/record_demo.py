"""Records the EHDS Bridge demo video (1920x1080) with title cards, captions, a visible cursor and zooms.

Needs the app running on http://localhost:8000 (make dev) and Google Chrome.
Run: .venv/bin/python video/record_demo.py  -> video/out/raw/*.webm, then video/make_mp4.sh
"""
import asyncio
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

APP = "http://localhost:8000/ui/index.html"
OUT = Path(__file__).resolve().parent / "out"
W, H = 1920, 1080

CARD = """<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;700&family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
html,body{margin:0;height:100%;background:radial-gradient(ellipse at 30% 20%,#16304a 0%,#0E1A2B 60%);color:#F5F6F2;font-family:Inter,sans-serif;overflow:hidden}
.wrap{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;padding:0 180px}
.eyebrow{font-size:28px;letter-spacing:6px;text-transform:uppercase;color:#19C3A6;font-weight:600;opacity:0;animation:up .7s .1s forwards}
.h{font-family:'Space Grotesk';font-weight:700;font-size:150px;line-height:1;letter-spacing:-4px;margin:24px 0;opacity:0;animation:up .8s .35s forwards}
.p{font-size:46px;line-height:1.35;color:#C9D5E0;max-width:1450px;opacity:0;animation:up .8s .8s forwards}
.p b{color:#F5F6F2}.t{color:#19C3A6}.a{color:#F2B544}
.row{display:flex;gap:40px;margin-top:56px}
.k{flex:1;border-top:5px solid #19C3A6;padding-top:22px;opacity:0;animation:up .7s forwards}
.k:nth-child(1){animation-delay:1.1s}.k:nth-child(2){animation-delay:1.35s}.k:nth-child(3){animation-delay:1.6s}.k:nth-child(4){animation-delay:1.85s}
.k .n{font-family:'Space Grotesk';font-size:84px;font-weight:700;color:#19C3A6}.k .l{font-size:26px;color:#C9D5E0;margin-top:6px}
.bar{position:absolute;left:0;bottom:0;height:8px;background:#19C3A6;width:0;animation:bar var(--d,4s) linear forwards}
@keyframes up{from{opacity:0;transform:translateY(40px)}to{opacity:1;transform:none}}
@keyframes bar{to{width:100%}}
</style></head><body><div class="wrap">%BODY%</div><div class="bar" style="--d:%DUR%s"></div></body></html>"""

OVERLAY_JS = """
() => {
  if (document.getElementById('vx-cap')) return;
  const st = document.createElement('style');
  st.textContent = `
  html{zoom:1.4} .toast{bottom:auto!important;top:28px;font-size:16px!important;padding:12px 20px!important;border:1px solid #19C3A6}
  #vx-cap{position:fixed;left:50%;bottom:44px;transform:translateX(-50%) translateY(30px);opacity:0;z-index:99999;
    background:rgba(14,26,43,.92);backdrop-filter:blur(8px);color:#F5F6F2;border-radius:18px;padding:18px 34px;
    font:600 26px/1.3 Inter,system-ui,sans-serif;box-shadow:0 20px 60px rgba(0,0,0,.35);transition:all .45s cubic-bezier(.2,.8,.2,1);
    max-width:1300px;text-align:center;border:1px solid rgba(25,195,166,.5)}
  #vx-cap.on{opacity:1;transform:translateX(-50%) translateY(0)}
  #vx-cap small{display:block;font:600 14px Inter,sans-serif;letter-spacing:4px;color:#19C3A6;text-transform:uppercase;margin-bottom:6px}
  #vx-cur{position:fixed;left:0;top:0;width:26px;height:26px;border-radius:50%;background:rgba(25,195,166,.35);border:3px solid #19C3A6;
    z-index:99998;pointer-events:none;transition:transform .7s cubic-bezier(.3,.9,.3,1);transform:translate(900px,600px)}
  #vx-cur.click{box-shadow:0 0 0 18px rgba(25,195,166,.25)}
  body{transition:transform .9s cubic-bezier(.3,.9,.3,1)}`;
  document.head.appendChild(st);
  const c = document.createElement('div'); c.id='vx-cap'; document.body.appendChild(c);
  const k = document.createElement('div'); k.id='vx-cur'; document.body.appendChild(k);
}"""


async def card(page, body: str, dur: float):
    await page.set_content(CARD.replace("%BODY%", body).replace("%DUR%", str(dur)))
    await page.wait_for_timeout(int(dur * 1000))


async def cap(page, eyebrow: str, text: str):
    await page.evaluate("""([e,t]) => {const c=document.getElementById('vx-cap'); c.classList.remove('on');
      setTimeout(()=>{c.innerHTML='<small>'+e+'</small>'+t; c.classList.add('on')},250)}""", [eyebrow, text])
    await page.wait_for_timeout(500)


async def zoom(page, sel=None, scale=1.0):
    if sel is None or scale == 1.0:
        await page.evaluate("() => { document.body.style.transform='none' }")
    else:
        await page.evaluate("""([s,z]) => { const e=document.querySelector(s) || s; const r=e.getBoundingClientRect();
          const zm=parseFloat(getComputedStyle(document.documentElement).zoom)||1;
          document.body.style.transformOrigin=(window.innerWidth/2)+'px '+((r.top+r.height/2)*zm + window.scrollY)+'px';
          document.body.style.transform='scale('+z+')' }""", [sel, scale])
    await page.wait_for_timeout(950)


async def click(page, locator, pause=500):
    await locator.scroll_into_view_if_needed()
    await page.wait_for_timeout(250)
    box = await locator.bounding_box()
    if box:
        x, y = box["x"] + box["width"] / 2 - 13, box["y"] + box["height"] / 2 - 13
        await page.evaluate("([x,y]) => { const k=document.getElementById('vx-cur'); k.style.transform=`translate(${x}px,${y}px)` }", [x, y])
        await page.wait_for_timeout(750)
        await page.evaluate("() => { const k=document.getElementById('vx-cur'); k.classList.add('click'); setTimeout(()=>k.classList.remove('click'),300) }")
    await locator.click()
    await page.wait_for_timeout(pause)


async def scroll_to(page, locator, offset=-140):
    await locator.evaluate(f"e => window.scrollTo({{top: e.getBoundingClientRect().top + window.scrollY + ({offset}), behavior: 'smooth'}})")
    await page.wait_for_timeout(1100)


async def main():
    httpx.post("http://localhost:8000/api/reset")
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        ctx = await browser.new_context(viewport={"width": W, "height": H}, record_video_dir=str(OUT / "raw"),
                                        record_video_size={"width": W, "height": H})
        page = await ctx.new_page()

        # 1 — hook
        await card(page, '<div class="eyebrow">EU uredba 2025/327 · EHDS</div><div class="h">26. 3. 2029.</div>'
                         '<div class="p">Od tog dana bolnički softver koji ne izvozi karton pacijenta u evropskom FHIR formatu '
                         '<b>ne sme da se prodaje u EU.</b></div>', 5.5)
        await card(page, '<div class="eyebrow">Problem</div><div class="h" style="font-size:110px">Podaci zarobljeni u<br>sistemima starim 20 godina.</div>'
                         '<div class="p"><span class="a">HBA1C</span> · <span class="a">2×1</span> · <span class="a">E119</span> — danas se mapira ručno, '
                         'vrednost po vrednost. <b>I ponovo za svaku bolnicu.</b></div>', 5.5)
        await card(page, '<div class="eyebrow">Upoznajte</div><div class="h">EHDS Bridge</div>'
                         '<div class="p">AI predlaže. Čovek potvrđuje. <span class="t">Potvrda postaje pravilo.</span></div>', 4)

        # 2 — source
        await page.goto(APP)
        await page.wait_for_selector("#analyzeBtn")
        await page.evaluate(OVERLAY_JS)
        await page.wait_for_timeout(400)
        await cap(page, "1 · Izvor", "Stara baza bolničkog softvera — srpske kolone, lokalni kodovi, doziranje kao tekst")
        await page.wait_for_timeout(1600)
        await scroll_to(page, page.locator("h3:has-text('terapija')"))
        await zoom(page, "h3:has-text('terapija')", 1.0)
        await page.wait_for_timeout(1800)
        await page.evaluate("() => window.scrollTo({top:0,behavior:'smooth'})")
        await page.wait_for_timeout(900)

        # 3 — analyze
        await cap(page, "2 · Analiza", "Jedan klik: pravila → deterministički alati → AI samo za ono što ostane")
        await click(page, page.locator("#analyzeBtn"), pause=1800)
        await page.wait_for_selector("text=Mapping board")
        await page.evaluate(OVERLAY_JS)
        await cap(page, "2 · Analiza", "38 vrednosti: zeleno pravila · plavo AI predlog · žuto čeka čoveka")
        await page.wait_for_timeout(2600)
        await zoom(page, ".grid", 1.08)
        await page.wait_for_timeout(1800)
        await zoom(page)
        await scroll_to(page, page.locator("h3:has-text('lab_nalaz.lokalna_sifra')"))
        await page.wait_for_timeout(2200)

        # 4 — review
        await click(page, page.locator("[data-tab=review]"), pause=1200)
        await page.evaluate("() => window.scrollTo(0,0)")
        await cap(page, "3 · Čovek u petlji", "HbA1c: AI predlaže LOINC 4548-4 (sigurnost 0.86) — inženjer potvrđuje")
        hb = page.locator(".card", has_text="HBA1C").first
        await zoom(page, ".card", 1.06)
        await page.wait_for_timeout(1500)
        await click(page, hb.locator("[data-confirm]"), pause=300)
        await zoom(page)
        await cap(page, "Pravilo sačuvano", "Sledeći put — bez AI-ja. Deterministički, proverljivo, zauvek.")
        await page.wait_for_timeout(2600)

        br = page.locator(".card", has_text="Brufen").first
        await scroll_to(page, br)
        await cap(page, "Čuvar", "AI je izmislio kod koji ne postoji među zvaničnim kandidatima → automatski odbačen")
        await page.wait_for_timeout(2600)
        await click(page, br.locator("input[value='M01AE01']"), pause=400)
        await click(page, br.locator("[data-save]"), pause=1600)

        xy = page.locator(".card", has_text="XYZ12").first
        await scroll_to(page, xy)
        await cap(page, "Nepoznat kod", "XYZ12: nijedan kandidat ne odgovara → odbijeno, nikad se ne mapira na izmišljen kod")
        await page.wait_for_timeout(1500)
        await click(page, xy.locator("[data-reject]"), pause=1400)

        tb = page.locator(".card", has_text="cannot determine").first
        await scroll_to(page, tb)
        await cap(page, "Doziranje", "„tbl“ parser ne razume → čovek upisuje strukturu, originalni tekst ostaje")
        await page.wait_for_timeout(1500)
        await click(page, tb.locator("[data-save]"), pause=1400)

        al = page.locator(".card", has_text="penicilin").first
        await scroll_to(page, al)
        await cap(page, "Dokaz iz izvora", "Alergija samo uz doslovan citat iz anamneze. Bez citata — nema nalaza.")
        await zoom(page, ".quote", 1.08)
        await page.wait_for_timeout(2400)
        await zoom(page)
        await click(page, al.locator("[data-confirm]"), pause=1200)
        neg = page.locator(".card", has_text="Negira").first
        if await neg.count():
            await click(page, neg.locator("[data-confirm]"), pause=900)
        await page.evaluate("() => window.scrollTo({top:0,behavior:'smooth'})")
        await page.wait_for_timeout(700)
        if await page.locator("#bulk").count():
            await cap(page, "3 · Čovek u petlji", "Predlozi visoke sigurnosti — potvrda jednim klikom")
            await click(page, page.locator("#bulk"), pause=1800)

        # 5 — run again
        await click(page, page.locator("[data-tab=compare]"), pause=900)
        await cap(page, "4 · Produkcija", "Ponovo pokrećemo ceo sistem nad istim podacima…")
        await click(page, page.locator("#again"), pause=2200)
        await page.evaluate(OVERLAY_JS)
        await page.wait_for_selector(".money")
        await cap(page, "Rezultat", "18 → 0 AI poziva. U produkciji model ne vidi nijednog pacijenta.")
        await zoom(page, ".money", 1.12)
        await page.wait_for_timeout(3600)
        await zoom(page)
        await page.wait_for_timeout(1200)

        # 6 — output
        await click(page, page.locator("[data-tab=output]"), pause=1200)
        await cap(page, "5 · Izlaz", "Validni HL7 FHIR Patient Summary za svakog pacijenta — spremno za razmenu")
        await zoom(page, ".panel", 1.06)
        await page.wait_for_timeout(2400)
        await zoom(page)
        await click(page, page.locator("details summary", has_text="AllergyIntolerance").first, pause=2600)
        await click(page, page.locator("[data-tab=report]"), pause=600)
        await cap(page, "6 · Dokaz za CE", "Izveštaj o usklađenosti: validacija, poreklo svake vrednosti, ko je šta potvrdio")
        await page.wait_for_timeout(3200)

        # 7 — proof + close
        await card(page, '<div class="eyebrow">Testirano na stvarnim bolničkim podacima · MIMIC-III</div>'
                         '<div class="h" style="font-size:100px">585 laboratorijskih testova</div>'
                         '<div class="row"><div class="k"><div class="n">93%</div><div class="l">tačno kad AI odgovori</div></div>'
                         '<div class="k"><div class="n">0</div><div class="l">izmišljenih kodova</div></div>'
                         '<div class="k"><div class="n">8 dana</div><div class="l">nova bolnica umesto ~45</div></div>'
                         '<div class="k"><div class="n">€333k</div><div class="l">neto ušteda, 30 bolnica / 3 god.</div></div></div>', 6)
        await card(page, '<div class="eyebrow">EHDS Bridge</div><div class="h">AI koji uči,<br>pa se povuče.</div>'
                         '<div class="p">Meseci ručnog mapiranja postaju dani.</div>', 4.5)
        await ctx.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
