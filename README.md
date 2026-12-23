# kohlr_AHB_i

<p align="center">
  <img src="kohlrahbi-image.png" alt="kohlrahbi-logo" width="512" height="512">
</p>

[![License: GPL](https://img.shields.io/badge/License-GPL-yellow.svg)](LICENSE)
![Python Versions (officially) supported](https://img.shields.io/pypi/pyversions/kohlrahbi.svg)
![Unittests status badge](https://github.com/Hochfrequenz/kohlrahbi/workflows/Unittests/badge.svg)
![Coverage status badge](https://github.com/Hochfrequenz/kohlrahbi/workflows/Coverage/badge.svg)
![Checks status badge](https://github.com/Hochfrequenz/kohlrahbi/workflows/checks/badge.svg)
![PyPI](https://img.shields.io/pypi/v/kohlrahbi)

Kohlr_AHB_i generates machine-readable files from AHB documents.
Kohlr_AHB_i's sister is [MIG_mose](https://github.com/Hochfrequenz/migmose).

If you'd like to create a nice diff view of AHBs in different versions, try [`ahlbatross`](https://github.com/Hochfrequenz/ahlbatross).

If you're looking for a tool to process the **official** BDEW XMLs for AHBs (available since 2024), checkout [fundamend](https://github.com/Hochfrequenz/xml-fundamend-python).

## Rationale

German utilities exchange data using [EDIFACT](https://en.wikipedia.org/wiki/EDIFACT); This is called market communication (mako).
The _Forum Datenformate_ of the BDEW publishes the technical regulations of the EDIFACT based market communication on [`edi-energy.de`](https://www.edi-energy.de/).
These rules are not stable but change twice a year (in theory) or few times per year (in reality).

Specific rules, which are binding for every German utility are kind of formalised in so called "**A**nwendungs**h**and**b**üchern" (AHB).
Those AHBs are basically long tables that describe:
> As a utility, if I want to exchange data about business process XYZ with a market partner, then I have to provide the following information: [...]

In total the regulations from these Anwendungshandbücher span several thousand pages.
And by pages, we really _mean_ pages.
EDIFACT communication is basically the API between German utilities for most of their B2B processes.
However, the technical specifications of this API are

* prose
* on DIN A4 pages.

The Anwendungshandbücher are the epitome of digitization with some good intentions.

Although the AHBs are publicly available as PDF or Word files on `edi-energy.de`, they are hardly accessible in a technical sense:

* You cannot automatically extract information from the AHBs.
* You cannot run automatic comparisons between different versions.
* You cannot automatically test your own API against the set of rules, described in the AHBs (as prose).
* You cannot view or visualize the information from the AHBs in any more intuitive or practical way, than the raw tables from the AHB files.
* ...any many more...

The root cause for all these inaccessibility is a technical one:
Information that are theoretically structured are published in an unstructured format (PDF or Word), which is not suited for technical specifications in IT.

Kohlr_AHB_i as a tool helps you to break those chains and access the AHBs as you'd expect it from technical specs: easy and automatically instead of with hours of mindless manual work.

**Kohlr_AHB_i takes the `.docx` files published by `edi-energy.de` as an input and returns truly machine-readable data in a variety of formats (JSON, CSV...) as a result.**

Hence, Kohlr_AHB_i is the key for unlocking any automation potential that is reliant on information hidden in the Anwendungshandbücher.

We're all hoping for the day of true digitization on which this repository will become obsolete.
**Update 2025**: Indeed the machine-readable (XML) MIGs and AHBs available in a paid BDEW subscription make lots of the kohlrahbi features obsolete 🎉.
Still, some issues remain:
  1. The XML AHBs do not contain an "Änderungshistorie" although with some work you could compute them from the XMLs (more of a ahlbatross feature)
  2. Kohlr_AHB_i generates the data model for the AHB Tabellen web application.

## Installation

Kohlr_AHB_i is a Python based tool.
Therefore you have to make sure, that Python is running on your machine.

We recommend to use virtual environments to keep your system clean.

Create a new virtual environment with

```bash
python -m venv .venv
```

The activation of the virtual environment depends on your used OS.

### Windows

```powershell
.venv\Scripts\activate
```

### MacOS/Linux

```zsh
source .venv/bin/activate
```

Finally, install the package with

```bash
pip install kohlrahbi
```

## Usage

Kohlrahbi is a command line tool. Run `kohlrahbi --help` to see all available commands.

```bash
kohlrahbi --help
```

### Commands overview

| Command                          | Description                                                  |
| -------------------------------- | ------------------------------------------------------------ |
| `kohlrahbi ahb`                  | Extract AHB tables from `.docx` files                        |
| `kohlrahbi conditions`           | Extract conditions and packages from `.docx` files           |
| `kohlrahbi linebreaks status`    | Show which AHB documents deviate from their line break decisions, and which line breaks have a decision |
| `kohlrahbi linebreaks decide`    | Let an AI model decide the undecided line breaks and store its decisions |
| `kohlrahbi context`              | Export the explanatory text around the AHB tables (for agents) |
| `kohlrahbi changehistory docx`   | Extract change histories from `.docx` files                  |
| `kohlrahbi changehistory bnetza` | Download documents from a BNetzA URL and extract change histories |

---

### `kohlrahbi ahb` — Extract AHB tables

> [!NOTE]
> This command requires a local clone of the [edi_energy_mirror](https://github.com/Hochfrequenz/edi_energy_mirror/) repository, which contains the `.docx` files of the AHBs.
> That repository is **private**, so cloning it requires a GitHub account with read access. Without it, the tests
> that read real AHB documents are skipped and the rest of the suite still runs.
> The folder structure should look like this:
> ```plaintext
> .
> ├── edi_energy_mirror
> └── kohlrahbi
> ```

Extract all AHB tables for a specific format version:

```bash
kohlrahbi ahb -eemp ../edi_energy_mirror/ --output-path ./output/ --file-type csv --format-version FV2310
```

Extract tables for specific Prüfidentifikatoren:

```bash
kohlrahbi ahb -eemp ../edi_energy_mirror/ --output-path ./output/ --file-type csv --pruefis 13002 --format-version FV2310
```

You can provide multiple `--pruefis` and multiple `--file-type` values:

```bash
kohlrahbi ahb -eemp ../edi_energy_mirror/ --output-path ./output/ \
  --file-type csv --file-type xlsx --file-type flatahb \
  --pruefis 13002 --pruefis 13003 --pruefis 13005 \
  --format-version FV2310
```

To remove old output files for Prüfidentifikatoren that no longer appear in the input, add `--clear-output-path`:

```bash
kohlrahbi ahb -eemp ../edi_energy_mirror/ --output-path ./output/ --file-type csv --format-version FV2310 --clear-output-path
```

---

### `kohlrahbi conditions` — Extract conditions and packages

> [!NOTE]
> This command also requires a local clone of the [edi_energy_mirror](https://github.com/Hochfrequenz/edi_energy_mirror/).

```bash
kohlrahbi conditions -eemp ../edi_energy_mirror/ --output-path ./output/ --format-version FV2310
```

This extracts all conditions and packages found in all AHBs (including the condition texts from package tables) within the `.docx` files. The output is saved per EDIFACT format as `conditions.json` and `packages.json`.

> [!NOTE]
> The conditions collected here may be more comprehensive than those collected via `kohlrahbi ahb`, because `conditions` uses a different extraction routine.

---

### `kohlrahbi linebreaks` — AI-assisted line break decisions

kohlrahbi reads the AHB documents with fixed rules. At a line break the rules are not enough.
A cell of an AHB document can hold hard line breaks, and a table row can end in the middle of a text.
kohlrahbi writes each text as running text, so each break becomes a space or nothing:
`Messlokationsänderu⏎ng` is one word, `in der⏎Rolle` are two.
No rule tells which one is right, and a wrong guess gives a faulty text like `Messlokationsänderu ng`.

An AI model can tell, because it reads the words.
But a model that runs during the extraction makes the output depend on the model: two runs can give two results, and nobody sees what the model changed.
So kohlrahbi asks the model in a step of its own and stores what the model decided:

1. `kohlrahbi linebreaks decide` asks a model about each undecided line break, once, and writes the answers to decisions files in this repository.
2. A person reviews the decisions files and commits them.
3. `kohlrahbi ahb` and `kohlrahbi conditions` read the decisions files. They never call a model, and they stop if a document has no up-to-date decisions file.

This gives three things:

* **The output is deterministic and reproducible.** The same documents and the same decisions files give the same output, on each machine and in each run. The extraction needs no model, no network and no API key.
* **Each correction is visible.** A decision is a line in a file under version control. You see it in a diff, review it and can change it by hand.
* **The model cannot make up text.** It answers with one letter per line break, space or join, and cannot change a character of a text.

Line breaks occur in three kinds of texts:

| Kind | Where it stands in the AHB table | Where it goes |
| ---- | -------------------------------- | ------------- |
| condition | the column "Bedingung" | `conditions.json` and the conditions of the AHB tables |
| name | the columns "Codes und Qualifier" and "Beschreibung", e.g. `Nachrichten-⏎Referenznummer` | `name` in the flat AHB |
| section name | the free text of the column "EDIFACT Struktur", e.g. `Sendungspositionseinzelhei⏎ten` | `section_name` in the flat AHB |

Only the documents with the older table layout have line breaks in names: there each line of a name is a paragraph of its own.
In the nested layout of the newer documents a name is one paragraph.

The decisions are data.
`src/kohlrahbi/linebreaks/decisions/` holds one file for each version of an AHB document, with the name of the document and its SHA-256.
`kohlrahbi conditions` and `kohlrahbi ahb` apply the decisions of the file that matches the document, so a condition has the same text in the `conditions.json` and in the AHB tables.
A decision for a condition holds for this condition. A decision for a name or a section name holds for the whole document, because the same name stands in many tables:

```json
{
 "document": "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.docx",
 "sha256": "…",
 "conditions": {"IFTSTA": {"155": {"join": ["Use-⏎Cases"], "space": ["im⏎Rahmen"]}}},
 "names": {"join": ["Nachrichten-⏎Referenznummer"], "space": ["Multimodaler⏎Statusbericht"]},
 "section_names": {"join": ["Sendungspositionseinzelhei⏎ten"], "space": ["geplanten⏎Leistungsbeginn"]}
}
```

`kohlrahbi ahb` and `kohlrahbi conditions` need the decisions of each document that they read.
If the decisions file of one of these documents is missing, outdated or incomplete (see the states below), they name the documents and stop with exit code 1, before they read a document or write a file.
Run `kohlrahbi linebreaks decide` for these documents first.

Only a line break that an up-to-date file does not know gets a default:
it becomes a space; only a row break after a hyphen in a condition joins.
`status --recheck` finds these line breaks, see below.

```bash
kohlrahbi linebreaks status -eemp ../edi_energy_mirror/
kohlrahbi linebreaks decide -eemp ../edi_energy_mirror/ --model claude-agent:claude-opus-5-5
```

`status` reports and writes no file. `decide` is the only command that writes the decisions files.
Both take the documents of all format versions of the mirror, or of the ones you give with `--format-version` (once for each format version).

`status` compares the SHA-256 of each AHB document with its decisions file and lists the documents that deviate.
It reads no document, so it takes seconds:

| State of the decisions file | Meaning |
| --------------------------- | ------- |
| up to date | the file has the SHA-256 of the document, and the run that wrote it left no line break undecided |
| missing | the document has no decisions file, e.g. a new version in the mirror |
| outdated | the file has another SHA-256: the document changed under the same name |
| incomplete | the file has the SHA-256 of the document, but states undecided line breaks (`"undecided": 12`): a run was stopped, or texts got no answer that fits |

With `--fail-on-deviation` it exits with code 1 if a document deviates, e.g. in a CI job after an update of the mirror.

`decide` reads the documents that deviate, decides each undecided line break and writes the decisions files. It skips a document whose file is up to date.
A new version of a document starts without decisions. If the file of another version of the same document has a decision for the same text and the same line break, `decide` carries it over.
It asks a model for the line breaks that are left.
An answer that does not fit its text is rejected, and `decide` asks for this text again, in a request of its own.
If no answer fits after three rounds, or a round brings no new answer, the line breaks of the text stay undecided and the file stays incomplete.
A document without a line break gets a file too, so the next run does not read it again.
An outdated file is replaced; the decisions that still fit the changed document are carried over.
`decide` lists the files that it changed. Review the joins in them before you commit them.

#### Read every document with `--recheck`

The SHA-256 tells that a document did not change. It does not tell that its decisions are complete.
After a change of the code that reads the documents, kohlrahbi can find line breaks in a document that its decisions file does not know: the file still looks up to date.
The same holds for a file that you changed by hand.
Only a read of the document finds these line breaks, so both commands have the option `--recheck`:

```bash
kohlrahbi linebreaks status -eemp ../edi_energy_mirror/ --format-version FV2610 --recheck
kohlrahbi linebreaks decide -eemp ../edi_energy_mirror/ --format-version FV2610 --recheck --model claude-agent:claude-opus-5-5
```

`status --recheck` reads every document. It lists the decided and undecided line breaks of each document, for each kind of text, and takes the state of a decisions file from the line breaks that the document has now.
A decision records that a line break was checked, so most decisions agree with the default. The column "Differs from default" counts the ones that change a text.
With `--fail-on-undecided` it exits with code 1 if a line break is undecided; this option reads every document too.
`decide --recheck` reads every document and decides the line breaks that it finds. A file whose decisions are complete stays as it is.

Run `status --fail-on-undecided` before a release and after each change of the code that reads the documents.
The run without `--recheck` is the fast check for new and changed documents; the read is the check that counts.

`--model` takes the name of a [Pydantic AI](https://ai.pydantic.dev/) model. The part before the colon selects the provider:

| Value | Model | Needs |
| ----- | ----- | ----- |
| `claude-agent:<model>` | a Claude model on your own Claude subscription, e.g. `claude-agent:claude-opus-5-5` | a subscription that includes [Claude Code](https://code.claude.com/docs) and a login with `claude auth login`; no API key |
| `<provider>:<model>` | a model of another provider, e.g. `anthropic:claude-opus-5-5`, `openai:gpt-5`, `ollama:llama3.3` | the credentials of the provider |

kohlrahbi does not choose the provider for you.
The extra `ai` installs Pydantic AI without the package of a provider; install the one of your model with it:

```bash
pip install "kohlrahbi[ai]" "pydantic-ai-slim[claude-agent]"   # or [anthropic], [openai], [google], ...; Ollama uses [openai]
pip install "kohlrahbi[ai]" pydantic-ai                         # all providers
```

`claude-agent` is for your own use: each person who runs `decide` with it uses their own subscription.

If the package is missing, `decide` names the one to install.

---

### `kohlrahbi context` — Export the explanatory text around the AHB tables

> [!NOTE]
> This command also requires a local clone of the [edi_energy_mirror](https://github.com/Hochfrequenz/edi_energy_mirror/).

```bash
kohlrahbi context -eemp ../edi_energy_mirror/ --output-path ./output/ --format-version FV2610
```

The other commands only read tables; the text between them (rules like _"ist im BGM-Segment DE1001 der Qualifier Z41
zu verwenden"_, the description of each use case, small tables of communication partners, …) is skipped. This command
exports exactly that skipped text as a separate **context layer**, e.g. for agents and MCP servers:

* **Structured layer** (unchanged): `flatahb`/`csv`/`xlsx`, `conditions.json`, `packages.json`, change histories.
* **Context layer** (new): unstructured text only. It never repeats structured facts; it _points_ to them with
  **anchors**, i.e. the keys of the structured layer.

Everything outside the AHB tables, the package table and the change history is exported, split into **passages** (one
per section, up to the next heading or AHB table). The title page and the disclaimer are skipped. Lists become `- `
items, small tables become Markdown tables.

Each anchor has a `kind`, a `value` and a `source` that tells how reliable it is:

| `kind`               | example `value` | found in the text as                       |
| -------------------- | --------------- | ------------------------------------------ |
| `pruefidentifikator` | `13017`         | see `source` below                         |
| `segment_group`      | `SG10`          | `SG10`, `SG 10`                            |
| `segment`            | `DTM+163`       | `DTM+163`, `BGM-Segment` (→ `BGM`)         |
| `data_element`       | `DE1001`        | `DE1001`, `DE 1001`, `Datenelement 1001`   |
| `code`               | `Z41`           | `Qualifier Z41`, `Code Z41`                |
| `condition`          | `492`           | `[492]`                                    |
| `package`            | `1P`            | `[1P0..1]`                                 |
| `ebd`                | `E_0623`        | `E_0623`                                   |

| `source`           | meaning (strongest first)                                                                       |
| ------------------ | ----------------------------------------------------------------------------------------------- |
| `explicit`         | the passage says it describes the Prüfi: `Tabellenspalte = … 13017`, `… Prüfidentifikator: 13025` |
| `table_in_section` | the passage is in the same section as the AHB table of the Prüfi                                |
| `section_scope`    | an `explicit` passage of an enclosing section names the Prüfi                                    |
| `mention`          | the key is just mentioned (Prüfis only if they are known Prüfidentifikatoren)                   |

The output is saved per EDIFACT format next to the other exports:

```plaintext
output/
├── context_schemas/                 # JSON schemas of both file types
│   ├── context_document.schema.json
│   └── pruefi_context.schema.json
└── MSCONS/
    ├── flatahb/13017.json           # structured layer (kohlrahbi ahb)
    └── context/                     # context layer (kohlrahbi context)
        ├── AHB_MSCONS_3.2_….json    # all passages of the document
        └── pruefi/13017.json        # only the passages with an anchor to 13017
```

`MSCONS/context/pruefi/13019.json` of FV2610 (shortened):

```json
{
  "layer": "context",
  "pruefidentifikator": "13019",
  "edifact_format": "MSCONS",
  "format_version": "FV2610",
  "source_file": "AHB_MSCONS_3.2_20261001_99991231_20261001_ooox_12173.docx",
  "passages": [
    {
      "id": "AHB_MSCONS_3.2_20261001_99991231_20261001_ooox_12173:0014",
      "order": 14,
      "heading_path": ["Zählerstände und Energiemengen", "Übertragung von Zählerständen und Energiemengen Strom", "Übertragung von Energiemengen Strom"],
      "text": "Tabellenspalte = Energiemenge (Strom) 13019\n\nDieser Anwendungsfall dient zur Übertragung von Energiemengen im Falle: …",
      "contains_table": true,
      "anchors": [
        { "kind": "pruefidentifikator", "value": "13019", "source": "explicit" },
        { "kind": "segment", "value": "BGM", "source": "mention" },
        { "kind": "data_element", "value": "DE1001", "source": "mention" },
        { "kind": "code", "value": "Z41", "source": "mention" }
      ]
    }
  ]
}
```

A `pruefi/<pruefi>.json` file is written for every Prüfi of the document, even if no passage refers to it (then
`passages` is empty), so a consumer can tell "no explanatory text" apart from "not exported".

---

### `kohlrahbi changehistory` — Extract change histories

The `changehistory` command has two subcommands depending on your data source.

#### `kohlrahbi changehistory docx` — From `.docx` files

> [!NOTE]
> This command requires a local clone of the [edi_energy_mirror](https://github.com/Hochfrequenz/edi_energy_mirror/).

Extract the change histories for one format version:

```bash
kohlrahbi changehistory docx -eemp ../edi_energy_mirror/ --output-path ./output/ --format-version FV2310
```

`--output-path` defaults to `./output`, so you can leave it out. Add `-v`/`--verbose` for detailed
logging and `-y`/`--assume-yes` to skip the interactive confirmation (handy in scripts and CI):

```bash
kohlrahbi changehistory docx -eemp ../edi_energy_mirror/ --format-version FV2310 --assume-yes --verbose
```

All extracted change histories are written to a single, timestamped
`<output-path>/<timestamp>_change_histories.xlsx` file, with one sheet per document. On completion a
summary reports how many files were processed and which ones contained no change history table.

#### `kohlrahbi changehistory bnetza` — From BNetzA documents

Downloads all linked documents from a BNetzA "Mitteilung" URL, extracts the change history
(`Änderungshistorie`) tables, and writes one Excel sheet per document.

It handles every document the page links, not just PDFs: newer pages serve most EDIFACT
documents as `.html`-named downloads (whose body is actually a PDF) and some as Office files.
Each file's real type is detected from its content, so nothing is skipped because of its URL
extension.

> [!TIP]
> The `--url` is a BNetzA "Mitteilung Nr. XX" page from the
> [Mitteilungen zu Datenformaten](https://www.bundesnetzagentur.de/DE/Beschlusskammern/BK06/BK6_83_Zug_Mess/835_mitteilungen_datenformate/mitteilungen_datenformate_node.html)
> overview. Open the Mitteilung you are interested in and copy its page URL.

Extract the change histories for a Mitteilung (documents and Excel go to `./output/`):

```bash
kohlrahbi changehistory bnetza \
  --url "https://www.bundesnetzagentur.de/DE/Beschlusskammern/BK06/BK6_83_Zug_Mess/835_mitteilungen_datenformate/Mitteilung_55/Mitteilung_Nr_55.html" \
  --output-path ./output/
```

`--output-path` defaults to `./output`, so a minimal invocation is just the URL. Add `-v`/`--verbose`
to see each download and extraction as it happens:

```bash
kohlrahbi changehistory bnetza \
  --url "https://www.bundesnetzagentur.de/DE/Beschlusskammern/BK06/BK6_83_Zug_Mess/835_mitteilungen_datenformate/Mitteilung_55/Mitteilung_Nr_55.html" \
  --verbose
```

The downloaded documents are saved to `<output-path>/pdfs/` and the resulting Excel file to
`<output-path>/change_history.xlsx`. On completion a summary reports how many links were found,
how many documents were downloaded (by type), how many sheets were written, and which documents
contained no change history. Re-running against the same output path reuses already-downloaded
documents (reported as `cached`).

## `.docx` Data Sources

Kohlr_AHB_i internally relies on a [specific naming schema](https://github.com/Hochfrequenz/kohlrahbi/blob/22a78dc076c7d5f9248cb9e8707b0cc14a2981d3/src/kohlrahbi/read_functions.py#L57) of the `.docx` files in which the file name holds information about the edifact format and validity period of the AHBs contained within the file.
The easiest way to be compliant with this naming schema is to clone our [edi_energy_mirror](https://github.com/Hochfrequenz/edi_energy_mirror/) repository to your localhost.

## Results

There is a kohlr_AHB_i based CI pipeline from the edi_energy_mirror mentioned above to the repository [machine-readable_anwendungshandbuecher](https://github.com/Hochfrequenz/machine-readable_anwendungshandbuecher) where you can find scraped AHBs as JSON, CSV or Excel files.

## Workflow

```mermaid
flowchart TB
    S[Start] --> RD[Read docx]
    RD --> RPT[Read all paragraphs <br> and tables]
    RPT --> I[Start iterating]
    I --> NI[Read next item]
    %% check for text paragraph %%
    NI --> CTP{Text Paragraph?}
    CTP -- Yes --> NI
    CTP -- No --> CCST{Is item just<br>Chapter or Section Title?}
    CCST -- Yes --> CTAenderunghistorie{Is Chapter Title<br>'Änderungshistorie'?}
    CTAenderunghistorie -- Yes --> EXPORT[Export Extract]
    CCST -- No --> CT{Is item a table<br>with prüfis?}
    CT -- Yes --> Extract[Create Extract]
```

## AHB page number per Format

The following table shows the page number of the AHBs for each format of the format version FV2310.

| Format       | Page number | Hint                                                |     |
| ------------ | ----------- | --------------------------------------------------- | --- |
| UTILMD Strom | 1064        |                                                     |     |
| UTILMD Gas   | 345         |                                                     |     |
| REQOTE       | 264         | together with QUOTES, ORDERS, ORDRSP, ORDCHG        |     |
| QUOTES       | 264         | together with REQOTE, ORDERS, ORDRSP, ORDCHG        |     |
| ORDRSP       | 264         | together with REQOTE, QUOTES, ORDERS, ORDCHG        |     |
| ORDERS       | 264         | together with REQOTE, QUOTES, ORDRSP, ORDCHG        |     |
| ORDCHG       | 264         | together with REQOTE, QUOTES, ORDERS, ORDRSP        |     |
| MSCONS       | 164         |                                                     |     |
| UTILMD MaBis | 133         |                                                     |     |
| REMADV       | 91          | together with INVOIC                                |     |
| INVOIC       | 91          | together with REMADV                                |     |
| IFTSTA       | 82          |                                                     |     |
| CONTRL       | 72          | together with APERAK, contains no Prüfis            |     |
| APERAK       | 72          | together with CONTRL, contains no Prüfis            |     |
| PARTIN       | 69          |                                                     |     |
| UTILTS       | 34          |                                                     |     |
| ORDRSP       | 30          | together with ORDERS                                |     |
| ORDERS       | 30          | together with ORDRSP                                |     |
| PRICAT       | 25          |                                                     |     |
| COMDIS       | 10          | good test for tables which are above change history |     |

## Development

This project uses [uv](https://docs.astral.sh/uv/) to manage dependencies and the development environment.

### Setup

To set up the development environment, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and sync the dev dependency group.

```bash
uv sync --group dev
```

This creates a `.venv` and installs the package together with all development tools (tests, linting, type checking, formatting, spelling).

### Run tests, linters and other checks

```bash
uv run --group test pytest --cov kohlrahbi --cov-report term-missing --cov-fail-under 79
uv run --group lint ruff check src/kohlrahbi
uv run --group typecheck mypy src/kohlrahbi unittests --strict
uv run --group lint ruff format --check src/kohlrahbi unittests
uv run --group spelling codespell src/kohlrahbi README.md
```

See our [Python Template Repository](https://github.com/Hochfrequenz/python_template_repository#how-to-use-this-repository-on-your-machine) for detailed explanations.

## Contribute

You are very welcome to contribute to this template repository by opening a pull request against the main branch.

## Related Tools and Context

This repository is part of the [Hochfrequenz Libraries and Tools for a truly digitized market communication](https://github.com/Hochfrequenz/digital_market_communication/).
