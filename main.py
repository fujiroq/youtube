"""Oyun kanalı için günlük video üretici.

Akış: haberleri tara -> konu seç -> senaryo yaz -> kaynakla karşılaştır ->
seslendir -> görüntüyü çiz -> videoyu, kapağı, altyazıyı ve YouTube metnini kaydet.

Her çalıştırmada bir video üretir: yatay 1920x1080, yaklaşık 4-5 dakika.
"""
import asyncio
import datetime as dt
import html
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

KOK = Path(__file__).resolve().parent
CIKTI = KOK / "cikti"
GECMIS = KOK / "gecmis.json"
W, H, FPS, HZ = 1920, 1080, 30, 48000

# ---------------- AYARLAR (istersen değiştir) ----------------
SES = "tr-TR-AhmetNeural"          # kadın sesi: tr-TR-EmelNeural
SES_HIZI = "+6%"
MODELLER = ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.6-flash"]
KAYNAKLAR = {
    "PC Gamer": "https://www.pcgamer.com/rss/",
    "VGC": "https://www.videogameschronicle.com/feed/",
    "Gematsu": "https://www.gematsu.com/feed",
    "PlayStation Blog": "https://blog.playstation.com/feed/",
    "Xbox Wire": "https://news.xbox.com/en-us/feed/",
    "Eurogamer": "https://www.eurogamer.net/feed",
}
# --------------------------------------------------------------

TEMALAR = [
    ((22, 10, 48), (190, 36, 120), (255, 176, 46)),
    ((6, 22, 46), (12, 104, 150), (74, 240, 214)),
    ((34, 8, 16), (168, 34, 38), (255, 206, 84)),
    ((8, 28, 24), (18, 120, 88), (190, 255, 96)),
    ((18, 14, 60), (76, 56, 200), (255, 122, 160)),
]


# ---------------- yardımcılar ----------------
def buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


def indir(url, sure=25):
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (oyun-kanali-bot)"})
    with urllib.request.urlopen(istek, timeout=sure) as r:
        return r.read(3_000_000)


