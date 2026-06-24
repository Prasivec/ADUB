# AD Name Builder — ADUB

**ADUB** (Active Directory Username Builder) is a pure Python command-line tool that generates Active Directory-style username lists from first-name and last-name combinations using common enterprise username schemas.

## What ADUB Does

ADUB reads person names from a file, comma-separated CLI input, or Cartesian first/last name ranges, then produces a plain text list of usernames—one per line—using schemas such as `first.last`, `flast`, `last_first`, and more. It normalizes Slovak/Czech and other Latin diacritics, deduplicates results while preserving order, and supports preview, filtering, and strict validation modes.

## Requirements

- Python **3.10+**
- No third-party runtime dependencies (standard library only)
- **pipx** recommended for installation on Linux (Ubuntu, Kali, Parrot OS)

## Supported Platforms

ADUB is developed and packaged for **Debian-family Linux**:

| Platform | Install tooling |
|----------|-----------------|
| Ubuntu | `apt` + `pipx` |
| Kali Linux | `apt` + `pipx` |
| Parrot OS | `apt` + `pipx` |

Windows and macOS are supported for development (`python adub.py`), but install scripts target Linux user environments.

## Installation (Linux)

ADUB uses **pipx** to install an isolated CLI without modifying system Python. Avoid `sudo pip install` on Debian-based systems.

### One-time prerequisites

```bash
sudo apt update
sudo apt install -y python3 python3-venv pipx
pipx ensurepath
```

Reopen your shell (or run `source ~/.bashrc` / `source ~/.zshrc`).

### Install from source

```bash
git clone <repository-url>
cd AD_Name_Builder
chmod +x install.sh uninstall.sh
./install.sh
```

`install.sh` will:

1. Use **pipx** when available (`pipx install --force .`)
2. Fall back to a manual `~/.local/bin/adub` wrapper if pipx is missing (with apt install hints)

### Verify installation

```bash
which adub
adub --version
adub --list-schemas
```

### Alternative install methods

| Method | Command | When to use |
|--------|---------|-------------|
| Install script (recommended) | `./install.sh` | Default on Ubuntu/Kali/Parrot |
| pipx direct | `pipx install --force .` | Same result, manual |
| Manual fallback | `./install.sh --manual` | pipx unavailable |
| Development (no install) | `python adub.py ...` | Working on the repo |

### Uninstall

```bash
./uninstall.sh
```

Or, if installed via pipx only:

```bash
pipx uninstall adub
```

## Quick Start

```bash
# After install
adub -i examples/names.txt

# From repo without install
python adub.py -i examples/names.txt
```

By default, usernames are written to `ad_users_list.txt` in the current working directory.

### Example files

Sample inputs are in [`examples/`](examples/):

- `examples/names.txt` — full-name file input
- `examples/firstnames.txt` / `examples/lastnames.txt` — range-mode token files

### Example Input File (`names.txt`)

```text
Jan Varga
Jozef Vajda
Peter Pan
```

Each line must contain exactly two tokens: `FIRST_NAME LAST_NAME`. Empty lines are ignored.

## Usage Examples

```bash
# File input with custom output
python adub.py -i names.txt -o output.txt

# Direct comma-separated names
python adub.py --names "Jan Varga,Jozef Vajda,Peter Pan"

# Cartesian range mode
python adub.py --firstnames "Jan,Peter" --lastnames "Varga,Kovac"

# Range mode (file-based and mixed sources)
python adub.py --firstnamesfile firstnames.txt --lastnames "Varga,Kovac"
python adub.py --firstnames "Jan,Peter" --lastnamesfile lastnames.txt
python adub.py --firstnamesfile firstnames.txt --lastnamesfile lastnames.txt

# Reverse name order (LAST_NAME FIRST_NAME)
python adub.py -i names.txt --reverse

# Select specific schemas
python adub.py -i names.txt --schema first.last,f.last,last.first

# Preview one record across schemas
python adub.py -i names.txt --preview

# List all supported schemas
python adub.py --list-schemas

# Legacy sAMAccountName length filter (20 characters)
python adub.py -i names.txt --max-length 20

# Strict parsing (fail on invalid records)
python adub.py -i names.txt --strict
```

## Input Modes

ADUB requires **exactly one** input strategy per run:

| Mode | Arguments | Description |
|------|-----------|-------------|
| File | `-i` / `--input` | One person per line as `FIRST_NAME LAST_NAME` |
| Direct names | `--names` | Comma-separated `FIRST_NAME LAST_NAME` items |
| Range | `--firstnames`/`--firstnamesfile` + `--lastnames`/`--lastnamesfile` | Cartesian product of inline and/or file-based lists |

Providing none or multiple input modes results in a clear error.

### File Format

Default line format:

```text
FIRST_NAME LAST_NAME
```

- Middle names and multi-word surnames are **not** supported.
- Empty lines are ignored.
- Invalid lines are skipped with a warning unless `--strict` is used.

### `--reverse`

When `--reverse` is set, each record is interpreted as `LAST_NAME FIRST_NAME`:

