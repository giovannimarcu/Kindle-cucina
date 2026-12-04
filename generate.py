#!/usr/bin/env python3
"""Genera kindle.png (758x1024, grigi 8 bit) con meteo e voli in arrivo.
Uso: python3 generate.py [cartella_output]   |   DEMO=1 usa dati finti."""
import json, math, os, sys, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

W, H, S = 758, 1024, 2  # S = supersampling
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json")))
TZ = ZoneInfo(CFG["timezone"])
# seconda citta del meteo: per cambiarla basta modificare queste quattro cose
# (Rodi: "Rodi", 36.40, 28.16, "Europe/Athens")
LUOGO2 = CFG.get("luogo2", {"nome": "Lisbona", "lat": 38.72, "lon": -9.14, "timezone": "Europe/Lisbon"})
UA = {"User-Agent": "kindle-cucina/1.0 (uso personale)"}
DBG = {"voli": ""}

GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
GIORNI_L = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
MESI_L = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# ---------------- meteo ----------------
def weather(lat=None, lon=None, tz=None, demo_shift=0):
    lat = CFG["lat"] if lat is None else lat
    lon = CFG["lon"] if lon is None else lon
    tz = CFG["timezone"] if tz is None else tz
    if os.environ.get("DEMO"):
        from datetime import timedelta
        g0 = datetime.now(ZoneInfo(tz)).date()
        gg = [(g0 + timedelta(days=i)).isoformat() for i in range(3)]
        return {"current": {"temperature_2m": 5.4 + demo_shift, "weather_code": 3, "apparent_temperature": 3.1 + demo_shift, "wind_speed_10m": 9.0},
                "daily": {"time": gg, "weather_code": [3, 61, 0],
                          "temperature_2m_max": [9.1 + demo_shift, 8.0 + demo_shift, 7.5 + demo_shift],
                          "temperature_2m_min": [-1.2 + demo_shift, 1.0 + demo_shift, -1.1 + demo_shift],
                          "precipitation_probability_max": [10, 80, 0]},
                "hourly": {"time": ["%sT%02d:00" % (g, h) for g in gg for h in range(24)],
                           "precipitation_probability": [0] * 24 + [0] * 14 + [60, 70, 80, 70, 20, 0, 0, 0, 0, 0] + [0] * 24,
                           "precipitation": [0] * 72,
                           "weather_code": [3] * 24 + [3] * 14 + [61] * 4 + [3] * 6 + [0] * 24}}
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&hourly=precipitation_probability,precipitation,weather_code"
           "&timezone=%s&forecast_days=3" % (lat, lon, tz.replace("/", "%2F")))
    for tentativo in range(2):
        try:
            return get_json(url)
        except Exception as e:
            print("meteo non disponibile (%s):" % tz, e)
    return None


def ore_pioggia(wx, now):
    """Testo con le fasce orarie di pioggia nelle prossime 24 ore."""
    h = (wx or {}).get("hourly")
    if not h:
        return ""
    adesso = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    ore = []
    for t, p, mm in zip(h["time"], h["precipitation_probability"], h["precipitation"]):
        dt = datetime.fromisoformat(t)
        if adesso <= dt < adesso.replace(hour=0) + __import__("datetime").timedelta(days=2):
            if (dt - adesso).total_seconds() <= 24 * 3600:
                ora_ora = (dt == adesso) and desc(wx["current"]["weather_code"])[1] in ("rain", "storm")
                ore.append((dt, ora_ora or (p or 0) >= 40 or (mm or 0) >= 0.3))
    fasce, cur = [], None
    for dt, pioggia in ore:
        if pioggia and cur is None:
            cur = [dt, dt]
        elif pioggia:
            cur[1] = dt
        elif cur is not None:
            fasce.append(cur); cur = None
    if cur is not None:
        fasce.append(cur)
    if not fasce:
        return "Nessuna pioggia prevista nelle prossime 24 ore"
    pezzi = []
    for a, b in fasce[:2]:
        fine = b.hour + 1
        giorno = "" if a.date() == adesso.date() else "domani "
        if a == adesso:
            pezzi.append("adesso fino alle %d" % (fine % 24 if fine != 24 else 24))
        else:
            pezzi.append("%sdalle %d alle %d" % (giorno, a.hour, fine % 24 if fine != 24 else 24))
    return "Pioggia " + " e ".join(pezzi)


