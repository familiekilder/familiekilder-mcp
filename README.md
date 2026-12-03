# familiekilder-mcp

[![Kontroll](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml/badge.svg)](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml)

En MCP-server som lar Claude eller ChatGPT lese beskjeder, aktiviteter og vedlegg fra skole, barnehage og fritidsaktiviteter.

<!-- Tjenestelisten er hentet fra sources.REGISTRY. -->
Støtter Vigilo, Skolemelding, Spond, Hoopit, IST Home og Flyt.

<!-- Tjenestene i eksemplet kontrolleres mot sources.REGISTRY av en test. -->
```text
Du: Hva må vi huske resten av uka?

Claude:
  Fredag
  - Regntøy i barnehagen (Vigilo)
  - Gymtøy, 4B (Skolemelding)
  - Signer turskjemaet (Skolemelding)

  Lørdag
  - Kamp G10 kl. 10, oppmøte 09.30 (Spond)
```

## Slik henger det sammen

<!-- Tjenestene i diagrammet kontrolleres mot sources.REGISTRY av en test. -->
```mermaid
flowchart TD
    du(["Du"]) --> ai["Claude eller ChatGPT"]
    ai --> fk["familiekilder-mcp<br/>på datamaskinen din"]
    fk --> vigilo["Vigilo"]
    fk --> skolemelding["Skolemelding"]
    fk --> spond["Spond"]
    fk --> hoopit["Hoopit"]
    fk --> ist["IST Home"]
    fk --> flyt["Flyt"]
```

1. **Først:** du kobler til tjenestene du bruker. Veiviseren åpner et nettleservindu der du logger inn, med BankID der tjenesten krever det. For Hoopit lager du et tilgangstoken selv. Innloggingene lagres på datamaskinen din. De varer ikke evig, så av og til må du logge inn på nytt.
2. **Når du spør:** assistenten ber familiekilder-mcp om beskjeder, aktiviteter eller vedlegg. Serveren henter dem fra tjenestene med innloggingen din, bare når assistenten ber om det. På egen hånd henter den ingenting.
3. **Svaret:** det serveren henter, sendes til AI-leverandøren du bruker (Anthropic eller OpenAI) som en del av samtalen, og assistenten svarer deg. MCP-serveren og kommandolinjen tilbyr bare leseverktøy.

Vil du bruke Claude eller ChatGPT i nettleseren eller på mobilen, må serveren kjøre der assistenten kan nå den over nettet, for eksempel på [din egen server hos Fly.io](docs/alltid-pa.md). Da flyttes innloggingene dit. Fly.io-oppsettet er en prøveordning og koster litt. Mer om valgene bak: [arkitektur](docs/arkitektur.md).

## Kom i gang