def duz_metin(h):
    h = re.sub(r"(?is)<(script|style|nav|footer|aside)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def gecmis_oku():
    try:
        return json.loads(GECMIS.read_text("utf-8"))
    except (OSError, ValueError):
        return []


# ---------------- haber tarama ----------------
def rss_oku(ad, veri, simdi, gun=3):
    sonuc = []
    for it in ET.fromstring(veri).iter("item"):
        try:
            tarih = parsedate_to_datetime(it.findtext("pubDate", ""))
            if tarih.tzinfo is None:
                tarih = tarih.replace(tzinfo=dt.timezone.utc)
        except (TypeError, ValueError):
            continue
        if (simdi - tarih).days >= gun:
            continue
        govde = it.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or it.findtext("description") or ""
        sonuc.append({"kaynak": ad, "baslik": duz_metin(it.findtext("title", "")),
                      "url": (it.findtext("link") or "").strip(),
                      "tarih": tarih.date().isoformat(), "metin": duz_metin(govde)[:7000]})
    return sonuc


def haberleri_topla():
    simdi, hepsi = dt.datetime.now(dt.timezone.utc), []
    for ad, url in KAYNAKLAR.items():
        try:
            bulunan = rss_oku(ad, indir(url), simdi)
            print(f"{ad}: {len(bulunan)} haber")
            hepsi += bulunan[:25]
        except Exception as e:  # bir site kapalıysa diğerleriyle devam
            print(f"{ad} okunamadı: {e}")
    if not hepsi:
        sys.exit("HATA: Hiçbir haber kaynağı okunamadı. Daha sonra tekrar çalıştır.")
    return hepsi


def haber_metni(h):
    metin = h["metin"]
    if len(metin) < 1500:
        try:
            sayfa = indir(h["url"]).decode("utf-8", "replace")
            p = " ".join(duz_metin(x) for x in re.findall(r"(?is)<p\b[^>]*>.*?</p>", sayfa))
            metin = max(metin, p[:7000], key=len)
        except Exception as e:
            print("Haber sayfası okunamadı:", e)
    return metin


# ---------------- Gemini ----------------
def gemini(istem):
    anahtar = os.environ.get("GEMINI_API_KEY", "").strip()
    if not anahtar:
        sys.exit("HATA: GEMINI_API_KEY eklenmemiş. KURULUM.md dosyasındaki 3. adımı yap.")
    govde = json.dumps({"contents": [{"parts": [{"text": istem}]}],
                        "generationConfig": {"responseMimeType": "application/json"}}).encode()
    kok = os.environ.get("GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta/models")
    son = None
    for model in MODELLER:
        for deneme in range(3):
            istek = urllib.request.Request(f"{kok}/{model}:generateContent", data=govde, headers={
                "Content-Type": "application/json", "x-goog-api-key": anahtar})
            try:
                with urllib.request.urlopen(istek, timeout=180) as r:
                    y = json.load(r)
                metin = "".join(p.get("text", "") for p in y["candidates"][0]["content"]["parts"]
                                if not p.get("thought"))
                metin = re.sub(r"^```(?:json)?|```$", "", metin.strip()).strip()
                return json.loads(metin)
            except urllib.error.HTTPError as e:
                son = f"{model}: HTTP {e.code} {e.read()[:300]!r}"
                print(son)
                if e.code not in (401, 429, 500, 503):
                    break
                time.sleep(20 * (deneme + 1))
            except (KeyError, IndexError, ValueError, OSError) as e:
                son = f"{model}: {e}"
                print(son)
                time.sleep(5)
    sys.exit(f"HATA: Gemini yanıt vermedi. Son hata: {son}")


SENARYO_KURALI = """
Türkçe yayın yapan bir oyun kanalının senaristisin. Aşağıdaki KAYNAKLAR'a dayanarak
4-6 dakikalık, tamamen özgün bir video yaz (toplam anlatım 600-900 kelime, 10-15 sahne).

Kurallar:
- Yalnızca kaynaklarda geçen bilgileri kullan. Tarih, sayı, isim veya alıntı uydurma.
- Söylenti ile resmî açıklamayı ayır. Cümleleri kaynaktan çevirme, kendi anlatımını kur.
- İlk 2 cümle doğrudan merak uyandırsın. "Merhaba arkadaşlar" gibi giriş yapma.
- Haberi aktarmakla kalma: neden önemli, oyuncuyu nasıl etkiler, sıradaki ihtimal ne?
  Net bir değerlendirme yap ve bunun yorum olduğunu belli et.
- Kısa, konuşur gibi cümleler. Tekrar ve dolgu yok. Son sahne tartışma başlatan bir soru sorsun.
- Yapıyı konuya göre değiştir; her videoda aynı kalıbı kullanma.
- Korsan indirme, hile veya zararlı yazılım yönlendirmesi yapma.
- Başlık 70 karakteri geçmesin, videoda yanıtı verilmeyen bir şey vaat etmesin.

Yalnızca şu yapıda JSON döndür:
{"baslik":"","alternatif_basliklar":["",""],"aciklama":"2-3 paragraf","etiketler":["8-15 etiket"],
 "hashtagler":["#oyun"],"kapak_yazisi":"en fazla 4 kelime","sabit_yorum":"izleyiciye soru",
 "sahneler":[{"tip":"...","bolum":"yalnızca yeni bölüm başlarken kısa ad","anlatim":"seslendirilecek metin", ...}]}

Sahne tipleri ve ek alanları (ekran yazıları kısa olsun):
- vurgu: "metin" (en fazla 9 kelime)
- sayi: "sayi" (kaynakta aynen geçen sayı), "etiket" (en fazla 8 kelime)
- liste: "metin" (başlık), "maddeler" (2-4 kısa madde)
- karsilastirma: "sol":{"baslik":"","metin":""}, "sag":{"baslik":"","metin":""}
- zaman: "metin" (başlık), "maddeler" (2-5 adet "TARİH | olay")
En az 3 farklı tip kullan.
"""


def denetle(v, kaynak=None):
    hata = []
    for alan in ("baslik", "aciklama", "etiketler", "kapak_yazisi", "sahneler"):
        if not v.get(alan):
            hata.append(f"'{alan}' eksik")
    if hata:
        return hata
    if len(v["baslik"]) > 100:
        hata.append("başlık 100 karakteri geçiyor")
    kelime = sum(len(str(s.get("anlatim", "")).split()) for s in v["sahneler"])
    if not 450 <= kelime <= 1200:
        hata.append(f"anlatım {kelime} kelime; 600-900 olmalı")
    if len({s.get("tip") for s in v["sahneler"]}) < 3:
        hata.append("en az 3 farklı sahne tipi gerekli")
    rakamlar = re.sub(r"(?<=\d)[.,\s](?=\d)", "", kaynak) if kaynak else None
    for i, s in enumerate(v["sahneler"], 1):
        t = s.get("tip")
        gerek = {"vurgu": ["metin"], "sayi": ["sayi", "etiket"], "liste": ["metin", "maddeler"],
                 "karsilastirma": ["sol", "sag"], "zaman": ["metin", "maddeler"]}.get(t)
        if gerek is None:
            hata.append(f"sahne {i}: geçersiz tip {t}")
            continue
        for g in gerek + ["anlatim"]:
            if not s.get(g):
                hata.append(f"sahne {i}: '{g}' eksik")
        for yan in ("sol", "sag"):
            if t == "karsilastirma" and not (isinstance(s.get(yan), dict) and s[yan].get("baslik") and s[yan].get("metin")):
                hata.append(f"sahne {i}: '{yan}' içinde baslik ve metin olmalı")
        if t == "sayi" and rakamlar is not None:
            for n in re.findall(r"\d+", re.sub(r"(?<=\d)[.,\s](?=\d)", "", str(s.get("sayi", "")))):
                if n not in rakamlar:
                    hata.append(f"sahne {i}: {s['sayi']} sayısı kaynaklarda yok")
    return hata


def senaryo_uret(gecmis):
    haberler = haberleri_topla()
    konu, yorum = os.environ.get("KONU", "").strip(), os.environ.get("YORUM", "").strip()
    liste = "\n".join(f"{i}. [{h['kaynak']} {h['tarih']}] {h['baslik']}" for i, h in enumerate(haberler))
    eski = "\n".join(g["baslik"] for g in gecmis[-40:]) or "(yok)"
    secim = gemini(f"""Türk oyuncular için YouTube video konusu seçiyorsun. Aşağıdaki güncel başlıklardan
izlenme potansiyeli en yüksek 3 konuyu sırala. Ölçütler: oyunun Türkiye'deki oyuncu kitlesi, güncellik,
tartışma yaratması ve 5 dakikalık analiz çıkaracak kadar içerik olması. İndirim listesi, donanım reklamı ve
önceki videoların tekrarı olmasın. Aynı olayı anlatan bütün başlıkların numaralarını birlikte ver.
{f'KULLANICININ İSTEDİĞİ KONU (öncelikli): {konu}' if konu else ''}
ÖNCEKİ VİDEOLAR:\n{eski}\n\nBAŞLIKLAR:\n{liste}
JSON: {{"konular":[{{"aci":"videonun açısı","numaralar":[0]}}]}}""")
    for aday in secim.get("konular", []):
        secilen = [haberler[n] for n in aday.get("numaralar", [])
                   if isinstance(n, int) and 0 <= n < len(haberler)][:4]
        kaynak = "\n\n".join(f"KAYNAK: {h['kaynak']} ({h['tarih']}) {h['baslik']}\n{haber_metni(h)}" for h in secilen)
        if len(kaynak) < 1500:
            print("Kaynak metni yetersiz, sıradaki konuya geçiliyor:", aday.get("aci"))
            continue
        print("Konu:", aday.get("aci"))
        ek = f"\nKANAL SAHİBİNİN GÖRÜŞÜ (videoya doğal biçimde yedir):\n{yorum}\n" if yorum else ""
        temel = f"{SENARYO_KURALI}\nVİDEONUN AÇISI: {aday.get('aci')}\n{ek}\nKAYNAKLAR:\n{kaynak}"
        v, duzelt = None, ""
        for _ in range(3):
            v = gemini(temel + duzelt)
            hata = denetle(v, kaynak)
            if not hata:
                break
            print("Düzeltilecek:", hata)
            duzelt = "\n\nÖnceki denemendeki hatalar, hepsini düzelt:\n- " + "\n- ".join(hata)
        else:
            continue
        kontrol = gemini(f"""Aşağıdaki video senaryosunu kaynaklarla karşılaştır. Kaynakta dayanağı olmayan her
iddiayı çıkar veya düzelt; söylentileri söylenti olarak belirt. Yorum cümleleri kalabilir.
Yapıyı ve bütün alanları koru, düzeltilmiş senaryonun tamamını aynı JSON yapısında döndür.
KAYNAKLAR:\n{kaynak}\n\nSENARYO:\n{json.dumps(v, ensure_ascii=False)}""")
        if denetle(kontrol, kaynak):
            print("Kontrol çıktısı bozuk, sıradaki konuya geçiliyor:", denetle(kontrol, kaynak))
            continue
        kontrol["kaynaklar"] = [{"ad": h["kaynak"], "url": h["url"]} for h in secilen]
        return kontrol
    sys.exit("HATA: Bugün güvenilir bir senaryo çıkmadı; kalitesiz video üretmek yerine duruldu.")


# ---------------- ses ----------------
async def _edge(metin, yol):
    import edge_tts
    await edge_tts.Communicate(metin, SES, rate=SES_HIZI).save(str(yol))


def wav_oku(yol):
    with wave.open(str(yol)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def wav_yaz(yol, x):
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(HZ)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def ffmpeg(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, a)], check=True)


