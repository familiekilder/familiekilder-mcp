# Kom i gang med familiekilder-mcp

[Tilbake til forsiden](../README.md).

Oppsettet krever Python 3.11+, Brave/Chrome/Edge og litt terminalbruk. PDF-lesing
krever Poppler (`pdftotext`, `pdftoppm`), og Word-dokumenter krever LibreOffice.
Mac med Brave er prøvd med ekte innlogging; Windows, Linux, Chrome og Edge er
foreløpig bare maskinelt testet ([detaljer og feilsøking](feilsoking.md)).

## Installere

### Rask installasjon

Kjør kommandoen i terminalen i en mappe du selv kontrollerer (for eksempel
hjemmemappen din). Den laster ned kildekoden til `./familiekilder-mcp`, setter
opp `.private/venv` og åpner veiviseren.

**macOS og Linux:**

```sh
s=$(curl -fsSL https://familiekilder.github.io/familiekilder-mcp/install.sh) && sh -c "$s"
```

**Windows (PowerShell):**

```powershell
irm https://familiekilder.github.io/familiekilder-mcp/install.ps1 | iex
```

Vil du lese skriptet først, ligger det på
[`install.sh`](https://familiekilder.github.io/familiekilder-mcp/install.sh) og
[`install.ps1`](https://familiekilder.github.io/familiekilder-mcp/install.ps1).
Se [feilsøking](feilsoking.md) for omkjøring, eksisterende mapper og
nettlesertillatelser.

## Oppsett i nettleseren

Kjør `familiekilder-mcp setup` hvis veiviseren ikke allerede er åpen. Den starter
lokalt på `http://127.0.0.1:28417` og åpner
`https://familiekilder.github.io/familiekilder-mcp/oppsett/`. Klikk **Koble til**
og **Tillat** hvis nettleseren spør om tilgang til lokale apper (vil du unngå
GitHub Pages, kjør `familiekilder-mcp setup --local`). Innlogginger og økter
lagres bare på din egen maskin.

1. **Koble til tjenester:** Velg «Logg inn» på tjenestene du bruker. Vigilo,
   Skolemelding, Spond og IST Home har innebygd appoppsett; Flyt spør om
   kommune; Hoopit bruker et personlig tilgangstoken du lager på
   [id.hoopit.io/security/access-tokens](https://id.hoopit.io/security/access-tokens/)
   (kryss av de to leseboksene under «Dine» – ikke «Svare på invitasjoner …» – og lim inn i veiviseren).
2. **Fullfør innloggingen:** BankID gjør du selv i det separate nettleservinduet.
   For Spond fortsetter veiviseren vanligvis av seg selv; hvis ikke, trykk
   «Jeg er logget inn».
3. **Koble til AI-klienten (steg 2):** Velg «Koble til» på Claude Desktop,
   Claude Code eller lokal ChatGPT / Codex. Veiviseren endrer bare oppføringen
   for `familiekilder-mcp`.
4. **Test og start på nytt:** Kjør testen i steg 3 (den henter ingen beskjeder)
   og start AI-klienten på nytt. I ChatGPT-appen velger du **Codex** og
   **This computer**.

**Avslutt** (eller Ctrl+C) lukker bare veiviseren. Lagrede innlogginger og
klientkoblinger beholdes, og AI-appen starter MCP-serveren selv ved bruk.

## Kom tilbake til oppsettet

Har veiviseren stoppet, kan du åpne den igjen uten å kjøre `pip` på nytt.

### Med kodeagent

Send beskjeden under til kodeagenten og trykk **Prøv igjen** på oppsettssiden:

> Åpne det eksisterende Familiekilder-oppsettet på denne maskinen igjen. Ikke installer på nytt, og ikke oppdater. Kjør i bakgrunnen, og la prosessen stå:
>
> macOS/Linux: `~/familiekilder-mcp/.private/venv/bin/python -I -m familiekilder setup --no-open`
>
> Windows (PowerShell): `& "$HOME\familiekilder-mcp\.private\venv\Scripts\python.exe" -I -m familiekilder setup --no-open`
>
> Brukte vi --root eller --profile sist, sett det samme før setup. Finnes ikke mappen eller miljøet, spør meg. Skriver kommandoen en annen adresse enn http://127.0.0.1:28417, gi meg den adressen. Foreslå gjerne oppdatering, men vent på svar.

### Åpne på nytt fra terminalen

Har du `familiekilder-mcp` i `PATH`, kjør `familiekilder-mcp setup`. Ellers:

**macOS og Linux:**

```sh
~/familiekilder-mcp/.private/venv/bin/python -I -m familiekilder setup --no-open
```

**Windows (PowerShell):**

```powershell
& "$HOME\familiekilder-mcp\.private\venv\Scripts\python.exe" -I -m familiekilder setup --no-open
```

Brukte du `--root MAPPE` eller `--profile NAVN` sist, må flagget stå **før**
`setup`. Fjern `--no-open` hvis nettleseren også skal åpnes. Flere flagg og
særtilfeller (Safari, avslått tillatelse, opptatt port) står i
[feilsøking](feilsoking.md).

### Last ned og installer

Foretrekker du manuell installasjon uten installasjonsskript: klon repoet med
`git clone https://github.com/familiekilder/familiekilder-mcp` (eller velg
**Code → Download ZIP** og pakk ut arkivet).

**macOS og Linux** (på Debian/Ubuntu trengs også `python3-venv`):

```sh
cd /sti/til/familiekilder-mcp
scripts/bootstrap-local-venv
export PATH="$PWD/.private/venv/bin:$PATH"
```

Kjør deretter `familiekilder-mcp setup` for å åpne veiviseren (legg til
`--local` hvis du vil unngå GitHub Pages).

**Windows (PowerShell):**

```powershell
cd C:\sti\til\familiekilder-mcp
py scripts\setup.py
$env:Path = "$PWD\.private\venv\Scripts;$env:Path"
```

### Kloning og lokalt oppsett uten GitHub Pages

Vil du granske en bestemt commit før installasjon og kjøre hele veiviseren
lokalt uten GitHub Pages:

**macOS og Linux:**

```sh
git clone https://github.com/familiekilder/familiekilder-mcp
cd familiekilder-mcp
python3 scripts/setup.py --local
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/familiekilder/familiekilder-mcp
cd familiekilder-mcp
py scripts\setup.py --local
```

### Hvor dataene ligger

Innlogginger, oppsett og mellomlager ligger i dataroten, utenfor koden:

| System | Standard datarot |
|---|---|
| macOS | `~/Library/Application Support/familiekilder-mcp` |
| Windows | `%LOCALAPPDATA%\familiekilder-mcp` |
| Linux | `~/.local/share/familiekilder-mcp`, eller `$XDG_DATA_HOME/familiekilder-mcp` |

`--root MAPPE` eller `FAMILIEKILDER_ROOT` velger en annen. Mappen `.private` er
låst til brukeren din (`0700`/`0600` på macOS/Linux, tilgangsliste på Windows) og
avvises hvis den eies av en annen bruker.

## Nettleseren

Innlogging åpner en isolert, midlertidig profil i Brave, Google Chrome eller
Microsoft Edge over en privat forbindelse (aldri en nettverksport), og sletter
profilen etterpå. Nettleseren må være installert fra leverandøren og kontrolleres
før hver start:

- **macOS:** i `/Applications` eller `~/Applications` (signatur og Gatekeeper).
- **Windows:** installert **for alle brukere** under `Program Files` eller
  `Program Files (x86)` (ikke under `AppData`).
- **Linux:** leverandørens egen `.deb`- eller `.rpm`-pakke under `/opt` (Snap,
  Flatpak og distribusjonens `chromium` støttes ikke; krever skrivebord med
  skjerm).

Uten valg brukes første godkjente av Brave, Chrome og Edge. Velg nettleser i
veiviseren eller med:

```sh
familiekilder-mcp browser            # vis installerte nettlesere og valget
familiekilder-mcp browser chrome     # bruk Chrome; også brave, edge eller auto
```

### Forhåndssjekk

```sh
familiekilder-mcp doctor           # rapport til skjermen
familiekilder-mcp doctor --json    # det samme som JSON
```

Kontrollerer lokalt nettlesere, nøkkelring, privat datamappe, AI-klienter og
aktiverte tjenester uten å inkludere hemmeligheter eller profilnavn. Se
[feilsøking](feilsoking.md#detaljer-om-forhåndssjekken-doctor) for detaljer per
system.

## Oppsett fra terminalen

Aktiver tjenester og logg inn uten veiviser (tjenester med appoppsett krever
enten første innlogging via veiviseren eller egen klientfil):

```sh
familiekilder-mcp configure spond                  # bare lesing
familiekilder-mcp configure hoopit --disable       # slå av igjen
familiekilder-mcp auth vigilo browser-login        # Vigilo, Skolemelding, IST Home, Flyt
familiekilder-mcp auth spond browser-bootstrap     # Spond
familiekilder-mcp auth hoopit token                # Hoopit (eller --stdin < fil)
```

Status og vedlikehold (uten å hente meldinger):

```sh
familiekilder-mcp connections               # alle tjenester
familiekilder-mcp auth spond status         # én tjeneste, uten nettverk
familiekilder-mcp auth spond refresh        # forny økten nå
familiekilder-mcp auth spond health         # levetidshistorikk
familiekilder-mcp auth spond logout
familiekilder-mcp mcp serve                 # start MCP-server over stdio
```

## Koble til agenten din

Oppgi den absolutte stien til kommandoen og argumentene `mcp serve`:

```sh
codex mcp add familiekilder-mcp -- /ABSOLUTT/STI/familiekilder-mcp/.private/venv/bin/familiekilder-mcp mcp serve
claude mcp add familiekilder-mcp -- /ABSOLUTT/STI/familiekilder-mcp/.private/venv/bin/familiekilder-mcp mcp serve
```

## Klientkonfigurasjon per tjeneste

Vigilo, Skolemelding, Spond og IST Home har innebygd appidentitet som veiviseren
legger inn automatisk; Flyt spør om kommune; Hoopit bruker personlig token. Se
[klientoppsett](klientoppsett.md). Egen klientfil (privat JSON, 0600) kan
importeres med:

```sh
familiekilder-mcp auth <tjeneste> configure --client-file FIL
```

## Valgfrie funksjoner og prøveordninger

Lokal stdio med standardprofil er det støttede oppsettet i 1.0
([lanseringsplanen](release.md)). Følgende er valgfritt eller prøveordninger:

- **Profiler og passordhjelper (valgfritt):** `--profile NAVN` gir isolert
  profil; `familiekilder-mcp password set bankid` lagrer passord i systemets
  nøkkelring (aldri i fil). Se [profiler og passord](personal-profiles.md).
- **Egen vert på Fly.io (prøveordning utenfor 1.0):** HTTP, OAuth, Fly.io og
  kryptert øktflytting er beskrevet i [alltid-på-oppsettet](alltid-pa.md).

## Dokumentasjon

| Dokument | Innhold |
|---|---|
| [Feilsøking og særtilfeller](feilsoking.md) | Safari, avslått tillatelse, opptatt port, klientfiler og hva som er prøvd |
| [Prøve på Windows eller Linux](prove-pa-windows-og-linux.md) | Hva du trenger, hva du skal se og hva som er prøvd |
| [Funksjonsmatrise](service-capabilities.md) | Lesing per tjeneste og grenser; intern kode for skriving er merket separat |
| [Fornyelse og levetid](auth-lifecycle.md) | Tokenfornyelse, lagring og hva som er målt |
| [Profiler og passord](personal-profiles.md) | Datarot, profiler og nøkkelring |
| [Mellomlagring](read-cache.md) | Cache, ferskhet og trafikkbudsjett |
| [Hoopit](hoopit-ingestion.md) | Token, kall, versjoner og grenser |
| [Flyt](flyt.md) | Kommunevalg, innlogging, ruter og grenser |
| [Trinnvis PDF-lesing](pdf-window-reading.md) | Vinduer, grenser og binding |
| [Legge til en ny tjeneste](adding-a-service.md) | Filer, kontrakter, registrering og tester |

## Hjelp og bidrag

Meld feil eller spørsmål under **Issues**. Oppgi kommando, feilmelding,
`familiekilder-mcp --version` og rapporten fra `familiekilder-mcp doctor` (del
aldri tokens, passord eller ekte beskjeder).

```sh
scripts/bootstrap-local-venv
scripts/test                          # alle testene
uvx ruff@0.17.4 check .
```
