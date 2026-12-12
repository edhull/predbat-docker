"""Lint and schema-validate chart branches, then check their wiring."""

import json
from pathlib import Path
import subprocess
import yaml


# CI and local runs use the same Renovate-managed schema version.
tools = json.loads((Path(__file__).resolve().parents[1] / ".test-tools.json").read_text())
kubernetes_version = tools["kubernetes"]["version"].removeprefix("v")

# Sample image tags and ports below are fixed test inputs, not dependencies.
cases = {
    "defaults": [],
    "ingress": ["--set", "ingress.enabled=true,ingress.className=nginx"],
    "autoscaling": ["--set", "autoscaling.enabled=true,autoscaling.targetMemoryUtilizationPercentage=70"],
    "overrides": ["--set", "image.tag=test-version,podLabels.test=enabled,service.port=8080,serviceAccount.create=false,serviceAccount.name=existing"],
}
for name, options in cases.items():
    print(f"Validating chart: {name}", flush=True)
    subprocess.run(["helm", "lint", "--strict", "charts/predbat", *options], check=True)
    rendered = subprocess.check_output(["helm", "template", "predbat-test", "charts/predbat", *options], text=True)
    subprocess.run(["kubeconform", "-strict", "-summary", "-kubernetes-version", kubernetes_version], input=rendered, text=True, check=True)
    resources = list(yaml.safe_load_all(rendered))
    deployment = next(item for item in resources if item["kind"] == "Deployment")
    service = next(item for item in resources if item["kind"] == "Service")
    config = next(item for item in resources if item["kind"] == "ConfigMap")
    pod = deployment["spec"]["template"]
    container = pod["spec"]["containers"][0]
    # A valid schema alone does not prove that the Service selects this Pod.
    assert all(pod["metadata"]["labels"][key] == value for key, value in service["spec"]["selector"].items())
    # Follow the mount through its volume to the ConfigMap's actual data key.
    mount = next(item for item in container["volumeMounts"] if item["mountPath"] == "/config/apps.yaml")
    volume = next(item for item in pod["spec"]["volumes"] if item["name"] == mount["name"])
    assert volume["configMap"]["name"] == config["metadata"]["name"]
    assert mount["subPath"] in config["data"]
    assert container["ports"][0]["containerPort"] == service["spec"]["ports"][0]["port"]
    if name == "ingress":
        assert any(item["kind"] == "Ingress" for item in resources)
    if name == "autoscaling":
        # HPA must control replica count without a competing fixed value.
        assert "replicas" not in deployment["spec"]
        assert any(item["kind"] == "HorizontalPodAutoscaler" for item in resources)
    if name == "overrides":
        # Confirm user values reach the rendered resources instead of defaults.
        assert container["image"].endswith(":test-version")
        assert pod["metadata"]["labels"]["test"] == "enabled"
        assert pod["spec"]["serviceAccountName"] == "existing"
        assert not any(item["kind"] == "ServiceAccount" for item in resources)
