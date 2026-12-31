#!/usr/bin/env python3
"""Regression checks for the NetExtender helper and QML sinks."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("netextender_ctl", ROOT / "netextender-ctl.py")
ctl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ctl)


class StatusParsingTest(unittest.TestCase):
    def test_disconnected_plain_text(self):
        parsed = ctl.parse_status_output("NetExtender is disconnected.\n")
        self.assertFalse(parsed["connected"])

    def test_json_connected_status(self):
        payload = json.dumps({
            "status": "connected",
            "name": "office",
            "server": "vpn.example.test",
            "ipv4": "10.8.0.12",
            "protocol": "WireGuard",
            "connectedSeconds": 42,
            "sentBytes": 10,
            "recvBytes": 20,
            "tunnelAll": True,
        })
        parsed = ctl.parse_status_output(payload)
        self.assertTrue(parsed["connected"])
        self.assertEqual(parsed["connection"], "office")
        self.assertEqual(parsed["virtualIp"], "10.8.0.12")
        self.assertEqual(parsed["dnsSuffix"], "")
        self.assertEqual(parsed["connectedSeconds"], 42)
        self.assertTrue(parsed["tunnelAll"])

    def test_markup_status_fields_are_clipped_plain_strings(self):
        payload = json.dumps({
            "connected": True,
            "name": '<img src="https://example.invalid/tracker">office',
            "ipv4": "10.0.0.2",
        })
        parsed = ctl.parse_status_output(payload)
        self.assertTrue(parsed["connection"].startswith("<img"))
        self.assertNotIn("\x00", parsed["connection"])

    def test_status_keeps_the_dns_suffix_and_ignores_the_login_domain(self):
        payload = json.dumps({
            "connected": True,
            "server": "vpn.example.test",
            "domain": "Example",
            "domainSuffixes": "office.example.test",
        })
        parsed = ctl.parse_status_output(payload)
        self.assertEqual(parsed["dnsSuffix"], "office.example.test")
        self.assertNotIn("domain", parsed)

    def test_text_status_reads_the_dns_suffix(self):
        parsed = ctl.parse_status_output(
            "NetExtender has been connected.\n"
            "  Server          : vpn.example.test\n"
            "  DNS Suffix      : office.example.test\n"
        )
        self.assertEqual(parsed["dnsSuffix"], "office.example.test")

    def test_connected_status_uses_the_saved_profile_when_json_has_no_name(self):
        payload = json.dumps({
            "server": "vpn.example.test",
            "ipv4": "10.8.0.12",
            "domainSuffixes": "office.example.test",
        })
        parsed = ctl.parse_status_output(payload)
        self.assertTrue(parsed["connected"])
        self.assertEqual(parsed["connection"], "")
        old = ctl.load_profiles
        old_nxcli = ctl.NXCLI
        old_version = ctl.cli_version
        old_saved = ctl.password_saved
        ctl.load_profiles = lambda: [{
            "name": "office",
            "server": "vpn.example.test:443",
            "username": "ada",
            "domain": "Example",
            "protocol": "auto",
            "safe": True,
        }]
        old_run = ctl.run_nxcli
        old_service = ctl.service_active
        old_tunnel = ctl.tunnel_up
        ctl.run_nxcli = lambda args, timeout: (0, payload, "")
        ctl.service_active = lambda: True
        ctl.tunnel_up = lambda: True
        ctl.cli_version = lambda: "10.3.6"
        ctl.password_saved = lambda *args: False
        try:
            with tempfile.TemporaryDirectory() as tmp:
                fake_nxcli = Path(tmp) / "nxcli"
                fake_nxcli.write_text("", encoding="utf-8")
                ctl.NXCLI = str(fake_nxcli)
                snap = ctl.snapshot()
        finally:
            ctl.load_profiles = old
            ctl.NXCLI = old_nxcli
            ctl.cli_version = old_version
            ctl.password_saved = old_saved
            ctl.run_nxcli = old_run
            ctl.service_active = old_service
            ctl.tunnel_up = old_tunnel
        self.assertEqual(snap["connection"], "office")

    def test_json_status_keeps_dns_routes_and_throughput(self):
        payload = json.dumps({
            "server": "vpn.example.test",
            "proto": "sslvpn",
            "ipv4": "10.8.0.12",
            "nameServers": "10.8.0.1",
            "domainSuffixes": "office.example.test",
            "routesv4": "10.8.0.0/24",
            "throughput": 2048.5,
            "connectedSeconds": 9,
        })
        parsed = ctl.parse_status_output(payload)
        self.assertEqual(parsed["dns"], "10.8.0.1")
        self.assertEqual(parsed["routes"], "10.8.0.0/24")
        self.assertEqual(parsed["throughput"], 2048.5)

    def test_markup_dns_suffix_is_clipped_plain_text(self):
        payload = json.dumps({
            "connected": True,
            "domainSuffixes": '<img src="https://example.invalid/tracker">office.example.test',
        })
        parsed = ctl.parse_status_output(payload)
        self.assertTrue(parsed["dnsSuffix"].startswith("<img"))
        self.assertNotIn("\x00", parsed["dnsSuffix"])


class ProfileParsingTest(unittest.TestCase):
    def test_profile_file_omits_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            path.write_text(json.dumps({
                "profiles": [{
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "password": "secret-password",
                    "domain": "Example",
                }]
            }), encoding="utf-8")
            profiles = ctl.load_profiles_from_file(path)
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["name"], "office")
        self.assertNotIn("password", profiles[0])
        dumped = json.dumps(profiles)
        self.assertNotIn("secret-password", dumped)

    def test_markup_profile_name_is_kept_for_plain_text_display(self):
        parsed = ctl.profile_from_mapping({
            "name": '<img src="https://example.invalid/x">',
            "server": "vpn.example.test",
        })
        self.assertFalse(parsed["safe"])
        self.assertIn("<img", parsed["name"])

    def test_connection_table(self):
        table = """
