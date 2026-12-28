import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1] / "telemetry"
spec = importlib.util.spec_from_file_location("sampler", ROOT / "sample-containers.py")
sampler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sampler)


def container(project="shared", service="grafana"):
    return {"Labels": {sampler.PROJECT_LABEL: project, sampler.SERVICE_LABEL: service},
            "Id": "a" * 64}


class SamplingTests(unittest.TestCase):
    def test_stopped_container_keeps_state_without_resource_samples(self):
        state = {"Status": "exited", "OOMKilled": True}
        info = {"State": state, "RestartCount": 2}
        with patch.object(sampler, "docker_get", side_effect=[info]):
            labels, values = sampler.take_sample("", container())
        self.assertIn('project="shared"', labels)
        self.assertEqual(values, dict(running=0, unhealthy=0, oom=1, restarts_total=2))

    def test_unhealthy_container_is_still_running(self):
        state = {"Status": "running", "OOMKilled": False, "Health": {"Status": "unhealthy"}}
        stats = {"cpu_stats": {"cpu_usage": {"total_usage": 3000000000}}}
        with patch.object(sampler, "docker_get", side_effect=[{"State": state, "RestartCount": 0}, stats]):
            _, values = sampler.take_sample("", container())
        self.assertEqual((values["running"], values["unhealthy"]), (1, 1))
        self.assertEqual(values["cpu_seconds_total"], 3)

    def test_ignore_unrelated_projects_and_invalid_service_names(self):
        with patch.object(sampler, "docker_get", return_value=[container("other"), container(service='a"b')]):
            self.assertFalse(sampler.collect(""))


class DashboardTests(unittest.TestCase):
    def test_provisioning_links_and_data_sources(self):
        dashboards = [json.loads(p.read_text()) for p in (ROOT / "grafana/dashboards").rglob("*.json")]
        keys = sampler.PROJECTS["shared"]["dashboards"] + [k for k,v in sampler.PROJECTS.items() if "receiver" in v]
        expected = {"shell-" + key for key in keys}
        self.assertEqual(len(dashboards), len(expected))
        self.assertEqual({d["uid"] for d in dashboards}, expected)
        for d in dashboards:
            self.assertEqual({link["url"].split("/")[2] for link in d["links"]}, expected - {d["uid"]})
            self.assertEqual(len({p["id"] for p in d["panels"]}), len(d["panels"]))
            for panel in d["panels"]:
                if "datasource" in panel:
                    self.assertIn(panel["datasource"]["uid"], ("shell-prom", "shell-tempo"))
            if d["uid"] == "shell-todini":
                for forbidden in ("/admin/telemetry", "container_", "otelcol_", "todini-collector"):
                    self.assertNotIn(forbidden, json.dumps(d["panels"]))


if __name__ == "__main__":
    unittest.main()
