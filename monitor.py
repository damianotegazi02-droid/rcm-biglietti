"""
Monitor biglietti AS Roma -> canale Telegram del Roma Club Montefiascone.

Legge la pagina ufficiale dei biglietti (https://www.asroma.com/it/biglietti/maschile),
confronta con l'ultimo controllo (state.json) e invia un messaggio al canale
quando:
  - compare una nuova partita in elenco
  - si apre la vendita (compare il pulsante per acquistare)
  - cambiano le modalita' di vendita (nuova fase: prelazione, vendita libera, trasferta...)
  - una partita va SOLD OUT
Segreti richiesti (GitHub > Settings > Secrets and variables > Actions):
  TELEGRAM_TOKEN    il token del bot creato con @BotFather
  TELEGRAM_CHAT_ID  facoltativo: se manca viene trovato da solo (vedi README)
"""
import hashlib, html, json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from bs4 import BeautifulSoup

URL = "https://www.asroma.com/it/biglietti/maschile"
NEWS_URL = "https://www.asroma.com/it/notizie"
# articoli sui biglietti delle trasferte: "X-Roma: le info per i biglietti del settore ospiti..."
NEWS_TICKETS = re.compile(r"bigliett|settore ospiti|trasfert|voucher", re.I)
NEWS_AWAY = re.compile(r"^(?!roma\b)[^:]{2,40}?\s?-\s?roma\b|settore ospiti|trasfert", re.I)
NEWS_SKIP = re.compile(r"tre fontane|tre-fontane|women|femminil|primavera|convocat", re.I)
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SALE_TITLES = re.compile(r"modalit|fasi|vendita|acquisto", re.I)
IGNORE_CTA = re.compile(r"banner", re.I)


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")


def parse(page):
    soup = BeautifulSoup(page, "html.parser")
    out = {}
    for it in soup.select(".asr-ticket-item"):
        teams_el = it.select_one(".asr-ticket-item_competition-teams")
        info_el = it.select_one(".asr-ticket-item-info")
        if not teams_el:
            continue
        teams = norm(teams_el.get_text(" ")).replace(" VS ", " – ")
        info = norm(info_el.get_text(" ")) if info_el else ""
        # giorno della partita (es. "2 Gen") per distinguere due partite con le stesse squadre
        m = re.search(r"\b(\d{1,2}\s+[A-Za-zÀ-ú]{3})", info)
        key = teams + " | " + (m.group(1) if m else info[:20])
        ctas = sorted({norm(e.get_text(" ")) for e in it.select(".asr-ticket-listing_purchase-row__item")
                       if norm(e.get_text(" ")) and not IGNORE_CTA.search(e.get_text())})
        sale = []
        for acc in it.select(".asr-details-accordion"):
            t = acc.select_one(".asr-details-accordion_title")
            c = acc.select_one(".asr-details-accordion_content")
            if t and c and SALE_TITLES.search(t.get_text()):
                sale.append(norm(c.get_text(" ")))
        sale_text = " ".join(sale)
        link = ""
        for a in it.select(".asr-ticket-listing_purchase-row a[href]"):
            if re.search(r"acquista|biglietti|vendita", a.get_text(), re.I):
                link = urllib.parse.urljoin(URL, a["href"])
                break
        out[key] = {
            "teams": teams,
            "info": info,
            "ctas": ctas,
            "sale_hash": hashlib.sha1(sale_text.encode()).hexdigest()[:16],
            "sale_text": sale_text[:700],
            "link": link,
        }
    return out


def parse_news(page):
    """Articoli della sezione notizie che parlano di biglietti per le trasferte della prima squadra."""
    soup = BeautifulSoup(page, "html.parser")
    out = {}
    for a in soup.select("a[href]"):
        m = re.search(r"/it/notizie/(\d+)/([a-z0-9-]+)", a["href"])
        if not m or m.group(1) in out:
            continue
        head = next((norm(el.get_text(" ")) for el in a.select("[class]")
                     if re.search(r"head|title", " ".join(el.get("class", []))) and norm(el.get_text())), "")
        title = head or m.group(2).replace("-", " ").capitalize()
        kick = next((norm(el.get_text(" ")) for el in a.select("[class]")
                     if "kick" in " ".join(el.get("class", [])) and norm(el.get_text())), "")
        hay = f"{title} {m.group(2).replace('-', ' ')} {kick}"
        if NEWS_TICKETS.search(hay) and NEWS_AWAY.search(title + " " + m.group(2).replace("-", " ")) and not NEWS_SKIP.search(hay):
            out[m.group(1)] = {"title": title, "kick": kick, "link": urllib.parse.urljoin(NEWS_URL, a["href"].split("?")[0])}
    return out


def check_news(state, chat):
    try:
        news = parse_news(fetch(NEWS_URL))
    except Exception as ex:
        print("News non lette:", ex)
        return
    seen = state.get("news_seen")
    if seen is None:  # primo avvio: segna come gia' visti, un solo messaggio di riepilogo
        state["news_seen"] = list(news)[:300]
        righe = "\n".join(f"• <a href=\"{e(n['link'])}\">{e(n['title'])}</a>" for n in list(news.values())[:5])
        send(chat, "📰 <b>Da ora controllo anche le news della Roma</b>\nVi avviso quando esce un articolo sui biglietti "
                   "delle trasferte (settore ospiti)." + (f"\n\n<b>Ultimi articoli sulle trasferte:</b>\n{righe}" if righe else ""))
        return
    for nid, n in news.items():
        if nid not in seen:
            send(chat, "📰 <b>TRASFERTA: info biglietti dalla Roma</b>\n" + (f"🏷️ {e(n['kick'])}\n" if n["kick"] else "") +
                       f"⚽ <b>{e(n['title'])}</b>\n\n👉 <a href=\"{e(n['link'])}\">Leggi l'articolo</a>")
            seen.insert(0, nid)
    state["news_seen"] = seen[:300]


