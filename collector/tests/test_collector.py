"""Offline tests using a mocked AzurLua adapter. Never attaches to or starts a game.
Run: python tests/test_collector.py
Lupa may be isolated at tests/.deps; do not include .deps in a mod/source release.
"""
import json
import importlib.util
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tests" / ".deps"))
from lupa import LuaRuntime

MOCK = r'''
local state = {ready=true, account=123456789, map=11, interval='1', targets={}, fail=false,
    guidAvailable=true, contextAvailable=true, nativeCalls=0, writeCalls=0, guidCounter=0}
local world, date_type, guid_type = {_kind='world'}, {_kind='date_type'}, {_kind='guid_type'}
local g = {}
function g.find(ns, name)
    state.nativeCalls=state.nativeCalls+1
    if name=='AzurWorld' then return world end
    if name=='DateTime' then return date_type end
    if name=='Guid' and state.guidAvailable then return guid_type end
end
function g.get(obj, field)
    state.nativeCalls=state.nativeCalls+1
    if obj._kind=='world' then
        if field=='<playerMgr>k__BackingField' then
            if not state.contextAvailable then return nil end
            return {['<myPlayerUnit>k__BackingField']={['<playerData>k__BackingField']={
                ['<playerId>k__BackingField']=state.account, mapData={m_PlayerPosition={x=1,y=2,z=3}}}}}
        end
        if field=='<areaManager>k__BackingField' then return {curAreaState={_sceneId=state.map}} end
    end
    return obj[field]
end
function g.invoke(obj, method, signature, ...)
    state.nativeCalls=state.nativeCalls+1
    assert(type(signature)=='table' and #signature==0, 'expected explicit empty signature')
    if obj==date_type and method=='get_UtcNow' then return {_kind='date'} end
    if obj._kind=='date' and method=='get_Ticks' then return 639028800000000000 end
    if obj==guid_type and method=='NewGuid' then
        state.guidCounter=state.guidCounter+1
        return {_kind='guid', value=string.format('12345678-1234-1234-1234-%012d',state.guidCounter)}
    end
    if obj._kind=='guid' and method=='ToString' then return obj.value end
    if obj==world and method=='get_SpecialMonsterHudManager' then
        return {m_MainScreenTipsTargets={_kind='dictionary'}}
    end
    if obj._kind=='dictionary' and method=='get_Values' then return {_kind='values'} end
    if obj._kind=='values' and method=='GetEnumerator' then return {_kind='iterator', index=0} end
    if obj._kind=='iterator' then
        if method=='MoveNext' then
            if state.fail then error('PRIVATE_ID_123456789_MUST_NOT_LEAK') end
            obj.index=obj.index+1
            return obj.index<=#state.targets
        end
        if method=='get_Current' then return state.targets[obj.index] end
        if method=='Dispose' then return end
    end
    error('Unapproved invocation: '..method)
end
function g.set(...) error('Game writes are forbidden') end
local ctx = {game=g, world_ready=function() return state.ready end,
    setting=function(key, default) return state.interval end,
    write_state=function(name,text)
        assert(name=='snapshot.json'); state.writeCalls=state.writeCalls+1; save(text)
    end,
    log=function(message) assert(not message:find('123456789')) end}
local function set_targets(count)
    state.targets={}
    for i=1,count do state.targets[i]={WorldMapId=1000+i,RefreshPosition={x=10+i,y=20,z=30+i}} end
end
return {state=state,ctx=ctx,set_targets=set_targets}
'''


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.writes = []
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().save = self.writes.append
        self.mock = self.lua.execute(MOCK)
        self.state, self.ctx = self.mock.state, self.mock.ctx
        self.mod = self.lua.execute((ROOT / "main.lua").read_text(encoding="utf-8"))
        self.mock.set_targets(1)
        self.mod.on_start(self.ctx)

    def tick(self, count=1, dt=1):
        for _ in range(count):
            self.mod.on_tick(self.ctx, dt)
        return self.last()

    def last(self):
        return json.loads(self.writes[-1])

    def through_core(self, age=0):
        """Write the collector's unchanged JSON, then parse it through the real reader."""
        core_path = ROOT.parent / "core.py"
        if not core_path.is_file():
            self.skipTest("End-to-end tests require sibling KiboLite core.py")
        spec = importlib.util.spec_from_file_location("kibolite_contract_core", core_path)
        core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core)
        temporary_root = ROOT / "tests" / ".tmp"
        temporary_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="contract-", dir=temporary_root) as directory:
            temporary = Path(directory).resolve()
            # Verify the unique directory before its context manager recursively removes it.
            self.assertTrue(temporary.is_relative_to(temporary_root.resolve()))
            state = temporary / "state" / "kibo.lite"
            state.mkdir(parents=True)
            path = state / "snapshot.json"
            path.write_text(self.writes[-1], encoding="utf-8")
            raw = self.last()
            stamp = raw["generatedAtUnixMs"] / 1000 if raw["generatedAtUnixMs"] is not None else time.time()
            os.utime(path, (stamp, stamp))
            return core.load_snapshot(temporary, now=stamp+age)

    def test_start_avoids_native_access(self):
        self.assertEqual(self.state.nativeCalls, 0)
        self.assertEqual(self.last()["status"], "world_unavailable")

    def test_two_observations_after_map_settle(self):
        self.assertEqual(self.tick()["status"], "map_transition")
        self.assertEqual(self.tick()["status"], "map_transition")
        first = self.tick()
        self.assertEqual(first["status"], "ready")
        self.assertEqual(first["targets"], [])
        self.assertEqual(first["pendingCount"], 1)
        second = self.tick()
        self.assertEqual(len(second["targets"]), 1)
        self.assertEqual(second["targets"][0]["consecutiveSamples"], 2)

    def test_transient_target_disappears(self):
        self.tick(3)
        self.mock.set_targets(0)
        self.assertEqual(self.tick()["targets"], [])
        self.mock.set_targets(1)
        self.assertEqual(self.tick()["targets"], [])
        self.assertEqual(len(self.tick()["targets"]), 1)

    def test_world_unavailable_invalidates(self):
        self.tick(4)
        self.state.ready = False
        result = self.tick()
        self.assertEqual(result["status"], "world_unavailable")
        self.assertEqual(result["targets"], [])
        self.assertIsNone(result["context"]["mapId"])
        self.state.ready = True
        self.assertEqual(self.tick()["status"], "map_transition")

    def test_map_change_clears_old_points(self):
        self.tick(4)
        self.state.map = 12
        result = self.tick()
        self.assertEqual(result["status"], "map_transition")
        self.assertEqual(result["context"]["mapId"], "12")
        self.assertEqual(result["targets"], [])
        self.tick(2)
        self.assertEqual(self.last()["targets"], [])
        self.assertEqual(len(self.tick()["targets"]), 1)

    def test_account_changes_tokens_without_id_leak(self):
        original = self.tick(4)["context"]["accountToken"]
        self.state.account = 987654321
        result = self.tick()
        self.assertNotEqual(result["context"]["accountToken"], original)
        self.assertEqual(result["status"], "map_transition")
        self.assertNotIn("123456789", "".join(self.writes))
        self.assertNotIn("987654321", "".join(self.writes))

    def test_cap_and_truncation(self):
        self.mock.set_targets(65)
        result = self.tick(4)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["observedCount"], 64)
        self.assertEqual(len(result["targets"]), 64)
        self.mock.set_targets(64)
        self.assertFalse(self.tick()["truncated"])

    def test_enumeration_exception_is_empty_safe_error(self):
        self.tick(4)
        self.state.fail = True
        result = self.tick()
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["targets"], [])
        self.assertEqual(result["error"], "enumeration_failed")
        self.assertNotIn("PRIVATE_ID", self.writes[-1])
        self.state.fail = False
        self.assertEqual(self.tick()["targets"], [])
        self.assertEqual(len(self.tick()["targets"]), 1)

    def test_context_failure_never_reuses_old_map(self):
        self.tick(4)
        self.state.contextAvailable = False
        result = self.tick()
        self.assertEqual(result["status"], "context_unavailable")
        self.assertIsNone(result["context"]["mapId"])
        self.assertIsNone(result["context"]["accountToken"])
        self.assertEqual(result["targets"], [])

    def test_session_failure_is_not_ready(self):
        self.state.guidAvailable = False
        result = self.tick(5)
        self.assertEqual(result["status"], "context_unavailable")
        self.assertEqual(result["error"], "session_unavailable")
        self.assertIsNone(result["sessionId"])

    def test_stop_and_no_further_ticks(self):
        self.tick(4)
        self.assertTrue(self.mod.on_stop(self.ctx))
        self.assertEqual(self.last()["status"], "stopped")
        self.assertEqual(self.last()["targets"], [])
        count = len(self.writes)
        self.tick(3)
        self.assertEqual(len(self.writes), count)

    def test_half_second_sampling_has_one_second_heartbeat(self):
        self.state.interval = "0.5"
        self.tick(7, .5)
        self.assertEqual(self.last()["sampleIntervalMs"], 500)
        before = len(self.writes)
        self.tick(20, .1)
        self.assertGreaterEqual(len(self.writes)-before, 1)
        self.assertLessEqual(len(self.writes)-before, 2)

    def test_position_change_and_long_gap_reset_stability(self):
        self.tick(4)
        self.state.targets[1].RefreshPosition.x = 200
        self.assertEqual(self.tick()["targets"], [])
        self.assertEqual(len(self.tick()["targets"]), 1)
        self.assertEqual(self.tick(dt=3)["targets"], [])

    def test_descriptor_and_manifest(self):
        descriptor = json.loads((ROOT / "config.ui.json").read_text(encoding="utf-8"))
        self.assertEqual(descriptor["schema"], 1)
        self.assertEqual(descriptor["fields"][0]["key"], "sample_interval")
        manifest = (ROOT / "mod.ini").read_text(encoding="utf-8")
        self.assertIn("id=kibo.lite", manifest)
        self.assertIn("enabled=false", manifest)

    def test_contract_start_pending_live_distance_and_privacy(self):
        initial = self.through_core()
        self.assertEqual(initial["status"], "loading")
        self.assertEqual(initial["targets"], [])
        self.tick(3)
        pending = self.through_core()
        self.assertEqual(pending["status"], "live")
        self.assertEqual(pending["targets"], [])
        raw = self.tick()
        live = self.through_core()
        self.assertEqual(live["status"], "live")
        self.assertEqual(live["context_key"], (raw["sessionId"], "account-1", "11"))
        self.assertEqual(len(live["targets"]), 1)
        target = live["targets"][0]
        self.assertEqual(target["id"], "1001")
        self.assertAlmostEqual(target["distance"], math.hypot(10, 28))
        self.assertEqual(target["height_delta"], 18)
        self.assertEqual(target["direction"], "��")
        self.assertNotIn("123456789", json.dumps(live))
        self.assertNotIn("123456789", self.writes[-1])

    def test_contract_account_map_and_world_changes_clear_display(self):
        self.tick(4)
        first = self.through_core()
        self.state.account = 987654321
        self.tick()
        changing = self.through_core()
        self.assertEqual(changing["status"], "loading")
        self.assertEqual(changing["targets"], [])
        self.assertIsNone(changing["context_key"])
        self.tick(3)
        second = self.through_core()
        self.assertEqual(second["status"], "live")
        self.assertNotEqual(first["context_key"], second["context_key"])
        self.assertNotIn("987654321", json.dumps(second))
        self.state.map = 12
        self.tick()
        self.assertEqual(self.through_core()["targets"], [])
        self.tick(3)
        third = self.through_core()
        self.assertEqual(third["scene_id"], "12")
        self.assertNotEqual(second["context_key"], third["context_key"])
        self.state.ready = False
        self.tick()
        gone = self.through_core()
        self.assertEqual(gone["status"], "loading")
        self.assertEqual(gone["targets"], [])

    def test_contract_truncation_failure_expiry_and_stop(self):
        self.mock.set_targets(65)
        self.tick(4)
        capped = self.through_core()
        self.assertEqual(capped["status"], "live")
        self.assertTrue(capped["truncated"])
        self.assertEqual(len(capped["targets"]), 64)
        expired = self.through_core(age=6)
        self.assertEqual(expired["status"], "stale")
        self.state.fail = True
        self.tick()
        failed = self.through_core()
        self.assertEqual(failed["status"], "invalid")
        self.assertEqual(failed["targets"], [])
        self.mod.on_stop(self.ctx)
        stopped = self.through_core()
        self.assertEqual(stopped["status"], "disconnected")
        self.assertEqual(stopped["targets"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