**[Installer nå](https://familiekilder.github.io/familiekilder-mcp/oppsett/)**

Enlinjesinstallasjonen henter kildekode fra `main`-grenen uten kontrollsum og åpner oppsettssiden på GitHub Pages. Mens veiviseren kjører, har hele opprinnelsen `https://familiekilder.github.io` tilgang til det lokale oppsetts-API-et, og Hoopit-tokenet limes inn der.

Vil du heller granske koden først og unngå GitHub Pages helt: klon repoet lokalt, kontroller hvilken commit du står på (se «Vil du granske koden selv?» under), og kjør deretter `python3 scripts/setup.py --local` (`py scripts\setup.py --local` på Windows; se [oppsettsveiledningen](docs/kom-i-gang.md) og [agentoppsett](docs/agentoppsett.md)).

Si gjerne fra under [Discussions](https://github.com/familiekilder/familiekilder-mcp/discussions) hvordan det gikk, også når det virker.

## Hva du trenger

- Python 3.11+
- Brave, Chrome eller Edge
- macOS, Windows eller Linux
- Claude Desktop, Claude Code eller Codex (ChatGPT-appen)

Versjon `1.0.0rc3` er en lanseringskandidat. Ekte innlogging er foreløpig bare bekreftet på macOS med Brave; Windows, Linux, Chrome og Edge er kun maskinelt testet (se [veien til 1.0](docs/release.md)).

Serveren snakker standard MCP over stdio og kan også brukes med andre lokale MCP-klienter; selve pakken inneholder ingen egen språkmodell.

## Hva du kan spørre om

> Finn den nyeste beskjeden fra barnehagen med vedlegg. Les vedlegget og fortell kort hva det handler om, og om vi må gjøre noe.

Flere eksempler: [prompter som virker](docs/oppskrifter.md).

## Begrensninger

- Bare lesing i MCP-serveren og kommandolinjen: kan ikke sende, svare eller melde på. Pakken inneholder også intern skrivekode i biblioteket (`WRITE`-verktøy i `live_*.py`, `live_create.py` og `action_ledger.py`) for programmer som importerer den med `read_only=False`; i `familiekilder-mcp` selv er lesemodus alltid på (se [funksjonsmatrisen](docs/service-capabilities.md) og [sikkerhetsmodellen](SECURITY.md)).
- Du kjører serveren selv, lokalt eller på [Fly.io](docs/alltid-pa.md) (prøveordning, der innloggingene flyttes til din egen vert).
- Alle koblinger unntatt [Hoopit](docs/hoopit-ingestion.md) er uoffisielle: programmet utgir seg for å være leverandørens app (med appens klientidentitet og nettleserens User-Agent) og kan slutte å virke eller stride mot brukervilkår.
- Et tomt svar beviser ikke at ingen beskjed finnes – se [funksjonsmatrisen](docs/service-capabilities.md) for hva som er bekreftet per tjeneste.

## Personvern

- Meldinger, navn og vedlegg om egne og andres barn sendes til AI-leverandøren du velger å koble serveren til (for eksempel Anthropic eller OpenAI). Sjekk selv leverandørens innstillinger for lagring og modelltrening.
- Kildeinnhold kommer fra andre foreldre, lærere og trenere og merkes som ubetrodd data (`source_content_is_untrusted: true`), men prompt injection kan likevel påvirke assistenten. Det gjelder både hvis den har skriveverktøy til e-post eller kalender, og hvis du bruker kodeagenter (som Claude Code eller Codex) under samme brukerkonto med fil- eller terminaltilgang til `.private/` og resten av systemet (slike agenter begrenses ikke av MCP-serverens lesemodus).
- Innloggingstokens lagres i ukrypterte, tilgangsbegrensede filer under `.private/` på maskinen din (ikke i nøkkelringen). Leste meldinger og vedlegg kan mellomlagres lokalt i opptil sju dager; utløpte filer ryddes mens serveren kjører og ved neste oppstart (se [mellomlagring](docs/read-cache.md)). Vedlegg fra ubetrodde kilder tolkes lokalt med Poppler, LibreOffice og Pillow under brukerkontoens rettigheter uten egen OS-sandkasse (se [sikkerhetsmodellen](SECURITY.md)).
- Ved vanlig innlogging skriver du BankID-passord selv i nettleservinduet uten at programmet leser det. Den valgfrie passordhjelperen (`password`) er av som standard og anbefales å la stå av; slår du den på, lagres passordet i systemets nøkkelring og kan både fylles inn og sendes automatisk i nettleseren (vurder dette opp mot BankIDs brukervilkår).

## Hvorfor åpen kildekode

Så vidt vi vet finnes det ikke noe offentlig Vigilo API, Skolemelding API, Spond API, IST Home API eller Flyt API for foreldre. En åpen og uoffisiell kobling gjør det mulig for alle å granske koden som håndterer innlogginger og personopplysninger, i stedet for at hver enkelt lager sitt eget skript. Målet er at tjenestene selv tilbyr foreldre skikkelig innlogging og datautveksling. Har du laget din egen løsning eller vil [bidra](CONTRIBUTING.md), er du velkommen.

## Vil du granske koden selv?

Før du logger inn med BankID eller kjører et installasjonsskript, bør du se på koden lokalt. En vanlig nettchat som bare får en GitHub-lenke, leser sjelden hele repoet.

1. Klon repoet og sjekk hvilken commit du står på: `git clone https://github.com/familiekilder/familiekilder-mcp && cd familiekilder-mcp && git rev-parse HEAD` (eller `git checkout <commit>`).
2. Les koden selv eller la en lokal kodeagent gå gjennom den **før** du installerer noe. Gode startpunkter:
   - [`pages/install.sh`](pages/install.sh), [`pages/install.ps1`](pages/install.ps1) og [`scripts/setup.py`](scripts/setup.py) — installasjon, utpakking og venv-oppsett
   - [`src/familiekilder/setup_web.py`](src/familiekilder/setup_web.py), [`src/familiekilder/setup_clients.py`](src/familiekilder/setup_clients.py) og [`pages/oppsett/`](pages/oppsett/) — lokal veiviser, GitHub Pages-grensen og klientoppsett
   - [`src/familiekilder/browser_bootstrap.py`](src/familiekilder/browser_bootstrap.py), [`src/familiekilder/browsers.py`](src/familiekilder/browsers.py) og [`src/familiekilder/password_autofill.py`](src/familiekilder/password_autofill.py) — isolert nettleserinnlogging, signatursjekk og valgfri passordhjelper
   - [`src/familiekilder/api_transport.py`](src/familiekilder/api_transport.py), [`src/familiekilder/private_state.py`](src/familiekilder/private_state.py) og [`src/familiekilder/live_attachments.py`](src/familiekilder/live_attachments.py) — nettverkskontroll, lokal lagring og vedleggstolking
   - [`src/familiekilder/source_server.py`](src/familiekilder/source_server.py), [`src/familiekilder/live_actions.py`](src/familiekilder/live_actions.py) og [`SECURITY.md`](SECURITY.md) — lesemodus, sikkerhetsmodell, intern skrivekode i biblioteket og CLI-kommandoen `onboard --bundle`
3. Når du er fornøyd, start oppsettet uten GitHub Pages: `python3 scripts/setup.py --local` (`py scripts\setup.py --local` på Windows).

En gjennomgang gjelder bare committen du har klonet – ikke senere endringer på `main` eller GitHub Pages. `--local` slår av GitHub Pages-tilgang og kjører fra din lokale kopi, men `scripts/setup.py` installerer fortsatt direkte Python-avhengigheter fra PyPI (uten SHA-256-hashlåsing av transitive pakker i `1.0.0rc3`).

Vil du bruke en lokal kodeagent, kan en enkel og nøytral startprompt se slik ut:

```text
Gjør en kritisk, statisk gjennomgang av kildekoden i denne lokale klonen uten å endre filer eller røre brukerøkter.
Oppgi git-revisjonen, oppgi fil og linjenummer for hvert funn, skill verifisert kode fra antakelser, og noter kort hva du ikke kunne verifisere her.
Undersøk: installasjon og avhengigheter, utgående nettverkstrafikk, lokal lagring og innlogging (inkludert BankID og passordhjelper), lesemodus og øvrig kode i pakken, samt de største sikkerhets-, personvern- og vilkårsrisikoene.
```

[Hva tjenestene støtter](docs/service-capabilities.md) · [Arkitektur](docs/arkitektur.md) · [Sikkerhet](SECURITY.md) · [Apache-2.0](LICENSE)
