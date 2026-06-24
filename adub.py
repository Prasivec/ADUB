#!/usr/bin/env python3
"""ADUB — Active Directory Username Builder.

Generates Active Directory-style username lists from first-name and last-name
combinations using common enterprise username schemas.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

__version__ = "1.0.0"
DEFAULT_OUTPUT_FILE = "ad_users_list.txt"

_SAFE_USERNAME_PATTERN = re.compile(r"[^a-zA-Z0-9._-]+")


@dataclass(frozen=True)
class NameRecord:
    """A parsed person record with first and last name parts."""

    first_name: str
    last_name: str


@dataclass
class GenerationResult:
    """Outcome of username generation for a batch of name records."""

    records_processed: int
    generated_before_dedup: int
    unique_usernames: list[str]
    skipped_too_long: int = 0


class ADUBError(Exception):
    """Base exception for expected ADUB failures."""


class ParseError(ADUBError):
    """Raised when input parsing fails in strict mode."""


class CLIValidationError(ADUBError):
    """Raised when CLI arguments are invalid."""


class NameNormalizer:
    """Normalizes and sanitizes name parts for username generation."""

    def collapse_whitespace(self, value: str) -> str:
        """Collapse repeated internal whitespace to a single space."""
        return " ".join(value.split())

    def remove_diacritics(self, value: str) -> str:
        """Strip Latin diacritics using Unicode decomposition."""
        normalized = unicodedata.normalize("NFKD", value)
        return "".join(ch for ch in normalized if not unicodedata.combining(ch))

    def normalize_name_part(self, value: str) -> str:
        """Strip, collapse whitespace, and remove diacritics from a name part."""
        collapsed = self.collapse_whitespace(value.strip())
        return self.remove_diacritics(collapsed)

    def sanitize_username(self, username: str) -> str:
        """Keep only characters valid in Active Directory-style usernames."""
        return _SAFE_USERNAME_PATTERN.sub("", username)


class NameParser:
    """Parses name records from files, CLI strings, and Cartesian ranges."""

    def __init__(self, normalizer: NameNormalizer | None = None) -> None:
        self._normalizer = normalizer or NameNormalizer()

    def _parse_two_tokens(
        self,
        tokens: list[str],
        reverse: bool,
        source: str,
        strict: bool,
    ) -> NameRecord | None:
        if len(tokens) == 0:
            return None
        if len(tokens) != 2:
            message = (
                f"Invalid name record in {source}: expected exactly two tokens, "
                f"got {len(tokens)} ({' '.join(tokens)!r})"
            )
            if strict:
                raise ParseError(message)
            print(f"Warning: {message}", file=sys.stderr)
            return None
        first_raw, last_raw = (tokens[1], tokens[0]) if reverse else (tokens[0], tokens[1])
        first = self._normalizer.normalize_name_part(first_raw)
        last = self._normalizer.normalize_name_part(last_raw)
        if not first or not last:
            message = f"Invalid name record in {source}: empty first or last name after normalization"
            if strict:
                raise ParseError(message)
            print(f"Warning: {message}", file=sys.stderr)
            return None
        return NameRecord(first_name=first, last_name=last)

    def parse_line(
        self,
        line: str,
        line_number: int,
        *,
        reverse: bool = False,
        strict: bool = False,
    ) -> NameRecord | None:
        """Parse a single file line into a name record."""
        stripped = line.strip()
        if not stripped:
            return None
        tokens = stripped.split()
        source = f"line {line_number}"
        return self._parse_two_tokens(tokens, reverse, source, strict)

    def parse_file(
        self,
        path: Path,
        *,
        reverse: bool = False,
        strict: bool = False,
    ) -> list[NameRecord]:
        """Parse name records from a text file, one person per line."""
        if not path.is_file():
            raise ParseError(f"Input file not found: {path}")
        records: list[NameRecord] = []
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                record = self.parse_line(
                    line,
                    line_number,
                    reverse=reverse,
                    strict=strict,
                )
                if record is not None:
                    records.append(record)
        return records

    def parse_names_argument(
        self,
        value: str,
        *,
        reverse: bool = False,
        strict: bool = False,
    ) -> list[NameRecord]:
        """Parse comma-separated full names from the --names argument."""
        records: list[NameRecord] = []
        items = [item.strip() for item in value.split(",")]
        for index, item in enumerate(items, start=1):
            if not item:
                if strict:
                    raise ParseError(f"Invalid name item {index}: empty entry")
                print(f"Warning: skipping empty name item {index}", file=sys.stderr)
                continue
            tokens = self._normalizer.collapse_whitespace(item).split()
            source = f"name item {index}"
            record = self._parse_two_tokens(tokens, reverse, source, strict)
            if record is not None:
                records.append(record)
        return records

    def parse_ranges(self, firstnames: str, lastnames: str) -> list[NameRecord]:
        """Build Cartesian combinations of comma-separated first and last names."""
        first_list = self.parse_csv_tokens(firstnames, "first names")
        last_list = self.parse_csv_tokens(lastnames, "last names")
        return self.build_range_records(first_list, last_list)

    def parse_name_token_file(self, path: Path, label: str, *, strict: bool = False) -> list[str]:
        """Parse a one-token-per-line file into a list of raw tokens.

        - Empty lines are ignored.
        - Lines containing more than one token are skipped with warnings unless strict mode is used.
        - Each line is stripped and internal whitespace is collapsed before validation.
        """
        if not path.is_file():
            raise ParseError(f"{label}: file not found: {path}")
        tokens: list[str] = []
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                collapsed = self._normalizer.collapse_whitespace(line.strip())
                if not collapsed:
                    continue
                parts = collapsed.split()
                if len(parts) != 1:
                    message = (
                        f"Invalid {label} line {line_number}: expected exactly one token, "
                        f"got {len(parts)} ({collapsed!r})"
                    )
                    if strict:
                        raise ParseError(message)
                    print(f"Warning: {message}", file=sys.stderr)
                    continue
                tokens.append(parts[0])
        return tokens

    def parse_csv_tokens(self, value: str, label: str) -> list[str]:
        """Parse a comma-separated list of tokens for range mode."""
        tokens = [token.strip() for token in value.split(",")]
        tokens = [token for token in tokens if token]
        if not tokens:
            raise ParseError(f"No {label} provided in range mode")
        return tokens

    def build_range_records(self, firstnames: list[str], lastnames: list[str]) -> list[NameRecord]:
        """Build Cartesian combinations from already-parsed token lists."""
        records: list[NameRecord] = []
        for first_raw in firstnames:
            for last_raw in lastnames:
                first = self._normalizer.normalize_name_part(first_raw)
                last = self._normalizer.normalize_name_part(last_raw)
                if not first or not last:
                    raise ParseError(
                        "Range mode requires non-empty first and last name values after normalization"
                    )
                records.append(NameRecord(first_name=first, last_name=last))
        return records


class SchemaRegistry:
    """Registry of supported username schema generators."""

    EXAMPLE_RECORD = NameRecord(first_name="jan", last_name="varga")

    def __init__(self, normalizer: NameNormalizer | None = None) -> None:
        self._normalizer = normalizer or NameNormalizer()
        self._schemas: dict[str, Callable[[NameRecord], str]] = {
            "first.last": self._first_dot_last,
            "firstlast": self._firstlast,
            "f.last": self._f_dot_last,
            "flast": self._flast,
            "first.l": self._first_dot_l,
            "firstl": self._firstl,
            "last.first": self._last_dot_first,
            "lastf": self._lastf,
            "last.f": self._last_dot_f,
            "f_last": self._f_underscore_last,
            "first_last": self._first_underscore_last,
            "first-last": self._first_hyphen_last,
            "f-last": self._f_hyphen_last,
            "last_f": self._last_underscore_f,
            "last_first": self._last_underscore_first,
            "last-first": self._last_hyphen_first,
            "first-l": self._first_hyphen_l,
        }

    def available_schemas(self) -> dict[str, Callable[[NameRecord], str]]:
        """Return all supported schema generators."""
        return dict(self._schemas)

    def schema_names(self) -> list[str]:
        """Return supported schema identifiers in registration order."""
        return list(self._schemas.keys())

    def validate_requested_schemas(self, requested: str | None) -> list[str]:
        """Validate and return the list of schemas to use."""
        if not requested:
            return self.schema_names()
        names = [name.strip() for name in requested.split(",")]
        names = [name for name in names if name]
        if not names:
            raise CLIValidationError("--schema requires at least one schema name")
        unknown = [name for name in names if name not in self._schemas]
        if unknown:
            valid = ", ".join(self.schema_names())
            raise CLIValidationError(
                f"Unsupported schema(s): {', '.join(unknown)}. "
                f"Valid schemas: {valid}"
            )
        return names

    def example_for(self, schema_name: str) -> str:
        """Return an example username for a schema."""
        generator = self._schemas[schema_name]
        return generator(self.EXAMPLE_RECORD)

    def apply(self, schema_name: str, record: NameRecord) -> str:
        """Generate a username for a record using the given schema."""
        return self._schemas[schema_name](record)

    def _initial(self, value: str) -> str:
        return value[0] if value else ""

    def _build(self, *parts: str) -> str:
        joined = "".join(parts)
        return self._normalizer.sanitize_username(joined)

    def _first_dot_last(self, record: NameRecord) -> str:
        return self._build(record.first_name, ".", record.last_name)

    def _firstlast(self, record: NameRecord) -> str:
        return self._build(record.first_name, record.last_name)

    def _f_dot_last(self, record: NameRecord) -> str:
        return self._build(self._initial(record.first_name), ".", record.last_name)

    def _flast(self, record: NameRecord) -> str:
        return self._build(self._initial(record.first_name), record.last_name)

    def _first_dot_l(self, record: NameRecord) -> str:
        return self._build(record.first_name, ".", self._initial(record.last_name))

    def _firstl(self, record: NameRecord) -> str:
        return self._build(record.first_name, self._initial(record.last_name))

    def _last_dot_first(self, record: NameRecord) -> str:
        return self._build(record.last_name, ".", record.first_name)

    def _lastf(self, record: NameRecord) -> str:
        return self._build(record.last_name, self._initial(record.first_name))

    def _last_dot_f(self, record: NameRecord) -> str:
        return self._build(record.last_name, ".", self._initial(record.first_name))

    def _f_underscore_last(self, record: NameRecord) -> str:
        return self._build(self._initial(record.first_name), "_", record.last_name)

    def _first_underscore_last(self, record: NameRecord) -> str:
        return self._build(record.first_name, "_", record.last_name)

    def _first_hyphen_last(self, record: NameRecord) -> str:
        return self._build(record.first_name, "-", record.last_name)

    def _f_hyphen_last(self, record: NameRecord) -> str:
        return self._build(self._initial(record.first_name), "-", record.last_name)

    def _last_underscore_f(self, record: NameRecord) -> str:
        return self._build(record.last_name, "_", self._initial(record.first_name))

    def _last_underscore_first(self, record: NameRecord) -> str:
        return self._build(record.last_name, "_", record.first_name)

    def _last_hyphen_first(self, record: NameRecord) -> str:
        return self._build(record.last_name, "-", record.first_name)

    def _first_hyphen_l(self, record: NameRecord) -> str:
        return self._build(record.first_name, "-", self._initial(record.last_name))


class CaseTransformer:
    """Applies output case rules to generated usernames."""

    def __init__(self, mode: str = "lower") -> None:
        if mode not in {"lower", "upper", "preserve"}:
            raise ValueError(f"Unsupported case mode: {mode}")
        self._mode = mode

    def apply(self, username: str) -> str:
        if self._mode == "lower":
            return username.lower()
        if self._mode == "upper":
            return username.upper()
        return username


class UsernameGenerator:
    """Generates usernames from name records and selected schemas."""

    def __init__(
        self,
        registry: SchemaRegistry | None = None,
        case_mode: str = "lower",
    ) -> None:
        self._registry = registry or SchemaRegistry()
        self._case = CaseTransformer(case_mode)

    def generate(
        self,
        records: list[NameRecord],
        schemas: list[str],
        *,
        max_length: int | None = None,
    ) -> GenerationResult:
        """Generate deduplicated usernames preserving first-seen order."""
        raw_usernames: list[str] = []
        skipped_too_long = 0

        for record in records:
            for schema_name in schemas:
                username = self._registry.apply(schema_name, record)
                username = self._case.apply(username)
                if max_length is not None and len(username) > max_length:
                    skipped_too_long += 1
                    continue
                raw_usernames.append(username)

        unique_usernames = self._deduplicate(raw_usernames)
        return GenerationResult(
            records_processed=len(records),
            generated_before_dedup=len(raw_usernames),
            unique_usernames=unique_usernames,
            skipped_too_long=skipped_too_long,
        )

    @staticmethod
    def _deduplicate(usernames: list[str]) -> list[str]:
        seen: set[str] = set()
        unique: list[str] = []
        for username in usernames:
            if username not in seen:
                seen.add(username)
                unique.append(username)
        return unique


class OutputWriter:
    """Writes generated usernames to plain text output files."""

    def write_txt(self, usernames: list[str], output_path: Path) -> None:
        """Write one username per line to a text file."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as handle:
            for username in usernames:
                handle.write(f"{username}\n")


