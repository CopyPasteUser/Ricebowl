"""Enterprise Wi-Fi and VPN enrollment must keep credentials out of argv."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import network_enrollment as enrollment
from ricebowl.de import settings_backend as backend


UUID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


class NetworkEnrollmentTests(unittest.TestCase):
    def test_enterprise_eap_requires_server_identity_and_never_saves_password(self):
        added = {"uuid": UUID, "kind": "802-11-wireless", "active": False}
        values = {
            "connection.autoconnect": "no",
            "802-11-wireless.ssid": "Campus", "802-1x.identity": "user@school.edu",
            "802-11-wireless-security.key-mgmt": "wpa-eap",
            "802-1x.eap": "peap", "802-1x.phase2-auth": "mschapv2",
            "802-1x.domain-suffix-match": "radius.school.edu",
            "802-1x.system-ca-certs": "yes", "802-1x.ca-cert": "",
            "802-1x.password-flags": "2",
        }

        def runner(*args, **kwargs):
            return values[args[1]] if args[0] == "-g" else ""

        with mock.patch.object(enrollment.uuidlib, "uuid4", return_value=UUID), \
                mock.patch.object(backend, "connection_profiles", side_effect=[[], [added]]), \
                mock.patch.object(enrollment, "_run", side_effect=runner) as run:
            result = enrollment.create_enterprise_wifi(
                ssid="Campus", identity="user@school.edu", domain="radius.school.edu",
                eap="peap", inner="mschapv2")
        self.assertEqual(result, UUID)
        arguments = run.call_args_list[0].args
        self.assertIn("802-1x.domain-suffix-match", arguments)
        self.assertIn("radius.school.edu", arguments)
        self.assertEqual(arguments[arguments.index("802-1x.password-flags") + 1], "2")
        self.assertEqual(arguments[arguments.index("802-1x.system-ca-certs") + 1], "yes")
        self.assertNotIn("802-1x.password", arguments)
        self.assertNotIn("password123", str(arguments))
        self.assertIn("connection.autoconnect", arguments)
        self.assertEqual(arguments[arguments.index("connection.autoconnect") + 1], "no")

    def test_custom_enterprise_ca_cannot_be_silently_overridden(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = Path(tmp, "campus-ca.pem")
            chosen.write_text("trusted CA", encoding="utf-8")
            other = Path(tmp, "other-ca.pem")
            other.write_text("different CA", encoding="utf-8")
            added = {"uuid": UUID, "kind": "802-11-wireless", "active": False}
            values = {
                "connection.autoconnect": "no",
                "802-11-wireless.ssid": "Campus",
                "802-1x.identity": "student",
                "802-11-wireless-security.key-mgmt": "wpa-eap",
                "802-1x.eap": "peap", "802-1x.phase2-auth": "mschapv2",
                "802-1x.domain-suffix-match": "radius.campus.example",
                "802-1x.system-ca-certs": "no",
                "802-1x.ca-cert": str(chosen),
                "802-1x.password-flags": "2",
            }

            def runner(*args, **_kwargs):
                return values[args[1]] if args[0] == "-g" else ""

            def create(certificate=str(chosen)):
                with (
                    mock.patch.object(enrollment.uuidlib, "uuid4", return_value=UUID),
                    mock.patch.object(backend, "connection_profiles",
                                      side_effect=[[], [added]]),
                    mock.patch.object(enrollment, "_run", side_effect=runner) as run,
                ):
                    result = enrollment.create_enterprise_wifi(
                        ssid="Campus", identity="student",
                        domain="radius.campus.example", eap="peap",
                        inner="mschapv2", ca_certificate=certificate)
                    return result, run.call_args_list

            result, calls = create()
            self.assertEqual(result, UUID)
            arguments = calls[0].args
            self.assertEqual(arguments[arguments.index("802-1x.system-ca-certs") + 1], "no")
            self.assertEqual(arguments[arguments.index("802-1x.ca-cert") + 1], str(chosen))

            # A valid local CA is still the wrong trust policy when the user
            # requested the system trust store and did not select that file.
            with self.assertRaisesRegex(
                    backend.SettingsError, "profile was added, but its safety"):
                create("")

            # NetworkManager may report certificate paths with a file:// scheme.
            values["802-1x.ca-cert"] = "file://" + str(chosen)
            self.assertEqual(create()[0], UUID)
            values["802-1x.ca-cert"] = str(chosen)

            # Neither a system CA override nor a different, valid CA may pass.
            for field, changed in (
                ("802-1x.system-ca-certs", "yes"),
                ("802-1x.ca-cert", str(other)),
                ("802-1x.ca-cert", ""),
            ):
                with self.subTest(field=field, changed=changed):
                    original = values[field]
                    values[field] = changed
                    try:
                        with self.assertRaisesRegex(
                                backend.SettingsError, "profile was added, but its safety"):
                            create()
                    finally:
                        values[field] = original

            # An authority-bearing URI is not an absolute local certificate.
            values["802-1x.ca-cert"] = "file://remote-host/campus-ca.pem"
            with self.assertRaisesRegex(
                    backend.SettingsError, "profile was added, but its safety"):
                create()

    def test_enterprise_eap_fails_closed_on_missing_domain_or_unsafe_mode(self):
        normal = dict(ssid="Campus", identity="someone", domain="radius.school.edu",
                      eap="peap", inner="mschapv2")
        bad = (
            {"domain": ""}, {"domain": "*.school.edu"},
            {"domain": "radius.school.edu;evil"}, {"domain": "school"},
            {"eap": "tls", "inner": "mschapv2"},
            {"eap": "peap", "inner": "pap"},
            {"ssid": "bad\nname"}, {"identity": "x\n"},
            {"ca_certificate": "/missing/cert.pem"},
        )
        with mock.patch.object(enrollment, "_run") as run:
            for changes in bad:
                with self.subTest(changes=changes), self.assertRaises(backend.SettingsError):
                    enrollment.create_enterprise_wifi(**{**normal, **changes})
        run.assert_not_called()

    def test_enterprise_connection_passes_password_only_by_stdin(self):
        before = {"uuid": UUID, "kind": "wifi", "name": "Campus profile", "active": False}
        after = {**before, "active": True}

        def runner(*args, **kwargs):
            if args[0] == "-g":
                return {
                    "802-11-wireless-security.key-mgmt": "wpa-eap",
                    "802-1x.eap": "peap",
                    "802-1x.phase2-auth": "mschapv2",
                    "802-1x.password-flags": "2",
                    "802-1x.domain-suffix-match": "radius.school.edu",
                    "802-1x.system-ca-certs": "yes",
                    "802-1x.ca-cert": "",
                    "802-11-wireless.ssid": "Campus",
                    "802-1x.identity": "student",
                }[args[1]]
            return ""

        with mock.patch.object(backend, "connection_profiles", side_effect=[[before], [after]]), \
                mock.patch.object(enrollment, "_run", side_effect=runner) as run:
            self.assertTrue(enrollment.connect_enterprise_wifi(UUID, "private-password"))
        activations = [call for call in run.call_args_list
                       if call.args[:2] == ("con", "up")]
        self.assertEqual(len(activations), 1)
        self.assertEqual(activations[0].kwargs["secret"],
                         "802-1x.password:private-password\n")
        self.assertIn("/dev/stdin", activations[0].args)
        self.assertNotIn("private-password", str(activations[0].args))

    def test_enterprise_connection_refuses_non_eap_and_untrusted_profiles(self):
        existing = {"uuid": UUID, "kind": "802-11-wireless", "name": "Campus profile",
                    "active": False}
        with mock.patch.object(backend, "connection_profiles", return_value=[existing]), \
                mock.patch.object(enrollment, "_run", return_value="wpa-psk") as run:
            with self.assertRaisesRegex(backend.SettingsError, "not an enterprise"):
                enrollment.connect_enterprise_wifi(UUID, "secret")
            self.assertEqual(run.call_count, 1)
        for secret in ("", "line\nbreak", "x" * 513, None):
            with self.subTest(secret=secret), self.assertRaises(backend.SettingsError):
                enrollment.connect_enterprise_wifi(UUID, secret)

    def test_existing_eap_profile_without_cert_verification_cannot_receive_password(self):
        fields = {"802-11-wireless-security.key-mgmt": "wpa-eap",
                  "802-1x.eap": "peap", "802-1x.phase2-auth": "mschapv2",
                  "802-1x.domain-suffix-match": "radius.school.edu",
                  "802-1x.system-ca-certs": "no", "802-1x.ca-cert": ""}
        with mock.patch.object(enrollment, "_run", side_effect=lambda *args, **kwargs:
                               fields[args[1]]) as run:
            with self.assertRaisesRegex(backend.SettingsError, "verify a CA"):
                enrollment.enterprise_password_ready(UUID)
            self.assertFalse(any("passwd-file" in str(call.args) for call in run.call_args_list))

    def test_password_prompt_rejects_unsupported_inner_auth_and_saved_secrets(self):
        fields = {
            "802-11-wireless-security.key-mgmt": "wpa-eap",
            "802-1x.eap": "peap", "802-1x.phase2-auth": "mschapv2",
            "802-1x.domain-suffix-match": "radius.school.edu",
            "802-1x.system-ca-certs": "yes", "802-1x.ca-cert": "",
            "802-1x.password-flags": "2",
        }

        def runner(*args, **kwargs):
            self.assertEqual(args[0], "-g")
            return fields[args[1]]

        with mock.patch.object(enrollment, "_run", side_effect=runner) as run:
            for eap, inner, flags in (
                ("peap", "pap", "2"), ("ttls", "gtc", "2"),
                ("peap", "mschapv2", "0"), ("peap", "mschapv2", "1"),
                ("peap", "mschapv2", ""),
            ):
                with self.subTest(eap=eap, inner=inner, flags=flags):
                    fields.update({"802-1x.eap": eap,
                                   "802-1x.phase2-auth": inner,
                                   "802-1x.password-flags": flags})
                    with self.assertRaises(backend.SettingsError):
                        enrollment.enterprise_password_ready(UUID)
            self.assertFalse(any("passwd-file" in str(call.args)
                                 for call in run.call_args_list))
            fields.update({"802-1x.eap": "ttls", "802-1x.phase2-auth": "pap",
                           "802-1x.password-flags": "2"})
            self.assertTrue(enrollment.enterprise_password_ready(UUID))
            fields["802-1x.phase2-auth"] = "mschapv2"
            self.assertTrue(enrollment.enterprise_password_ready(UUID))

    def test_creation_refuses_unverified_networkmanager_security_policy(self):
        added = {"uuid": UUID, "kind": "802-11-wireless", "active": False}
        values = {
            "connection.autoconnect": "no",
            "802-11-wireless.ssid": "Campus", "802-1x.identity": "user@school.edu",
            "802-11-wireless-security.key-mgmt": "wpa-eap",
            "802-1x.eap": "peap", "802-1x.phase2-auth": "mschapv2",
            "802-1x.domain-suffix-match": "radius.school.edu",
            "802-1x.system-ca-certs": "yes", "802-1x.ca-cert": "",
            "802-1x.password-flags": "2",
        }

        def runner(*args, **kwargs):
            return values[args[1]] if args[0] == "-g" else ""

        for field, unsafe in (
            ("connection.autoconnect", "yes"),
            ("802-11-wireless.ssid", "OtherNetwork"),
            ("802-1x.identity", "other-user@school.edu"),
            ("802-1x.domain-suffix-match", ""),
            ("802-1x.password-flags", "0"),
            ("802-1x.phase2-auth", "pap"),
        ):
            with self.subTest(field=field):
                values[field] = unsafe
                with mock.patch.object(enrollment.uuidlib, "uuid4", return_value=UUID), \
                        mock.patch.object(backend, "connection_profiles",
                                          side_effect=[[], [added]]), \
                        mock.patch.object(enrollment, "_run", side_effect=runner) as run:
                    with self.assertRaisesRegex(backend.SettingsError,
                                                "profile was added, but its safety"):
                        enrollment.create_enterprise_wifi(
                            ssid="Campus", identity="user@school.edu",
                            domain="radius.school.edu", eap="peap",
                            inner="mschapv2")
                self.assertTrue(any(call.args[:2] == ("con", "add")
                                    for call in run.call_args_list))
                self.assertFalse(any("passwd-file" in str(call.args)
                                     for call in run.call_args_list))
                values[field] = {
                    "connection.autoconnect": "no",
                    "802-11-wireless.ssid": "Campus",
                    "802-1x.identity": "user@school.edu",
                    "802-1x.domain-suffix-match": "radius.school.edu",
                    "802-1x.password-flags": "2",
                    "802-1x.phase2-auth": "mschapv2",
                }[field]

    def test_subprocess_secret_is_stdin_only_and_errors_hide_output(self):
        with mock.patch.object(enrollment.shutil, "which", return_value="/usr/bin/nmcli"), \
                mock.patch.object(enrollment.subprocess, "run", return_value=mock.Mock(
                    returncode=0, stdout="activated", stderr="")) as run:
            self.assertEqual(enrollment._run("con", "up", "uuid", UUID,
                                             secret="802-1x.password:secret\n"), "activated")
            self.assertNotIn("secret", str(run.call_args.args))
            self.assertEqual(run.call_args.kwargs["input"], "802-1x.password:secret\n")
        with mock.patch.object(enrollment.shutil, "which", return_value="/usr/bin/nmcli"), \
                mock.patch.object(enrollment.subprocess, "run", return_value=mock.Mock(
                    returncode=1, stdout="secret leaked", stderr="secret leaked")):
            with self.assertRaises(backend.SettingsError) as caught:
                enrollment._run("con", "up", "uuid", UUID, secret="sensitive")
            self.assertNotIn("secret leaked", str(caught.exception))

    def test_vpn_import_verifies_single_new_profile_and_disables_autoconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "home.ovpn")
            source.write_text("client\nremote vpn.example.com 1194\n", encoding="utf-8")
            imported = {"uuid": UUID, "kind": "vpn", "active": False}
            with mock.patch.object(backend, "connection_profiles",
                                   side_effect=[[], [imported], [imported]]), \
                    mock.patch.object(enrollment, "_run", side_effect=["", "", "no"]) as run:
                self.assertEqual(enrollment.import_vpn_profile(str(source)), UUID)
            self.assertIn("openvpn", run.call_args_list[0].args)
            self.assertEqual(run.call_args_list[1].args,
                             ("con", "modify", "uuid", UUID, "connection.autoconnect", "no"))
            self.assertEqual(run.call_args_list[2].args,
                             ("-g", "connection.autoconnect", "con", "show", "uuid", UUID))

    def test_vpn_import_reports_if_networkmanager_keeps_autoconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "home.conf")
            source.write_text("[Interface]\nPrivateKey=test\n", encoding="utf-8")
            imported = {"uuid": UUID, "kind": "wireguard", "active": False}
            with mock.patch.object(backend, "connection_profiles",
                                   side_effect=[[], [imported]]), \
                    mock.patch.object(enrollment, "_run", side_effect=["", "", "yes"]):
                with self.assertRaisesRegex(backend.SettingsError, "autoconnect could not"):
                    enrollment.import_vpn_profile(str(source))

    def test_vpn_import_rejects_wrong_type_and_concurrent_addition(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "example.conf")
            source.write_text("[Interface]\nPrivateKey=not-a-real-key\n")
            wireguard = {"uuid": UUID, "kind": "wireguard", "active": False}
            vpn = {"uuid": UUID, "kind": "vpn", "active": False}
            second = {"uuid": "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff",
                      "kind": "vpn", "active": False}
            for additions in ([vpn], [wireguard, second]):
                with (
                    self.subTest(additions=additions),
                    mock.patch.object(backend, "connection_profiles",
                                      side_effect=[[], additions]),
                    mock.patch.object(enrollment, "_run", return_value="") as run,
                ):
                    with self.assertRaisesRegex(backend.SettingsError,
                                                "identity could not be verified"):
                        enrollment.import_vpn_profile(str(source))
                    run.assert_called_once()
                    self.assertEqual(run.call_args.args[:3], ("con", "import", "type"))

    def test_vpn_import_checks_final_profile_not_only_autoconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "example.conf")
            source.write_text("[Interface]\nPrivateKey=not-a-real-key\n")
            imported = {"uuid": UUID, "kind": "wireguard", "active": False}
            for change in ({"active": True}, {"kind": "vpn"}):
                with (
                    self.subTest(change=change),
                    mock.patch.object(backend, "connection_profiles",
                        side_effect=[[], [imported], [{**imported, **change}]]),
                    mock.patch.object(enrollment, "_run",
                                      side_effect=["", "", "no"]) as run,
                ):
                    with self.assertRaisesRegex(backend.SettingsError,
                                                "changed or became active"):
                        enrollment.import_vpn_profile(str(source))
                    self.assertEqual(run.call_count, 3)
                    self.assertFalse(any(
                        call.args[:2] in (("con", "down"), ("con", "delete"))
                        for call in run.call_args_list))

    def test_vpn_import_transport_loss_is_never_treated_as_safe_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "example.ovpn")
            source.write_text("client\nremote vpn.example.net 1194\n")
            with (
                mock.patch.object(backend, "connection_profiles",
                                  return_value=[]),
                mock.patch.object(enrollment, "_run",
                                  side_effect=backend.SettingsError("request timed out")) as run,
            ):
                with self.assertRaisesRegex(backend.SettingsError,
                                            "import outcome is unknown"):
                    enrollment.import_vpn_profile(str(source))
                run.assert_called_once()
            with (
                mock.patch.object(backend, "connection_profiles",
                                  side_effect=[[], backend.SettingsError("provider offline")]),
                mock.patch.object(enrollment, "_run", return_value="") as run,
            ):
                with self.assertRaisesRegex(backend.SettingsError,
                                            "profile inventory is unavailable"):
                    enrollment.import_vpn_profile(str(source))
                run.assert_called_once()

    def test_vpn_import_reports_indeterminate_post_import_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "example.ovpn")
            source.write_text("client\nremote vpn.example.net 1194\n")
            imported = {"uuid": UUID, "kind": "vpn", "active": False}
            with (
                mock.patch.object(backend, "connection_profiles",
                                  side_effect=[[], [imported]]),
                mock.patch.object(enrollment, "_run",
                                  side_effect=["", backend.SettingsError("transport lost")])
                as run,
            ):
                with self.assertRaisesRegex(backend.SettingsError,
                                            "autoconnect state is unverified"):
                    enrollment.import_vpn_profile(str(source))
                self.assertEqual(run.call_count, 2)
            with (
                mock.patch.object(backend, "connection_profiles",
                    side_effect=[[], [imported], backend.SettingsError("readback lost")]),
                mock.patch.object(enrollment, "_run",
                                  side_effect=["", "", "no"]) as run,
            ):
                with self.assertRaisesRegex(backend.SettingsError, "profile readback failed"):
                    enrollment.import_vpn_profile(str(source))
                self.assertEqual(run.call_count, 3)

    def test_wireguard_import_success_requires_verified_inactive_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "example.conf")
            source.write_text("[Interface]\nPrivateKey=not-a-real-key\n")
            imported = {"uuid": UUID, "kind": "wireguard", "active": False}
            with (
                mock.patch.object(backend, "connection_profiles",
                                  side_effect=[[], [imported], [imported]]),
                mock.patch.object(enrollment, "_run", side_effect=["", "", "no"]),
            ):
                self.assertEqual(enrollment.import_vpn_profile(str(source)), UUID)

    def test_vpn_import_rejects_invalid_files_and_ambiguous_additions(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp, "home.zip")
            bad.write_bytes(b"archive")
            with mock.patch.object(enrollment, "_run") as run:
                for path in (str(bad), "relative.ovpn", "/missing/vpn.ovpn", ""):
                    with self.subTest(path=path), self.assertRaises(backend.SettingsError):
                        enrollment.import_vpn_profile(path)
                run.assert_not_called()
            good = Path(tmp, "home.conf")
            good.write_text("[Interface]\n", encoding="utf-8")
            with mock.patch.object(backend, "connection_profiles", side_effect=[[], []]), \
                    mock.patch.object(enrollment, "_run", return_value=""):
                with self.assertRaisesRegex(backend.SettingsError, "could not be verified"):
                    enrollment.import_vpn_profile(str(good))


if __name__ == "__main__":
    unittest.main()
