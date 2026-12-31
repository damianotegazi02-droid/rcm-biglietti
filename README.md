# Monitor biglietti AS Roma – Roma Club Montefiascone

Ogni 10 minuti controlla https://www.asroma.com/it/biglietti/maschile e scrive nel
canale Telegram dei fondatori quando:

- compare una nuova partita nella pagina biglietti
- si apre la vendita (pulsante «Acquista biglietti» / «Vendita libera»)
- cambiano le modalità di vendita (nuova fase, prelazione, trasferta…)
- una partita va sold out
- esce nelle news della Roma (https://www.asroma.com/it/notizie) un articolo sui
  biglietti di una trasferta (settore ospiti)

## Segreti (Settings → Secrets and variables → Actions)

- `TELEGRAM_TOKEN`: il token del bot dato da @BotFather
- `TELEGRAM_CHAT_ID`: facoltativo. Se manca, il bot trova da solo il canale,
  purché sia amministratore del canale e nel canale ci sia almeno un messaggio
  scritto dopo averlo aggiunto.

## Comandi utili

- Actions → «Monitor biglietti AS Roma» → **Run workflow** per lanciarlo subito.
- Per ricominciare da zero (nuovo riepilogo nel canale) cancella `state.json`.
