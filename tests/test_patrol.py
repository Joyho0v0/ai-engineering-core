from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import patrol


def row(key,status="blocked",*deps,**fields):
    return dict(id=key,title=key,status=status,depends=list(deps),owner="operator",
                updated="2026-06-19T01:00:00Z",**fields)


class PatrolTests(unittest.TestCase):
    def check(self,rows,state,evidence=None,assess=None):
        return patrol.inspect(rows,state,evidence or {},False,datetime(2026,6,19,2,tzinfo=timezone.utc),4,assess)

    def test_root_impact_and_dedup(self):
        state = {}
        assess = Mock(return_value="verify A")
        rows = [row("A"),row("B","in_review","A"),row("C","testing","B")]
        report = self.check(rows,state,assess=assess)
        self.assertEqual(report["items"][0]["impact"],2)
        self.assertEqual(report["alerts"],1)
        self.check(rows,json.loads(json.dumps(state)),assess=assess)
        assess.assert_called_once()
        rows.append(row("D","todo","A"))
        self.check(rows,state,assess=assess)
        self.assertEqual(assess.call_count,2)

    def test_cycle_missing_and_cancelled(self):
        report=self.check([row("A","blocked","B"),row("B","blocked","A"),
                           row("C","todo","missing"),row("D","cancelled"),row("E","todo","D")],{})
        self.assertEqual(report["alerts"],3)
        self.assertFalse(report["ready"])

    def test_guard_and_outcomes(self):
        ledger={}
        task=dict(row("A"),roots=[],ask="")
        clear=dict(active=False,pending=False)
        for blocked in ({},dict(clear,pending=True),dict(clear,active=True),dict(clear,last_ids=["unknown"])):
            self.assertFalse(patrol.reserve(task,ledger,blocked,"a",""))
        self.assertTrue(patrol.reserve(task,ledger,clear,"a",""))
        self.assertFalse(patrol.reserve(task,ledger,clear,"b",""))
        first=dict(id="1",result="unchanged",condition="a",proof="case 1")
        patrol.record(ledger,first)
        patrol.record(ledger,first)
        self.assertEqual(ledger["failures"],1)
        self.assertFalse(patrol.reserve(task,ledger,clear,"b",""))
        self.assertFalse(patrol.reserve(task,ledger,clear,"a","diagnosed"))
        self.assertTrue(patrol.reserve(task,ledger,clear,"b","diagnosed"))
        patrol.record(ledger,dict(first,id="2",condition="b"))
        self.assertFalse(patrol.reserve(task,ledger,clear,"c","changed"))
        self.assertEqual(patrol.guard(task,ledger,clear)[0],"stop")
        patrol.record(ledger,dict(id="3",result="progress",proof="consumer receipt"))
        self.assertEqual(ledger["failures"],0)

    def test_idle_and_unknown(self):
        state={}
        self.assertFalse(self.check([row("A","todo")],state)["idle"])
        self.assertTrue(self.check([row("A","todo")],state)["idle"])
        with patch.object(patrol.progress,"cli",side_effect=OSError):
            self.assertIsNone(patrol.probe("A")["active"])

    def test_live_inputs_read_only_and_sanitized(self):
        fixture=dict(id="id",project_id="project",identifier="A",title="Task",status="blocked",
                     metadata={"board_attempt":{"id":"r","result":"unchanged","proof":"private"}})
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"boards"/"board"
            folder.mkdir(parents=True)
            (folder/"config.json").write_text(json.dumps(dict(project=tmp,source="project",hours=4)))
            with patch.object(patrol.progress,"cli",side_effect=[dict(issues=[fixture]),[],[]]) as cli:
                patrol.patrol(Path(tmp))
                self.assertEqual([c.args[:2] for c in cli.call_args_list],
                                 [("issue","list"),("issue","runs"),("issue","wakeup")])
                self.assertEqual(cli.call_args_list[-1].args[2],"list")
            report=(folder/"patrol.json").read_text()
            self.assertNotIn("private",report)
            self.assertEqual(json.loads(report)["items"][0]["action"],"diagnose")

    def test_decision_preserves_upstream_impact(self):
        rows = [row("A"),row("B","blocked","A",ask="Choose"),row("C","todo","B")]
        tasks = patrol.progress.analyze(rows,datetime(2026,6,19,2,tzinfo=timezone.utc),4)
        self.assertEqual(tasks[0]["impact"],2)
        self.assertEqual(tasks[1]["ask"],"Choose")
        self.assertEqual(tasks[2]["roots"],["A","B"])

    def test_concurrent_writers(self):
        rows = [row("A","in_progress",resource="store"),row("B","testing",resource="store")]
        self.assertEqual(self.check(rows,{})["conflicts"],2)
        rows[0]["status"]="done"
        self.assertEqual(self.check(rows,{})["conflicts"],0)

    def test_missing_empty_then_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"boards"/"demo"
            folder.mkdir(parents=True)
            (root/"engineering.yaml").write_text("{}")
            (root/"engineering").mkdir()
            (folder/"config.json").write_text(json.dumps(dict(project=tmp,source=None,hours=4)))
            def read():
                patrol.patrol(root)
                return json.loads((folder/"patrol.json").read_text())
            self.assertTrue(read()["missing"])
            self.assertTrue(patrol.progress.snapshot(root,None,4)["missing"])
            path=root/"engineering/progress.json"
            path.write_text('{"tasks":[]}')
            self.assertEqual(read()["total"],0)
            self.assertFalse(patrol.progress.snapshot(root,None,4)["missing"])
            path.write_text(json.dumps({"tasks":[row("A")]}))
            self.assertEqual(read()["alerts"],1)

    def test_live_conflicts_are_not_suppressed(self):
        rows = [row("A","in_progress",resource="store"),row("B","testing",resource="store")]
        with patch.object(patrol,"probe",return_value={"active":True,"pending":False}):
            report=patrol.inspect(rows,{}, {},True,datetime(2026,6,19,2,tzinfo=timezone.utc),4)
            self.assertEqual(report["alerts"],2)
            self.assertTrue(all("冲突" in t["reason"] for t in report["items"]))
            rows[0]["status"]="done"
            self.assertEqual(patrol.inspect(rows,{}, {},True,datetime(2026,6,19,2,tzinfo=timezone.utc),4)["alerts"],0)

    def test_demo_matches_tasks(self):
        data=json.loads((Path(patrol.progress.__file__).parent/"board/example-source.json").read_text())
        self.assertEqual(data["patrol"]["total"],len(data["tasks"]))
        self.assertEqual(data["patrol"]["alerts"],len(data["patrol"]["items"]))

    def test_contended_dependents(self):
        rows = [row("A","in_progress"),row("B","in_progress","A",resource="store"),
                row("C","testing","A",resource="store")]
        report = self.check(rows,{})
        self.assertEqual((report["conflicts"],report["alerts"]),(2,2))
        rows[1]["status"]="done"
        self.assertEqual(self.check(rows,{})["conflicts"],0)

    def test_hold_survives_later_dependency(self):
        state={}
        events=[dict(id=str(i),result="unchanged",proof="checked") for i in range(2)]
        self.check([row("A")],state,{"A":events})
        rows=[row("A","blocked","B"),row("B","in_progress")]
        self.assertEqual(self.check(rows,state)["stopped"],1)
        self.assertEqual(self.check(rows,state,{"A":dict(id="3",result="progress",proof="accepted")})["stopped"],0)