def piper_yukle(gecici):
    from piper_tts import PiperVoice
    ad = "tr_TR-dfki-medium"
    subprocess.run([sys.executable, "-m", "piper_tts.download_voices", ad], check=True, cwd=gecici)
    return PiperVoice.load(str(gecici / f"{ad}.onnx"))


class Seslendirici:
    """Tek seste okur; Edge çalışmazsa Piper'a geçer ve öyle devam eder."""

    def __init__(self, gecici):
        self.gecici, self.piper, self.ses = gecici, None, None

    def oku(self, metinler, on_ek=""):
        if self.piper is False:
            return self._piper(metinler, on_ek)
        try:
            hamlar = []
            for i, m in enumerate(metinler):
                yol = self.gecici / f"{on_ek}{i}.mp3"
                for deneme in range(3):
                    try:
                        asyncio.run(_edge(m, yol))
                        if yol.stat().st_size < 1000:
                            raise RuntimeError("boş ses")
                        break
                    except Exception:
                        if deneme == 2:
                            raise
                        time.sleep(5 * (deneme + 1))
                hamlar.append(yol)
            print("Ses: Edge")
        except Exception as e:
            print("Edge sesi çalışmadı, Piper'a geçiliyor:", e)
            self.piper = False
            return self._piper(metinler, on_ek)
        return [self._wav(ham, f"{on_ek}{i}") for i, ham in enumerate(hamlar)]

    def _piper(self, metinler, on_ek):
        if self.ses is None:
            self.ses = piper_yukle(self.gecici)
        hamlar = []
        for i, m in enumerate(metinler):
            yol = self.gecici / f"{on_ek}p{i}.wav"
            with wave.open(str(yol), "wb") as w:
                self.ses.synthesize_wav(m, w)
            hamlar.append(yol)
        return [self._wav(ham, f"{on_ek}p{i}") for i, ham in enumerate(hamlar)]

    def _wav(self, ham, ad):
        cikti = self.gecici / f"{ad}.wav"
        ffmpeg("-i", ham, "-ar", HZ, "-ac", 1, "-c:a", "pcm_s16le", cikti)
        return wav_oku(cikti)