def tg(method, **params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def find_chat_id():
    """Cerca il canale tra gli ultimi messaggi visti dal bot (serve un post nel canale dopo aver aggiunto il bot)."""
    res = tg("getUpdates", allowed_updates=json.dumps(["message", "channel_post", "edited_channel_post", "my_chat_member"]))
    for u in reversed(res.get("result", [])):
        for k in ("channel_post", "edited_channel_post", "my_chat_member", "message"):
            chat = (u.get(k) or {}).get("chat")
            if chat and chat.get("type") == "channel":
                return str(chat["id"]), chat.get("title", "")
    print("Aggiornamenti visti dal bot:", [list(u.keys()) for u in res.get("result", [])])
    return "", ""


def send(chat, text):
    tg("sendMessage", chat_id=chat, text=text, parse_mode="HTML", disable_web_page_preview="true")
    time.sleep(1)


def e(s):
    return html.escape(s or "", quote=False)


def card(x, head):
    lines = [f"<b>{head}</b>", f"⚽ <b>{e(x['teams'])}</b>"]
    if x["info"]:
        lines.append(f"📅 {e(x['info'])}")
    if x["ctas"]:
        lines.append("🏷️ " + e(" · ".join(x["ctas"])))
    if x["sale_text"]:
        lines.append("\n" + e(x["sale_text"][:500]) + ("…" if len(x["sale_text"]) > 500 else ""))
    lines.append(f"\n👉 <a href=\"{e(x['link'] or URL)}\">Vai ai biglietti</a>")
    return "\n".join(lines)


def is_open(ctas):
    return any(re.search(r"acquista|vendita libera|compra", c, re.I) for c in ctas)


def is_sold(ctas):
    return any(re.search(r"sold out|esaurit", c, re.I) for c in ctas)


def main():
    state = {}
    if os.path.exists(STATE):
        with open(STATE) as f:
            state = json.load(f)
    if not TOKEN:
        sys.exit("Manca il segreto TELEGRAM_TOKEN")
    chat = CHAT or state.get("chat_id", "")
    if not chat:
        chat, title = find_chat_id()
        if not chat:
            sys.exit("Canale non trovato: aggiungi il bot come amministratore del canale e scrivi un messaggio nel canale, poi rilancia.")
        state["chat_id"] = chat
        print("Canale trovato:", title, chat)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        items = parse(fetch(URL))
    except Exception as ex:  # rete o pagina giu'
        items, err = {}, str(ex)
    else:
        err = "" if items else "nessuna partita trovata nella pagina"

    if err:
        state["fail"] = state.get("fail", 0) + 1
        print("Errore:", err)
        if state["fail"] == 12:  # circa un'ora di errori di fila (un controllo ogni 5 minuti): avvisa una volta sola
            send(chat, "⚠️ <b>Monitor biglietti</b>\nNon riesco a leggere la pagina biglietti della Roma da circa un'ora. "
                       f"Controlla direttamente: {e(URL)}\n<i>({e(err[:150])})</i>")
    else:
        if state.get("fail", 0) >= 12:
            send(chat, "✅ <b>Monitor biglietti</b>\nLa pagina dei biglietti è di nuovo leggibile.")
        state["fail"] = 0
        old = state.get("items")
        if old is None:  # primo avvio: niente raffica di messaggi, solo un riepilogo
            elenco = "\n".join(f"• {e(x['teams'])} — {e(x['info'][:40])}" + (" 🎟️" if is_open(x["ctas"]) else "") +
                               (" 🔴 sold out" if is_sold(x["ctas"]) else "") for x in items.values())
            send(chat, "✅ <b>Monitor biglietti attivo</b>\nDa ora vi avviso quando si apre una vendita o cambiano le "
                       f"modalità di acquisto per le partite della Roma.\n\n<b>Partite in elenco ora:</b>\n{elenco}\n\n"
                       f"🎟️ = biglietti in vendita\n👉 <a href=\"{URL}\">Pagina biglietti</a>")
        else:
            for k, x in items.items():
                o = old.get(k)
                if not o:
                    send(chat, card(x, "🆕 Nuova partita nella pagina biglietti"))
                elif is_open(x["ctas"]) and not is_open(o["ctas"]):
                    send(chat, card(x, "🎟️ BIGLIETTI IN VENDITA"))
                elif is_sold(x["ctas"]) and not is_sold(o["ctas"]):
                    send(chat, card(x, "🔴 SOLD OUT"))
                elif x["sale_hash"] != o.get("sale_hash") and x["sale_text"]:
                    send(chat, card(x, "📢 Nuove modalità di vendita"))
                elif x["ctas"] != o.get("ctas"):
                    send(chat, card(x, "🔄 Aggiornamento vendita"))
        state["items"] = items
        state["last_ok"] = today
    check_news(state, chat)

    with open(STATE, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
