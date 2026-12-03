# Feilsøking og særtilfeller

Her ligger detaljer og særtilfeller som er flyttet ut fra
[oppsettsveiledningen](kom-i-gang.md).

## Hva som er prøvd

- **Mac med Brave:** prøvd med ekte innlogging hos tjenestene.
- **Chrome og Edge på Mac, og alle tre nettleserne på Windows og Linux:** prøvd
  maskinelt mot lokale testsider (installasjon, veiviser, MCP-server, nettleser
  og nøkkelring), ikke med ekte innlogging ennå. Se
  [Prøve på Windows eller Linux](prove-pa-windows-og-linux.md).
- **Fast oppsettsside (`https://familiekilder.github.io/familiekilder-mcp/oppsett/`):**
  prøvd uten synlig vindu med oppdiktet profil på Brave 156 / Chrome 157 (Mac),
  Brave 158 (Ubuntu) og Edge 158 / Chrome 158 (Windows). Ikke prøvd ennå: den
  synlige tillatelsesdialogen, Safari, Firefox, Edge på Mac, og ekte innlogging
  på Windows og Linux.

## Rask installasjon: omkjøring og eksisterende mapper

- Har du allerede oppsettssiden åpen med lokal tilgang, oppdager den åpne fanen
  serveren uten at et nytt nettleservindu åpnes.
- Kjører du installasjonskommandoen på nytt fra samme mappe senere, starter den
  veiviseren rett fra installasjonen den laget, uten å laste ned på nytt.
- Ligger det allerede en `familiekilder-mcp`-mappe der som skriptet ikke kjenner
  igjen, spør det før det kjører noe i den (`j` for å bekrefte, eller
  `FAMILIEKILDER_REUSE_EXISTING=1` uten terminal).

## Flagg til `familiekilder-mcp setup`

Kan også gis til `scripts/setup.py` og `scripts/setup`:

- `--local`: åpner den lokale veiviseren direkte (`http://127.0.0.1:28417`) i
  stedet for den faste oppsettssiden.
- `--no-open`: skriver adressene i terminalen uten å åpne nettleseren.
- `--port N`: binder til valgt lokal port `N` (1–65535); stopper med kode 1 hvis
  porten er opptatt. På en annen port enn `28417` åpnes den lokale veiviseren
  direkte.
- `--port 0`: velger en ledig port og åpner den lokale veiviseren direkte.

Kjører veiviseren allerede for samme datamappe og versjon, gjenbruker en ny
`setup`-kommando den kjørende prosessen. Er pakken oppdatert mens veiviseren
kjører, eller ber du om en annen `--port`, må du avslutte den kjørende
veiviseren først.

## Hva som overlever, og hva som må gjentas

- **Overlever:** Lagrede innlogginger og tokens, aktiverte tjenester, valgt
  nettleser, valgt Flyt-kommune og klientkoblinger.
- **Må gjentas:** En avbrutt innlogging må startes på nytt. Steg (1–3) og
  resultatet av **Kjør test** huskes ikke mellom kjøringer.

## Vanlige situasjoner med oppsettssiden

- **Avslått tillatelse i nettleseren.** Bruk lenken **Åpne veiviseren direkte**
  (`http://127.0.0.1:28417/`). Vil du at oppsettssiden skal koble til igjen,
  tillat tilgang til lokale apper i nettleserens nettstedsinnstillinger, last på
  nytt og klikk **Prøv igjen**.
- **Safari.** WebKit (sak 171934) blokkerer tilkobling fra HTTPS til
  `http://127.0.0.1` som blandet innhold. Åpne `http://127.0.0.1:28417/` direkte
  eller start med `familiekilder-mcp setup --local`.
- **Opptatt port.** Uten `--port` velger veiviseren automatisk en ledig port hvis
  `28417` er opptatt (på Windows prøves porten i opptil ti sekunder først) og
  skriver den lokale adressen i terminalen.
- **To profiler samtidig.** Bare én veiviser kan bruke port `28417`. Den andre
  profilen får en ledig port og egen adresse i terminalen; sjekk `Datamappe:` i
  bunnteksten.
- **Eldre installasjon uten fast port.** Bruk adressen som skrives i terminalen,
  eller oppdater pakken.
- **GitHub Pages utilgjengelig eller uten nett.** Veiviseren kjører lokalt; åpne
  `http://127.0.0.1:28417/` direkte eller kjør `familiekilder-mcp setup --local`.

## Hvor AI-klientene lagrer MCP-konfigurasjon

- **Claude Desktop:** `~/Library/Application Support/Claude/claude_desktop_config.json`
  (macOS), `%APPDATA%\Claude\claude_desktop_config.json` (Windows),
  `~/.config/Claude/claude_desktop_config.json` (Linux).
- **Claude Code:** `~/.claude.json` (alle systemer).
- **Lokal ChatGPT / Codex:** `~/.codex/config.toml` (alle systemer).

Konfigurasjoner som ikke kan leses sikkert, overskrives ikke. Har du valgt en
annen konfigurasjonsmappe for Claude Code eller Codex, legger du til serveren der
manuelt. En lokal konfigurasjon gir ikke vanlig ChatGPT-nettchat tilgang.

## Detaljer om forhåndssjekken (`doctor`)

- **macOS:** sjekker appstien og leser app- og utgiver-ID med `codesign -dv`.
  Gatekeeper (`spctl`) kjøres ved innlogging.
- **Windows:** sjekker programstien, lenker og skrivetilgang med lokale
  tilgangslister. Authenticode-signaturen sjekkes ved innlogging.
- **Linux:** sjekker pakkestien, eier, rettigheter og lenker i hele
  nettleserpakken lokalt.

På Mac og Windows står det «KANDIDAT» ved første aktuelle installasjon og
«UAVKLART» ved øvrige. Avslutningskoden er 1 ved en feil som blokkerer
innlogging.