def muzik(n, tohum):
    """Kodla üretilen, kimseye ait olmayan sakin arka plan müziği."""
    if n <= 0:
        return np.zeros(0, np.float32)
    r = random.Random(tohum)
    kok_nota = r.choice([45, 47, 48, 50])
    akorlar = r.choice([[(0, 3, 7), (-4, 0, 3), (-9, -5, 0), (-2, 2, 5)],
                        [(0, 3, 7), (5, 8, 12), (-4, 0, 3), (-2, 2, 5)]])
    vurus = 60 / r.choice([84, 92, 100])
    olcu = int(vurus * 4 * HZ)
    u = np.arange(olcu, dtype=np.float32) / HZ
    parca = []
    for akor in akorlar:
        x = np.zeros(olcu, np.float32)
        for a in akor:
            f = 440 * 2 ** ((kok_nota + a + 12 - 69) / 12)
            x += (np.sin(2 * np.pi * f * u) + .4 * np.sin(2 * np.pi * f * 1.004 * u)) * .1
        x *= np.minimum(1, np.minimum(u / .5, (u[-1] - u) / .5))
        for k in range(8):
            bas = int(k * vurus / 2 * HZ)
            tt = np.arange(min(int(.35 * HZ), olcu - bas)) / HZ
            f = 440 * 2 ** ((kok_nota + akor[k % 3] + 24 - 69) / 12)
            x[bas:bas + len(tt)] += (np.sin(2 * np.pi * f * tt) * np.exp(-tt * 9) * .12).astype(np.float32)
        parca.append(x)
    dongu = np.concatenate(parca)
    return np.tile(dongu, n // len(dongu) + 1)[:n]


# ---------------- görüntü ----------------
_font = {}


def font(boy, kalin="Black"):
    if (boy, kalin) not in _font:
        yol = next((p for p in Path("/usr/share/fonts").rglob(f"NotoSans-{kalin}.ttf")), None)
        yol = yol or next(Path("/usr/share/fonts").rglob("DejaVuSans-Bold.ttf"))
        _font[boy, kalin] = ImageFont.truetype(str(yol), boy)
    return _font[boy, kalin]


def sar(metin, f, en):
    satir, sonuc = "", []
    for k in str(metin).split():
        if satir and f.getlength(f"{satir} {k}") > en:
            sonuc.append(satir)
            satir = k
        else:
            satir = f"{satir} {k}".strip()
    return sonuc + [satir]


def yazi(metin, boy, en, renk=(255, 255, 255), kalin="Black", azami=4, orta=False):
    """Metni kutuya sığana kadar küçültüp saydam görsel olarak döndürür."""
    while True:
        f = font(boy, kalin)
        s = sar(metin, f, en)
        if (len(s) <= azami and max(map(f.getlength, s)) <= en) or boy <= 26:
            break
        boy -= 4
    yuk = int(boy * 1.22)
    g = Image.new("RGBA", (en + 20, yuk * len(s) + boy // 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    for i, x in enumerate(s):
        sol = (en - f.getlength(x)) / 2 if orta else 0
        d.text((sol + 4, i * yuk + 5), x, font=f, fill=(0, 0, 0, 150))
        d.text((sol, i * yuk), x, font=f, fill=renk)
    return g


def kutu(en, boy, renk, cizgi=None):
    g = Image.new("RGBA", (en, boy), (0, 0, 0, 0))
    ImageDraw.Draw(g).rounded_rectangle((2, 2, en - 3, boy - 3), 28, fill=renk, outline=cizgi, width=4)
    return g


def arkaplan(tema, tohum, resim=None):
    en, boy = W + 240, H + 136
    if resim and Path(resim).exists():
        im = Image.open(resim).convert("RGB")
        o = max(en / im.width, boy / im.height)
        im = im.resize((math.ceil(im.width * o), math.ceil(im.height * o))).crop((0, 0, en, boy))
        return Image.blend(im, Image.new("RGB", (en, boy), tema[0]), .62)
    r = random.Random(tohum)
    k = Image.new("RGB", (en // 8, boy // 8), tema[0])
    d = ImageDraw.Draw(k)
    for _ in range(3):
        x, y, c = r.randrange(en // 8), r.randrange(boy // 8), r.randrange(45, 85)
        d.ellipse((x - c, y - c, x + c, y + c), fill=tuple(int(v * .62) for v in tema[1]))
    im = k.filter(ImageFilter.GaussianBlur(26)).resize((en, boy), Image.BICUBIC).convert("RGBA")
    ust = Image.new("RGBA", (en, boy), (0, 0, 0, 0))
    d, desen = ImageDraw.Draw(ust), r.randrange(4)
    c = (255, 255, 255, 13)
    if desen == 0:
        for x in range(0, en, 90):
            d.line((x, 0, x, boy), fill=c, width=2)
        for y in range(0, boy, 90):
            d.line((0, y, en, y), fill=c, width=2)
    elif desen == 1:
        for x in range(-boy, en, 120):
            d.line((x, boy, x + boy, 0), fill=c, width=26)
    elif desen == 2:
        x, y = r.randrange(en), r.randrange(boy)
        for q in range(100, 2400, 130):
            d.ellipse((x - q, y - q, x + q, y + q), outline=c, width=5)
    else:
        for x in range(0, en, 64):
            for y in range(0, boy, 64):
                d.ellipse((x, y, x + 7, y + 7), fill=(255, 255, 255, 24))
    return Image.alpha_composite(im, ust).convert("RGB")


def ogeler(s, tema, sure):
    """Sahnedeki öğeler: (görsel, x, y, giriş anı). Alt 210 piksel altyazıya ayrılır."""
    vurgu, tip, o = tema[2], s["tip"], []
    if tip == "vurgu":
        g = yazi(buyuk(s["metin"]), 132, 1600, orta=True)
        y = (H - 210 - g.height) // 2 + 20
        o += [(g, 160, y, 0), (kutu(260, 16, vurgu), W // 2 - 130, y - 50, .25)]
    elif tip == "sayi":
        g = yazi(s["sayi"], 330, 1700, vurgu, azami=1, orta=True)
        o += [(g, 110, 190, 0), (yazi(buyuk(s["etiket"]), 64, 1500, azami=2, orta=True), 210, 610, .5)]
    elif tip == "liste":
        o.append((yazi(buyuk(s["metin"]), 78, 1680, vurgu, azami=1), 120, 100, 0))
        md = s["maddeler"][:4]
        for i, m in enumerate(md):
            k = kutu(1680, 138, (10, 10, 24, 190), (*vurgu, 90))
            k.alpha_composite(yazi(str(i + 1), 76, 90, vurgu, azami=1), (44, 14))
            g = yazi(m, 50, 1480, kalin="Bold", azami=2)
            k.alpha_composite(g.crop((0, 0, g.width, min(g.height, 130))), (150, max(4, (138 - g.height) // 2 + 8)))
            o.append((k, 120, 240 + i * 152, .3 + i * sure * .75 / len(md)))
    elif tip == "karsilastirma":
        for i, yan in enumerate(("sol", "sag")):
            k = kutu(800, 560, (10, 10, 24, 200), (*(vurgu if i else (255, 255, 255)), 150))
            k.alpha_composite(yazi(buyuk(s[yan]["baslik"]), 66, 690, vurgu if i else (255, 255, 255), azami=2), (55, 50))
            g = yazi(s[yan]["metin"], 54, 690, kalin="Bold", azami=5)
            k.alpha_composite(g.crop((0, 0, g.width, min(g.height, 330))), (55, 225))
            o.append((k, 120 + i * 880, 170, i * sure * .4))
    else:
        o.append((yazi(buyuk(s["metin"]), 78, 1680, vurgu, azami=1), 120, 90, 0))
        md = s["maddeler"][:5]
        o.append((kutu(10, 126 * len(md) - 20, (255, 255, 255, 90)), 178, 230, 0))
        for i, m in enumerate(md):
            tarih, _, olay = str(m).partition("|")
            k = Image.new("RGBA", (1680, 120), (0, 0, 0, 0))
            ImageDraw.Draw(k).ellipse((44, 32, 84, 72), fill=vurgu)
            k.alpha_composite(yazi(buyuk(tarih.strip()), 50, 380, vurgu, azami=1), (125, 18))
            g = yazi(olay.strip(), 46, 1120, kalin="Bold", azami=2)
            k.alpha_composite(g.crop((0, 0, g.width, min(g.height, 116))), (530, 4 if g.height > 90 else 20))
            o.append((k, 120, 225 + i * 126, .3 + i * sure * .75 / len(md)))
    return o


def altyazi_parcala(metin, bas, sure):
    """Anlatımı en çok 9 kelimelik parçalara böler, süreyi harf sayısına göre dağıtır."""
    parca = []
    for cumle in re.split(r"(?<=[.!?…])\s+", metin.strip()):
        k = cumle.split()
        adet = max(1, math.ceil(len(k) / 9))
        boy = math.ceil(len(k) / adet)
        parca += [" ".join(k[i:i + boy]) for i in range(0, len(k), boy)]
    toplam, t, sonuc = sum(len(p) + 4 for p in parca), bas, []
    for p in parca:
        d = sure * (len(p) + 4) / toplam
        sonuc.append((t, t + d, p))
        t += d
    return sonuc


def altyazi_gorseli(metin):
    f = font(50, "Bold")
    s = sar(metin, f, 1500)
    en = int(max(map(f.getlength, s))) + 70
    g = kutu(en, 72 * len(s) + 26, (0, 0, 0, 175))
    d = ImageDraw.Draw(g)
    for i, x in enumerate(s):
        d.text(((en - f.getlength(x)) / 2, 8 + i * 70), x, font=f, fill=(255, 255, 255))
    return g


def yumusak(x):
    x = min(1, max(0, x))
    return 1 - (1 - x) ** 3


class Sahne:
    def __init__(self, s, tema, i, sure, resim=None):
        self.arka = arkaplan(tema, f"{s['anlatim'][:40]}{i}", resim)
        self.oge = [(g, g.getchannel("A"), x, y, t) for g, x, y, t in ogeler(s, tema, sure)]
        self.i, self.sure = i, sure

    def ciz(self, t):
        p = t / self.sure
        q = p if self.i % 2 else 1 - p
        kare = self.arka.crop((int(240 * q), int(136 * p), int(240 * q) + W, int(136 * p) + H))
        yon = 1 if self.i % 2 else -1
        for g, a, x, y, giris in self.oge:
            e = yumusak((t - giris) / .45)
            if e <= 0:
                continue
            if e < 1:
                a = a.point(lambda v, e=e: int(v * e))
                x += int((1 - e) * 140 * yon)
            kare.paste(g, (x, y), a)
        return kare


def kareler(sahneler, tema, sureler, altyazilar, resim=None):
    toplam, bas, sira, ag = sum(sureler), 0.0, 0, None
    no, onceki = 0, -1
    for i, (s, sure) in enumerate(zip(sahneler, sureler)):
        sahne = Sahne(s, tema, i, sure, resim if s["tip"] == "vurgu" else None)
        while no / FPS < bas + sure - 1e-6:
            t = no / FPS
            kare = sahne.ciz(t - bas)
            while sira < len(altyazilar) - 1 and t >= altyazilar[sira][1]:
                sira += 1
            if sira != onceki:
                ag, onceki = altyazi_gorseli(altyazilar[sira][2]), sira
            if altyazilar[sira][0] <= t < altyazilar[sira][1]:
                kare.paste(ag, ((W - ag.width) // 2, H - 60 - ag.height), ag)
            ImageDraw.Draw(kare).rectangle((0, H - 10, int(W * t / toplam), H), fill=tema[2])
            yield kare
            no += 1
        bas += sure


def kapak(v, tema, yol):
    en, boy = 1280, 720
    resim = v.get("kapak_gorseli")
    if resim and (KOK / resim).exists():
        im = Image.open(KOK / resim).convert("RGB")
        o = max(en / im.width, boy / im.height)
        im = im.resize((math.ceil(im.width * o), math.ceil(im.height * o))).crop((0, 0, en, boy))
        golge = Image.fromarray(np.tile(np.linspace(215, 0, en).clip(0, 215).astype(np.uint8), (boy, 1)))
        im.paste((8, 4, 20), (0, 0), golge)
        genis = 730
    else:
        im = arkaplan(tema, v["baslik"]).resize((en, boy))
        d = ImageDraw.Draw(im)
        d.polygon([(980, 0), (en, 0), (en, boy), (760, boy)], fill=tema[1])
        d.polygon([(1040, 0), (1070, 0), (850, boy), (820, boy)], fill=tema[2])
        sayi = next((str(s["sayi"]) for s in v["sahneler"] if s["tip"] == "sayi" and len(str(s["sayi"])) <= 7), "?")
        buyuk_isaret = yazi(sayi, 420 if len(sayi) < 2 else 190, 310, (255, 255, 255), azami=1, orta=True)
        im.paste(buyuk_isaret, (950, (boy - buyuk_isaret.height) // 2), buyuk_isaret)
        genis = 740
    g = yazi(buyuk(v["kapak_yazisi"]), 170, genis, azami=3)
    y = (boy - g.height) // 2
    im.paste(g, (56, y), g)
    ImageDraw.Draw(im).rectangle((60, max(30, y - 34), 260, max(46, y - 18)), fill=tema[2])
    im.save(yol, quality=92)


# ---------------- metin çıktıları ----------------
def zaman(t, srt=False):
    if srt:
        ms = round(t * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return f"{int(t) // 60}:{int(t) % 60:02}"


def bolumler(sahneler, sureler):
    """YouTube bölümleri: ilki 0:00, her biri en az 10 saniye, en az 3 adet."""
    sonuc, t = [], 0.0
    for i, (s, d) in enumerate(zip(sahneler, sureler)):
        ad = s.get("bolum") or ("Giriş" if i == 0 else None)
        if ad and (not sonuc or t - sonuc[-1][0] >= 10):
            sonuc.append((t, ad))
        t += d
    if sonuc and t - sonuc[-1][0] < 10:
        sonuc.pop()
    return sonuc if len(sonuc) >= 3 else []


def youtube_metni(v, sureler):
    b = "\n".join(f"{zaman(t)} {ad}" for t, ad in bolumler(v["sahneler"], sureler))
    k = "\n".join(f"- {x['ad']}: {x['url']}" for x in v.get("kaynaklar", []))
    etiket, uz = [], 0
    for e in v["etiketler"]:
        if uz + len(e) + 3 <= 480:
            etiket.append(e)
            uz += len(e) + 3
    return (f"BAŞLIK\n{v['baslik']}\n\nALTERNATİF BAŞLIKLAR\n" + "\n".join(v.get("alternatif_basliklar", [])) +
            f"\n\nAÇIKLAMA\n{v['aciklama']}\n\n" + (f"Bölümler\n{b}\n\n" if b else "") +
            f"Kaynaklar\n{k}\n\n{' '.join(v.get('hashtagler', [])[:3])}\n\n"
            f"ETİKETLER\n{', '.join(etiket)}\n\nSABİTLENECEK YORUM\n{v.get('sabit_yorum', '')}\n")


# ---------------- ana akış ----------------
def main():
    CIKTI.mkdir(exist_ok=True)
    gecici = KOK / "gecici"
    gecici.mkdir(exist_ok=True)
    gecmis = gecmis_oku()
    ilk = KOK / "varlik" / "ilk_video.json"
    if not gecmis and ilk.exists() and not os.environ.get("KONU", "").strip():
        v = json.loads(ilk.read_text("utf-8"))
        hata = denetle(v)
        if hata:
            sys.exit(f"HATA: ilk_video.json bozuk: {hata}")
    else:
        v = senaryo_uret(gecmis)
    print("Video:", v["baslik"])
    tema = TEMALAR[len(gecmis) % len(TEMALAR)]

    seslendirici = Seslendirici(gecici)
    parcalar = seslendirici.oku([s["anlatim"] for s in v["sahneler"]])
    bosluk = np.zeros(int(.35 * HZ), np.float32)
    sureler, altyazi, t = [], [], 0.0
    for s, x in zip(v["sahneler"], parcalar):
        altyazi += altyazi_parcala(s["anlatim"], t, len(x) / HZ)
        sureler.append((len(x) + len(bosluk)) / HZ)
        t += sureler[-1]
    konusma = np.concatenate([np.concatenate([x, bosluk]) for x in parcalar])
    konusma *= .85 / max(.01, float(np.abs(konusma).max()))
    m = muzik(len(konusma), v["baslik"])
    kisma = np.minimum(1, np.minimum(np.arange(len(m)) / HZ, np.arange(len(m))[::-1] / HZ / 2))
    wav_yaz(gecici / "ses.wav", konusma + m * kisma * .13)
    print(f"Süre: {zaman(t)}, sahne: {len(sureler)}")

    resim = KOK / v["kapak_gorseli"] if v.get("kapak_gorseli") else None
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(gecici / "ses.wav"),
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                          "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                          str(CIKTI / "video.mp4")], stdin=subprocess.PIPE)
    for n, kare in enumerate(kareler(v["sahneler"], tema, sureler, altyazi, resim)):
        p.stdin.write(kare.tobytes())
        if n % 900 == 0:
            print(f"Çiziliyor: {zaman(n / FPS)} / {zaman(t)}", flush=True)
    p.stdin.close()
    if p.wait():
        sys.exit("HATA: Video birleştirilemedi.")

    kapak(v, tema, CIKTI / "kapak.jpg")
    (CIKTI / "altyazi.srt").write_text("\n".join(
        f"{i}\n{zaman(a, True)} --> {zaman(b, True)}\n{x}\n" for i, (a, b, x) in enumerate(altyazi, 1)), "utf-8")
    (CIKTI / "youtube.txt").write_text(youtube_metni(v, sureler), "utf-8")
    (CIKTI / "baslik.txt").write_text(v["baslik"], "utf-8")
    gecmis.append({"tarih": dt.date.today().isoformat(), "baslik": v["baslik"]})
    GECMIS.write_text(json.dumps(gecmis, ensure_ascii=False, indent=1), "utf-8")
    print("Bitti.")


if __name__ == "__main__":
    main()
