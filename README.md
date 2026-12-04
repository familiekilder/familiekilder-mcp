# familiekilder-mcp

[![Kontroll](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml/badge.svg)](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml)

En MCP-server som lar Claude eller ChatGPT (Codex) lese beskjeder, aktiviteter og vedlegg fra skole, barnehage og fritidsaktiviteter.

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
3. **Svaret:** det serveren henter, sendes til AI-leverandøren du bruker (Anthropic eller OpenAI) som en del av samtalen, og assistenten svarer deg.

Vil du bruke Claude eller ChatGPT i nettleseren eller på mobilen, må serveren kjøre der assistenten kan nå den over nettet, for eksempel på [din egen server hos Fly.io](docs/alltid-pa.md). Da flyttes innloggingene dit. Fly.io-oppsettet er en prøveordning og koster litt. Mer om valgene bak: [arkitektur](docs/arkitektur.md).

## Kom i gang

**[Installer nå](https://familiekilder.github.io/familiekilder-mcp/oppsett/)**

Enlinjesinstallasjonen henter siste kode fra `main` og åpner oppsettssiden på GitHub Pages, som styrer den lokale veiviseren og tar imot Hoopit-tokenet. Vil du heller se gjennom koden lokalt og unngå GitHub Pages, se [granskingsveiledningen i SECURITY.md](SECURITY.md#granske-koden-selv) (og [oppsettsveiledningen](docs/kom-i-gang.md) eller [agentoppsett](docs/agentoppsett.md)).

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

- Bare lesing: kan ikke sende, svare eller melde på (se [funksjonsmatrisen](docs/service-capabilities.md); intern skrivekode i biblioteket er alltid slått av i `familiekilder-mcp`, se [SECURITY.md](SECURITY.md)).
- Du kjører serveren selv, lokalt eller på [Fly.io](docs/alltid-pa.md) (prøveordning, der innloggingene flyttes til din egen vert).
- Alle koblinger unntatt [Hoopit](docs/hoopit-ingestion.md) er uoffisielle: programmet utgir seg for å være leverandørens app og kan slutte å virke eller stride mot brukervilkår.
- Et tomt svar beviser ikke at ingen beskjed finnes – se [funksjonsmatrisen](docs/service-capabilities.md) for hva som er bekreftet per tjeneste.

## Personvern

- Meldinger, navn og vedlegg om egne og andres barn sendes til AI-leverandøren du kobler til (for eksempel Anthropic eller OpenAI). Sjekk selv leverandørens innstillinger for lagring og modelltrening.
- Kildeinnhold kommer fra andre foreldre, lærere og trenere og merkes som ubetrodd data. Prompt injection kan likevel påvirke assistenten hvis den også har verktøy for e-post, kalender eller lokal fil- og terminaltilgang (for eksempel Claude Code eller Codex under samme brukerkonto).
- Innloggingstokens ligger ukryptert i tilgangsbegrensede filer under `.private/` på maskinen din. Leste meldinger og vedlegg kan mellomlagres lokalt i opptil sju dager ([mellomlagring](docs/read-cache.md)), og vedlegg tolkes lokalt uten egen sandkasse ([SECURITY.md](SECURITY.md)).
- Ved vanlig innlogging henter ikke programmet BankID-passordet ditt — du skriver det selv i nettleservinduet. Den valgfrie passordhjelperen er av som standard og bør stå av; slås den på, lagres passordet i nøkkelringen og kan fylles inn og sendes automatisk (vurder mot BankIDs vilkår).

## Hvorfor åpen kildekode

Så vidt vi vet finnes det ikke noe offentlig Vigilo API, Skolemelding API, Spond API, IST Home API eller Flyt API for foreldre. En åpen og uoffisiell kobling gjør det mulig for alle å granske koden som håndterer innlogginger og personopplysninger, i stedet for at hver enkelt lager sitt eget skript. Målet er at tjenestene selv tilbyr foreldre skikkelig innlogging og datautveksling. Har du laget din egen løsning eller vil [bidra](CONTRIBUTING.md), er du velkommen.

## Vil du granske koden selv?

Klon repoet lokalt, kontroller hvilken commit du står på og se gjennom koden før du installerer — eller la en lokal kodeagent gå gjennom den. Steg-for-steg oppskrift, viktige filer og forbehold om lokalt oppsett står i [SECURITY.md](SECURITY.md#granske-koden-selv).

[Hva tjenestene støtter](docs/service-capabilities.md) · [Arkitektur](docs/arkitektur.md) · [Sikkerhet](SECURITY.md) · [Apache-2.0](LICENSE)
