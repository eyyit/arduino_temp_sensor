import copy
import json
import unittest
import os
from pathlib import Path
from unittest.mock import patch
from release_checks import (ReleaseError, Secret, load, validate_credentials, validate_config,
                            validate_generated, wifi_digest)

SECRETS = {'wifi_ssid': 'Fixture network', 'wifi_password': 'fixture-strong-pass!',
           'ota_password': '0123456789abcdef' * 4}

def config():
    receiver = {'platform': 'esphome', 'password': Secret('ota_password')}
    for event, busy in [('on_begin', 'true'), ('on_end', 'false'), ('on_error', 'false')]:
        receiver[event] = {'then': [{'lambda': 'esphome::wifi::global_wifi_component->office_set_ota_busy(' + busy + ');'}]}
    return {'wifi': {'ssid': Secret('wifi_ssid'), 'password': Secret('wifi_password')},
            'ota': [receiver], 'web_server': {'ota': False}}

def generated(secrets=SECRETS):
    source = ('ESPHomeOTAComponent *receiver;\n'
              'ap.set_ssid(' + json.dumps(secrets['wifi_ssid'], ensure_ascii=False) + ');\n'
              'ap.set_password(' + json.dumps(secrets['wifi_password'], ensure_ascii=False) + ');\n'
              'receiver->set_auth_password(' + json.dumps(secrets['ota_password']) + ');\n')
    for event, busy, arg in [('Start','true',''), ('End','false',''), ('Error','false','uint8_t')]:
        source += f'new(t{event}) ota::OTA{event}Trigger(receiver);\n'
        source += f'new(a{event}) Automation<{arg}>(t{event});\n'
        source += f'new(l{event}) StatelessLambdaAction<{arg}>([]() -> void {{\n'
        source += f'esphome::wifi::global_wifi_component->office_set_ota_busy({busy});\n}});\n'
        source += f'a{event}->add_actions({{l{event}}});\n'
    return source

class Checks(unittest.TestCase):
    def test_valid(self):
        validate_credentials(SECRETS, {'sha256': wifi_digest(SECRETS)})
        validate_config(config())
        validate_generated(generated(), SECRETS)

    def test_placeholders_and_empty(self):
        for key in SECRETS:
            for value in ('', 'COMPILE_ONLY_NOT_A_REAL_PASSWORD', 'REPLACE_WITH_A_PASSWORD', 'changeme'):
                bad = dict(SECRETS, **{key:value})
                with self.subTest(key=key, case=value), self.assertRaises(ReleaseError):
                    validate_credentials(bad, {'sha256':wifi_digest(bad)})

    def test_weak_or_changed_credentials(self):
        for change in ({'wifi_password':'password'}, {'ota_password':'a'*64}, {'wifi_ssid':'x'*33}):
            bad = dict(SECRETS, **change)
            with self.assertRaises(ReleaseError): validate_credentials(bad, {'sha256':wifi_digest(bad)})
        with self.assertRaises(ReleaseError): validate_credentials(SECRETS, {'sha256':'wrong'})

    def test_yaml_events(self):
        for event in ('on_begin','on_end','on_error'):
            bad = config(); del bad['ota'][0][event]
            with self.assertRaises(ReleaseError): validate_config(bad)
            bad = config(); bad['ota'][0][event]['then'][0]['lambda'] = 'office_set_ota_busy(true);'
            with self.assertRaises(ReleaseError): validate_config(bad)
        bad = config(); bad['web_server']['ota'] = True
        with self.assertRaises(ReleaseError): validate_config(bad)
        bad = config(); bad['ota'][0]['password'] = 'inline-secret'
        with self.assertRaises(ReleaseError): validate_config(bad)

    def test_compiled_wiring_mutations(self):
        source = generated()
        for before, after in [
            ('OTAStartTrigger(receiver)', 'OTAStartTrigger(other_receiver)'),
            ('Automation<>(tStart)', 'Automation<>(tEnd)'),
            ('aStart->add_actions({lStart})', 'aStart->add_actions({lEnd})'),
            ('office_set_ota_busy(true)', 'office_set_ota_busy(false)'),
            ('OTAErrorTrigger(receiver)', 'OTAEndTrigger(receiver)'),
            ('set_auth_password(', 'set_password('),
        ]:
            with self.subTest(case=before), self.assertRaises(ReleaseError):
                validate_generated(source.replace(before, after), SECRETS)
        with self.assertRaises(ReleaseError):
            validate_generated('\n'.join('// '+line for line in source.splitlines()), SECRETS)

    def test_compiled_credential_mismatch(self):
        for key in SECRETS:
            bad = dict(SECRETS, **{key:SECRETS[key]+'x'})
            with self.assertRaises(ReleaseError): validate_generated(generated(bad), SECRETS)

    def test_cpp_literal_escaping(self):
        special = dict(SECRETS, wifi_ssid='Office "x" \\ café', wifi_password='fixture"quoted\\password')
        validate_generated(generated(special), special)

    def test_scheduled_restart_is_rejected(self):
        bad = config()
        bad['interval'] = [{'interval': '24h', 'then': [{'lambda': 'ESP.restart();'}]}]
        with self.assertRaisesRegex(ReleaseError, 'Scheduled restart'):
            validate_config(bad)
        bad = config()
        bad['time'] = [{'on_time': [{'then': [{'lambda': 'ESP.restart();'}]}]}]
        with self.assertRaisesRegex(ReleaseError, 'Scheduled restart'):
            validate_config(bad)
        for call in ('ESP.restart();', 'App.safe_reboot();'):
            with self.subTest(call=call), self.assertRaisesRegex(ReleaseError, 'scheduled restart'):
                validate_generated(generated() + call, SECRETS)

