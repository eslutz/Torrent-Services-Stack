import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
render = runpy.run_path(str(ROOT / "stack_renderer.py"))["render"]
APP = Path("opt/home-network/torrent-services")
MOUNT = APP / "config/gluetun/reconcile-qbittorrent-port"


class PortRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        output = self.root / "rendered"
        render(ROOT / "templates", json.loads((ROOT / "settings.example.json").read_text()), output)
        self.script = output / MOUNT
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        TMPDIR=str(self.root), FIXTURE=str(self.root))
        self.state = self.root / "state"
        self.mock("timeout", '''shift
if [ "$1" = /gluetun-entrypoint ]; then
    test ! -f "$FIXTURE/unhealthy"
else
    exec "$@"
fi
''')
        self.mock("ip", '''test ! -f "$FIXTURE/no-tun" || exit 1
echo 'inet 10.0.0.5/32 scope global tun0'
''')
        wget = self.bin / "wget"
        wget.write_text(f"#!{sys.executable}\n" + '''
import json
import os
from pathlib import Path
import sys

state_file = Path(os.environ["FIXTURE"]) / "state"
state = json.loads(state_file.read_text())
url = sys.argv[-1]
if url.endswith("/portforward"):
    print(state["lease"].pop(0) if len(state["lease"]) > 1 else state["lease"][0])
elif url.endswith("/preferences"):
    if not state["ready"]:
        sys.exit(1)
    print(json.dumps(state["prefs"], indent=2))
elif url.endswith("/setPreferences"):
    values = json.loads(sys.argv[-2].removeprefix("json="))
    state["writes"].append(values)
    if not state["reject"]:
        state["prefs"].update(values)
else:
    sys.exit(2)
state_file.write_text(json.dumps(state))
if url.endswith("/setPreferences") and state["reject"]:
    sys.exit(1)
''')
        wget.chmod(0o755)
        self.configure(ready=True, reject=False, lease=['{"port":41234,"ports":[41234]}'],
                       writes=[], prefs=self.binding(0, "lo", random=True))

    def mock(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def configure(self, **values):
        state = self.read() if self.state.exists() else {}
        state.update(values)
        self.state.write_text(json.dumps(state))

    def read(self):
        return json.loads(self.state.read_text())

    @staticmethod
    def binding(port, interface, random=False):
        return dict(listen_port=port, current_network_interface=interface,
                    random_port=random, upnp=False)

    def run_entry(self, *args, status=0):
        result = subprocess.run(["sh", str(self.script), *args], env=self.env,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, status, result.stderr)
        return self.read()["writes"]

    def test_startup_retry_and_restart(self):
        self.configure(ready=False)
        self.assertEqual(self.run_entry(), [])
        self.configure(ready=True, reject=True)
        self.assertEqual(self.run_entry(), [self.binding(41234, "tun0")])
        self.configure(reject=False)
        self.assertEqual(self.run_entry(), [self.binding(41234, "tun0")] * 2)
        self.assertEqual(self.run_entry(), [self.binding(41234, "tun0")] * 2)
        self.configure(prefs=self.binding(0, "lo", random=True))
        self.assertEqual(self.run_entry(), [self.binding(41234, "tun0")] * 3)

    def test_same_port_loss_and_delayed_down(self):
        self.configure(prefs=self.binding(41234, "tun0"))
        self.run_entry("invalidate")
        self.configure(reject=True)
        self.assertEqual(self.run_entry(), [self.binding(0, "lo")])
        self.configure(reject=False)
        self.assertEqual(self.run_entry(), [self.binding(0, "lo")] * 2)
        self.assertEqual(self.run_entry()[-1], self.binding(41234, "tun0"))

    def test_changed_lease_during_handoff(self):
        self.configure(lease=['{"port":41234}', '{"port":41234}', '{"port":41235}'])
        self.assertEqual(self.run_entry(), [self.binding(41234, "tun0"), self.binding(0, "lo")])
        self.assertEqual(self.run_entry()[-1], self.binding(41235, "tun0"))

    def test_invalid_lease_or_missing_tunnel_parks(self):
        for lease in ('{"port":0,"ports":[]}', '{"port":65536}', '{"port":41234,"ports":[41235]}',
                      '{"port":41234,"ports":[]}', '{"port":"41234"}', 'unavailable'):
            with self.subTest(lease=lease):
                self.configure(lease=[lease], prefs=self.binding(41234, "tun0"), writes=[])
                self.assertEqual(self.run_entry(), [self.binding(0, "lo")])
        self.configure(lease=['{"port":41234}'], prefs=self.binding(41234, "tun0"), writes=[])
        (self.root / "no-tun").touch()
        self.assertEqual(self.run_entry(), [self.binding(0, "lo")])

    def test_unhealthy_tunnel_parks_and_reports_unhealthy(self):
        self.configure(prefs=self.binding(41234, "tun0"))
        (self.root / "unhealthy").touch()
        self.assertEqual(self.run_entry(status=1), [self.binding(0, "lo")])
