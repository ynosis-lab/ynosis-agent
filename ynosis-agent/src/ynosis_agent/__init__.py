"""Ynosis Agent API クライアント（CLI / MCP）。

インストール:
  pip install ynosis-agent
  pip install 'ynosis-agent[mcp]'   # MCP 利用時

環境変数:
  YNOSIS_AGENT_API_KEY または AGENT_API_KEY
  YNOSIS_AGENT_API_BASE または AGENT_API_BASE（既定 https://ynosis.jp）
"""

from ynosis_agent.client import (
    DEFAULT_AGENT_API_BASE,
    AgentApiClient,
    AgentApiError,
    resolve_agent_api_base,
    resolve_agent_api_key,
)
from ynosis_agent.facility_match import (
    MATCH_SCORE_MIN,
    NAME_SIMILARITY_HIGH,
    NAME_SIMILARITY_LOW_WITH_LOCATION_HINT,
    find_existing_facility,
    name_similarity,
)
from ynosis_agent.tags import FACILITY_TAG_OPTIONS

__all__ = [
    "DEFAULT_AGENT_API_BASE",
    "AgentApiClient",
    "AgentApiError",
    "FACILITY_TAG_OPTIONS",
    "MATCH_SCORE_MIN",
    "NAME_SIMILARITY_HIGH",
    "NAME_SIMILARITY_LOW_WITH_LOCATION_HINT",
    "find_existing_facility",
    "name_similarity",
    "resolve_agent_api_base",
    "resolve_agent_api_key",
]

__version__ = "0.3.16"