```text
Varga Jan
Vajda Jozef
```

`--reverse` applies to file input and `--names` mode. It is **not** supported with range mode and will produce an error.

### Range Mode (Cartesian Product)

```bash
python adub.py --firstnames "Jan,Peter" --lastnames "Varga,Kovac"
```

Generates all combinations:

- Jan Varga
- Jan Kovac
- Peter Varga
- Peter Kovac

#### Range Mode Files

You can provide first names and/or last names from files using:

- `--firstnamesfile FIRSTNAMES_FILE`
- `--lastnamesfile LASTNAMES_FILE`

Each file is plain text with **one token per valid line**:

```text
Jan
Peter
Mária
Štefan
```

Empty lines are ignored. Lines containing more than one token are skipped with a warning by default.
With `--strict`, the first invalid line fails the run with a clear error message.

You can mix inline and file sources (still Cartesian):

```bash
python adub.py --firstnamesfile firstnames.txt --lastnames "Varga,Kovac"
python adub.py --firstnames "Jan,Peter" --lastnamesfile lastnames.txt
python adub.py --firstnamesfile firstnames.txt --lastnamesfile lastnames.txt
```

Only one first-name source and one last-name source may be selected at once:

- first names: `--firstnames` **or** `--firstnamesfile`
- last names: `--lastnames` **or** `--lastnamesfile`

## Output

- Output is a plain text file with **one username per line**.
- Default output file: `ad_users_list.txt`
- Override with `-o` / `--output`
- No CSV, custom separators, or audit metadata

After a successful run, ADUB prints a summary including:

- Number of name records processed
- Usernames generated before deduplication
- Unique usernames written
- Output file path
- Count of usernames skipped due to `--max-length` (if applicable)

Exact duplicate usernames are removed automatically while preserving generation order.

## Supported Schemas

Use `--list-schemas` to print this list with examples at runtime.

| Schema | Example (`Jan Varga`) |
|--------|------------------------|
| `first.last` | `jan.varga` |
| `firstlast` | `janvarga` |
| `f.last` | `j.varga` |
| `flast` | `jvarga` |
| `first.l` | `jan.v` |
| `firstl` | `janv` |
| `last.first` | `varga.jan` |
| `lastf` | `vargaj` |
| `last.f` | `varga.j` |
| `f_last` | `j_varga` |
| `first_last` | `jan_varga` |
| `first-last` | `jan-varga` |
| `f-last` | `j-varga` |
| `last_f` | `varga_j` |
| `last_first` | `varga_jan` |
| `last-first` | `varga-jan` |
| `first-l` | `jan-v` |

### `--schema`

Provide a comma-separated list to generate only selected schemas:

```bash
python adub.py -i names.txt --schema first.last,f.last,last.first
```

If omitted, all supported schemas are used.

## Diacritic Normalization

ADUB normalizes Slovak/Czech and other Latin diacritics using the Python standard library (`unicodedata`) before username generation:

| Input | Normalized |
|-------|------------|
| Ján Varga | jan.varga |
| Jozef Černý | jozef.cerny |
| Mária Mokrá | maria.mokra |
| Štefan Žabka | stefan.zabka |
| Ľuboš Ťažký | lubos.tazky |

Non-alphanumeric characters (except `.`, `_`, `-`) are removed from generated usernames.

## Case Options

| Option | Behavior |
|--------|----------|
| *(default)* | Lowercase output |
| `--upper` | Uppercase output |
| `--preserve` | Preserve normalized input casing |

Active Directory usernames are generally case-insensitive; lowercase is the recommended default.

`--upper` and `--preserve` are mutually exclusive.

## Preview Mode

```bash
python adub.py -i names.txt --preview
```

Preview mode does **not** write an output file. It uses the first valid input record and prints one username per selected schema:

```text
Preview using: Jan Varga

first.last   -> jan.varga
firstlast    -> janvarga
f.last       -> j.varga
...
```

Use `--schema` to limit previewed schemas.

## `--max-length` and Legacy AD

```bash
python adub.py -i names.txt --max-length 20
```

Usernames longer than the specified length are **skipped** (not truncated). This is useful for legacy Active Directory environments where `sAMAccountName` historically had a 20-character limit. Skipped counts appear in the completion summary.

## Strict Mode

```bash
python adub.py -i names.txt --strict
```

By default, invalid records are skipped with warnings and processing continues. In strict mode, ADUB fails immediately on the first invalid record with a clear error message. Strict mode applies to file input and `--names` input.

## Development vs Installed Usage

| Context | Command |
|---------|---------|
| Installed CLI | `adub -i examples/names.txt` |
| Repo development | `python adub.py -i examples/names.txt` |
| Run tests | `python -m unittest discover -s tests` |

## Testing

Run the unit test suite with:

```bash
python -m unittest discover -s tests
```

Tests disable the startup banner via the `ADUB_NO_BANNER` environment variable.

## CLI Help

```bash
adub --help
# or from repo:
python adub.py --help
```

## License

This project is released under the [MIT License](LICENSE).