class BannerRenderer:
    """Renders the ADUB startup banner with optional ANSI styling."""

    def __init__(self, enabled: bool = True, use_color: bool = True) -> None:
        self._enabled = enabled
        self._use_color = use_color and self._stdout_supports_color()

    @staticmethod
    def _stdout_supports_color() -> bool:
        if os.environ.get("NO_COLOR"):
            return False
        if os.environ.get("ADUB_NO_COLOR"):
            return False
        try:
            return sys.stdout.isatty()
        except AttributeError:
            return False

    @staticmethod
    def is_disabled_by_env() -> bool:
        return bool(os.environ.get("ADUB_NO_BANNER"))

    def render(self, stream: TextIO | None = None) -> None:
        if not self._enabled or self.is_disabled_by_env():
            return
        target = stream or sys.stdout
        cyan = "\033[96m" if self._use_color else ""
        blue = "\033[94m" if self._use_color else ""
        magenta = "\033[95m" if self._use_color else ""
        reset = "\033[0m" if self._use_color else ""
        banner = (
            f"{cyan}"
            "    _    ____  _   _ ____  \n"
            "   / \\  |  _ \\| | | | __ ) \n"
            "  / _ \\ | | | | | | |  _ \\ \n"
            " / ___ \\| |_| | |_| | |_) |\n"
            "/_/   \\_\\____/ \\___/|____/ \n"
            f"{reset}"
            f"{blue}Active Directory Username Builder{reset}\n"
            f"{magenta}Enterprise username schema generator{reset}\n"
        )
        print(banner, file=target)


