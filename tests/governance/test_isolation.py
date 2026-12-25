"""O provider simulado recebe só as chaves dele."""
import json

from stack import compose, setting

OWN = {"FAKE_OPENAI_KEY", "FAKE_ANTHROPIC_KEY"}
OTHERS = ["LITELLM_MASTER_KEY", "GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY", "GATEWAY_RPM_KEY",
          "POSTGRES_PASSWORD"]


def test_provider_fake_recebe_so_as_chaves_dele():
    service = json.loads(compose("config", "--format", "json"))["services"]["provider-fake"]
    assert set(service["environment"]) == OWN
    env = dict(line.partition("=")[::2]
               for line in compose("exec", "-T", "provider-fake", "env").splitlines())
    assert not [name for name in OTHERS if name in env or setting(name) in env.values()]
    assert all(env[name] == setting(name) for name in OWN)