class PackageChecks(unittest.TestCase):
    def load_files(self, files, entry='main.yaml', *, aliases=None):
        root = Path('/fixture/config')
        aliases = aliases or {}
        def resolve(path, *args, **kwargs):
            normalized = Path(os.path.normpath(str(path)))
            return aliases.get(normalized, normalized)
        def read(path, *args, **kwargs):
            return files[str(path.relative_to(root))]
        with patch.object(Path, 'read_text', read), patch.object(Path, 'resolve', resolve):
            return load(root / entry, True, root=root)

    def test_nested_includes_merge_precedence_and_secrets(self):
        result = self.load_files({
            'main.yaml': 'packages:\n  first: !include sub/a.yaml\n  last: {wifi: {domain: .last}}\nwifi: {use_address: node.local}\nsensor: [{name: extra}]\n',
            'sub/a.yaml': 'packages: {base: !include ../base.yaml}\nwifi: {domain: .first}\n',
            'base.yaml': 'wifi: {ssid: !secret wifi_ssid, domain: .base}\nsensor: [{name: base}]\nlogger: {level: INFO}\n',
        })
        self.assertEqual(result, {
            'wifi': {'ssid': Secret('wifi_ssid'), 'domain': '.last', 'use_address': 'node.local'},
            'sensor': [{'name': 'base'}, {'name': 'extra'}],
            'logger': {'level': 'INFO'},
        })

    def test_lists_nulls_and_repeated_noncyclic_includes(self):
        result = self.load_files({
            'main.yaml': 'packages: [!include base.yaml, !include base.yaml]\nlogger:\n',
            'base.yaml': 'logger: {level: INFO}\nsensor: [{name: repeated}]\n',
        })
        self.assertEqual(result['logger'], {'level': 'INFO'})
        self.assertEqual(result['sensor'], [{'name': 'repeated'}] * 2)

    def test_bad_includes_tags_packages_and_alias_cycles(self):
        for source in (
            'packages: {bad: !include ../escape.yaml}',
            'packages: {bad: !include /outside.yaml}',
            'packages: {bad: !include https://example.invalid/x.yaml}',
            'packages: {bad: !include {file: base.yaml}}',
            'packages: {bad: !include missing.yaml}',
            'packages: {bad: !include main.yaml}',
            'packages: {bad: !include key.txt}',
            'wifi: !unknown value',
            'wifi: !!python/object:builtins.object {}',
            'packages: {bad: {url: https://example.invalid/repo}}',
            'packages: {bad: github://example/repo/file.yaml}',
            'packages: {bad: [wrong]}',
            'packages: wrong',
            'wifi: &cycle {again: *cycle}',
        ):
            with self.subTest(source=source), self.assertRaises(ReleaseError) as error:
                self.load_files({'main.yaml': source})
            self.assertEqual(str(error.exception), 'Cannot safely parse required configuration')

    def test_indirect_include_cycle(self):
        with self.assertRaises(ReleaseError):
            self.load_files({'main.yaml': 'packages: {x: !include other.yaml}',
                             'other.yaml': 'packages: {x: !include main.yaml}'})

    def test_symlink_escape(self):
        with self.assertRaises(ReleaseError):
            self.load_files(
                {'main.yaml': 'packages: {x: !include link.yaml}'},
                aliases={Path('/fixture/config/link.yaml'): Path('/outside/secret.yaml')})

    def test_equivalence_is_type_and_order_sensitive(self):
        from verify_package_equivalence import same_tree
        for left, right in ((True, 1), (1, 1.0), ([1, 2], [2, 1]),
                            ({'a': None}, {}), (Secret('x'), '!secret x')):
            self.assertFalse(same_tree(left, right))

if __name__ == '__main__':
    unittest.main(verbosity=1)