@dataclass
class AppConfig:
    """Resolved runtime configuration for an ADUB run."""

    input_path: Path | None = None
    names: str | None = None
    firstnames: str | None = None
    lastnames: str | None = None
    firstnamesfile: Path | None = None
    lastnamesfile: Path | None = None
    output_path: Path = field(default_factory=lambda: Path(DEFAULT_OUTPUT_FILE))
    reverse: bool = False
    strict: bool = False
    preview: bool = False
    schema: str | None = None
    max_length: int | None = None
    case_mode: str = "lower"
    list_schemas: bool = False
    no_banner: bool = False


class ADUBApplication:
    """Top-level application orchestrating CLI parsing and execution."""

    def __init__(self) -> None:
        self._normalizer = NameNormalizer()
        self._parser = NameParser(self._normalizer)
        self._registry = SchemaRegistry(self._normalizer)
        self._writer = OutputWriter()

    def run(self, argv: list[str] | None = None) -> int:
        try:
            try:
                args = self._build_parser().parse_args(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
                return code if code is not None else 1
            config = self._resolve_config(args)

            if config.list_schemas:
                return self._list_schemas()

            if not config.no_banner and not BannerRenderer.is_disabled_by_env():
                BannerRenderer().render()

            schemas = self._registry.validate_requested_schemas(config.schema)
            records = self._load_records(config)

            if config.preview:
                self._print_preview(records[0] if records else None, schemas)
                return 0

            generator = UsernameGenerator(self._registry, config.case_mode)
            result = generator.generate(records, schemas, max_length=config.max_length)

            if not config.preview:
                self._writer.write_txt(result.unique_usernames, config.output_path)

            self._print_summary(result, config.output_path)
            return 0
        except (CLIValidationError, ParseError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"Error: failed to write output: {exc}", file=sys.stderr)
            return 1

    def _build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="adub",
            description=(
                "ADUB - Active Directory Username Builder. "
                "Generate AD-style username lists from first and last names."
            ),
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog=(
                "Input modes (use exactly one):\n"
                "  --input FILE              File with FIRST_NAME LAST_NAME per line\n"
                "  --names \"First Last,...\"  Comma-separated full names\n"
                "  Range mode (Cartesian combinations):\n"
                "    --firstnames or --firstnamesfile  Select one first-name source\n"
                "    --lastnames or --lastnamesfile    Select one last-name source\n"
            ),
        )
        parser.add_argument("-v", "--version", action="version", version=f"ADUB {__version__}")

        input_group = parser.add_argument_group("input")
        input_group.add_argument(
            "-i",
            "--input",
            metavar="FILE",
            help=(
                "Input file with one person per line as FIRST_NAME LAST_NAME. "
                "Empty lines are ignored. Middle names and multi-word surnames are "
                "not supported. Invalid lines are skipped with warnings unless --strict."
            ),
        )
        input_group.add_argument(
            "--names",
            metavar="NAMES",
            help=(
                "Comma-separated full names (FIRST_NAME LAST_NAME). "
                "Invalid items are skipped with warnings unless --strict."
            ),
        )
        input_group.add_argument(
            "--firstnames",
            metavar="NAMES",
            help=(
                "Comma-separated first names for range mode. Only one first-name source may be "
                "used (--firstnames or --firstnamesfile). Range mode generates Cartesian "
                "combinations with a selected last-name source."
            ),
        )
        input_group.add_argument(
            "--firstnamesfile",
            metavar="FIRSTNAMES_FILE",
            help=(
                "Text file with one first name token per line for range mode. Empty lines are "
                "ignored. Multi-token lines are skipped with warnings unless --strict."
            ),
        )
        input_group.add_argument(
            "--lastnames",
            metavar="NAMES",
            help=(
                "Comma-separated last names for range mode. Only one last-name source may be "
                "used (--lastnames or --lastnamesfile). Range mode generates Cartesian "
                "combinations with a selected first-name source."
            ),
        )
        input_group.add_argument(
            "--lastnamesfile",
            metavar="LASTNAMES_FILE",
            help=(
                "Text file with one last name token per line for range mode. Empty lines are "
                "ignored. Multi-token lines are skipped with warnings unless --strict."
            ),
        )
        input_group.add_argument(
            "--reverse",
            action="store_true",
            help=(
                "Interpret each input record as LAST_NAME FIRST_NAME instead of "
                "FIRST_NAME LAST_NAME. Applies only to --input and --names."
            ),
        )

        output_group = parser.add_argument_group("output")
        output_group.add_argument(
            "-o",
            "--output",
            metavar="FILE",
            help=f"Output text file (default: {DEFAULT_OUTPUT_FILE}).",
        )
        output_group.add_argument(
            "--preview",
            action="store_true",
            help=(
                "Preview one generated username per selected schema without writing "
                "an output file."
            ),
        )

        schema_group = parser.add_argument_group("schemas")
        schema_group.add_argument(
            "--schema",
            metavar="SCHEMAS",
            help="Comma-separated supported schema names (default: all schemas).",
        )
        schema_group.add_argument(
            "--list-schemas",
            action="store_true",
            help="Print all supported schemas with examples and exit.",
        )

        filter_group = parser.add_argument_group("filtering and formatting")
        filter_group.add_argument(
            "--max-length",
            type=int,
            metavar="N",
            help=(
                "Skip usernames longer than N characters. Useful for legacy Active "
                "Directory sAMAccountName compatibility (historical 20-character limit)."
            ),
        )
        case_group = filter_group.add_mutually_exclusive_group()
        case_group.add_argument(
            "--upper",
            action="store_true",
            help="Output usernames in uppercase.",
        )
        case_group.add_argument(
            "--preserve",
            action="store_true",
            help="Preserve normalized input case in generated usernames.",
        )

        parser.add_argument(
            "--strict",
            action="store_true",
            help="Fail on the first invalid input record instead of skipping it.",
        )
        parser.add_argument(
            "--no-banner",
            action="store_true",
            help="Suppress the startup banner.",
        )
        return parser

    def _resolve_config(self, args: argparse.Namespace) -> AppConfig:
        if args.upper and args.preserve:
            raise CLIValidationError("--upper and --preserve are mutually exclusive")

        if args.list_schemas:
            if any(
                (
                    args.input,
                    args.names,
                    args.firstnames,
                    args.lastnames,
                    args.firstnamesfile,
                    args.lastnamesfile,
                )
            ):
                raise CLIValidationError("--list-schemas does not accept input arguments")
            return AppConfig(list_schemas=True, no_banner=True)

        first_source_inline = bool(args.firstnames)
        first_source_file = bool(args.firstnamesfile)
        last_source_inline = bool(args.lastnames)
        last_source_file = bool(args.lastnamesfile)

        if first_source_inline and first_source_file:
            raise CLIValidationError(
                "Select only one first-name source: --firstnames or --firstnamesfile."
            )
        if last_source_inline and last_source_file:
            raise CLIValidationError(
                "Select only one last-name source: --lastnames or --lastnamesfile."
            )

        range_first_present = first_source_inline or first_source_file
        range_last_present = last_source_inline or last_source_file
        range_mode_requested = range_first_present or range_last_present

        file_mode_requested = bool(args.input)
        names_mode_requested = bool(args.names)

        if range_mode_requested and (file_mode_requested or names_mode_requested):
            raise CLIValidationError(
                "Range mode (--firstnames/--firstnamesfile with --lastnames/--lastnamesfile) "
                "cannot be combined with --input or --names."
            )

        if args.reverse and range_mode_requested:
            raise CLIValidationError(
                "--reverse only applies to full-name inputs (--input or --names), not range mode."
            )

        if range_mode_requested and not (range_first_present and range_last_present):
            raise CLIValidationError(
                "Range mode requires exactly one first-name source (--firstnames or --firstnamesfile) "
                "and exactly one last-name source (--lastnames or --lastnamesfile)."
            )

        if not (file_mode_requested or names_mode_requested or range_mode_requested):
            raise CLIValidationError(
                "No input mode specified. Use --input, --names, or range mode "
                "(--firstnames/--firstnamesfile with --lastnames/--lastnamesfile)."
            )

        if args.max_length is not None and args.max_length < 1:
            raise CLIValidationError("--max-length must be a positive integer")

        case_mode = "lower"
        if args.upper:
            case_mode = "upper"
        elif args.preserve:
            case_mode = "preserve"

        output_path = Path(args.output) if args.output else Path(DEFAULT_OUTPUT_FILE)

        return AppConfig(
            input_path=Path(args.input) if args.input else None,
            names=args.names,
            firstnames=args.firstnames,
            lastnames=args.lastnames,
            firstnamesfile=Path(args.firstnamesfile) if args.firstnamesfile else None,
            lastnamesfile=Path(args.lastnamesfile) if args.lastnamesfile else None,
            output_path=output_path,
            reverse=args.reverse,
            strict=args.strict,
            preview=args.preview,
            schema=args.schema,
            max_length=args.max_length,
            case_mode=case_mode,
            no_banner=args.no_banner,
        )

    def _load_records(self, config: AppConfig) -> list[NameRecord]:
        if config.input_path is not None:
            return self._parser.parse_file(
                config.input_path,
                reverse=config.reverse,
                strict=config.strict,
            )
        if config.names is not None:
            return self._parser.parse_names_argument(
                config.names,
                reverse=config.reverse,
                strict=config.strict,
            )
        if (
            (config.firstnames is not None or config.firstnamesfile is not None)
            and (config.lastnames is not None or config.lastnamesfile is not None)
        ):
            if config.firstnames is not None:
                first_tokens = self._parser.parse_csv_tokens(config.firstnames, "first names")
            else:
                first_tokens = self._parser.parse_name_token_file(
                    config.firstnamesfile, "first name file", strict=config.strict  # type: ignore[arg-type]
                )

            if config.lastnames is not None:
                last_tokens = self._parser.parse_csv_tokens(config.lastnames, "last names")
            else:
                last_tokens = self._parser.parse_name_token_file(
                    config.lastnamesfile, "last name file", strict=config.strict  # type: ignore[arg-type]
                )

            return self._parser.build_range_records(first_tokens, last_tokens)
        raise CLIValidationError("No input records available")

    def _list_schemas(self) -> int:
        for name in self._registry.schema_names():
            example = self._registry.example_for(name)
            print(f"{name:<14} -> {example}")
        return 0

    def _print_preview(self, record: NameRecord | None, schemas: list[str]) -> None:
        if record is None:
            print("Preview: no valid input records to preview.", file=sys.stderr)
            return
        display_first = record.first_name
        display_last = record.last_name
        print(f"Preview using: {display_first} {display_last}")
        generator = UsernameGenerator(self._registry, "lower")
        for schema_name in schemas:
            username = generator._registry.apply(schema_name, record)
            username = generator._case.apply(username)
            print(f"{schema_name:<12} -> {username}")

    def _print_summary(self, result: GenerationResult, output_path: Path) -> None:
        print(
            f"Processed {result.records_processed} name record(s). "
            f"Generated {result.generated_before_dedup} username(s) before deduplication."
        )
        print(f"Wrote {len(result.unique_usernames)} unique username(s) to {output_path}.")
        if result.skipped_too_long:
            print(
                f"Skipped {result.skipped_too_long} username(s) exceeding max length."
            )


def main() -> int:
    """Program entry point."""
    return ADUBApplication().run()


if __name__ == "__main__":
    sys.exit(main())
