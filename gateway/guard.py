"""Hook de pré-chamada: o cliente não escolhe a credencial nem o destino de uma chamada.

Sem ele, uma `api_key` no corpo faz o router do LiteLLM registrar um destino novo no grupo, que
passa a atender todos os clientes até o gateway reiniciar. O LiteLLM já recusa, na autenticação,
`api_base` e `base_url` na raiz do corpo; `api_key` e os demais passam sem este hook.
"""
from fastapi import HTTPException
from litellm.integrations.custom_logger import CustomLogger
from litellm.router_utils.clientside_credential_handler import clientside_credential_keys
from litellm.types.router import CredentialLiteLLMParams

FORBIDDEN = frozenset({*clientside_credential_keys, *CredentialLiteLLMParams.model_fields,
                       "azure_ad_token", "litellm_credential_name", "user_config",
                       "organization", "extra_headers", "default_headers"})
# `headers` só vale na raiz: em `metadata`, o próprio proxy guarda os cabeçalhos recebidos.
FORBIDDEN_AT_ROOT = FORBIDDEN | {"headers"}
# Acrescentados pelo proxy ao corpo, com o que ele mesmo sabe da requisição.
ADDED_BY_PROXY = frozenset({"proxy_server_request", "secret_fields", "litellm_logging_obj"})


def forbidden_fields(body: dict) -> set[str]:
    found = FORBIDDEN_AT_ROOT & body.keys()
    pending = [value for key, value in body.items() if key not in ADDED_BY_PROXY]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            found |= FORBIDDEN & value.keys()
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return found


class CredentialGuard(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        found = forbidden_fields(data)
        if found:
            raise HTTPException(status_code=400, detail={
                "error": f"Campos não aceitos no corpo: {', '.join(sorted(found))}"})
        return data


credential_guard = CredentialGuard()