+----+--------+------------------+
| ID | NAME   | SERVER           |
+----+--------+------------------+
| 1  | office | vpn.example.test |
+----+--------+------------------+
"""
        profiles = ctl.parse_connection_table(table)
        self.assertEqual(profiles[0]["name"], "office")
        self.assertEqual(profiles[0]["server"], "vpn.example.test")
        self.assertTrue(profiles[0]["safe"])


class ConnectSafetyTest(unittest.TestCase):
    def test_rejects_shell_and_markup_names(self):
        for name in ("office; reboot", "a b", "$(id)", "<img>", "", "x" * 65):
            self.assertIsNone(ctl.SAFE_NAME.match(name), name)


class AddStdinTest(unittest.TestCase):
    def test_add_reads_one_line_without_waiting_for_eof(self):
        import subprocess
        helper = ROOT / "netextender-ctl.py"
        proc = subprocess.Popen(
            ["python3", "-I", str(helper), "add"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            proc.stdin.write('{"name":"bad name","server":"example.com"}\n')
            proc.stdin.flush()
            # Leave stdin open: the bar does the same after writing the payload.
            proc.wait(timeout=3)
            stdout = proc.stdout.read()
            stderr = proc.stderr.read()
        except Exception:
            proc.kill()
            proc.communicate(timeout=2)
            raise
        finally:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream and not stream.closed:
                    stream.close()
        self.assertEqual(proc.returncode, 2, stderr)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])


DOMAIN_TABLE = """
+-------+---------------------+-------+
| INDEX | NAME                | TYPE  |
+-------+---------------------+-------+
| 0     | Choose During Login |       |
| 1     | MICRON              | local |
+-------+---------------------+-------+
Please select a domain(id) to login:
"""


class DomainChoiceTest(unittest.TestCase):
    def test_reads_the_domain_table(self):
        choices = ctl.parse_domain_choices(DOMAIN_TABLE)
        self.assertEqual([choice["name"] for choice in choices], ["Choose During Login", "MICRON"])

    def test_empty_domain_chooses_login(self):
        choices = ctl.parse_domain_choices(DOMAIN_TABLE)
        self.assertEqual(ctl.choose_domain_id(choices, ""), "0")

    def test_named_domain_matches_case_insensitively(self):
        choices = ctl.parse_domain_choices(DOMAIN_TABLE)
        self.assertEqual(ctl.choose_domain_id(choices, "micron"), "1")

    def test_unknown_domain_is_rejected(self):
        choices = ctl.parse_domain_choices(DOMAIN_TABLE)
        self.assertIsNone(ctl.choose_domain_id(choices, "Other"))


class AddValidationTest(unittest.TestCase):
    def test_accepts_a_normal_connection(self):
        cleaned, error = ctl.validate_add({
            "name": "office",
            "server": "vpn.company.com:4433",
            "username": "ada",
            "domain": "Corp Domain",
            "protocol": "TLS",
            "trust": False,
        })
        self.assertEqual(error, "")
        self.assertEqual(cleaned["server"], "vpn.company.com:4433")
        self.assertEqual(cleaned["protocol"], "TLS")

    def test_add_and_edit_args_never_pass_force_or_always_trust(self):
        cleaned, error = ctl.validate_add({
            "name": "office",
            "server": "vpn.company.com",
            "username": "ada",
            "protocol": "TLS",
        })
        self.assertEqual(error, "")
        for args in (ctl.add_args(cleaned), ctl.edit_args(cleaned)):
            self.assertNotIn("--force", args)
            self.assertNotIn("--always-trust", args)

    def test_rejects_markup_and_shell_input(self):
        for payload in (
            {"name": "<img src=x>", "server": "vpn.company.com"},
            {"name": "office", "server": "vpn.company.com; reboot"},
            {"name": "office", "server": "vpn.company.com", "username": "ada\nroot"},
            {"name": "office", "server": "not a host"},
            {"name": "office", "server": "vpn.company.com", "protocol": "pptp"},
        ):
            cleaned, error = ctl.validate_add(payload)
            self.assertIsNone(cleaned, payload)
            self.assertTrue(error)


class CertificateGateTest(unittest.TestCase):
    def test_detects_a_host_certificate_warning(self):
        warning = (
            "Certificate warning: x509: certificate is not valid for any names, "
            "but wanted to match vpn.example.test"
        )
        self.assertTrue(ctl.certificate_untrusted("", "vpn.example.test", warning))
        self.assertFalse(ctl.certificate_untrusted("Connection office is added", "vpn.example.test", ""))

    def test_untrusted_abort_reports_untrusted_certificate(self):
        result = ctl.finish_add(
            "Certificate warning: untrusted certificate\nDo you want to proceed? (T:Trust, V:View Certificate, Q:Quit)\n",
            "office",
            "vpn.example.test",
            False,
            0,
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "The server certificate is not trusted")

    def test_connected_banner_is_not_treated_as_a_saved_profile(self):
        result = ctl.finish_add(
            "NetExtender has been connected.\nConnected!!!\n",
            "office",
            "vpn.example.test",
            False,
            0,
        )
        self.assertFalse(result["ok"])
        self.assertIn("Disconnect", result["message"])


class OutputLimitTest(unittest.TestCase):
    def test_run_nxcli_stops_a_process_that_prints_too_much(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, time\n"
                "sys.stdout.write('x' * 70000)\n"
                "sys.stdout.flush()\n"
                "time.sleep(30)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                started = __import__("time").monotonic()
                code, output, error = ctl.run_nxcli(["status"], 5)
                elapsed = __import__("time").monotonic() - started
            finally:
                ctl.NXCLI = old
        self.assertEqual(error, "nxcli output was too large")
        self.assertEqual(code, 1)
        self.assertLessEqual(len(output), ctl.MAX_OUTPUT)
        self.assertLess(elapsed, 4)


class LoginPromptTest(unittest.TestCase):
    def test_password_prompt_is_secret(self):
        prompt = ctl.classify_prompt("Connecting\nPassword:")
        self.assertEqual(prompt["kind"], "password")
        self.assertTrue(prompt["secret"])

    def test_certificate_choice_lists_accept_and_decline(self):
        prompt = ctl.classify_prompt("Do you want to proceed?  (A:Accept, D:Decline)")
        self.assertEqual(prompt["kind"], "choice")
        self.assertEqual([choice["id"] for choice in prompt["choices"]], ["A", "D"])

    def test_passcode_prompt_is_secret(self):
        prompt = ctl.classify_prompt("Select OTP Method\nInput the passcode:")
        self.assertEqual(prompt["kind"], "passcode")
        self.assertTrue(prompt["secret"])

    def test_otp_wait_is_recognized_from_the_cli_prompt(self):
        text = "Get a verification code from the two-factor authentication app and verify your identity.\nDo you want to proceed? (I:Input Passcode, Q:Quit)"
        self.assertTrue(ctl.otp_waiting(text))
        self.assertFalse(ctl.otp_waiting("Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)"))

    def test_otp_menu_lists_passcode_and_quit(self):
        prompt = ctl.classify_prompt("Do you want to proceed? (C:Change Method, I:Input Passcode, Q:Quit)")
        self.assertEqual(prompt["kind"], "choice")
        self.assertEqual([choice["id"] for choice in prompt["choices"]], ["C", "I", "Q"])
        self.assertEqual(ctl.passcode_menu_choice(prompt), "I")
        simple = ctl.classify_prompt("Do you want to proceed? (I:Input Passcode, Q:Quit)")
        self.assertEqual(ctl.passcode_menu_choice(simple), "I")
        cert = ctl.classify_prompt("Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)")
        self.assertEqual(ctl.passcode_menu_choice(cert), "")

    def test_certificate_trust_menu_uses_trust_view_and_quit(self):
        prompt = ctl.classify_prompt(
            "Subject: CN=vpn.example.test\n"
            "Issuer: CN=vpn.example.test\n"
            "SHA-256: AA:BB:CC\n"
            "Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)"
        )
        self.assertEqual([choice["id"] for choice in prompt["choices"]], ["T", "V", "Q"])
        self.assertIn("Subject: CN=vpn.example.test", prompt["detail"])
        self.assertIn("SHA-256: AA:BB:CC", prompt["detail"])

    def test_password_change_and_pin_prompts_are_secret(self):
        old = ctl.classify_prompt("Old Password:")
        new = ctl.classify_prompt("New Password:")
        pin = ctl.classify_prompt("Please input PIN:")
        self.assertEqual(old["kind"], "password")
        self.assertTrue(old["secret"])
        self.assertEqual(new["kind"], "password")
        self.assertTrue(pin["secret"])
        self.assertEqual(pin["kind"], "pin")

    def test_notice_prompt_offers_yes_no_and_exit(self):
        prompt = ctl.classify_prompt("Connect Notice:\nIs that OK? [y]es [n]o [e]xit:")
        self.assertEqual(prompt["kind"], "choice")
        self.assertEqual([choice["id"] for choice in prompt["choices"]], ["y", "n", "e"])

    def test_connect_session_answers_prompts_without_a_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Password:')\n"
                "sys.stdout.flush()\n"
                "password = sys.stdin.readline()\n"
                "sys.stdout.write('\\nDo you want to proceed? (I:Input Passcode, Q:Quit)')\n"
                "sys.stdout.flush()\n"
                "menu = sys.stdin.readline()\n"
                "if menu.strip() != 'I':\n"
                "    sys.stdout.write('\\nLogin failed\\n')\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('\\nInput the passcode:')\n"
                "sys.stdout.flush()\n"
                "code = sys.stdin.readline()\n"
                "if password.strip() == 'secret' and code.strip() == '123456':\n"
                "    sys.stdout.write('\\nConnected!!!\\n')\n"
                "else:\n"
                "    sys.stdout.write('\\nLogin failed\\n')\n"
                "    sys.exit(1)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            env = dict(**{k: v for k, v in __import__("os").environ.items()})
            # The helper hardcodes NXCLI. Point a copy at the fake client.
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                "def session_connected():\n    return bool(snapshot().get(\"connected\"))",
                "def session_connected():\n    return False",
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")
            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "connect-session", "office"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            lines = []
            try:
                deadline = __import__("time").monotonic() + 8
                answered = 0
                while __import__("time").monotonic() < deadline:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    lines.append(line)
                    event = json.loads(line)
                    if event.get("event") == "prompt" and answered == 0:
                        proc.stdin.write(json.dumps({"answer": "secret"}) + "\n")
                        proc.stdin.flush()
                        answered = 1
                    elif event.get("event") == "prompt" and answered == 1:
                        proc.stdin.write(json.dumps({"answer": "123456"}) + "\n")
                        proc.stdin.flush()
                        answered = 2
                    elif event.get("event") == "done":
                        break
                proc.wait(timeout=3)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate(timeout=2)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream and not stream.closed:
                        stream.close()
        done = [json.loads(line) for line in lines if '"done"' in line]
        self.assertTrue(done, lines)
        self.assertTrue(done[-1].get("ok"), done[-1])
        blob = "".join(lines)
        self.assertNotIn("Password:secret", blob)
        self.assertNotIn("passcode:123456", blob)
        self.assertNotIn("123456", blob)
        for line in lines:
            event = json.loads(line)
            if event.get("event") == "prompt":
                self.assertNotIn("secret", str(event.get("prompt") or ""))
                self.assertNotIn("123456", json.dumps(event))


class QmlSinkTest(unittest.TestCase):
    def test_dynamic_text_uses_plain_text(self):
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        self.assertNotIn("textFormat: Text.AutoText", panel)
        for needle in (
            "profileRow.profileName",
            "profileRow.profileMeta",
            "root.errorText",
            "root.tooltipText",
        ):
            self.assertIn(needle, panel)
        self.assertIn("textFormat: Text.PlainText", panel)

    def test_service_never_interpolates_profile_names_into_a_shell(self):
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        self.assertIn('helperCommand(["connect-session", String(name)])', service)
        self.assertNotIn("nxcli connect", service)
        self.assertIn('helperCommand([mode === "edit" ? "edit-session" : "add-session"])', service)
        self.assertIn("stdinEnabled = true", service)
        self.assertNotIn("bash", service)
        self.assertNotIn('bar.run("nxcli connect', service)
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        self.assertIn("nx.addProfile", panel)
        self.assertIn("blocked: root.formOpen || (root.loginActive && nx.loginChoices.length === 0) || root.manageFieldActive", panel)
        self.assertIn('tooltipText: strings.t("action.add")', panel)
        self.assertIn('iconText: "󰐕"', panel)
        self.assertNotIn('text: strings.t("action.add")', panel)
        self.assertIn("onClicked: root.openForm()", panel)
        self.assertIn("Keys.onEscapePressed: root.dismissForm()", panel)
        self.assertIn("if (nx.adding) nx.cancelAdd()", panel)
        self.assertIn("onClicked: root.dismissForm()", panel)
        self.assertNotIn("Keys.onEscapePressed: root.closeForm()", panel)
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        self.assertIn("readonly property bool busy: actionProcess.running || addProcess.running || manageProcess.running || loginProcess.running || connecting", service)
        self.assertNotIn("busy: statusProcess.running", service)
        self.assertIn("if (!lastErrorSticky) lastError = Model.plainText(parsed.error, 200)", service)
        self.assertIn("Still checking NetExtender", service)
        self.assertIn("root._addSettled = true", service)
        self.assertIn("id: formError", panel)
        self.assertIn("visible: root.errorText !== \"\"", panel)
        self.assertIn('strings.t("profiles.locked")', panel)
        self.assertIn('iconText: "󰋽"', panel)
        self.assertIn('tooltipText: strings.t("profiles.locked")', panel)
        self.assertNotIn("lockedInfo.tipVisible", panel)
        self.assertIn('"profiles.locked": "Disconnect to edit connections"', (ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        self.assertIn('"profiles.locked": "Disconnetti per modificare le connessioni"', (ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))
        self.assertIn("if (changesLocked) return", panel)
        self.assertIn("strings.t(key)", panel)
        self.assertIn('strings.t("status.dnsSuffix")', panel)
        self.assertIn("value: root.dnsSuffix", panel)
        self.assertNotIn('strings.t("status.domain")', panel)
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        self.assertIn("dnsSuffix = Model.plainText(parsed.dnsSuffix, 128)", service)
        english = (ROOT / "i18n" / "en.json").read_text(encoding="utf-8")
        italian = (ROOT / "i18n" / "it.json").read_text(encoding="utf-8")
        self.assertIn('"status.dnsSuffix": "DNS suffix"', english)
        self.assertIn('"status.dnsSuffix": "Suffisso DNS"', italian)
        self.assertIn('strings.t("status.dns")', panel)
        self.assertIn('strings.t("action.certs")', panel)
        self.assertIn("nx.answerLogin", panel)
        self.assertIn("connect-session", service)
        self.assertNotIn("openGui", panel)
        self.assertNotIn("Apri NetExtender", panel)
        self.assertIn("nx.pickCertificate(strings.t(\"certs.pickerTitle\"))", panel)
        self.assertIn("nx.answerLogin", panel)
        self.assertIn('strings.t("login.password")', panel)
        self.assertIn("omarchy-file-select", service)
        self.assertIn("Commons.Translations { id: strings", panel)
        self.assertIn("Commons.ShellIpc {", panel)
        self.assertIn("fittedContentHeight(panel.loadedContentHeight)", panel)
        self.assertIn('focusSection = "header"', panel)
        self.assertIn('tooltipText: root.detailsOpen ? strings.t("status.hideDetails") : strings.t("status.details")', panel)
        self.assertIn('iconText: root.detailsOpen ? "󰅃" : "󰅀"', panel)
        self.assertNotIn('text: root.detailsOpen ? strings.t("status.hideDetails")', panel)
        self.assertNotIn('strings.t("connected.lock")', panel)
        self.assertNotIn('strings.t("hint.keys")', panel)
        self.assertIn("ManageButton {", panel)
        self.assertIn('page = "manage"', panel)
        self.assertIn('iconText: "󰒓"', panel)
        self.assertIn('tooltipText: strings.t("action.settings")', panel)
        self.assertNotIn("id: settingsButton\n                    anchors.verticalCenter: parent.verticalCenter\n                    bordered: true", panel)
        self.assertNotIn("id: addButton\n                anchors.right: parent.right\n                anchors.verticalCenter: parent.verticalCenter\n                bordered: true", panel)
        self.assertIn('strings.t("action.advanced")', panel)
        self.assertIn('iconGlyph: "󰘮"', panel)
        self.assertIn('"action.advanced": "Advanced"', (ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        self.assertIn('"action.advanced": "Avanzate"', (ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))
        self.assertNotIn("action.tools", panel)
        self.assertIn('visible: root.page === "manage"', panel)
        self.assertNotIn('strings.t("manage")', panel)
        self.assertNotIn("id: actionRow", panel)
        self.assertIn('tooltipText: strings.t("action.edit")', panel)
        self.assertIn('tooltipText: confirming ? strings.t("action.deleteConfirm") : strings.t("action.delete")', panel)
        self.assertNotIn('text: strings.t("action.edit")', panel)
        self.assertNotIn('strings.t("action.addHelp")', panel)
        self.assertNotIn('"action.addHelp"', (ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        self.assertNotIn('"action.addHelp"', (ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))

    def test_known_helper_errors_have_translation_keys(self):
        model = (ROOT / "Model.js").read_text(encoding="utf-8")
        english = (ROOT / "i18n" / "en.json").read_text(encoding="utf-8")
        italian = (ROOT / "i18n" / "it.json").read_text(encoding="utf-8")
        self.assertIn("function errorKey", model)
        self.assertIn('"Disconnect NetExtender before adding a connection": "error.connected"', model)
        self.assertIn('"error.connected"', english)
        self.assertIn("Disconnetti NetExtender prima di aggiungere una connessione.", italian)
        self.assertIn('"Disconnect NetExtender before changing a connection": "error.connectedChange"', model)
        self.assertIn('"Could not save the proxy": "error.proxySave"', model)
        self.assertIn('"error.proxySave"', english)
        self.assertIn("Non è stato possibile salvare il proxy.", italian)

    def test_recent_log_skips_blank_lines_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "ui.log").write_text("ready\n\npassword hidden\nstill ready\n", encoding="utf-8")
            old_service = ctl.SERVICE_LOG
            old_user = ctl.USER_LOG_DIR
            ctl.SERVICE_LOG = folder / "missing.log"
            ctl.USER_LOG_DIR = folder
            try:
                lines = ctl.recent_log()
            finally:
                ctl.SERVICE_LOG = old_service
                ctl.USER_LOG_DIR = old_user
        self.assertEqual(lines, ["ready", "<redacted>", "still ready"])

    def test_settings_match_includes_the_saml_browser(self):
        saved = {
            "mtu": 1420,
            "forceTls12Only": False,
            "disableAutoUpgrade": True,
            "browser": "firefox",
        }
        wanted = dict(saved)
        self.assertTrue(ctl.settings_match(saved, wanted))
        wanted["browser"] = "chrome"
        self.assertFalse(ctl.settings_match(saved, wanted))

    def test_helper_error_messages_are_mapped(self):
        helper = (ROOT / "netextender-ctl.py").read_text(encoding="utf-8")
        model = (ROOT / "Model.js").read_text(encoding="utf-8")
        english = (ROOT / "i18n" / "en.json").read_text(encoding="utf-8")
        italian = (ROOT / "i18n" / "it.json").read_text(encoding="utf-8")
        messages = set()
        for line in helper.splitlines():
            if '"message":' not in line and "message:" not in line:
                continue
            for quote in ('"',):
                start = 0
                while True:
                    left = line.find(quote, start)
                    if left < 0:
                        break
                    right = line.find(quote, left + 1)
                    if right < 0:
                        break
                    text = line[left + 1:right]
                    if text[:1].isupper() and " " in text:
                        messages.add(text)
                    start = right + 1
        skip = {
            "Could not add the connection",
            "Connection added",
            "Connection updated",
            "Connection deleted",
            "Saved password forgotten",
            "Certificate removed",
            "Logs exported",
            "Debug log updated",
            "Settings saved",
            "Proxy disabled",
            "Proxy saved",
            "Disconnected",
            "No pending login",
            "Connecting",
            "Done",
            "Complete sign-in in the browser",
            "Scan the QR code, then enter the passcode",
            "Review the connection notice",
        }
        missing = []
        for message in sorted(messages - skip):
            needle = f'"{message}":'
            if needle not in model:
                missing.append(message)
                continue
            key = model.split(needle, 1)[1].split('"', 2)[1]
            self.assertIn(f'"{key}"', english, message)
            self.assertIn(f'"{key}"', italian, message)
        self.assertEqual(missing, [])
        self.assertEqual(set(json.loads(english)), set(json.loads(italian)))

    def test_password_prompt_can_be_saved_and_change_prompts_cannot(self):
        login = ctl.classify_prompt("Password:")
        old = ctl.classify_prompt("Old Password:")
        new = ctl.classify_prompt("New Password:")
        self.assertTrue(login["saveable"])
        self.assertFalse(old["saveable"])
        self.assertFalse(new["saveable"])

    def test_keyring_round_trip_stays_out_of_helper_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / "secret-tool"
            tool.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                "store = Path(__file__).with_suffix('.store')\n"
                "args = sys.argv[2:]\n"
                "attrs = []\n"
                "i = 0\n"
                "while i < len(args):\n"
                "    if args[i] == '--label':\n"
                "        i += 2\n"
                "        continue\n"
                "    attrs.append(args[i])\n"
                "    i += 1\n"
                "key = '\\n'.join(attrs)\n"
                "data = json.loads(store.read_text()) if store.exists() else {}\n"
                "if sys.argv[1] == 'store':\n"
                "    data[key] = sys.stdin.read()\n"
                "    store.write_text(json.dumps(data))\n"
                "    raise SystemExit(0)\n"
                "if sys.argv[1] == 'lookup':\n"
                "    if key not in data:\n"
                "        raise SystemExit(1)\n"
                "    sys.stdout.write(data[key])\n"
                "    raise SystemExit(0)\n"
                "if sys.argv[1] == 'clear':\n"
                "    data.pop(key, None)\n"
                "    store.write_text(json.dumps(data))\n"
                "    raise SystemExit(0)\n"
                "raise SystemExit(2)\n",
                encoding="utf-8",
            )
            tool.chmod(0o755)
            old = ctl.SECRET_TOOL
            ctl.SECRET_TOOL = str(tool)
            try:
                self.assertTrue(ctl.store_password("office", "ada", "vpn.example.test:443", "secret-password"))
                self.assertTrue(ctl.password_saved("office", "ada", "vpn.example.test:443"))
                self.assertEqual(ctl.lookup_password("office", "ada", "vpn.example.test:443"), "secret-password")
                dumped = json.dumps({"saved": ctl.password_saved("office", "ada", "vpn.example.test:443")})
                self.assertNotIn("secret-password", dumped)
                self.assertFalse(ctl.store_password("office", "ada", "vpn.example.test:443", "bad\nsecret"))
                self.assertTrue(ctl.clear_password("office", "ada", "vpn.example.test:443"))
                self.assertFalse(ctl.password_saved("office", "ada", "vpn.example.test:443"))
            finally:
                ctl.SECRET_TOOL = old

    def test_panel_takes_the_connection_password_from_the_form(self):
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        self.assertIn("password: formPassword", panel)
        self.assertIn('strings.t("form.password")', panel)
        self.assertNotIn('strings.t("login.savePassword")', panel)
        self.assertNotIn("payload.save = true", service)
        self.assertIn('"form.password": "Password"', (ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        self.assertIn('"form.passwordKeep": "Lascia vuoto per mantenere la password salvata"', (ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))

    def test_cli_version_warning_ignores_the_build_number(self):
        banner = "SonicWall NetExtender for Linux - Version 10.3.6(39)\n"
        self.assertEqual(ctl.parse_cli_version(banner), "10.3.6")
        self.assertFalse(ctl.cli_version_mismatch("10.3.6"))
        self.assertTrue(ctl.cli_version_mismatch("10.3.7"))
        self.assertFalse(ctl.cli_version_mismatch(""))
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        english = (ROOT / "i18n" / "en.json").read_text(encoding="utf-8")
        italian = (ROOT / "i18n" / "it.json").read_text(encoding="utf-8")
        self.assertIn('strings.t("warning.cliVersion").arg(nx.cliVersion)', panel)
        self.assertIn("cliVersionMismatch = parsed.cliVersionMismatch === true", service)
        self.assertIn("NetExtender 10.3.6", readme)
        self.assertIn('"warning.cliVersion"', english)
        self.assertIn('"warning.cliVersion"', italian)
        self.assertEqual(set(json.loads(english)), set(json.loads(italian)))

    def test_review_fixes_stay_in_the_panel_and_service(self):
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        helper = (ROOT / "netextender-ctl.py").read_text(encoding="utf-8")
        self.assertNotIn("--always-trust", helper)
        self.assertNotIn("formTrust", panel)
        self.assertIn("nx.loginDetail", panel)
        self.assertIn("function connectVpn(): string {\n      if (root.active) return \"ok\"", panel)
        self.assertNotIn("function connectVpn(): string { root.toggleVpn(); return \"ok\" }", panel)
        self.assertIn("property real sentBytes: 0", service)
        self.assertIn("property real recvBytes: 0", service)
        self.assertIn("parsed.ok !== true", service)
        self.assertIn("_pendingManage", service)
        self.assertIn("else if (actionFocus === \"edit\") actionFocus = \"delete\"", panel)
        self.assertIn("root.activateLoginChoice()", panel)
        self.assertIn("hasCursor: index === root.loginChoiceIndex", panel)


class ReviewFixTest(unittest.TestCase):
    def test_profile_match_requires_the_exact_server_and_protocol(self):
        profile = {
            "name": "office",
            "server": "vpn.example.test:443",
            "username": "ada",
            "domain": "Example",
            "protocol": "TLS",
        }
        cleaned = {
            "name": "office",
            "server": "vpn.example.test",
            "username": "ada",
            "domain": "Example",
            "protocol": "TLS",
        }
        self.assertTrue(ctl.profile_matches(profile, cleaned))
        cleaned["server"] = "vpn.example"
        self.assertFalse(ctl.profile_matches(profile, cleaned))
        cleaned["server"] = "vpn.example.test"
        cleaned["protocol"] = "WireGuard"
        self.assertFalse(ctl.profile_matches(profile, cleaned))

    def test_password_rejection_ignores_later_login_failures(self):
        self.assertTrue(ctl.password_rejected("Error: invalid password"))
        self.assertFalse(ctl.password_rejected("Login failed"))
        self.assertFalse(ctl.password_rejected("Input the passcode:\nLogin failed"))
        self.assertFalse(ctl.password_rejected("Unable to connect"))

    def test_blank_edit_moves_the_saved_password_to_the_new_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / "secret-tool"
            tool.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                "store = Path(__file__).with_suffix('.store')\n"
                "args = sys.argv[2:]\n"
                "attrs = []\n"
                "i = 0\n"
                "while i < len(args):\n"
                "    if args[i] == '--label':\n"
                "        i += 2\n"
                "        continue\n"
                "    attrs.append(args[i])\n"
                "    i += 1\n"
                "key = '\\n'.join(attrs)\n"
                "data = json.loads(store.read_text()) if store.exists() else {}\n"
                "if sys.argv[1] == 'store':\n"
                "    data[key] = sys.stdin.read()\n"
                "    store.write_text(json.dumps(data))\n"
                "    raise SystemExit(0)\n"
                "if sys.argv[1] == 'lookup':\n"
                "    if key not in data:\n"
                "        raise SystemExit(1)\n"
                "    sys.stdout.write(data[key])\n"
                "    raise SystemExit(0)\n"
                "if sys.argv[1] == 'clear':\n"
                "    data.pop(key, None)\n"
                "    store.write_text(json.dumps(data))\n"
                "    raise SystemExit(0)\n"
                "raise SystemExit(2)\n",
                encoding="utf-8",
            )
            tool.chmod(0o755)
            profile = Path(tmp) / "profile.json"
            profile.write_text(json.dumps({"profiles": [{
                "name": "office",
                "server": "vpn.example.test",
                "port": "443",
                "username": "ada",
                "domain": "Example",
                "protocol": "TLS",
            }]}), encoding="utf-8")
            old_tool = ctl.SECRET_TOOL
            old_profile = ctl.PROFILE_FILE
            ctl.SECRET_TOOL = str(tool)
            ctl.PROFILE_FILE = profile
            try:
                self.assertTrue(ctl.store_password("office", "ada", "vpn.example.test:443", "secret-password"))
                previous = ctl.profile_identity("office")
                profile.write_text(json.dumps({"profiles": [{
                    "name": "office",
                    "server": "vpn.example.test",
                    "port": "443",
                    "username": "grace",
                    "domain": "Example",
                    "protocol": "TLS",
                }]}), encoding="utf-8")
                warning = ctl.retain_connection_password("office", previous, "")
                self.assertEqual(warning, "")
                self.assertFalse(ctl.password_saved("office", "ada", "vpn.example.test:443"))
                self.assertEqual(ctl.lookup_password("office", "grace", "vpn.example.test:443"), "secret-password")
            finally:
                ctl.SECRET_TOOL = old_tool
                ctl.PROFILE_FILE = old_profile

    def test_failed_edit_is_not_reported_as_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile.json"
            profile.write_text(json.dumps({"profiles": [{
                "name": "office",
                "server": "vpn.example.test",
                "port": "443",
                "username": "ada",
                "domain": "Example",
                "protocol": "TLS",
            }]}), encoding="utf-8")
            old_profile = ctl.PROFILE_FILE
            old_connected = ctl.session_connected
            old_pending = ctl.pending_login
            old_edit = ctl.run_nxcli_add
            ctl.PROFILE_FILE = profile
            ctl.session_connected = lambda: False
            ctl.pending_login = lambda: False
            ctl.run_nxcli_add = lambda *args, **kwargs: {"ok": False, "message": "Update connection 'office' failed"}
            try:
                result = ctl.edit_connection({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "Example",
                    "protocol": "TLS",
                    "trust": False,
                    "password": "",
                })
            finally:
                ctl.PROFILE_FILE = old_profile
                ctl.session_connected = old_connected
                ctl.pending_login = old_pending
                ctl.run_nxcli_add = old_edit
        self.assertFalse(result["ok"])
        self.assertIn("failed", result["message"].lower())

    def test_settings_save_applies_every_changed_property(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp) / "setting.json"
            settings.write_text(json.dumps({
                "mtu": 1420,
                "forceTls12Only": False,
                "disableAutoUpgrade": False,
                "useBrowser": "default",
            }), encoding="utf-8")
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                "path = Path(sys.argv[0]).with_name('setting.json')\n"
                "data = json.loads(path.read_text())\n"
                "def menu():\n"
                "    sys.stdout.write('Input the index of property to edit ([Q] for Quit): ')\n"
                "    sys.stdout.flush()\n"
                "while True:\n"
                "    menu()\n"
                "    choice = sys.stdin.readline().strip()\n"
                "    if choice.lower() == 'q':\n"
                "        sys.stdout.write('New Settings:\\nSave? ([y]es / [n]o): ')\n"
                "        sys.stdout.flush()\n"
                "        if sys.stdin.readline().strip().lower().startswith('y'):\n"
                "            path.write_text(json.dumps(data))\n"
                "            sys.stdout.write('Update settings successfully.\\n')\n"
                "        else:\n"
                "            sys.stdout.write('User canceled\\n')\n"
                "        sys.stdout.flush()\n"
                "        break\n"
                "    if choice == '1':\n"
                "        sys.stdout.write('Set the MTU value(1000-9000): ')\n"
                "        sys.stdout.flush()\n"
                "        data['mtu'] = int(sys.stdin.readline().strip())\n"
                "    elif choice == '2':\n"
                "        sys.stdout.write('Force TLS 1.2 only? ([Y]es or [N]o): ')\n"
                "        sys.stdout.flush()\n"
                "        data['forceTls12Only'] = sys.stdin.readline().strip().lower().startswith('y')\n"
                "    elif choice == '3':\n"
                "        sys.stdout.write('Disable auto upgrade? ([Y]es or [N]o): ')\n"
                "        sys.stdout.flush()\n"
                "        data['disableAutoUpgrade'] = sys.stdin.readline().strip().lower().startswith('y')\n"
                "    elif choice == '4':\n"
                "        sys.stdout.write(\n"
                "            '| ID | BROWSER |\\n'\n"
                "            '| 0  | Default Browser |\\n'\n"
                "            '| 1  | Firefox |\\n'\n"
                "            '| 2  | Google Chrome |\\n'\n"
                "            '| 3  | Brave |\\n'\n"
                "            '| 4  | Microsoft Edge |\\n'\n"
                "            '| 5  | Opera |\\n'\n"
                "            'Choose the index of Browser: '\n"
                "        )\n"
                "        sys.stdout.flush()\n"
                "        mapping = {'0': 'default', '1': 'firefox', '2': 'chrome', '3': 'brave', '4': 'edge', '5': 'opera'}\n"
                "        idx = sys.stdin.readline().strip()\n"
                "        if idx not in mapping:\n"
                "            sys.stdout.write(f\"Invalid browser id '{idx}'\\n\")\n"
                "            sys.stdout.flush()\n"
                "            raise SystemExit(1)\n"
                "        data['useBrowser'] = mapping[idx]\n"
                "    else:\n"
                "        sys.stdout.write('Error: Unexpected value\\n')\n"
                "        sys.stdout.flush()\n"
                "        raise SystemExit(1)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_binary = ctl.NXCLI
            old_settings = ctl.SETTING_FILE
            old_connected = ctl.session_connected
            ctl.NXCLI = str(binary)
            ctl.SETTING_FILE = settings
            ctl.session_connected = lambda: False
            try:
                result = ctl.save_settings({
                    "mtu": 1400,
                    "forceTls12Only": True,
                    "disableAutoUpgrade": True,
                    "browser": "firefox",
                })
            finally:
                ctl.NXCLI = old_binary
                ctl.SETTING_FILE = old_settings
                ctl.session_connected = old_connected
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["settings"]["mtu"], 1400)
        self.assertTrue(result["settings"]["forceTls12Only"])
        self.assertTrue(result["settings"]["disableAutoUpgrade"])
        self.assertEqual(result["settings"]["browser"], "firefox")

    def test_certificate_password_is_not_returned_in_the_command_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Input the certficate password: ')\n"
                "sys.stdout.flush()\n"
                "password = sys.stdin.readline().strip()\n"
                "sys.stdout.write('Error: invalid certificate: ' + password + '\\n')\n"
                "sys.stdout.flush()\n"
                "raise SystemExit(1)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                result = ctl.drive_nxcli(
                    ["cert", "add", "/tmp/client.p12"],
                    lambda text: "password" if "password" in text.lower() else "",
                    "cert-secret",
                    5,
                )
            finally:
                ctl.NXCLI = old
        self.assertFalse(result["ok"])
        self.assertNotIn("cert-secret", result["message"])
        self.assertIn("<redacted>", result["message"])

    def test_snapshot_when_nxcli_missing_skips_service_and_tunnel_probes(self):
        old_binary = ctl.nxcli_binary
        old_service = ctl.service_active
        old_tunnel = ctl.tunnel_up
        old_run = ctl.run_nxcli
        old_profiles = ctl.load_profiles
        old_version = ctl.cli_version
        calls = []
        ctl.nxcli_binary = lambda: None
        ctl.service_active = lambda: calls.append("service") or True
        ctl.tunnel_up = lambda: calls.append("tunnel") or True
        ctl.run_nxcli = lambda *args, **kwargs: calls.append("run") or (0, "", "")
        ctl.load_profiles = lambda: calls.append("profiles") or []
        ctl.cli_version = lambda: calls.append("version") or "10.3.6"
        try:
            snap = ctl.snapshot()
            managed = ctl.manage_snapshot()
        finally:
            ctl.nxcli_binary = old_binary
            ctl.service_active = old_service
            ctl.tunnel_up = old_tunnel
            ctl.run_nxcli = old_run
            ctl.load_profiles = old_profiles
            ctl.cli_version = old_version
        self.assertEqual(calls, [])
        self.assertTrue(snap["ok"])
        self.assertFalse(snap["installed"])
        self.assertFalse(snap["service"])
        self.assertFalse(snap["connected"])
        self.assertEqual(snap["profiles"], [])
        self.assertEqual(snap["cliVersion"], "")
        self.assertFalse(snap["cliVersionMismatch"])
        self.assertEqual(snap["error"], "")
        self.assertTrue(managed["ok"])
        self.assertEqual(managed["certs"], [])
        self.assertEqual(managed["log"], [])

    def test_missing_cli_ux_guards_panel_and_service(self):
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        english = json.loads((ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        italian = json.loads((ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))
        self.assertIn('strings.t("meta.checking")', panel)
        self.assertIn('strings.t("missing.title")', panel)
        self.assertIn('strings.t("missing.help")', panel)
        self.assertIn('readonly property string installCommand: "yay -S netextender"', panel)
        self.assertIn('readonly property string startServiceCommand: "systemctl enable --now NEService.service"', panel)
        self.assertIn('strings.t("stopped.title")', panel)
        self.assertIn('strings.t("stopped.help")', panel)
        self.assertIn('if (showServiceStopped && key === "error.stopped") return ""', panel)
        self.assertIn('strings.t("action.copy")', panel)
        self.assertIn('strings.t("action.copied")', panel)
        self.assertIn('strings.t("error.copy")', panel)
        self.assertIn("if (nx.copyText(cmdBox.command)) root._pendingCopyKey = cmdBox.copyKey", panel)
        self.assertIn('copyProcess.command = ["wl-copy"]', service)
        self.assertIn("signal copied(bool ok)", service)
        self.assertIn("visible: root.installed && root.page === \"main\" && !root.loginActive && !root.formOpen", panel)
        self.assertIn("visible: !root.installed && !root.preview && nx.statusReady && nx.statusOk && root.page === \"main\" && !root.loginActive", panel)
        self.assertIn("property bool statusOk: false", service)
        self.assertIn("if (!installed) return []", panel)
        self.assertIn("if (!installed || formOpen) return", panel)
        self.assertIn("if (!installed || formOpen || loginActive) return", panel)
        self.assertIn("if (!installed || manageProcess.running || loginProcess.running) return", service)
        self.assertIn("if (!installed || pickerProcess.running || loginProcess.running) return", service)
        for key in ("meta.checking", "missing.title", "missing.help", "stopped.title", "stopped.help", "action.copy", "action.copied", "error.copy"):
            self.assertIn(key, english)
            self.assertIn(key, italian)
        self.assertEqual(set(english), set(italian))

    def test_export_logs_uses_private_dir_and_refuses_symlinks(self):
        import os
        import stat
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            state_dir.mkdir(mode=0o755)
            export_root = state_dir / "io.github.gbordiga.nx-vpn-panel" / "logs"

            old_root = ctl.LOG_EXPORT_ROOT
            old_run = ctl.run_nxcli
            ctl.LOG_EXPORT_ROOT = export_root
            ctl.run_nxcli = lambda args, timeout: (0, "Exported", "")
            try:
                res = ctl.export_logs()
                self.assertTrue(res["ok"], res)
                exported = Path(res["path"])
                self.assertTrue(exported.is_dir())
                self.assertEqual(exported.parent, export_root)
                self.assertEqual(stat.S_IMODE(export_root.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(export_root.parent.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(exported.stat().st_mode), 0o700)

                # Symlink at export root must be refused.
                real_dir = Path(tmp) / "other"
                real_dir.mkdir()
                link_root = Path(tmp) / "app" / "logs"
                link_root.parent.mkdir(mode=0o700)
                os.symlink(real_dir, link_root)
                ctl.LOG_EXPORT_ROOT = link_root
                res_link = ctl.export_logs()
                self.assertFalse(res_link["ok"])
                self.assertEqual(res_link["message"], "Could not create the log export folder")

                # Symlink at app parent dir must also be refused.
                link_parent = Path(tmp) / "linked-app"
                os.symlink(real_dir, link_parent)
                ctl.LOG_EXPORT_ROOT = link_parent / "logs"
                res_parent_link = ctl.export_logs()
                self.assertFalse(res_parent_link["ok"])

                # Symlink at XDG_STATE_HOME base dir must also be refused.
                link_state = Path(tmp) / "linked-state"
                os.symlink(real_dir, link_state)
                ctl.LOG_EXPORT_ROOT = link_state / "io.github.gbordiga.nx-vpn-panel" / "logs"
                res_state_link = ctl.export_logs()
                self.assertFalse(res_state_link["ok"])
            finally:
                ctl.LOG_EXPORT_ROOT = old_root
                ctl.run_nxcli = old_run

    def test_untrusted_edit_is_not_reported_as_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile.json"
            profile.write_text(json.dumps({"profiles": [{
                "name": "office",
                "server": "vpn.example.test",
                "port": "443",
                "username": "ada",
                "domain": "Example",
                "protocol": "TLS",
            }]}), encoding="utf-8")
            old_profile = ctl.PROFILE_FILE
            old_connected = ctl.session_connected
            old_pending = ctl.pending_login
            old_edit = ctl.run_nxcli_add
            ctl.PROFILE_FILE = profile
            ctl.session_connected = lambda: False
            ctl.pending_login = lambda: False
            ctl.run_nxcli_add = lambda *args, **kwargs: {
                "ok": False,
                "message": "The server certificate is not trusted",
            }
            try:
                result = ctl.edit_connection({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "Example",
                    "protocol": "TLS",
                    "password": "",
                })
            finally:
                ctl.PROFILE_FILE = old_profile
                ctl.session_connected = old_connected
                ctl.pending_login = old_pending
                ctl.run_nxcli_add = old_edit
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "The server certificate is not trusted")

    def test_edit_answers_interactive_menu_and_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('What field do you want to edit?\\n[Q]Quit and Save: ')\n"
                "sys.stdout.flush()\n"
                "choice = sys.stdin.readline().strip().lower()\n"
                "if choice != 'q':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Is that OK? [y]es [n]o [e]xit: ')\n"
                "sys.stdout.flush()\n"
                "confirm = sys.stdin.readline().strip().lower()\n"
                "if confirm != 'y':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Update a connection that id = 1\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_log_since = ctl.log_since
            ctl.NXCLI = str(binary)
            ctl.log_since = lambda *args, **kwargs: ""
            try:
                result = ctl.run_nxcli_add(
                    ["connection", "edit", "office", "-s", "vpn.example.test", "-v", "Auto", "-u", "ada", "-d", "CORP"],
                    "CORP",
                    5,
                    name="office",
                    server="vpn.example.test",
                    existed=True,
                    log_at=0,
                )
            finally:
                ctl.NXCLI = old_nxcli
                ctl.log_since = old_log_since
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["message"], "Connection updated")

    def test_pending_login_detects_state_logging(self):
        old_run = ctl.run_nxcli
        try:
            ctl.run_nxcli = lambda args, timeout: (0, "StateLogging\n", "")
            self.assertTrue(ctl.pending_login())
            ctl.run_nxcli = lambda args, timeout: (0, "NetExtender is disconnected.\n", "")
            self.assertFalse(ctl.pending_login())
        finally:
            ctl.run_nxcli = old_run

    def test_quit_nxcli_sends_ctrl_c_to_cancel_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "canceled"
            script = Path(tmp) / "fake_nxcli.py"
            script.write_text(
                "#!/usr/bin/env python3\n"
                "import signal, sys, time\n"
                f"marker = {str(marker)!r}\n"
                "def on_sigint(_s, _f):\n"
                "    with open(marker, 'w', encoding='utf-8') as fh:\n"
                "        fh.write('sigint')\n"
                "    sys.exit(0)\n"
                "signal.signal(signal.SIGINT, on_sigint)\n"
                "sys.stdout.write('Input password of ada@CORP: ')\n"
                "sys.stdout.flush()\n"
                "time.sleep(10)\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            import os
            import pty
            import select
            pid, fd = pty.fork()
            if pid == 0:
                os.execv(str(script), [str(script)])
            try:
                select.select([fd], [], [], 2)
                os.read(fd, 4096)
                ctl.quit_nxcli(pid, fd, "Input password of ada@CORP: ")
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
            self.assertTrue(marker.is_file())
            self.assertEqual(marker.read_text(encoding="utf-8"), "sigint")

    def test_edit_clear_domain_selects_field_4_and_choose_during_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('What field do you want to edit?\\n[4]Domain [Q]Quit and Save: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '4':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('| 0 | Choose During Login | |\\n| 1 | CORP | local |\\nPlease select a domain(id) to login: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '0':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('What field do you want to edit?\\n[4]Domain [Q]Quit and Save: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().lower() != 'q':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Is that OK? [y]es [n]o [e]xit: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().lower() != 'y':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Update a connection that id = 1\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_log_since = ctl.log_since
            ctl.NXCLI = str(binary)
            ctl.log_since = lambda *args, **kwargs: ""
            try:
                result = ctl.run_nxcli_add(
                    ["connection", "edit", "office"],
                    "",
                    5,
                    name="office",
                    server="vpn.example.test",
                    existed=True,
                    log_at=0,
                    clear_domain=True,
                )
            finally:
                ctl.NXCLI = old_nxcli
                ctl.log_since = old_log_since
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["message"], "Connection updated")

    def test_add_untrusted_cert_saves_with_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Server certificate issue: self signed\\nDo you want to proceed? (T:Trust, V:View Certificate, Q:Quit)')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().upper() != 'Q':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Save this connection anyway? [Y/N]: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().upper() != 'Y':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Connection office is added\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_log_since = ctl.log_since
            ctl.NXCLI = str(binary)
            ctl.log_since = lambda *args, **kwargs: ""
            try:
                result = ctl.run_nxcli_add(
                    ["connection", "add", "office", "-s", "vpn.example.test", "-v", "Auto", "-u", "ada"],
                    "CORP",
                    5,
                    name="office",
                    server="vpn.example.test",
                    existed=False,
                    log_at=0,
                )
            finally:
                ctl.NXCLI = old_nxcli
                ctl.log_since = old_log_since
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["message"], "Connection added")
        self.assertEqual(result.get("warning"), "The server certificate is not verified")

    def test_add_without_username_answers_empty_username_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('| 0 | Choose During Login | |\\n| 1 | CORP | local |\\nPlease select a domain(id) to login: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '0':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Input username: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Connection office is added.\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_log_since = ctl.log_since
            ctl.NXCLI = str(binary)
            ctl.log_since = lambda *args, **kwargs: ""
            try:
                result = ctl.run_nxcli_add(
                    ["connection", "add", "office", "-s", "vpn.example.test", "-v", "Auto"],
                    "",
                    5,
                    name="office",
                    server="vpn.example.test",
                    existed=False,
                    log_at=0,
                )
            finally:
                ctl.NXCLI = old_nxcli
                ctl.log_since = old_log_since
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["message"], "Connection added")

    def test_actions_never_auto_cancel_pending_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            called = []
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                f"with open({str(Path(tmp) / 'called')!r}, 'a', encoding='utf-8') as fh:\n"
                "    fh.write('called\\n')\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_pending = ctl.pending_login
            old_connected = ctl.session_connected
            old_nxcli = ctl.NXCLI
            old_emit = ctl.emit
            ctl.pending_login = lambda: True
            ctl.session_connected = lambda: False
            ctl.NXCLI = str(binary)
            emitted = []
            ctl.emit = lambda payload: emitted.append(payload)
            try:
                res_disconnect = ctl.disconnect()
                res_add = ctl.add_connection({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "Example",
                    "protocol": "TLS",
                    "password": "",
                })
                res_delete = ctl.delete_profile("office")
                res_edit = ctl.edit_connection({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "Example",
                    "protocol": "TLS",
                    "password": "",
                })
                code_connect = ctl.connect_session("office")
            finally:
                ctl.pending_login = old_pending
                ctl.session_connected = old_connected
                ctl.NXCLI = old_nxcli
                ctl.emit = old_emit
            for res in (res_disconnect, res_add, res_delete, res_edit):
                self.assertFalse(res["ok"])
                self.assertEqual(res["message"], "Another NetExtender login is already in progress")
            self.assertEqual(code_connect, 2)
            self.assertEqual(emitted[-1], {
                "event": "done",
                "ok": False,
                "message": "Another NetExtender login is already in progress",
            })
            self.assertFalse((Path(tmp) / "called").exists())
            self.assertEqual(called, [])

    def test_cancel_pending_login_is_explicit_and_clears_when_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            canceled = Path(tmp) / "canceled"
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import signal, sys, time\n"
                f"flag = {str(canceled)!r}\n"
                "def on_int(_s, _f):\n"
                "    with open(flag, 'w', encoding='utf-8') as fh:\n"
                "        fh.write('yes')\n"
                "    sys.exit(0)\n"
                "signal.signal(signal.SIGINT, on_int)\n"
                "sys.stdout.write('Input password of ada@CORP: ')\n"
                "sys.stdout.flush()\n"
                "time.sleep(5)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_run = ctl.run_nxcli
            old_nxcli = ctl.NXCLI
            ctl.NXCLI = str(binary)
            ctl.run_nxcli = lambda args, timeout: (
                (0, "NetExtender is disconnected.\n", "")
                if canceled.is_file()
                else (0, "StateLogging\n", "")
            )
            try:
                result = ctl.cancel_pending_login()
            finally:
                ctl.run_nxcli = old_run
                ctl.NXCLI = old_nxcli
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["message"], "Login canceled")
            self.assertTrue(canceled.is_file())

    def test_cancel_pending_login_noop_when_clear_status_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            called = Path(tmp) / "called"
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                f"with open({str(called)!r}, 'w', encoding='utf-8') as fh:\n"
                "    fh.write('called')\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_run = ctl.run_nxcli
            old_nxcli = ctl.NXCLI
            ctl.run_nxcli = lambda args, timeout: (0, "NetExtender is disconnected.\n", "")
            ctl.NXCLI = str(binary)
            try:
                result = ctl.cancel_pending_login()
            finally:
                ctl.run_nxcli = old_run
                ctl.NXCLI = old_nxcli
            self.assertTrue(result["ok"])
            self.assertEqual(result["message"], "No pending login")
            self.assertFalse(called.exists())

    def test_cancel_pending_login_fails_when_nxcli_missing(self):
        old_binary = ctl.nxcli_binary
        old_run = ctl.run_nxcli
        ctl.nxcli_binary = lambda: None
        ctl.run_nxcli = lambda args, timeout: (127, "", "nxcli is not installed")
        try:
            result = ctl.cancel_pending_login()
        finally:
            ctl.nxcli_binary = old_binary
            ctl.run_nxcli = old_run
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "nxcli is not installed")

    def test_cancel_pending_login_fails_when_precheck_status_unavailable(self):
        cases = [
            ((124, "", "timed out"), "Status error"),
            ((1, "", ""), "Status error"),
            ((0, "", ""), "Status error"),
            ((0, "unexpected output\n", ""), "Status error"),
            ((0, "Error: not connected to daemon\n", ""), "Status error"),
            ((1, "Connect to NX service failed\n", ""), "NetExtender service is not reachable"),
            ((1, "Failed to set terminal\n", ""), "nxcli needs a terminal"),
            ((1, "", "nxcli output was too large"), "nxcli output was too large"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            called = Path(tmp) / "called"
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                f"with open({str(called)!r}, 'w', encoding='utf-8') as fh:\n"
                "    fh.write('called')\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_run = ctl.run_nxcli
            old_nxcli = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                for probe, expected in cases:
                    ctl.run_nxcli = lambda args, timeout, response=probe: response
                    result = ctl.cancel_pending_login()
                    self.assertFalse(result["ok"], (probe, result))
                    self.assertEqual(result["message"], expected, (probe, result))
            finally:
                ctl.run_nxcli = old_run
                ctl.NXCLI = old_nxcli
            self.assertFalse(called.exists())

    def test_cancel_pending_login_fails_when_postcheck_status_unavailable(self):
        post_cases = [
            (124, "", "timed out"),
            (1, "", ""),
            (0, "", ""),
            (0, "unexpected status banner\n", ""),
            (1, "Connect to NX service failed\n", ""),
            (0, json.dumps({"state": "unknown"}), ""),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n", encoding="utf-8")
            binary.chmod(0o755)
            old_run = ctl.run_nxcli
            old_nxcli = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                for post_response in post_cases:
                    responses = iter([(0, "StateLogging\n", ""), post_response])
                    ctl.run_nxcli = lambda args, timeout, seq=responses: next(seq)
                    result = ctl.cancel_pending_login()
                    self.assertFalse(result["ok"], (post_response, result))
                    self.assertEqual(
                        result["message"],
                        "Could not verify that the pending login ended",
                        (post_response, result),
                    )
            finally:
                ctl.run_nxcli = old_run
                ctl.NXCLI = old_nxcli

    def test_cancel_pending_login_reports_failure_if_still_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n", encoding="utf-8")
            binary.chmod(0o755)
            old_run = ctl.run_nxcli
            old_nxcli = ctl.NXCLI
            ctl.run_nxcli = lambda args, timeout: (0, "StateLogging\n", "")
            ctl.NXCLI = str(binary)
            try:
                result = ctl.cancel_pending_login()
            finally:
                ctl.run_nxcli = old_run
                ctl.NXCLI = old_nxcli
            self.assertFalse(result["ok"])
            self.assertEqual(result["message"], "Could not cancel the pending login")

    def test_classify_login_status_distinguishes_pending_clear_and_unknown(self):
        self.assertEqual(ctl.classify_login_status(0, "StateLogging\n", "")[0], "pending")
        self.assertEqual(ctl.classify_login_status(0, "NeedTOTP\n", "")[0], "pending")
        self.assertEqual(ctl.classify_login_status(124, "StateLogging\n", "timed out")[0], "pending")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"connected": False, "state": "StateLogging"}), "")[0], "pending")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"connected": False, "state": "connecting"}), "")[0], "pending")

        self.assertEqual(ctl.classify_login_status(0, "NetExtender is disconnected.\n", "")[0], "clear")
        self.assertEqual(ctl.classify_login_status(0, "Disconnected\n", "")[0], "clear")
        self.assertEqual(ctl.classify_login_status(0, "StateDisconnected\n", "")[0], "clear")
        self.assertEqual(
            ctl.classify_login_status(
                0,
                "NetExtender has been connected.\n  Server : failover.example.invalid\n",
                "",
            )[0],
            "clear",
        )
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"status": "disconnected"}), "")[0], "clear")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"status": "connected", "ipv4": "10.8.0.12"}), "")[0], "clear")

        self.assertEqual(ctl.classify_login_status(124, "", "timed out")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(127, "", "nxcli is not installed")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(1, "Disconnected\n", "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, "", "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, "Error: not connected to daemon\n", "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, "Connecting...\n", "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({}), "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"connected": False, "state": "mystery"}), "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"state": "updating"}), "")[0], "unknown")
        self.assertEqual(ctl.classify_login_status(0, json.dumps({"state": "setup"}), "")[0], "unknown")

    def test_snapshot_reports_pending_login(self):
        old_binary = ctl.nxcli_binary
        old_service = ctl.service_active
        old_run = ctl.run_nxcli
        old_tunnel = ctl.tunnel_up
        old_profiles = ctl.load_profiles
        old_version = ctl.cli_version
        ctl.nxcli_binary = lambda: "/fake/nxcli"
        ctl.service_active = lambda: True
        ctl.tunnel_up = lambda: False
        ctl.load_profiles = lambda: []
        ctl.cli_version = lambda: "10.3.6"
        try:
            ctl.run_nxcli = lambda args, timeout: (0, "StateLogging\n", "")
            snap = ctl.snapshot()
            self.assertTrue(snap["pendingLogin"])
            self.assertEqual(snap["loginStatus"], "pending")
            ctl.run_nxcli = lambda args, timeout: (0, "NeedTOTP\n", "")
            snap = ctl.snapshot()
            self.assertTrue(snap["pendingLogin"])
            self.assertEqual(snap["loginStatus"], "pending")
            ctl.run_nxcli = lambda args, timeout: (0, "Disconnected\n", "")
            snap = ctl.snapshot()
            self.assertFalse(snap["pendingLogin"])
            self.assertEqual(snap["loginStatus"], "clear")
            ctl.run_nxcli = lambda args, timeout: (124, "", "timed out")
            snap = ctl.snapshot()
            self.assertFalse(snap["pendingLogin"])
            self.assertEqual(snap["loginStatus"], "unknown")
        finally:
            ctl.nxcli_binary = old_binary
            ctl.service_active = old_service
            ctl.run_nxcli = old_run
            ctl.tunnel_up = old_tunnel
            ctl.load_profiles = old_profiles
            ctl.cli_version = old_version

    def test_cancel_verify_error_key_and_i18n_parity(self):
        model = (ROOT / "Model.js").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        english = json.loads((ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        italian = json.loads((ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))
        self.assertEqual(set(english.keys()), set(italian.keys()))
        self.assertIn('"Could not verify that the pending login ended": "error.cancelPendingLoginVerify"', model)
        self.assertIn("error.cancelPendingLoginVerify", english)
        self.assertIn('parsed.loginStatus === "clear"', service)

    def test_extract_choice_detail_summarizes_full_view_certificate_dump(self):
        rsa_lines = "\n".join(f"            \t{'ab:' * 15}cd" for _ in range(30))
        sig_lines = "\n".join(f"    \t{'ef:' * 15}01" for _ in range(15))
        output = (
            "Certificate:\n"
            "    Data:\n"
            "        Version: 3 (0x3)\n"
            "        Serial Number: 12345 (0x3039)\n"
            "    Signature Algorithm: SHA256-RSA\n"
            "        Issuer: CN=vpn.example.test,O=Example\n"
            "        Validity:\n"
            "            Not Before: 2026-01-01 00:00:00 +0000 UTC\n"
            "            Not After : 2036-01-01 00:00:00 +0000 UTC\n"
            "        Subject: CN=vpn.example.test,O=Example\n"
            "        Subject Public Key Info:\n"
            "            Public Key Algorithm: RSA\n"
            "            Public Key:\n"
            f"{rsa_lines}\n"
            "    Signature:\n"
            f"{sig_lines}\n"
            "    Fingerprint:\n"
            "        SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:\n"
            "        \tc9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa\n"
            "        SHA1:   34:e9:8e:97:a9:e7:84:9d:a7:a9:02:48:e0:b1:8c:c6:1b:27:b9:f0\n"
            "Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)"
        )
        prompt = ctl.classify_prompt(output)
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "choice")
        detail = prompt["detail"]
        self.assertIn("Subject: CN=vpn.example.test,O=Example", detail)
        self.assertIn("Issuer: CN=vpn.example.test,O=Example", detail)
        self.assertIn("Not Before: 2026-01-01", detail)
        self.assertIn("0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:c9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa", detail)
        self.assertIn("SHA1: 34:e9:8e:97", detail)
        self.assertNotIn("ab:ab:ab:", detail)

    def test_add_session_supports_interactive_view_and_trust_certificate(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write(\n"
                "    'Server certificate issue: self signed\\n'\n"
                "    'Certificate Issue To: vpn.example.test\\n'\n"
                "    'Certificate Issue By: vpn.example.test\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "first = sys.stdin.readline().strip().upper()\n"
                "if first != 'V':\n"
                "    sys.stdout.write('Error: Quit\\n')\n"
                "    sys.exit(1)\n"
                "sys.stdout.write(\n"
                "    'Certificate:\\n'\n"
                "    '    Issuer: CN=vpn.example.test\\n'\n"
                "    '    Subject: CN=vpn.example.test\\n'\n"
                "    '    Fingerprint:\\n'\n"
                "    '        SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:\\n'\n"
                "    '        \\tc9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "second = sys.stdin.readline().strip().upper()\n"
                "if second != 'T':\n"
                "    sys.stdout.write('Error: Quit\\n')\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('| 0 | Choose During Login | |\\n| 1 | CORP | local |\\nPlease select a domain(id) to login: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '1':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Connection office is added\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")
            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "add-session"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            events = []
            try:
                proc.stdin.write(json.dumps({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                    "password": "",
                }) + "\n")
                proc.stdin.flush()
                deadline = __import__("time").monotonic() + 8
                while __import__("time").monotonic() < deadline:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    event = json.loads(line)
                    events.append(event)
                    if event.get("event") == "prompt":
                        self.assertIn("Server certificate issue: self signed", event.get("detail", ""))
                        self.assertIn("SHA256: 0c:56:18:99", event.get("detail", ""))
                        self.assertEqual([c["id"] for c in event.get("choices", [])], ["T", "Q"])
                        proc.stdin.write(json.dumps({"answer": "T"}) + "\n")
                        proc.stdin.flush()
                    elif event.get("event") == "done":
                        break
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([e["event"] for e in events], ["prompt", "done"])
        self.assertTrue(events[-1]["ok"], events[-1])
        self.assertEqual(events[-1]["message"], "Connection added")
        self.assertNotIn("warning", events[-1])

    def test_detail_has_fingerprint_validates_full_digests(self):
        self.assertTrue(ctl.detail_has_fingerprint(
            "SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:c9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa"
        ))
        self.assertTrue(ctl.detail_has_fingerprint(
            "SHA-1: 34:e9:8e:97:a9:e7:84:9d:a7:a9:02:48:e0:b1:8c:c6:1b:27:b9:f0"
        ))
        self.assertFalse(ctl.detail_has_fingerprint("Signature Algorithm: SHA256-RSA"))
        self.assertFalse(ctl.detail_has_fingerprint("SHA-256: AA:BB:CC"))
        self.assertFalse(ctl.detail_has_fingerprint("Subject: CN=vpn.example.test"))

    def test_extract_choice_detail_never_truncates_fingerprint_lines(self):
        long_val = "A" * 115
        output = (
            "Server certificate issue: self signed\n"
            "Certificate:\n"
            f"    Subject: {long_val}\n"
            f"    Issuer: {long_val}\n"
            f"    Serial Number: {long_val}\n"
            f"    Not Before: {long_val}\n"
            f"    Not After: {long_val}\n"
            "    Fingerprint:\n"
            "        SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:\n"
            "        \tc9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa\n"
            "        SHA1:   34:e9:8e:97:a9:e7:84:9d:a7:a9:02:48:e0:b1:8c:c6:1b:27:b9:f0\n"
            "Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)"
        )
        prompt = ctl.classify_prompt(output)
        self.assertTrue(ctl.detail_has_fingerprint(prompt["detail"]))
        self.assertIn("Server certificate issue: self signed", prompt["detail"])
        self.assertIn("SHA1: 34:e9:8e:97:a9:e7:84:9d:a7:a9:02:48:e0:b1:8c:c6:1b:27:b9:f0", prompt["detail"])

    def test_add_session_disables_and_rejects_trust_without_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write(\n"
                "    'Server certificate issue: self signed\\n'\n"
                "    'Certificate Issue To: vpn.example.test\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "first = sys.stdin.readline().strip().upper()\n"
                "if first != 'V':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write(\n"
                "    'Certificate:\\n'\n"
                "    '    Subject: CN=vpn.example.test\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "sys.stdin.readline()\n"
                "sys.stdout.write('Error: Quit\\n')\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")
            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "add-session"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            events = []
            try:
                proc.stdin.write(json.dumps({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                    "password": "",
                }) + "\n")
                proc.stdin.flush()
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    event = json.loads(line)
                    events.append(event)
                    if event.get("event") == "prompt":
                        choice_ids = [c["id"] for c in event.get("choices", [])]
                        self.assertNotIn("T", choice_ids)
                        self.assertIn("Q", choice_ids)
                        proc.stdin.write(json.dumps({"answer": "T"}) + "\n")
                        proc.stdin.flush()
                    elif event.get("event") == "done":
                        break
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["message"], "The server certificate is not trusted")

    def test_add_session_reports_untrusted_when_user_quits_cert_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Server certificate issue: self signed\\nDo you want to proceed? (T:Trust, V:View Certificate, Q:Quit)')\n"
                "sys.stdout.flush()\n"
                "ans = sys.stdin.readline().strip().upper()\n"
                "sys.stdout.write('Error: Quit\\n')\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")
            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "add-session"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            events = []
            try:
                proc.stdin.write(json.dumps({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                    "password": "",
                }) + "\n")
                proc.stdin.flush()
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    event = json.loads(line)
                    events.append(event)
                    if event.get("event") == "prompt":
                        proc.stdin.write(json.dumps({"answer": "Q"}) + "\n")
                        proc.stdin.flush()
                    elif event.get("event") == "done":
                        break
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["message"], "The server certificate is not trusted")

    def test_interactive_add_qml_and_i18n_wiring(self):
        panel = (ROOT / "Panel.qml").read_text(encoding="utf-8")
        service = (ROOT / "Service.qml").read_text(encoding="utf-8")
        model = (ROOT / "Model.js").read_text(encoding="utf-8")
        english = json.loads((ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        italian = json.loads((ROOT / "i18n" / "it.json").read_text(encoding="utf-8"))
        self.assertEqual(set(english.keys()), set(italian.keys()))
        self.assertIn("add-session", service)
        self.assertIn("edit-session", service)
        self.assertIn("nx.addPromptActive", panel)
        self.assertIn("nx.answerAdd(", panel)
        self.assertIn("login.certVerify", english)
        self.assertIn("cert.copyFingerprint", english)
        self.assertIn("cert.noFingerprint", english)
        self.assertIn("PromptDetailCard", panel)
        self.assertIn("ChoiceRow", panel)
        self.assertIn("browserChoices", panel)
        self.assertIn("settings.browserDefault", english)
        self.assertIn("Model.parseCertDetail", panel)
        self.assertIn("function formatFingerprint(", (ROOT / "Model.js").read_text(encoding="utf-8"))
        self.assertIn('"Canceled": "error.canceled"', model)


class EdgeCaseTest(unittest.TestCase):
    def test_add_connection_rejects_existing_name_without_calling_nxcli(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile_file = Path(tmp) / "profile.json"
            profile_file.write_text(json.dumps({
                "profiles": [{
                    "name": "office",
                    "server": "vpn.example.test:443",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                }]
            }), encoding="utf-8")
            called = []
            old_profile_file = ctl.PROFILE_FILE
            old_pending = ctl.pending_login
            old_run_add = ctl.run_nxcli_add
            old_save_pw = ctl.save_connection_password
            ctl.PROFILE_FILE = profile_file
            ctl.pending_login = lambda: False
            ctl.run_nxcli_add = lambda *a, **kw: called.append((a, kw)) or {"ok": True, "message": "Connection added"}
            ctl.save_connection_password = lambda *a, **kw: called.append(("pw", a)) or ""
            try:
                exact = ctl.add_connection({
                    "name": "office",
                    "server": "vpn2.example.test",
                    "username": "bob",
                    "domain": "",
                    "protocol": "Auto",
                    "password": "secret",
                })
                diff_case = ctl.add_connection({
                    "name": "OFFICE",
                    "server": "vpn2.example.test",
                    "username": "bob",
                    "domain": "",
                    "protocol": "Auto",
                    "password": "",
                })
            finally:
                ctl.PROFILE_FILE = old_profile_file
                ctl.pending_login = old_pending
                ctl.run_nxcli_add = old_run_add
                ctl.save_connection_password = old_save_pw
        self.assertFalse(exact["ok"])
        self.assertEqual(exact["message"], "That connection name already exists")
        # nxcli connection names are case-sensitive, so OFFICE is allowed through.
        self.assertTrue(diff_case["ok"])
        self.assertEqual([c[0] for c in called if c[0] != "pw"], [
            (["connection", "add", "OFFICE", "-s", "vpn2.example.test", "-v", "Auto", "-u", "bob"], "", ctl.ADD_TIMEOUT)
        ])

    def test_run_nxcli_add_aborts_immediately_on_duplicate_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, time\n"
                "sys.stdout.write(\"Connection name 'office' duplicated.\\nPlease input a new connection name: \")\n"
                "sys.stdout.flush()\n"
                "time.sleep(10)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                started = __import__("time").monotonic()
                result = ctl.run_nxcli_add(
                    ["connection", "add", "office", "-s", "vpn.example.test", "-v", "Auto"],
                    "",
                    timeout=8,
                    name="office",
                    server="vpn.example.test",
                    existed=False,
                    interactive=False,
                )
                elapsed = __import__("time").monotonic() - started
            finally:
                ctl.NXCLI = old_nxcli
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "That connection name already exists")
        self.assertLess(elapsed, 3.0)

    def test_finish_add_duplicate_and_invalid_domain_and_update_guard(self):
        dup = ctl.finish_add("Connection name 'office' duplicated.", "office", "vpn.example.test", False, 0)
        self.assertFalse(dup["ok"])
        self.assertEqual(dup["message"], "That connection name already exists")

        dup_prompt = ctl.finish_add("Please input a new connection name:", "office", "vpn.example.test", False, 0)
        self.assertFalse(dup_prompt["ok"])
        self.assertEqual(dup_prompt["message"], "That connection name already exists")

        bad_domain = ctl.finish_add("Invalid domain name.", "office", "vpn.example.test", False, 0)
        self.assertFalse(bad_domain["ok"])
        self.assertEqual(bad_domain["message"], "Domain contains unsupported characters")

        old_profile_saved = ctl.profile_saved
        ctl.profile_saved = lambda _name: False
        try:
            unexpected_update = ctl.finish_add("Update a connection that id = 1", "office", "vpn.example.test", False, 0)
            valid_update = ctl.finish_add("Update a connection that id = 1", "office", "vpn.example.test", True, 0)
        finally:
            ctl.profile_saved = old_profile_saved
        self.assertFalse(unexpected_update["ok"])
        self.assertTrue(valid_update["ok"])
        self.assertEqual(valid_update["message"], "Connection updated")

    def test_run_nxcli_add_handles_domain_prompt_variants(self):
        for prompt_text in ("Input Domain: ", "Input domain name: ", "Please input domain name: "):
            with self.subTest(prompt=prompt_text):
                with tempfile.TemporaryDirectory() as tmp:
                    binary = Path(tmp) / "nxcli"
                    binary.write_text(
                        "#!/usr/bin/env python3\n"
                        "import sys\n"
                        f"sys.stdout.write({prompt_text!r})\n"
                        "sys.stdout.flush()\n"
                        "if sys.stdin.readline().strip() == 'CORP':\n"
                        "    sys.stdout.write('Connection office is added.\\n')\n"
                        "else:\n"
                        "    sys.stdout.write('Invalid domain name.\\n')\n"
                        "sys.stdout.flush()\n",
                        encoding="utf-8",
                    )
                    binary.chmod(0o755)
                    old_nxcli = ctl.NXCLI
                    ctl.NXCLI = str(binary)
                    try:
                        res = ctl.run_nxcli_add(
                            ["connection", "add", "office", "-s", "vpn.example.test", "-v", "Auto"],
                            "CORP",
                            timeout=5,
                            name="office",
                            server="vpn.example.test",
                        )
                    finally:
                        ctl.NXCLI = old_nxcli
                self.assertTrue(res["ok"], res)

    def test_run_nxcli_add_handles_chunked_ansi_cert_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, time\n"
                "sys.stdout.write('\\x1b[33mServer certificate issue: self signed\\x1b[0m\\r\\nDo you want to proceed? (T:Trust')\n"
                "sys.stdout.flush()\n"
                "time.sleep(0.15)\n"
                "sys.stdout.write(', V:View Certificate, Q:Quit)')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().upper() != 'V':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write(\n"
                "    'Certificate:\\r\\n'\n"
                "    '    Subject: CN=vpn.example.test\\r\\n'\n"
                "    '    Not After : 2027-01-01 00:00:00 +0000 UTC\\r\\n'\n"
                "    '    Fingerprint:\\r\\n'\n"
                "    '        SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:\\r\\n'\n"
                "    '        \\ta5:53:2a:e0:3c:93:6f:c5:30:f2:\\r\\n'\n"
                "    '        \\tc9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa\\r\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().upper() != 'T':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Connection office is added.\\r\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            ).replace(
                "if profile_saved(cleaned[\"name\"]):",
                "if False:",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")
            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "add-session"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            events = []
            try:
                proc.stdin.write(json.dumps({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "",
                    "protocol": "Auto",
                    "password": "",
                }) + "\n")
                proc.stdin.flush()
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    ev = json.loads(line)
                    events.append(ev)
                    if ev.get("event") == "prompt":
                        self.assertEqual([c["id"] for c in ev["choices"]], ["T", "Q"])
                        self.assertIn("0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:c9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa", ev["detail"])
                        proc.stdin.write(json.dumps({"answer": "T"}) + "\n")
                        proc.stdin.flush()
                    elif ev.get("event") == "done":
                        break
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
        self.assertEqual([e["event"] for e in events], ["prompt", "done"])
        self.assertTrue(events[-1]["ok"], events[-1])

    def test_add_session_cancel_and_malformed_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, time\n"
                "sys.stdout.write('Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)')\n"
                "sys.stdout.flush()\n"
                "sys.stdin.readline()\n"
                "sys.stdout.write(\n"
                "    'Certificate:\\n'\n"
                "    '    Subject: CN=vpn.example.test\\n'\n"
                "    '    Fingerprint:\\n'\n"
                "    '        SHA256: 0c:56:18:99:b3:b1:7a:a3:bd:5f:a5:53:2a:e0:3c:93:6f:c5:30:f2:c9:52:4b:ad:f8:79:f3:01:d3:d5:f1:fa\\n'\n"
                "    'Do you want to proceed? (T:Trust, V:View Certificate, Q:Quit)'\n"
                ")\n"
                "sys.stdout.flush()\n"
                "time.sleep(10)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            helper = ROOT / "netextender-ctl.py"
            source = helper.read_text(encoding="utf-8").replace(
                'NXCLI = "/opt/netextender/nxcli"',
                f'NXCLI = "{binary}"',
            ).replace(
                'def pending_login():\n    return login_status()[0] == "pending"',
                "def pending_login():\n    return False",
            ).replace(
                "if profile_saved(cleaned[\"name\"]):",
                "if False:",
            )
            fake_helper = Path(tmp) / "helper.py"
            fake_helper.write_text(source, encoding="utf-8")

            bad = __import__("subprocess").run(
                ["python3", "-I", str(fake_helper), "add-session"],
                input="{not-json\n",
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertEqual(bad.returncode, 2)
            self.assertFalse(json.loads(bad.stdout)["ok"])

            proc = __import__("subprocess").Popen(
                ["python3", "-I", str(fake_helper), "add-session"],
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
            )
            events = []
            try:
                proc.stdin.write(json.dumps({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "",
                    "protocol": "Auto",
                    "password": "",
                }) + "\n")
                proc.stdin.flush()
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    ev = json.loads(line)
                    events.append(ev)
                    if ev.get("event") == "prompt":
                        proc.stdin.write(json.dumps({"cancel": True}) + "\n")
                        proc.stdin.flush()
                    elif ev.get("event") == "done":
                        break
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
        self.assertEqual(events[-1]["message"], "Canceled")
        self.assertFalse(events[-1]["ok"])

    def test_edit_connection_does_not_mask_duplicate_name_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile_file = Path(tmp) / "profile.json"
            profile_file.write_text(json.dumps({
                "profiles": [{
                    "name": "office",
                    "server": "vpn.example.test:443",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                }]
            }), encoding="utf-8")
            old_profile_file = ctl.PROFILE_FILE
            old_connected = ctl.session_connected
            old_pending = ctl.pending_login
            old_run_add = ctl.run_nxcli_add
            ctl.PROFILE_FILE = profile_file
            ctl.session_connected = lambda: False
            ctl.pending_login = lambda: False
            ctl.run_nxcli_add = lambda *a, **kw: {"ok": False, "message": "That connection name already exists"}
            try:
                res = ctl.edit_connection({
                    "name": "office",
                    "server": "vpn.example.test",
                    "username": "ada",
                    "domain": "CORP",
                    "protocol": "Auto",
                    "password": "",
                })
            finally:
                ctl.PROFILE_FILE = old_profile_file
                ctl.session_connected = old_connected
                ctl.pending_login = old_pending
                ctl.run_nxcli_add = old_run_add
        self.assertFalse(res["ok"])
        self.assertEqual(res["message"], "That connection name already exists")

    def test_delete_profile_reports_missing_profile_as_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile_file = Path(tmp) / "profile.json"
            profile_file.write_text(json.dumps({"profiles": []}), encoding="utf-8")
            old_profile_file = ctl.PROFILE_FILE
            old_connected = ctl.session_connected
            old_pending = ctl.pending_login
            old_run = ctl.run_nxcli
            ctl.PROFILE_FILE = profile_file
            ctl.session_connected = lambda: False
            ctl.pending_login = lambda: False
            ctl.run_nxcli = lambda *a, **kw: (0, "No specified profile found.", "")
            try:
                missing_from_file = ctl.delete_profile("ghost")
                ctl.PROFILE_FILE = Path(tmp) / "unreadable.json"
                missing_from_cli = ctl.delete_profile("ghost")
            finally:
                ctl.PROFILE_FILE = old_profile_file
                ctl.session_connected = old_connected
                ctl.pending_login = old_pending
                ctl.run_nxcli = old_run
        self.assertFalse(missing_from_file["ok"])
        self.assertEqual(missing_from_file["message"], "That connection does not exist")
        self.assertFalse(missing_from_cli["ok"])

    def test_validate_add_rejects_boundary_inputs(self):
        bad_payloads = [
            {"name": "", "server": "vpn.example.test", "protocol": "Auto"},
            {"name": "a" * 65, "server": "vpn.example.test", "protocol": "Auto"},
            {"name": "office", "server": "[::1]:443", "protocol": "Auto"},
            {"name": "office", "server": "vpn.example.test:0", "protocol": "Auto"},
            {"name": "office", "server": "vpn.example.test:65536", "protocol": "Auto"},
            {"name": "office", "server": "vpn.example.test", "protocol": "SSH"},
            {"name": "office", "server": "999.0.0.1", "protocol": "Auto"},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                cleaned, err = ctl.validate_add(payload)
                self.assertIsNone(cleaned)
                self.assertTrue(err)
        pw, pw_err = ctl.connection_password({"password": "abc\ndef"})
        self.assertEqual(pw, "")
        self.assertTrue(pw_err)

    def test_classify_login_status_handles_real_nxcli_state_enum(self):
        for pending in (
            '{"state": "StateLogging"}',
            '{"state": "StateNeedOtp"}',
            '{"state": "StateNeedSms"}',
            '{"state": "StateNeedCert"}',
            '{"state": "StateNeedSamlInfo"}',
            '{"state": "StateNeedChangePass"}',
            '{"state": "StateNeedNewPin"}',
            '{"state": "StateNeedChallenge"}',
            '{"state": "StateNeedBackupcode"}',
            '{"state": "StateConnectNotice"}',
            '{"state": "NEED_CERT_PIN"}',
            '{"state": "NO_TOTP_BIND"}',
            '{"state": "RECONNECTING"}',
        ):
            with self.subTest(pending=pending):
                state, _ = ctl.classify_login_status(0, pending, "")
                self.assertEqual(state, "pending")
                parsed = ctl.parse_json_status(pending)
                self.assertIsNotNone(parsed)
                self.assertFalse(parsed["connected"])

        for clear in (
            '{"state": "StateLoggingFailed"}',
            '{"state": "StateConnectingFailed"}',
            '{"state": "StateOtpFailed"}',
            '{"state": "CONNECTING_FAILED"}',
            '{"state": "StatePasswdChanged"}',
            '{"state": "DISCONNECTING"}',
            '{"state": "StateDisconnected"}',
            '{"state": "StateIdle"}',
        ):
            with self.subTest(clear=clear):
                state, _ = ctl.classify_login_status(0, clear, "")
                self.assertEqual(state, "clear")
                parsed = ctl.parse_json_status(clear)
                self.assertIsNotNone(parsed)
                self.assertFalse(parsed["connected"])

        state_failed_text, _ = ctl.classify_login_status(0, "StateLoggingFailed", "")
        self.assertNotEqual(state_failed_text, "pending")
        logon_ok = ctl.parse_json_status('{"state": "StateLogonSuccess"}')
        self.assertIsNotNone(logon_ok)
        self.assertTrue(logon_ok["connected"])
        self.assertEqual(ctl.classify_login_status(0, '{"state": "StateLogonSuccess"}', "")[0], "clear")

    def test_expired_password_change_now_prompt_is_choice(self):
        prompt = ctl.classify_prompt("You must change your password before logging in. Change now? (Y:Yes, N: No)")
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "choice")
        self.assertEqual([c["id"] for c in prompt["choices"]], ["Y", "N"])

    def test_browser_choice_id_maps_names_aliases_and_rejects_unknown(self):
        table = (
            "+----+-----------------+\n"
            "| ID | BROWSER         |\n"
            "+----+-----------------+\n"
            "| 0  | Default Browser |\n"
            "| 1  | Firefox         |\n"
            "| 2  | Google Chrome   |\n"
            "| 3  | Brave           |\n"
            "| 4  | Microsoft Edge  |\n"
            "| 5  | Opera           |\n"
            "+----+-----------------+\n"
            "Choose the index of Browser: "
        )
        self.assertEqual(ctl.browser_choice_id(table, "default"), "0")
        self.assertEqual(ctl.browser_choice_id(table, "firefox"), "1")
        self.assertEqual(ctl.browser_choice_id(table, "chrome"), "2")
        self.assertEqual(ctl.browser_choice_id(table, "Google Chrome"), "2")
        self.assertEqual(ctl.browser_choice_id(table, "brave"), "3")
        self.assertEqual(ctl.browser_choice_id(table, "edge"), "4")
        self.assertEqual(ctl.browser_choice_id(table, "opera"), "5")
        self.assertEqual(ctl.browser_choice_id(table, "2"), "2")
        self.assertIsNone(ctl.browser_choice_id(table, "9"))
        self.assertIsNone(ctl.browser_choice_id(table, "safari"))

    def test_edit_clear_domain_uses_dynamic_domain_menu_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('What field do you want to edit?\\n[1]Name [2]Server [3]Domain [4]Protocol [S]Show Connection [Q]Quit and Save: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '3':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('| 0 | Choose During Login | |\\n| 1 | CORP | local |\\nPlease select a domain(id) to login: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip() != '0':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('What field do you want to edit?\\n[1]Name [2]Server [3]Domain [4]Protocol [Q]Quit and Save: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().lower() != 'q':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Is that OK? [y]es [n]o [e]xit: ')\n"
                "sys.stdout.flush()\n"
                "if sys.stdin.readline().strip().lower() != 'y':\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Update a connection that id = 1\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            ctl.NXCLI = str(binary)
            try:
                res = ctl.run_nxcli_add(
                    ["connection", "edit", "office"],
                    "",
                    timeout=5,
                    name="office",
                    server="vpn.example.test",
                    existed=True,
                    clear_domain=True,
                )
            finally:
                ctl.NXCLI = old_nxcli
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["message"], "Connection updated")

    def test_save_proxy_fails_when_nxcli_skips_password_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Proxy setting updated.\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_connected = ctl.session_connected
            ctl.NXCLI = str(binary)
            ctl.session_connected = lambda: False
            try:
                res = ctl.save_proxy({
                    "enabled": True,
                    "server": "127.0.0.1:8080",
                    "username": "ada",
                    "password": "secret",
                    "bypass": "",
                })
                bad = ctl.save_proxy({
                    "enabled": True,
                    "server": "999.0.0.1:8080",
                    "username": "ada",
                    "password": "",
                    "bypass": "",
                })
            finally:
                ctl.NXCLI = old_nxcli
                ctl.session_connected = old_connected
        self.assertFalse(res["ok"])
        self.assertEqual(res["message"], "nxcli did not prompt for the proxy password")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["message"], "Enter a proxy server as host:port")

    def test_save_proxy_succeeds_when_nxcli_prompts_for_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "nxcli"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('Input password: ')\n"
                "sys.stdout.flush()\n"
                "pw = sys.stdin.readline().strip()\n"
                "if pw != 'secret':\n"
                "    sys.stdout.write('Error: invalid password\\n')\n"
                "    sys.exit(1)\n"
                "sys.stdout.write('Proxy setting updated.\\n')\n"
                "sys.stdout.flush()\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            old_nxcli = ctl.NXCLI
            old_connected = ctl.session_connected
            ctl.NXCLI = str(binary)
            ctl.session_connected = lambda: False
            try:
                res = ctl.save_proxy({
                    "enabled": True,
                    "server": "127.0.0.1:8080",
                    "username": "ada",
                    "password": "secret",
                    "bypass": "",
                })
            finally:
                ctl.NXCLI = old_nxcli
                ctl.session_connected = old_connected
        self.assertTrue(res["ok"], res)
        self.assertNotIn("secret", res["message"])


if __name__ == "__main__":
    unittest.main()