# ---------------- treni ----------------
def treni():
    """Prossime partenze da Treviglio (ViaggiaTreno). None se non disponibile."""
    if os.environ.get("DEMO"):
        base = datetime.now(TZ)
        demo = [("REG", "BRESCIA", 5, "5", 0), ("S", "MILANO PORTA GARIBALDI", 17, "1", 0),
                ("REG", "MILANO CENTRALE", 24, "2", 6), ("RV", "VERONA PORTA NUOVA", 33, "4", 0), ("REG", "BERGAMO", 41, "3", 0)]
        r = []
        for cat, dest, m, b, rit in demo:
            r.append({"ora": "%02d:%02d" % ((base.hour + (base.minute + m) // 60) % 24, (base.minute + m) % 60),
                      "cat": cat, "dest": dest, "bin": b, "rit": rit, "sopp": False})
        return r
    sid = CFG.get("stazione_id", "S01708")
    quando = datetime.now(TZ)
    q = urllib.request.quote(quando.strftime("%a %b %d %Y %H:%M:%S GMT%z"))
    url = "https://www.viaggiatreno.it/infomobilita/resteasy/viaggiatreno/partenze/%s/%s" % (sid, q)
    try:
        dati = get_json(url, timeout=25)
    except Exception as e:
        print("treni non disponibili:", e)
        return None
    if not isinstance(dati, list):
        return None
    adesso_ms = quando.timestamp() * 1000
    out = []
    for t in dati:
        try:
            ms = t.get("orarioPartenza")
            if ms is None or ms < adesso_ms - 60000:
                continue
            ora = datetime.fromtimestamp(ms / 1000, TZ)
            bin_ = (t.get("binarioEffettivoPartenzaDescrizione") or t.get("binarioProgrammatoPartenzaDescrizione") or "").strip()
            out.append({"ms": ms, "ora": "%02d:%02d" % (ora.hour, ora.minute),
                        "cat": (t.get("categoria") or t.get("categoriaDescrizione") or "").strip(),
                        "dest": (t.get("destinazione") or "?").strip(),
                        "bin": bin_, "rit": int(t.get("ritardo") or 0),
                        "sopp": t.get("provvedimento") == 1})
        except Exception:
            continue
    out.sort(key=lambda x: x["ms"])
    return out


# ---------------- borsa ----------------
INDICI = [("FTSE MIB", "FTSEMIB.MI", "^fmib", 0), ("S&P 500", "^GSPC", "^spx", 0),
          ("Nasdaq", "^IXIC", "^ndq", 0), ("EUR/USD", "EURUSD=X", "eurusd", 4)]


def _yahoo(sym):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=1d" % urllib.request.quote(sym)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        m = json.load(r)["chart"]["result"][0]
    ts = m.get("timestamp") or []
    cl = m["indicators"]["quote"][0]["close"]
    coppie = [(t, c) for t, c in zip(ts, cl) if c is not None]
    closes = [c for _, c in coppie]
    global _ULTIMA
    _ULTIMA = datetime.fromtimestamp(coppie[-1][0], TZ).date() if coppie else None
    # ultima chiusura contro la precedente (mai chartPreviousClose, che con range 5d e di 5 giorni fa)
    if len(closes) < 2:
        raise ValueError("serie troppo corta")
    return closes[-1], closes[-2]


_ULTIMA = None


def _stooq(sym):
    url = "https://stooq.com/q/d/l/?s=%s&i=d" % urllib.request.quote(sym)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        righe = r.read().decode().strip().splitlines()
    ok = [x.split(",") for x in righe[1:] if x.count(",") >= 4]
    global _ULTIMA
    _ULTIMA = datetime.fromisoformat(ok[-1][0]).date()
    c = [float(x[4]) for x in ok]
    return c[-1], c[-2]


def borsa():
    """Lista di (nome, valore, variazione %) oppure None. Ogni indice e indipendente."""
    if os.environ.get("DEMO"):
        return [("FTSE MIB", 43210, 0.62, 0, "oggi"), ("S&P 500", 6850, -0.31, 0, "ven"), ("Nasdaq", 23400, 0.12, 0, "ven"), ("EUR/USD", 1.1580, -0.08, 4, "oggi")]
    global _ULTIMA
    out = []
    for nome, ys, ss, dec in INDICI:
        ris = None
        _ULTIMA = None
        for fn, sym in ((_yahoo, ys), (_stooq, ss)):
            try:
                ris = fn(sym)
                if ris and ris[0] and ris[1]:
                    break
            except Exception as e:
                print("borsa %s via %s non disponibile: %s" % (nome, fn.__name__, e))
                ris = None
        if ris and ris[0] and ris[1]:
            u = _ULTIMA
            oggi = datetime.now(TZ).date()
            lab = "oggi" if (u is None or u == oggi) else GIORNI[u.weekday()]
            out.append((nome, ris[0], (ris[0] / ris[1] - 1) * 100, dec, lab))
        else:
            out.append((nome, None, None, dec, ""))
    return out if any(o[1] for o in out) else None


def giorno_prev(wx, i, now):
    """Icona e probabilita di pioggia per il giorno i, guardando le ore diurne (7 to 21);
    per oggi solo le ore che restano. Evita che una nebbia del mattino o una pioggia
    gia passata decidano l'icona di tutta la giornata."""
    dd, h = wx["daily"], wx.get("hourly") or {}
    giorno = dd["time"][i]
    adesso = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    prob, codici = [], []
    for k, t in enumerate(h.get("time", [])):
        if not t.startswith(giorno):
            continue
        dt = datetime.fromisoformat(t)
        if not (7 <= dt.hour <= 21) or dt < adesso:
            continue
        try:
            prob.append(h["precipitation_probability"][k] or 0)
            codici.append(h["weather_code"][k])
        except Exception:
            pass
    if not codici:  # niente ore utili (es. sera tardi): uso il dato giornaliero
        p = dd["precipitation_probability_max"][i] or 0
        _, kd = desc(dd["weather_code"][i])
        if kd in ("rain", "storm") and p < 40:
            kd = "cloud"
        return kd, p
    pmax = max(prob) if prob else 0
    if pmax >= 40:
        kd = "storm" if any(c >= 95 for c in codici) else ("snow" if any(desc(c)[1] == "snow" for c in codici) else "rain")
        return kd, pmax
    conta = {}
    for c in codici:
        k2 = desc(c)[1]
        if k2 in ("rain", "storm"):
            k2 = "cloud"
        conta[k2] = conta.get(k2, 0) + 1
    return max(conta, key=conta.get), pmax


def desc(code):
    if code == 0: return "Sereno", "sun"
    if code in (1, 2): return "Poco nuvoloso", "partly"
    if code == 3: return "Coperto", "cloud"
    if code in (45, 48): return "Nebbia", "fog"
    if code in (51, 53, 55, 56, 57): return "Pioggerella", "rain"
    if code in (61, 63, 65, 66, 67): return "Pioggia", "rain"
    if code in (71, 73, 75, 77, 85, 86): return "Neve", "snow"
    if code in (80, 81, 82): return "Rovesci", "rain"
    if code in (95, 96, 99): return "Temporale", "storm"
    return "Variabile", "cloud"


# ---------------- notizie ----------------
FEEDS_ITALIA = [("ANSA", "https://www.ansa.it/sito/notizie/cronaca/cronaca_rss.xml"),
                ("ANSA", "https://www.ansa.it/sito/notizie/politica/politica_rss.xml")]
FEEDS_MONDO = [("ANSA", "https://www.ansa.it/sito/notizie/mondo/mondo_rss.xml"),
               ("Google News", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=it&gl=IT&ceid=IT:it")]


def _leggi_feed(fonte, url):
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kindle-cucina)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        tit = (it.findtext("title") or "").strip()
        if fonte == "Google News" and " - " in tit:
            tit = tit.rsplit(" - ", 1)[0].strip()
        if not tit or tit.startswith("=="):
            continue
        try:
            q = parsedate_to_datetime(it.findtext("pubDate")).astimezone(TZ)
        except Exception:
            q = None
        out.append({"titolo": tit, "fonte": fonte, "quando": q})
    return out


def _unisci(items):
    """Toglie i doppioni e ordina dalla piu recente."""
    visti, out = set(), []
    for x in items:
        chiave = "".join(ch for ch in x["titolo"].lower() if ch.isalnum())[:60]
        if chiave in visti:
            continue
        visti.add(chiave)
        out.append(x)
    out.sort(key=lambda x: x["quando"] or datetime.min.replace(tzinfo=TZ), reverse=True)
    return out[:8]


def notizie():
    """Dict {"Italia": [...], "Mondo": [...]} con le ultime notizie. None se non disponibili."""
    if os.environ.get("DEMO"):
        from datetime import timedelta
        t = datetime.now(TZ)
        ita = ["Alta pressione fino all'8 dicembre, freddo notturno e sole prevalente",
               "Crollo della gru a Torino, cinque condanne per la morte di 3 operai",
               "Inchiesta sisma, Acquaroli: diffamatorio accusarci di aver fatto entrare la mafia",
               "Garlasco, perquisito il tenente colonnello del Ris dei Carabinieri Marino",
               "Inaugurata la Scuola interforze per i droni, l'uomo rimane al centro"]
        mon = ["Haiti, esercito riprende controllo penitenziario di Port-au-Prince occupato dalle gang",
               "Ecuador, espulso dagli Usa imprenditore imputato per omicidio Villavicencio",
               "Google condannata in Brasile a pagare 330.000 euro per falsi medici creati con Ia",
               "Eisenkot e i partner pronti a formare nuovo governo il prima possibile"]
        return {"Italia": [{"titolo": x, "fonte": "ANSA", "quando": t - timedelta(minutes=23 * (i + 1))} for i, x in enumerate(ita)],
                "Mondo": [{"titolo": x, "fonte": "ANSA", "quando": t - timedelta(minutes=41 * (i + 1))} for i, x in enumerate(mon)]}
    ris = {}
    # Italia: cronaca e politica insieme
    voci = []
    for fonte, url in FEEDS_ITALIA:
        try:
            voci += _leggi_feed(fonte, url)
        except Exception as e:
            print("notizie Italia non disponibili da %s:" % url, e)
    ris["Italia"] = _unisci(voci)
    # Mondo: il primo feed che risponde
    ris["Mondo"] = []
    for fonte, url in FEEDS_MONDO:
        try:
            v = _unisci(_leggi_feed(fonte, url))
            if len(v) >= 3:
                ris["Mondo"] = v
                break
        except Exception as e:
            print("notizie Mondo non disponibili da %s:" % fonte, e)
    if len(ris["Italia"]) < 3 and len(ris["Mondo"]) < 3:
        return None
    return ris


def pagina_notizie(now):
    """True se questo giro mostra la pagina notizie: un giro su due (ogni 30 minuti), solo di giorno."""
    forzata = os.environ.get("PAGINA")
    if forzata:
        return forzata == "news"
    if not (7 <= now.hour < 20) or (now.hour == 19 and now.minute >= 30):
        return False
    return ((now.hour * 60 + now.minute) // 15) % 2 == 1


# ---------------- voli ----------------
def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def dist_nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2 +
         math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 3440.065 * math.asin(math.sqrt(a))


def flights():
    ap = CFG["airport"]
    mode = CFG.get("mode", "partenze")
    if os.environ.get("DEMO"):
        base = [{"flight": "RYR4821", "city": "Londra", "iata": "STN", "alt": 2300, "casa": True},
                {"flight": "WZZ5113", "city": "Bucarest", "iata": "OTP", "alt": 4800, "casa": False},
                {"flight": "EZY2204", "city": "Parigi", "iata": "CDG", "alt": 7900, "casa": False}]
        return base
    try:
        data = get_json("https://api.adsb.lol/v2/point/%s/%s/%d" % (ap["lat"], ap["lon"], CFG["radius_nm"]))
    except Exception as e:
        print("voli non disponibili:", e)
        DBG["voli"] = "voli err: %s" % str(e)[:40]
        return None
    if "ac" not in data:
        DBG["voli"] = "risposta senza ac: %s" % str(data)[:60]
    tot = len(data.get("ac", []))
    cand = []
    for a in data.get("ac", []):
        call = (a.get("flight") or "").strip()
        alt = a.get("alt_baro")
        if not call or not isinstance(alt, (int, float)) or alt > 12000:
            continue
        if a.get("category") == "A7":  # elicotteri
            continue
        gs, trk, dst = a.get("gs"), a.get("track"), a.get("dst")
        if gs is None or trk is None or dst is None or gs < 90:
            continue
        brg = bearing(a["lat"], a["lon"], ap["lat"], ap["lon"])
        diff = abs((trk - brg + 180) % 360 - 180)  # 0 = verso l'aeroporto, 180 = si allontana
        rate = a.get("baro_rate", a.get("geom_rate", 0)) or 0
        if mode == "arrivi":
            if diff > 65 or alt > 10000:
                continue
        else:
            # partenza: si allontana, sale (o e' ancora bassa), non troppo lontano
            if diff < 100 or dst > 25 or not (rate > 300 or alt < 3000):
                continue
        casa = dist_nm(a["lat"], a["lon"], CFG["lat"], CFG["lon"]) <= CFG.get("casa_nm", 2.5)
        cand.append({"flight": call, "alt": int(alt), "dst": dst, "gs": gs, "casa": casa})
    cand.sort(key=lambda x: x["dst"])
    res = []
    for f in cand[:8]:
        city, iata, ok = "?", "", True
        forte = f["alt"] <= 6000 and f["dst"] <= 15
        try:
            r = get_json("https://api.adsbdb.com/v0/callsign/" + f["flight"], timeout=10)
            fr = r["response"]["flightroute"]
            if mode == "arrivi":
                if fr["destination"]["icao_code"] == ap["icao"]:
                    city, iata = fr["origin"]["municipality"], fr["origin"]["iata_code"]
                elif not forte:
                    ok = False
            else:
                if fr["origin"]["icao_code"] == ap["icao"]:
                    city, iata = fr["destination"]["municipality"], fr["destination"]["iata_code"]
                elif not forte:
                    ok = False
        except Exception:
            pass
        if ok:
            res.append({"flight": f["flight"], "city": city, "iata": iata, "alt": f["alt"], "casa": f["casa"]})
    if "ac" in data:
        DBG["voli"] = "aerei %d, candidati %d, mostrati %d" % (tot, len(cand), len(res))
    res.sort(key=lambda x: (not x["casa"]))  # prima quelli sopra casa
    return res[:6]


# ---------------- disegno ----------------
def font(size, bold=False):
    names = ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for d in ["/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/", "/Library/Fonts/", ""]:
        for n in names:
            try:
                return ImageFont.truetype(d + n, int(size * S))
            except Exception:
                pass
    return ImageFont.load_default()


def icon(d, kind, cx, cy, r):
    cx, cy, r = cx * S, cy * S, r * S
    k = 0  # nero
    def sun(x, y, rr):
        d.ellipse([x - rr * .5, y - rr * .5, x + rr * .5, y + rr * .5], outline=k, width=int(S * 3))
        for i in range(8):
            a = math.radians(i * 45)
            d.line([x + math.cos(a) * rr * .7, y + math.sin(a) * rr * .7,
                    x + math.cos(a) * rr * 1.0, y + math.sin(a) * rr * 1.0], fill=k, width=int(S * 3))
    def cloud(x, y, rr):
        w = int(S * 3)
        d.ellipse([x - rr, y - rr * .1, x - rr * .1, y + rr * .6], fill=255, outline=k, width=w)
        d.ellipse([x - rr * .55, y - rr * .6, x + rr * .35, y + rr * .35], fill=255, outline=k, width=w)
        d.ellipse([x - rr * .0, y - rr * .2, x + rr * .95, y + rr * .6], fill=255, outline=k, width=w)
        d.rectangle([x - rr * .6, y + rr * .05, x + rr * .5, y + rr * .58], fill=255)
        d.line([x - rr * .6, y + rr * .6, x + rr * .5, y + rr * .6], fill=k, width=w)
    if kind == "sun":
        sun(cx, cy, r)
    elif kind == "partly":
        sun(cx - r * .35, cy - r * .3, r * .8); cloud(cx + r * .1, cy + r * .1, r * .8)
    elif kind == "cloud":
        cloud(cx, cy, r)
    elif kind == "fog":
        cloud(cx, cy - r * .2, r * .85)
        for i in range(3):
            y = cy + r * (.55 + i * .22)
            d.line([cx - r * .8, y, cx + r * .8, y], fill=k, width=int(S * 3))
    elif kind == "rain":
        cloud(cx, cy - r * .25, r * .85)
        for i in range(3):
            x = cx - r * .5 + i * r * .5
            d.line([x, cy + r * .5, x - r * .2, cy + r * .95], fill=k, width=int(S * 3))
    elif kind == "snow":
        cloud(cx, cy - r * .25, r * .85)
        for i in range(3):
            x = cx - r * .5 + i * r * .5
            d.ellipse([x - S * 3, cy + r * .6 - S * 3, x + S * 3, cy + r * .6 + S * 3], fill=k)
    elif kind == "storm":
        cloud(cx, cy - r * .25, r * .85)
        d.polygon([(cx + r * .05, cy + r * .3), (cx - r * .25, cy + r * .75), (cx, cy + r * .72),
                   (cx - r * .15, cy + r * 1.05), (cx + r * .3, cy + r * .6), (cx + r * .05, cy + r * .62)], fill=k)


def text(d, xy, s, f, fill=0, anchor="la"):
    d.text((xy[0] * S, xy[1] * S), s, font=f, fill=fill, anchor=anchor)


def hline(d, y, x0=30, x1=W - 30, w=2, fill=0):
    d.line([x0 * S, y * S, x1 * S, y * S], fill=fill, width=int(w * S))


def wrap(f, testo, maxw, maxrighe):
    """Spezza il testo in righe che stanno in maxw pixel; l'ultima riga con puntini se troppo lunga."""
    parole, righe, cur = testo.split(), [], ""
    for p in parole:
        prova = (cur + " " + p).strip()
        if f.getlength(prova) / S <= maxw:
            cur = prova
        else:
            if cur:
                righe.append(cur)
            cur = p
    if cur:
        righe.append(cur)
    if len(righe) > maxrighe:
        righe = righe[:maxrighe]
        ult = righe[-1]
        while ult and f.getlength(ult + "...") / S > maxw:
            ult = ult[:-1]
        righe[-1] = ult.rstrip() + "..."
    return righe


def breve_pioggia(wx, nl, f, maxw):
    t = ore_pioggia(wx, nl)
    t = t.replace("Nessuna pioggia prevista nelle prossime 24 ore", "Niente pioggia nelle 24 ore")
    if f.getlength(t) / S > maxw and " e " in t:
        t = t.split(" e ")[0] + "..."
    return t


def colonna(d, x0, w, nome, wx, nl):
    """Una colonna meteo (citta, tempo attuale, 3 giorni) larga w pixel."""
    text(d, (x0, 104), nome, font(28, True))
    if not wx:
        text(d, (x0, 170), "Meteo non disponibile", font(24), fill=90)
        return
    c = wx["current"]
    name, kind = desc(c["weather_code"])
    icon(d, kind, x0 + 40, 192, 40)
    text(d, (x0 + 92, 136), "%d°" % round(c["temperature_2m"]), font(84, True))
    text(d, (x0, 240), name, font(26))
    text(d, (x0, 276), "percepita %d°   vento %d km/h" % (round(c.get("apparent_temperature", c["temperature_2m"])),
                                                           round(c.get("wind_speed_10m", 0))), font(19), fill=60)
    fr = font(21, True)
    text(d, (x0, 304), breve_pioggia(wx, nl, fr, w), fr)
    dd = wx["daily"]
    for i in range(3):
        y = 350 + i * 42
        label = "Oggi" if i == 0 else GIORNI[datetime.fromisoformat(dd["time"][i]).weekday()].capitalize()
        text(d, (x0, y), label, font(22, True))
        kd, pr = giorno_prev(wx, i, nl)
        icon(d, kd, x0 + 82, y + 14, 16)
        text(d, (x0 + 112, y - 1), "%d° / %d°" % (round(dd["temperature_2m_max"][i]), round(dd["temperature_2m_min"][i])), font(24))
        text(d, (x0 + w, y + 3), "☂ %d%%" % pr, font(19), fill=70, anchor="ra")


def render(wx, wx2, tr, now, bo=None):
    """Pagina principale: meteo di due citta, treni, borsa."""
    im = Image.new("L", (W * S, H * S), 255)
    d = ImageDraw.Draw(im)
    data = "%s %d %s" % (GIORNI_L[now.weekday()], now.day, MESI_L[now.month - 1])
    text(d, (30, 24), data, font(38, True))
    text(d, (W - 30, 38), "aggiornato alle %02d:%02d" % (now.hour, now.minute), font(22), fill=70, anchor="ra")
    hline(d, 92, w=4)
    # meteo: due colonne
    l2 = LUOGO2
    now2 = now.astimezone(ZoneInfo(l2["timezone"]))
    colonna(d, 30, 335, CFG["place"], wx, now)
    colonna(d, 394, 334, l2["nome"], wx2, now2)
    d.line([379 * S, 104 * S, 379 * S, 466 * S], fill=170, width=int(1.5 * S))
    hline(d, 480, w=4)
    # treni
    text(d, (30, 492), "Treni da Treviglio", font(30, True))
    y = 536
    if tr is None:
        text(d, (30, y), "Dati treni non disponibili", font(28), fill=70)
    elif not tr:
        text(d, (30, y), "Nessun treno in partenza", font(28), fill=70)
    else:
        for t in tr[:5]:
            text(d, (30, y), t["ora"], font(30, True))
            dest = t["dest"].title()
            dest = dest if len(dest) <= 19 else dest[:18] + "."
            text(d, (140, y), dest, font(28))
            if t["sopp"]:
                text(d, (W - 30, y + 2), "SOPPRESSO", font(24, True), anchor="ra")
            elif t["bin"]:
                text(d, (W - 30, y + 2), "binario %s" % t["bin"], font(26, True), anchor="ra")
            nota = t["cat"]
            if t["rit"] > 0:
                nota += ("   " if nota else "") + "ritardo %d min" % t["rit"]
            elif not t["sopp"]:
                nota += ("   " if nota else "") + "in orario"
            text(d, (140, y + 32), nota, font(18), fill=70)
            hline(d, y + 52, w=1, fill=150) if t is not tr[:5][-1] else None
            y += 58
    # borsa
    if bo:
        hline(d, 838, w=4)
        colw = (W - 60) / len(bo)
        for i, o in enumerate(bo):
            nome, val, var = o[0], o[1], o[2]
            dec = o[3] if len(o) > 3 else 0
            cx = 30 + i * colw + colw / 2
            text(d, (cx, 850), nome, font(24, True), anchor="ma")
            if val is None:
                text(d, (cx, 892), "n.d.", font(30), fill=90, anchor="ma")
            else:
                v = ("{:,.%df}" % dec).format(val)
                v = v.replace(",", "X").replace(".", ",").replace("X", ".")
                text(d, (cx, 880), v, font(32), anchor="ma")
                pc = ("%s%.2f%%" % ("+" if var >= 0 else "−", abs(var))).replace(".", ",")
                lab = o[4] if len(o) > 4 else ""
                f1, f2 = font(28, True), font(18)
                w1 = f1.getlength(pc) / S
                w2 = (f2.getlength(" " + lab) / S) if lab else 0
                x0 = cx - (w1 + w2) / 2
                text(d, (x0, 916), pc, f1)
                if lab:
                    text(d, (x0 + w1, 926), " " + lab, f2, fill=90)
    return im.resize((W, H), Image.LANCZOS)


def quando_txt(q, now):
    if q is None:
        return ""
    if q.date() == now.date():
        return "oggi %02d:%02d" % (q.hour, q.minute)
    if (now.date() - q.date()).days == 1:
        return "ieri %02d:%02d" % (q.hour, q.minute)
    return "%d %s %02d:%02d" % (q.day, MESI[q.month - 1], q.hour, q.minute)


def render_news(sez, now):
    """Pagina intera con le ultime notizie: sezione Italia e sezione Mondo."""
    im = Image.new("L", (W * S, H * S), 255)
    d = ImageDraw.Draw(im)
    text(d, (30, 24), "Notizie", font(38, True))
    text(d, (W - 30, 38), "aggiornato alle %02d:%02d" % (now.hour, now.minute), font(22), fill=70, anchor="ra")
    hline(d, 92, w=4)
    ft, fm, fs = font(26, True), font(18), font(22, True)
    fine = 1006
    y = 106
    nomi = [n for n in ("Italia", "Mondo") if sez.get(n)]
    for k, nome in enumerate(nomi):
        # tetto di spazio per questa sezione: meta' di quello che resta (l'ultima prende tutto)
        tetto = fine if k == len(nomi) - 1 else y + (fine - y) // 2 - 4
        d.rectangle([30 * S, y * S, (W - 30) * S, (y + 30) * S], fill=0)
        text(d, (40, y + 3), nome.upper(), fs, fill=255)
        y += 40
        primo = True
        for it in sez[nome]:
            righe = wrap(ft, it["titolo"], W - 60, 2)
            altezza = len(righe) * 32 + 24
            if y + altezza > tetto:
                break
            if not primo:
                hline(d, y - 8, w=1, fill=170)
                y += 4
            primo = False
            for r in righe:
                text(d, (30, y), r, ft)
                y += 32
            meta = "%s   %s" % (it["fonte"], quando_txt(it["quando"], now))
            text(d, (30, y), meta.strip(), fm, fill=80)
            y += 24 + 10
        y += 8
    return im.resize((W, H), Image.LANCZOS)


def probe_tabellone(out):
    """Test una tantum: legge la pagina partenze dell'aeroporto e scrive cosa trova."""
    import re
    righe = []
    ua = {"User-Agent": "Kindle-cucina-test/1.0 (uso personale, una sola richiesta)"}
    def prendi(url):
        req = urllib.request.Request(url, headers=ua)
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")
    pagine = ["https://www.milanbergamoairport.it/it/voli/partenze/",
              "https://www.milanbergamoairport.it/en/flights/departures/"]
    for u in pagine:
        righe.append("== " + u)
        try:
            st, ct, body = prendi(u)
            righe.append("stato %s tipo %s lunghezza %d" % (st, ct, len(body)))
            righe.append("contiene 'FR' o orari: %s" % bool(re.search(r"\b\d{2}:\d{2}\b", body)))
            urls = set(re.findall(r"https?://[^\"'\s<>)]*", body))
            utili = sorted(x for x in urls if re.search(r"api|flight|voli|json|departure|partenz", x, re.I))
            righe.append("indirizzi interessanti: %d" % len(utili))
            righe += utili[:30]
            righe.append("--- inizio pagina ---")
            righe.append(re.sub(r"\s+", " ", body)[:1500])
        except Exception as e:
            righe.append("ERRORE %r" % (e,))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "test_tabellone.txt"), "w") as f:
        f.write("\n".join(righe))


def probe_treni(out):
    """Test una tantum: prova ViaggiaTreno per le partenze da Treviglio."""
    import re
    righe = []
    ua = {"User-Agent": "Kindle-cucina-test/1.0 (uso personale, poche richieste)"}
    base = "https://www.viaggiatreno.it/infomobilita/resteasy/viaggiatreno/"
    def prendi(url):
        req = urllib.request.Request(url, headers=ua)
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.read().decode("utf-8", "replace")
    try:
        st, body = prendi(base + "cercaStazione/Treviglio")
        righe.append("cercaStazione stato %s" % st)
        righe.append(body[:800])
        ids = re.findall(r'"id"\s*:\s*"(S\d+)"', body)
    except Exception as e:
        righe.append("cercaStazione ERRORE %r" % (e,))
        ids = []
    adesso = datetime.now(TZ)
    quando = adesso.strftime("%a %b %d %Y %H:%M:%S GMT+0100")
    for sid in ids[:3]:
        try:
            st, body = prendi(base + "partenze/%s/%s" % (sid, urllib.request.quote(quando)))
            righe.append("== partenze %s stato %s lunghezza %d" % (sid, st, len(body)))
            righe.append(body[:6000])
        except Exception as e:
            righe.append("== partenze %s ERRORE %r" % (sid, e))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "test_treni.txt"), "w") as f:
        f.write("\n".join(righe))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else HERE
    os.makedirs(out, exist_ok=True)
    now = datetime.now(TZ)
    items = notizie() if pagina_notizie(now) else None
    if items:
        im = render_news(items, now).convert("L")
        print("pagina notizie:", ", ".join("%s %d" % (k, len(v)) for k, v in items.items()))
    else:
        l2 = LUOGO2
        im = render(weather(), weather(l2["lat"], l2["lon"], l2["timezone"], demo_shift=9), treni(), now, borsa()).convert("L")
        print("pagina principale")
    # solo grigi 8 bit, nessun canale alpha
    path = os.path.join(out, "kindle.png")
    im.save(path, optimize=True)
    chk = Image.open(path)
    assert chk.size == (W, H) and chk.mode == "L", (chk.size, chk.mode)
    print("ok", path, chk.size, chk.mode)
    try:
        if json.load(open(os.path.join(HERE, "config.json"))).get("test_tabellone"):
            probe_treni(out)
    except Exception as e:
        print("probe errore", e)


if __name__ == "__main__":
    main()
