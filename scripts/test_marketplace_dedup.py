import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("marketplace_dedup.py")

RETRIO_BODY = "Retrospective guidance body.\n"
DOMAIN_BODY = "Domain modeling guidance body.\n"
WRITE_BODY = "Agent documentation guidance body.\n"


def write_skill(base, name, files):
    for filename, content in files.items():
        target = base / name / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class MarketplaceDedupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.plugins_root = self.root / "copilot" / "installed-plugins"
        self.workspace = self.root / "work"
        self.quarantine = self.root / "quarantine"
        write_skill(
            self.plugins_root / "iasi-marketplace" / "iasi" / "skills",
            "retro", {"SKILL.md": f"---\nname: retro\ndisable-model-invocation: true\n---\n{RETRIO_BODY}"},
        )
        write_skill(
            self.plugins_root / "bmc-marketplace" / "ipt-bmc" / "skills",
            "retro", {"SKILL.md": f"---\ndisable-model-invocation: true\nname: retro\n---\n{RETRIO_BODY}"},
        )
        write_skill(
            self.plugins_root / "bmc-marketplace" / "ipt-bmc" / "skills",
            "domain-modeling", {"SKILL.md": f"---\nname: domain-modeling\n---\n{DOMAIN_BODY}", "ADR-FORMAT.md": "status line\n"},
        )
        write_skill(self.workspace / ".github" / "skills", "retro", {"SKILL.md": f"---\nname: retro\ndisable-model-invocation: true\n---\n{RETRIO_BODY}"})
        write_skill(self.workspace / ".github" / "skills", "domain-modeling", {"SKILL.md": f"---\nname: domain-modeling\n---\n{DOMAIN_BODY}", "ADR-FORMAT.md": "status line\n"})
        write_skill(self.workspace / ".github" / "skills", "writing-for-agents", {"SKILL.md": f"---\nname: writing-for-agents\n---\nlocally adapted\n{WRITE_BODY}"})
        write_skill(self.plugins_root / "bmc-marketplace" / "ipt-bmc" / "skills", "writing-for-agents", {"SKILL.md": f"---\nname: writing-for-agents\n---\nupstream body only\n"})

    def run_cli(self, *arguments, scope="all", success=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--plugins-root", str(self.plugins_root),
             "--workspace", str(self.workspace), "--quarantine-root", str(self.quarantine),
             "--scope", scope, *arguments],
            capture_output=True, text=True, timeout=30,
        )
        if not success:
            self.assertNotEqual(result.returncode, 0)
            return result
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_apply_quarantines_shadowed_marketplace_and_identical_local(self):
        output = self.run_cli("--apply")
        self.assertIn("ARCHIVED", output)
        iasi_retro = self.plugins_root / "iasi-marketplace" / "iasi" / "skills" / "retro" / "SKILL.md"
        bmc_retro = self.plugins_root / "bmc-marketplace" / "ipt-bmc" / "skills" / "retro" / "SKILL.md"
        local_retro = self.workspace / ".github" / "skills" / "retro" / "SKILL.md"
        local_domain = self.workspace / ".github" / "skills" / "domain-modeling" / "SKILL.md"
        self.assertTrue(iasi_retro.is_file(), "IASI keeper copy must survive")
        self.assertFalse(bmc_retro.exists(), "lower-priority marketplace copy must be moved")
        self.assertFalse(local_retro.exists(), "identical local copy must be moved")
        self.assertTrue(local_domain.is_file() is False or not local_domain.exists(), "identical-to-keeper local copy must be removed")
        self.assertFalse(local_domain.exists(), "identical-to-keeper local copy is removed too")
        self.assertTrue((self.workspace / ".github" / "skills" / "writing-for-agents").exists(), "differing local copy stays and is only reported")
        archives = list(self.quarantine.rglob("*.manifest.json"))
        self.assertGreaterEqual(len(archives), 3)
        for manifest in archives:
            record = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertIn("reason", record)
            self.assertTrue(Path(record["source"]).is_absolute())

    def test_dry_run_moves_nothing(self):
        output = self.run_cli()
        self.assertIn("DRY-RUN", output)
        self.assertNotIn("ARCHIVED", output)
        self.assertTrue((self.plugins_root / "bmc-marketplace" / "ipt-bmc" / "skills" / "retro").is_dir())
        self.assertTrue((self.workspace / ".github" / "skills" / "retro").is_dir())
        self.assertFalse(self.quarantine.exists())
        self.assertIn("REVIEW", output, "differing local skill must be listed for manual review")

    def test_differing_local_skill_is_reported_only(self):
        output = self.run_cli("--apply")
        self.assertIn("REVIEW", output)
        local_differing = self.workspace / ".github" / "skills" / "writing-for-agents" / "SKILL.md"
        self.assertTrue(local_differing.is_file())

    def test_equal_combined_digest_does_not_hide_different_file_names(self):
        market = self.plugins_root / "iasi-marketplace/iasi/skills/retro"
        local = self.workspace / ".github/skills/retro"
        (market / "a").write_text("bc", encoding="utf-8")
        (local / "ab").write_text("c", encoding="utf-8")
        output = self.run_cli("--apply")
        self.assertIn("REVIEW", output)
        self.assertTrue(local.is_dir())

    def test_workspace_parent_symlink_records_real_common_path(self):
        common = self.root / "common"
        shutil.move(str(self.workspace / ".github"), str(common))
        (self.workspace / ".github").symlink_to(common, target_is_directory=True)
        output = self.run_cli("--apply")
        records = [
            json.loads(filename.read_text(encoding="utf-8"))
            for filename in self.quarantine.rglob("*.manifest.json")
        ]
        self.assertTrue(any(record["source"] == str(common / "skills/retro") for record in records))
        self.assertIn("ARCHIVED", output)

    def test_local_alias_does_not_remove_marketplace_target(self):
        alias = self.workspace / ".agents/skills/retro"
        alias.parent.mkdir(parents=True)
        target = self.plugins_root / "iasi-marketplace/iasi/skills/retro"
        alias.symlink_to(target, target_is_directory=True)
        output = self.run_cli("--apply")
        self.assertTrue(alias.is_symlink())
        self.assertTrue((target / "SKILL.md").is_file())
        self.assertNotIn("symbolic link", output)

    def test_marketplace_links_expose_originals_and_are_idempotent(self):
        shutil.rmtree(self.workspace)
        output = self.run_cli("--link-marketplaces", "--apply")
        entry = self.workspace / ".github/skills/retro"
        source = self.plugins_root / "iasi-marketplace/iasi/skills/retro"
        self.assertTrue(entry.is_symlink())
        self.assertEqual(entry.resolve(), source.resolve())
        self.assertIn("LINKED", output)
        second = self.run_cli("--link-marketplaces", "--apply")
        self.assertNotIn("LINKED", second)
        report = self.run_cli()
        self.assertNotIn("REVIEW", report)
        self.assertNotIn("[workspace:", report)

    def test_marketplace_links_refuse_to_overwrite_local_content(self):
        local = self.workspace / ".github/skills/retro/SKILL.md"
        before = local.read_bytes()
        result = self.run_cli("--link-marketplaces", "--apply", success=False)
        self.assertIn("existing entry preserved", result.stderr)
        self.assertEqual(local.read_bytes(), before)
        self.assertFalse((self.workspace / ".github/skills/retro").is_symlink())

    def test_second_run_is_idempotent(self):
        self.run_cli("--apply")
        before = sorted(str(path) for path in self.quarantine.rglob("*"))
        second = self.run_cli("--apply")
        self.assertIn("moves=0", second)
        after = sorted(str(path) for path in self.quarantine.rglob("*"))
        self.assertEqual(before, after, "a clean second run must archive nothing")

    def test_marketplace_scope_preserves_all_workspace_copies(self):
        before = {
            item.relative_to(self.workspace): item.read_bytes()
            for item in self.workspace.rglob("*") if item.is_file()
        }
        output = self.run_cli("--apply", scope="marketplaces")
        after = {
            item.relative_to(self.workspace): item.read_bytes()
            for item in self.workspace.rglob("*") if item.is_file()
        }
        self.assertEqual(before, after)
        self.assertIn("moves=1", output)
        self.assertNotIn("[workspace:", output)
        self.assertTrue((self.plugins_root / "iasi-marketplace/iasi/skills/retro/SKILL.md").is_file())
        self.assertFalse((self.plugins_root / "bmc-marketplace/ipt-bmc/skills/retro").exists())

    def test_direct_live_marketplace_uses_manifest_name(self):
        live = self.root / "bmc-live"
        manifest = live / ".github/plugin/marketplace.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "ipt-bmc-marketplace"}), encoding="utf-8")
        write_skill(live / "plugins/ipt-bmc/skills", "retro", {"SKILL.md": RETRIO_BODY})
        output = self.run_cli("--extra-plugins-root", str(live), scope="marketplaces")
        self.assertIn("[marketplace:ipt-bmc-marketplace]", output)
        self.assertIn(str(live / "plugins/ipt-bmc/skills/retro"), output)

    def test_repeated_roots_do_not_quarantine_the_keeper(self):
        output = self.run_cli(
            "--extra-plugins-root", str(self.plugins_root), "--apply", scope="marketplaces",
        )
        self.assertIn("moves=1", output)
        self.assertTrue((self.plugins_root / "iasi-marketplace/iasi/skills/retro/SKILL.md").is_file())

    def test_restore_live_copies_preserves_archive_and_existing_edits(self):
        live = self.root / "bmc-live"
        skill = live / "plugins/ipt-bmc/skills/retro/SKILL.md"
        write_skill(live / "plugins/ipt-bmc/skills", "retro", {"SKILL.md": RETRIO_BODY})
        self.run_cli("--extra-plugins-root", str(live), "--apply", scope="marketplaces")
        self.assertFalse(skill.exists())
        self.run_cli("--restore-marketplace", str(live), "--apply")
        self.assertEqual(skill.read_text(encoding="utf-8"), RETRIO_BODY)
        self.assertTrue(list(self.quarantine.rglob("*.manifest.json")))
        skill.write_text("user edit\n", encoding="utf-8")
        self.run_cli("--restore-marketplace", str(live), "--apply")
        self.assertEqual(skill.read_text(encoding="utf-8"), "user edit\n")

    def test_sync_entry_reports_without_gerrit_or_updates(self):
        import os

        entry = SCRIPT.parent.parent / "common/skills/skill-sync-guide/scripts/sync_all.sh"
        fake_home = self.root / "home"
        scripts = fake_home / "VSC_guide/scripts"
        scripts.mkdir(parents=True)
        (scripts / "marketplace_dedup.py").write_text(
            "import sys\nprint('REPORT ' + ' '.join(sys.argv[1:]))\n", encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", str(entry)], env=dict(os.environ, HOME=str(fake_home)),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--scope marketplaces", result.stdout)
        self.assertNotIn("--apply", result.stdout)

    def test_sync_entry_propagates_market_update_failure(self):
        import os

        entry = SCRIPT.parent.parent / "common/skills/skill-sync-guide/scripts/sync_all.sh"
        fake_home = self.root / "home"
        scripts = fake_home / "VSC_guide/scripts"
        scripts.mkdir(parents=True)
        (scripts / "copilot-marketplace-sync.sh").write_text("exit 17\n", encoding="utf-8")
        result = subprocess.run(
            ["bash", str(entry), "update"], env=dict(os.environ, HOME=str(fake_home)),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 17)

    def test_marketplace_reference_patch_is_reversible(self):
        patch = SCRIPT.with_name("marketplace-local.patch")
        repository = self.root / "repository"
        subprocess.run(["git", "init", "-q", str(repository)], check=True, capture_output=True)
        target = repository / "plugins/ipt-bmc/skills/bmc-issue-triage/SKILL.md"
        target.parent.mkdir(parents=True)
        original = (
            "   - **\u6545\u969c\u5355** \u2192 \u672c\u6d41\u7a0b\u7ee7\u7eed\u3002\n"
            "   - **\u660e\u786e\u9700\u6c42\u5355** \u2192 \u8f6c\u51fa [grill-with-docs](../grill-with-docs/SKILL.md) \u5bf9\u9f50\u610f\u56fe\uff08IPDD \u4e3b\u7ebf\uff0c\u540e\u7eed\u63a5 writing-plans\uff09\uff0c\u9644\u5f52\u7c7b\u7406\u7531\u4e0e\u4e0a\u4e0b\u6587\u6458\u8981\u3002\n"
            "   - **\u6a21\u7cca\u9700\u6c42\u5355** \u2192 \u5148 needs-info \u6f84\u6e05\u671f\u671b\u884c\u4e3a\uff0c\u6210\u578b\u540e\u8f6c\u51fa\u3002\n"
        )
        target.write_text(original, encoding="utf-8")
        for arguments in (["apply", str(patch)], ["apply", "--reverse", str(patch)]):
            result = subprocess.run(
                ["git", "-C", str(repository), *arguments], capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), original)


class MarketplaceSyncTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.live = self.home / "VSC_guide/marketplace/ipt-bmc-marketplace-live"
        self.iasi = self.home / ".copilot/installed-plugins/iasiv5-marketplace/iasi"
        self.candidate = self.root / "candidate"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for root, name, version in (
            (self.live / "plugins/ipt-bmc", "ipt-bmc", "old"),
            (self.candidate / "plugins/ipt-bmc", "ipt-bmc", "new"),
            (self.iasi, "iasi", "old"),
        ):
            manifest = root / ".github/plugin/plugin.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"name": name, "version": version}), encoding="utf-8")
        for root in (self.live, self.candidate):
            manifest = root / ".github/plugin/marketplace.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"name": "ipt-bmc-marketplace"}), encoding="utf-8")
            (root / ".git").mkdir()
            write_skill(root / "plugins/ipt-bmc/skills", "bmc-only", {"SKILL.md": root.name})
        write_skill(self.candidate / "plugins/ipt-bmc/skills", "retro", {"SKILL.md": "candidate duplicate"})
        write_skill(self.iasi / "skills", "retro", {"SKILL.md": "old IASI"})
        credentials = self.home / ".github/skills/skill-debug-p9000ag7/resources/pass.md"
        credentials.parent.mkdir(parents=True)
        credentials.write_text("| Gitlab | fixture | fixture/fixture |\n", encoding="utf-8")
        (self.home / ".github/skills/retro").symlink_to(self.iasi / "skills/retro", target_is_directory=True)
        (self.home / ".github/skills/bmc-only").symlink_to(self.live / "plugins/ipt-bmc/skills/bmc-only", target_is_directory=True)
        self.write_command("git", """
import os, shutil, sys
if 'clone' in sys.argv:
    if os.environ.get('FAULT') == 'download':
        raise SystemExit(9)
    shutil.copytree(os.environ['CANDIDATE'], sys.argv[-1])
""")
        self.write_command("copilot", """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
home = Path(os.environ['HOME'])
if args[:3] == ['plugin', 'marketplace', 'list']:
    print('ipt-bmc-marketplace (Local: fixture)')
if args[:3] == ['plugin', 'update', 'iasi']:
    root = home / '.copilot/installed-plugins/iasiv5-marketplace/iasi'
    (root / 'skills/retro/SKILL.md').write_text('new IASI')
    if os.environ.get('FAULT') == 'iasi':
        raise SystemExit(19)
if args[:3] == ['plugin', 'install', 'ipt-bmc@ipt-bmc-marketplace'] and os.environ.get('FAULT') == 'install':
    raise SystemExit(23)
""")

    def write_command(self, name, body):
        filename = self.bin / name
        filename.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        filename.chmod(0o700)

    def snapshot(self, root):
        return {str(filename.relative_to(root)): filename.read_bytes() for filename in root.rglob("*") if filename.is_file()}

    def run_sync(self, fault=""):
        return subprocess.run(
            ["bash", str(SCRIPT.with_name("copilot-marketplace-sync.sh")), "update"],
            env=dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + os.pathsep + os.environ["PATH"], CANDIDATE=str(self.candidate), FAULT=fault),
            capture_output=True, text=True, timeout=20,
        )

    def test_failed_download_keeps_current_market_versions(self):
        before_live, before_iasi = self.snapshot(self.live), self.snapshot(self.iasi)
        result = self.run_sync("download")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(self.live), before_live)
        self.assertEqual(self.snapshot(self.iasi), before_iasi)
        self.assertFalse((self.live / "plugins/ipt-bmc/skills/retro").exists())

    def test_failed_iasi_upgrade_keeps_previous_market_content(self):
        before_live, before_iasi = self.snapshot(self.live), self.snapshot(self.iasi)
        result = self.run_sync("iasi")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(self.live), before_live)
        self.assertEqual(self.snapshot(self.iasi), before_iasi)

    def test_failed_activation_keeps_old_versions_and_entry_links(self):
        before_live, before_iasi = self.snapshot(self.live), self.snapshot(self.iasi)
        result = self.run_sync("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(self.live), before_live)
        self.assertEqual(self.snapshot(self.iasi), before_iasi)
        self.assertEqual((self.home / ".github/skills/retro/SKILL.md").read_text(), "old IASI")
        self.assertTrue((self.home / ".github/skills/bmc-only/SKILL.md").is_file())

    def test_success_activates_checked_deduplicated_candidate(self):
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        metadata = json.loads((self.live / "plugins/ipt-bmc/.github/plugin/plugin.json").read_text())
        self.assertEqual(metadata["version"], "new")
        self.assertFalse((self.live / "plugins/ipt-bmc/skills/retro").exists())
        self.assertEqual((self.home / ".github/skills/retro/SKILL.md").read_text(), "new IASI")
        self.assertFalse(list(self.live.parent.glob(".sync-candidate.*")))
        previous = list((self.home / ".local/share/copilot-market-versions").glob("previous.*"))
        self.assertEqual(len(previous), 1)
        self.assertEqual((previous[0] / "iasi/skills/retro/SKILL.md").read_text(), "old IASI")
        old_metadata = json.loads((previous[0] / "bmc/plugins/ipt-bmc/.github/plugin/plugin.json").read_text())
        self.assertEqual(old_metadata["version"], "old")


if __name__ == "__main__":
    unittest.main()
