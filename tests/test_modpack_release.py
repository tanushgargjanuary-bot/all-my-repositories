"""Tests for the modpack archive builder and its verifier.

The interesting failure is not "the zip was created". It is "the zip was created and a
launcher still cannot use it", so most of these tests build a *bad* pack and assert that
`verify` refuses it.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import modpack_release as mr  # noqa: E402


class TempPack(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.mods = self.root / "mods"
        (self.repo / "config").mkdir(parents=True)
        (self.repo / "kubejs").mkdir()
        (self.repo / "resourcepacks" / "bureaucracy_ui").mkdir(parents=True)
        (self.repo / "config" / "server.properties").write_text("a=b\n")
        (self.repo / "kubejs" / "startup.js").write_text("// hi\n")
        (self.repo / "resourcepacks" / "bureaucracy_ui" / "pack.mcmeta").write_text("{}\n")
        self.mods.mkdir()
        (self.mods / "create-1.20.1.jar").write_bytes(b"PK\x03\x04create")
        (self.mods / "kubejs-1.20.1.jar").write_bytes(b"PK\x03\x04kubejs")
        self.out = self.root / "dist" / "pack.mrpack"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def zip_out(self, entries: dict[str, str]) -> None:
        self.out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(self.out, "w") as archive:
            for name, payload in entries.items():
                archive.writestr(name, payload)

    def build(self, **overrides):
        kwargs = dict(mods_dir=self.mods, repo=self.repo, out=self.out,
                      name="Bureaucracy", version="1.0.0", loader="forge@47.2.0",
                      minecraft="1.20.1", mode="link",
                      sources={p.name: f"https://example.invalid/{p.name}"
                               for p in self.mods.glob("*.jar")})
        kwargs.update(overrides)
        return mr.build(**kwargs)


class SafePathTests(unittest.TestCase):
    def test_accepts_ordinary_relative_paths(self):
        for path in ("mods/create.jar", "overrides/config/x.toml", "a/b/c.txt"):
            self.assertTrue(mr.safe_member_path(path), path)

    def test_rejects_traversal_absolute_and_drive_paths(self):
        for path in ("../escape", "a/../../b", "/etc/passwd", "\\windows",
                     "C:/x", "c:x", ""):
            self.assertFalse(mr.safe_member_path(path), path)

    def test_rejects_windows_invalid_names_and_devices(self):
        for path in ("mods/a|b.jar", 'mods/a"b.jar', "mods/CON", "mods/con.txt",
                     "mods/LPT1.jar", "mods/trailing. ", "mods/name."):
            self.assertFalse(mr.safe_member_path(path), path)


class BuildTests(TempPack):
    def test_reports_every_mod_with_both_hashes(self):
        report = self.build()
        self.assertEqual(report["mods"], 2)
        with zipfile.ZipFile(self.out) as archive:
            index = json.loads(archive.read("modrinth.index.json"))
        paths = sorted(entry["path"] for entry in index["files"])
        self.assertEqual(paths, ["mods/create-1.20.1.jar", "mods/kubejs-1.20.1.jar"])
        for entry in index["files"]:
            self.assertEqual(set(entry["hashes"]), {"sha1", "sha512"})
            self.assertGreater(entry["fileSize"], 0)
            # A link-mode entry always has a URL, because a launcher needs one.
            self.assertEqual(len(entry["downloads"]), 1)
            self.assertTrue(entry["downloads"][0].startswith("https://"))

    def test_link_mode_refuses_when_a_url_is_missing(self):
        # The pack must not be half-built: refuse and name the jars that need a source.
        with self.assertRaises(ValueError) as caught:
            self.build(sources={"create-1.20.1.jar": "https://example.invalid/c.jar"})
        self.assertIn("kubejs-1.20.1.jar", str(caught.exception))
        self.assertFalse(self.out.exists())

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            self.build(mode="magic")

    def test_bundle_mode_carries_the_jars_and_verifies(self):
        report = self.build(mode="bundle", sources={})
        self.assertEqual(report["bundled_mods"], 2)
        self.assertEqual(report["mods"], 2)
        with zipfile.ZipFile(self.out) as archive:
            names = set(archive.namelist())
            index = json.loads(archive.read("modrinth.index.json"))
        self.assertIn("overrides/mods/create-1.20.1.jar", names)
        self.assertEqual(index["files"], [])
        self.assertTrue(mr.verify(self.out)["ok"], mr.verify(self.out)["problems"])

    def test_index_declares_loader_and_minecraft_versions(self):
        self.build()
        with zipfile.ZipFile(self.out) as archive:
            index = json.loads(archive.read("modrinth.index.json"))
        self.assertEqual(index["dependencies"],
                         {"minecraft": "1.20.1", "forge": "47.2.0"})
        self.assertEqual(index["formatVersion"], 1)
        self.assertEqual(index["versionId"], "1.0.0")

    def test_unknown_versions_are_omitted_not_invented(self):
        self.build(loader=None, minecraft=None)
        with zipfile.ZipFile(self.out) as archive:
            index = json.loads(archive.read("modrinth.index.json"))
        self.assertNotIn("dependencies", index)

    def test_config_files_land_under_overrides(self):
        self.build()
        with zipfile.ZipFile(self.out) as archive:
            names = archive.namelist()
        self.assertIn("overrides/config/server.properties", names)
        self.assertIn("overrides/kubejs/startup.js", names)
        self.assertIn("overrides/resourcepacks/bureaucracy_ui/pack.mcmeta", names)

    def test_hidden_files_are_left_out(self):
        (self.repo / "config" / ".secret").write_text("x")
        self.build()
        with zipfile.ZipFile(self.out) as archive:
            self.assertNotIn("overrides/config/.secret", archive.namelist())

    def test_empty_mods_folder_is_an_error_not_an_empty_pack(self):
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(ValueError):
            self.build(mods_dir=empty)

    def test_case_insensitive_duplicate_names_are_reported(self):
        if (self.mods / "Create-1.20.1.jar").exists():
            self.skipTest("case-insensitive filesystem")
        (self.mods / "Create-1.20.1.jar").write_bytes(b"different")
        report = self.build()
        self.assertEqual(report["mods"], 2)
        self.assertEqual(len(report["skipped_mods"]), 1)
        self.assertIn("case-insensitive", report["skipped_mods"][0])

    def test_sources_are_matched_case_insensitively(self):
        report = self.build(sources={"CREATE-1.20.1.JAR": "https://example.invalid/c.jar",
                                     "KubeJS-1.20.1.jar": "https://example.invalid/k.jar"})
        self.assertEqual(report["mods"], 2)

    def test_unsafe_override_is_refused_and_reported(self):
        bad = self.repo / "config" / "a|b.toml"
        try:
            bad.write_text("x")
        except OSError:
            self.skipTest("filesystem rejects the name")
        report = self.build()
        self.assertEqual(report["unsafe_override_paths"], ["config/a|b.toml"])
        with zipfile.ZipFile(self.out) as archive:
            self.assertNotIn("overrides/config/a|b.toml", archive.namelist())


class VerifyTests(TempPack):
    def test_good_pack_verifies_with_matching_checksums(self):
        self.build()
        report = mr.verify(self.out, mods_dir=self.mods)
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["mods"], 2)
        self.assertEqual(report["checksum_mismatches"], [])
        self.assertEqual(len(report["sha256"]), 64)

    def test_missing_archive_is_reported(self):
        report = mr.verify(self.root / "nope.mrpack")
        self.assertFalse(report["ok"])

    def test_non_zip_is_rejected(self):
        bogus = self.root / "bogus.mrpack"
        bogus.write_text("not a zip")
        report = mr.verify(bogus)
        self.assertFalse(report["ok"])
        self.assertIn("not a zip archive", report["problems"][0])

    def test_zip_without_index_is_rejected(self):
        self.zip_out({"readme.txt": "hello"})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertIn("not a modpack", report["problems"][0])

    def test_malformed_index_json_is_rejected(self):
        self.zip_out({"modrinth.index.json": "{not json"})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertIn("not JSON", report["problems"][0])

    def test_unbundled_file_without_url_is_rejected(self):
        broken = mr.PackFile("mods/x.jar", {"sha1": "a", "sha512": "b"}, 4)
        index = mr.index_document(name="x", version="1", loader=None, minecraft=None,
                                  files=[broken])
        self.zip_out({"modrinth.index.json": json.dumps(index)})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertTrue(any("no download URL" in p for p in report["problems"]))

    def test_empty_file_list_is_rejected(self):
        index = mr.index_document(name="x", version="1", loader=None,
                                  minecraft=None, files=[])
        self.zip_out({"modrinth.index.json": json.dumps(index)})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertTrue(any("nothing" in p for p in report["problems"]))

    def test_unsafe_index_path_is_rejected(self):
        index = mr.index_document(name="x", version="1", loader=None, minecraft=None,
                                  files=[mr.PackFile("../evil.jar", {"sha1": "a"},
                                                     4, ["https://example.invalid/e.jar"])])
        self.zip_out({"modrinth.index.json": json.dumps(index)})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertTrue(any("unsafe file path" in p for p in report["problems"]))

    def test_tampered_jar_is_caught_against_the_source_folder(self):
        self.build()
        (self.mods / "create-1.20.1.jar").write_bytes(b"tampered")
        report = mr.verify(self.out, mods_dir=self.mods)
        self.assertFalse(report["ok"])
        self.assertTrue(any("does not match" in p for p in report["problems"]))

    def test_mod_present_in_index_but_absent_from_folder_is_caught(self):
        self.build()
        (self.mods / "kubejs-1.20.1.jar").unlink()
        report = mr.verify(self.out, mods_dir=self.mods)
        self.assertFalse(report["ok"])
        self.assertTrue(any("not in the mods folder" in p for p in report["problems"]))

    def test_wrong_format_version_is_rejected(self):
        self.build()
        with zipfile.ZipFile(self.out) as archive:
            index = json.loads(archive.read("modrinth.index.json"))
        index["formatVersion"] = 99
        self.zip_out({"modrinth.index.json": json.dumps(index)})
        report = mr.verify(self.out)
        self.assertFalse(report["ok"])
        self.assertTrue(any("formatVersion" in p for p in report["problems"]))


class CliTests(TempPack):
    def test_build_then_verify_exit_codes(self):
        sources = self.root / "sources.json"
        sources.write_text(json.dumps({"create-1.20.1.jar": "https://example.invalid/c.jar",
                                       "kubejs-1.20.1.jar": "https://example.invalid/k.jar"}))
        code = mr.main(["build", "--mods-dir", str(self.mods), "--repo", str(self.repo),
                        "--out", str(self.out), "--name", "B", "--version", "1.0.0",
                        "--loader", "forge@47.2.0", "--minecraft", "1.20.1",
                        "--sources", str(sources)])
        self.assertEqual(code, 0)
        self.assertEqual(mr.main(["verify", str(self.out), "--mods-dir", str(self.mods)]), 0)
        self.assertEqual(mr.main(["verify", str(self.out), "--mods-dir",
                                  str(self.root / "missing")]), 1)

    def test_missing_mods_dir_exits_2(self):
        self.assertEqual(mr.main(["build", "--mods-dir", str(self.root / "none"),
                                  "--repo", str(self.repo), "--out", str(self.out),
                                  "--name", "B", "--version", "1"]), 2)

    def test_cli_bundle_mode_needs_no_sources_file(self):
        self.assertEqual(mr.main(["build", "--mods-dir", str(self.mods), "--repo",
                                  str(self.repo), "--out", str(self.out), "--name", "B",
                                  "--version", "1.0.0", "--mode", "bundle"]), 0)
        self.assertEqual(mr.main(["verify", str(self.out)]), 0)

    def test_cli_rejects_sources_that_are_not_an_object(self):
        bad = self.root / "bad.json"
        bad.write_text("[1, 2]")
        self.assertEqual(mr.main(["build", "--mods-dir", str(self.mods), "--repo",
                                  str(self.repo), "--out", str(self.out), "--name", "B",
                                  "--version", "1", "--sources", str(bad)]), 2)
