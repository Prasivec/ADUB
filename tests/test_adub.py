"""Unit tests for ADUB core components."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from adub import (
    ADUBApplication,
    BannerRenderer,
    CLIValidationError,
    NameNormalizer,
    NameParser,
    NameRecord,
    ParseError,
    SchemaRegistry,
    UsernameGenerator,
)


class TestNameNormalizer(unittest.TestCase):
  def setUp(self) -> None:
    self.normalizer = NameNormalizer()

  def test_diacritic_normalization_examples(self) -> None:
    cases = [
      ("Ján", "Jan"),
      ("Černý", "Cerny"),
      ("Mária", "Maria"),
      ("Mokrá", "Mokra"),
      ("Štefan", "Stefan"),
      ("Žabka", "Zabka"),
      ("Ľuboš", "Lubos"),
      ("Ťažký", "Tazky"),
    ]
    for raw, expected in cases:
      with self.subTest(raw=raw):
        self.assertEqual(self.normalizer.normalize_name_part(raw), expected)

  def test_collapse_whitespace(self) -> None:
    self.assertEqual(self.normalizer.normalize_name_part("  Jan   "), "Jan")

  def test_sanitize_username_removes_invalid_characters(self) -> None:
    self.assertEqual(self.normalizer.sanitize_username("jan@varga!"), "janvarga")


class TestSchemaRegistry(unittest.TestCase):
  def setUp(self) -> None:
    self.registry = SchemaRegistry()
    self.record = NameRecord(first_name="jan", last_name="varga")

  def test_all_supported_schemas(self) -> None:
    expected = {
      "first.last": "jan.varga",
      "firstlast": "janvarga",
      "f.last": "j.varga",
      "flast": "jvarga",
      "first.l": "jan.v",
      "firstl": "janv",
      "last.first": "varga.jan",
      "lastf": "vargaj",
      "last.f": "varga.j",
      "f_last": "j_varga",
      "first_last": "jan_varga",
      "first-last": "jan-varga",
      "f-last": "j-varga",
      "last_f": "varga_j",
      "last_first": "varga_jan",
      "last-first": "varga-jan",
      "first-l": "jan-v",
    }
    for schema_name, username in expected.items():
      with self.subTest(schema=schema_name):
        self.assertEqual(self.registry.apply(schema_name, self.record), username)

  def test_validate_requested_schemas_default(self) -> None:
    schemas = self.registry.validate_requested_schemas(None)
    self.assertEqual(schemas, self.registry.schema_names())

  def test_validate_unknown_schema_raises(self) -> None:
    with self.assertRaises(CLIValidationError) as ctx:
      self.registry.validate_requested_schemas("not.real")
    self.assertIn("Unsupported schema", str(ctx.exception))


class TestUsernameGenerator(unittest.TestCase):
  def test_deduplication_preserves_order(self) -> None:
    records = [
      NameRecord("jan", "varga"),
      NameRecord("jan", "varga"),
    ]
    generator = UsernameGenerator()
    result = generator.generate(records, ["first.last", "firstlast"])
    self.assertEqual(result.generated_before_dedup, 4)
    self.assertEqual(result.unique_usernames, ["jan.varga", "janvarga"])

  def test_max_length_filtering(self) -> None:
    records = [NameRecord("jan", "varga")]
    generator = UsernameGenerator()
    result = generator.generate(records, ["first.last"], max_length=5)
    self.assertEqual(result.unique_usernames, [])
    self.assertEqual(result.skipped_too_long, 1)

  def test_case_lower_default(self) -> None:
    records = [NameRecord("Jan", "Varga")]
    generator = UsernameGenerator(case_mode="lower")
    result = generator.generate(records, ["first.last"])
    self.assertEqual(result.unique_usernames, ["jan.varga"])

  def test_case_upper(self) -> None:
    records = [NameRecord("jan", "varga")]
    generator = UsernameGenerator(case_mode="upper")
    result = generator.generate(records, ["first.last"])
    self.assertEqual(result.unique_usernames, ["JAN.VARGA"])

  def test_case_preserve(self) -> None:
    records = [NameRecord("Jan", "Varga")]
    generator = UsernameGenerator(case_mode="preserve")
    result = generator.generate(records, ["first.last"])
    self.assertEqual(result.unique_usernames, ["Jan.Varga"])


class TestNameParser(unittest.TestCase):
  def setUp(self) -> None:
    self.parser = NameParser()

  def test_parse_file_default_order(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan Varga\n\nJozef Vajda\n")
      path = Path(handle.name)
    try:
      records = self.parser.parse_file(path)
      self.assertEqual(len(records), 2)
      self.assertEqual(records[0], NameRecord("Jan", "Varga"))
      self.assertEqual(records[1], NameRecord("Jozef", "Vajda"))
    finally:
      path.unlink()

  def test_parse_file_reverse(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Varga Jan\n")
      path = Path(handle.name)
    try:
      records = self.parser.parse_file(path, reverse=True)
      self.assertEqual(records[0], NameRecord("Jan", "Varga"))
    finally:
      path.unlink()

  def test_parse_names_argument(self) -> None:
    records = self.parser.parse_names_argument("Jan Varga,Peter Pan")
    self.assertEqual(len(records), 2)
    self.assertEqual(records[1].last_name, "Pan")

  def test_parse_names_reverse(self) -> None:
    records = self.parser.parse_names_argument("Varga Jan", reverse=True)
    self.assertEqual(records[0], NameRecord("Jan", "Varga"))

  def test_parse_ranges_cartesian(self) -> None:
    records = self.parser.parse_ranges("Jan,Peter", "Varga,Kovac")
    self.assertEqual(
      records,
      [
        NameRecord("Jan", "Varga"),
        NameRecord("Jan", "Kovac"),
        NameRecord("Peter", "Varga"),
        NameRecord("Peter", "Kovac"),
      ],
    )

  def test_parse_name_token_file_ignores_empty_lines(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("\nJan\n \nPeter\n")
      path = Path(handle.name)
    try:
      tokens = self.parser.parse_name_token_file(path, "first name file")
      self.assertEqual(tokens, ["Jan", "Peter"])
    finally:
      path.unlink()

  def test_parse_name_token_file_skips_multi_token_lines_non_strict(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan\nToo Many\nPeter\n")
      path = Path(handle.name)
    try:
      stderr = io.StringIO()
      with redirect_stderr(stderr):
        tokens = self.parser.parse_name_token_file(path, "first name file", strict=False)
      self.assertEqual(tokens, ["Jan", "Peter"])
      self.assertIn("Warning", stderr.getvalue())
      self.assertIn("line 2", stderr.getvalue())
    finally:
      path.unlink()

  def test_parse_name_token_file_fails_multi_token_lines_strict(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan\nToo Many\nPeter\n")
      path = Path(handle.name)
    try:
      with self.assertRaises(ParseError) as ctx:
        self.parser.parse_name_token_file(path, "first name file", strict=True)
      self.assertIn("line 2", str(ctx.exception))
    finally:
      path.unlink()

  def test_invalid_row_skipped_with_warning(self) -> None:
    stderr = io.StringIO()
    with redirect_stderr(stderr):
      records = self.parser.parse_names_argument("Jan Varga,OnlyOne")
    self.assertEqual(len(records), 1)
    self.assertIn("Warning", stderr.getvalue())

  def test_invalid_row_strict_raises(self) -> None:
    with self.assertRaises(ParseError):
      self.parser.parse_names_argument("Jan Varga,OnlyOne", strict=True)


class TestCLI(unittest.TestCase):
  def setUp(self) -> None:
    self.app = ADUBApplication()
    self.env_patch = os.environ.copy()
    os.environ["ADUB_NO_BANNER"] = "1"

  def tearDown(self) -> None:
    os.environ.clear()
    os.environ.update(self.env_patch)

  def _run(self, argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
      code = self.app.run(argv)
    return code, stdout.getvalue(), stderr.getvalue()

  def test_list_schemas(self) -> None:
    code, out, _ = self._run(["--list-schemas"])
    self.assertEqual(code, 0)
    self.assertIn("first.last", out)
    self.assertIn("jan.varga", out)
    self.assertNotIn("Active Directory Username Builder", out)

  def test_no_input_mode_error(self) -> None:
    code, _, err = self._run(["--no-banner"])
    self.assertNotEqual(code, 0)
    self.assertIn("No input mode specified", err)

  def test_multiple_input_modes_error(self) -> None:
    code, _, err = self._run(["--names", "Jan Varga", "--firstnames", "Jan"])
    self.assertNotEqual(code, 0)
    self.assertIn("cannot be combined with --input or --names", err)

  def test_reverse_with_range_rejected(self) -> None:
    code, _, err = self._run(
      ["--firstnames", "Jan", "--lastnames", "Varga", "--reverse"]
    )
    self.assertNotEqual(code, 0)
    self.assertIn("--reverse only applies to full-name inputs", err)

  def test_range_firstnamesfile_and_lastnames(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan\nPeter\n")
      first_path = Path(handle.name)
    try:
      with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "out.txt"
        code, _, err = self._run(
          [
            "--firstnamesfile",
            str(first_path),
            "--lastnames",
            "Varga,Kovac",
            "-o",
            str(output),
            "--schema",
            "first.last",
          ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(
          output.read_text(encoding="utf-8").splitlines(),
          ["jan.varga", "jan.kovac", "peter.varga", "peter.kovac"],
        )
    finally:
      first_path.unlink()

  def test_range_firstnames_and_lastnamesfile(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Varga\nKovac\n")
      last_path = Path(handle.name)
    try:
      with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "out.txt"
        code, _, err = self._run(
          [
            "--firstnames",
            "Jan,Peter",
            "--lastnamesfile",
            str(last_path),
            "-o",
            str(output),
            "--schema",
            "first.last",
          ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(
          output.read_text(encoding="utf-8").splitlines(),
          ["jan.varga", "jan.kovac", "peter.varga", "peter.kovac"],
        )
    finally:
      last_path.unlink()

  def test_range_firstnamesfile_and_lastnamesfile(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as f:
      f.write("Mária\nŠtefan\n")
      first_path = Path(f.name)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as l:
      l.write("Kováč\nHorváth\n")
      last_path = Path(l.name)
    try:
      with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "out.txt"
        code, _, err = self._run(
          [
            "--firstnamesfile",
            str(first_path),
            "--lastnamesfile",
            str(last_path),
            "-o",
            str(output),
            "--schema",
            "first.last",
          ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(
          output.read_text(encoding="utf-8").splitlines(),
          ["maria.kovac", "maria.horvath", "stefan.kovac", "stefan.horvath"],
        )
    finally:
      first_path.unlink()
      last_path.unlink()

  def test_range_validation_both_first_sources_error(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as f:
      f.write("Jan\n")
      first_path = Path(f.name)
    try:
      code, _, err = self._run(
        [
          "--firstnames",
          "Jan",
          "--firstnamesfile",
          str(first_path),
          "--lastnames",
          "Varga",
        ]
      )
      self.assertNotEqual(code, 0)
      self.assertIn("Select only one first-name source", err)
    finally:
      first_path.unlink()

  def test_range_validation_both_last_sources_error(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as f:
      f.write("Varga\n")
      last_path = Path(f.name)
    try:
      code, _, err = self._run(
        [
          "--firstnames",
          "Jan",
          "--lastnames",
          "Varga",
          "--lastnamesfile",
          str(last_path),
        ]
      )
      self.assertNotEqual(code, 0)
      self.assertIn("Select only one last-name source", err)
    finally:
      last_path.unlink()

  def test_range_validation_only_first_source_error(self) -> None:
    code, _, err = self._run(["--firstnames", "Jan"])
    self.assertNotEqual(code, 0)
    self.assertIn("Range mode requires exactly one first-name source", err)

  def test_range_validation_only_last_source_error(self) -> None:
    code, _, err = self._run(["--lastnames", "Varga"])
    self.assertNotEqual(code, 0)
    self.assertIn("Range mode requires exactly one first-name source", err)

  def test_range_validation_combined_with_input_error(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan Varga\n")
      path = Path(handle.name)
    try:
      code, _, err = self._run(["-i", str(path), "--firstnames", "Jan", "--lastnames", "Varga"])
      self.assertNotEqual(code, 0)
      self.assertIn("cannot be combined with --input or --names", err)
    finally:
      path.unlink()

  def test_range_validation_combined_with_names_error(self) -> None:
    code, _, err = self._run(["--names", "Jan Varga", "--firstnames", "Jan", "--lastnames", "Varga"])
    self.assertNotEqual(code, 0)
    self.assertIn("cannot be combined with --input or --names", err)

  def test_upper_and_preserve_mutually_exclusive(self) -> None:
    code, _, _ = self._run(
      ["--names", "Jan Varga", "--upper", "--preserve"]
    )
    self.assertNotEqual(code, 0)

  def test_preview_output(self) -> None:
    code, out, _ = self._run(["--names", "Jan Varga", "--preview", "--schema", "first.last,flast"])
    self.assertEqual(code, 0)
    self.assertIn("Preview using: Jan Varga", out)
    self.assertIn("first.last", out)
    self.assertIn("-> jan.varga", out)
    self.assertIn("flast", out)
    self.assertIn("-> jvarga", out)

  def test_preview_does_not_write_output_file(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      output = Path(tmp) / "out.txt"
      code, _, _ = self._run(
        ["--names", "Jan Varga", "--preview", "-o", str(output)]
      )
      self.assertEqual(code, 0)
      self.assertFalse(output.exists())

  def test_end_to_end_names_output(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      output = Path(tmp) / "users.txt"
      code, out, _ = self._run(
        ["--names", "Jan Varga", "-o", str(output), "--schema", "first.last"]
      )
      self.assertEqual(code, 0)
      self.assertTrue(output.exists())
      self.assertEqual(output.read_text(encoding="utf-8").strip(), "jan.varga")
      self.assertIn("Wrote 1 unique username(s)", out)

  def test_strict_file_mode(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan Varga\nInvalidOnly\n")
      path = Path(handle.name)
    try:
      code, _, err = self._run(["-i", str(path), "--strict"])
      self.assertNotEqual(code, 0)
      self.assertIn("Invalid name record", err)
    finally:
      path.unlink()

  def test_non_strict_file_mode_skips_invalid(self) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
      handle.write("Jan Varga\nInvalidOnly\n")
      path = Path(handle.name)
    try:
      with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "out.txt"
        stderr = io.StringIO()
        stdout = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
          code = self.app.run(["-i", str(path), "-o", str(output), "--schema", "first.last"])
        self.assertEqual(code, 0)
        self.assertIn("Warning", stderr.getvalue())
        self.assertEqual(output.read_text(encoding="utf-8").strip(), "jan.varga")
    finally:
      path.unlink()


class TestBanner(unittest.TestCase):
    def test_banner_disabled_by_env(self) -> None:
        os.environ["ADUB_NO_BANNER"] = "1"
        try:
            self.assertTrue(BannerRenderer.is_disabled_by_env())
            out = io.StringIO()
            BannerRenderer().render(out)
            self.assertEqual(out.getvalue(), "")
        finally:
            os.environ.pop("ADUB_NO_BANNER", None)

    def test_banner_renders_when_enabled(self) -> None:
        os.environ.pop("ADUB_NO_BANNER", None)
        out = io.StringIO()
        BannerRenderer(enabled=True, use_color=False).render(out)
        self.assertIn("Active Directory Username Builder", out.getvalue())


if __name__ == "__main__":
  unittest.main()
