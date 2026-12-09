"""Opt-in new Phase 1 checks using existing Wiki and indexed graph data.

No ingestion or resource mutations. Credentials are supplied by environment;
fixtures must contain attributable published entries and graph evidence.
"""

import json
import os

import pytest

pytestmark = pytest.mark.asyncio


def _required(*names):
    if os.getenv("DEER_FLOW_RUN_LIVE_TESTS") != "1":
        pytest.skip("live knowledge checks are opt-in")
    if any(not os.getenv(name) for name in names):
        pytest.fail("Set all documented live provider environment variables")
    return {name: os.environ[name] for name in names}


def _evidence(result):
    from deerflow.knowledge import format_result, sources_from_messages
    from deerflow.knowledge.sources import forward_sources, prune_sources

    content, artifact = format_result(result)
    message = json.loads(json.dumps({"type": "tool", "content": content, "artifact": artifact}))
    sources = sources_from_messages([message])
    assert sources, "Live fixture must return attributable evidence"
    for source in sources:
        assert source.page is None and source.url is None
        assert any(hit.source and source.title == hit.source.title and source.excerpt.rstrip("…") in hit.content for hit in result.hits)
    forwarded, envelope = forward_sources(content, [source.model_dump(mode="json") for source in sources])
    assert sources_from_messages([{"type": "tool", "content": forwarded, "artifact": envelope}]) == sources
    assert prune_sources("removed", artifact)[1]["knowledge_sources"] == []
    return sources


async def test_weknora_live_published_entries(monkeypatch):
    env = _required("WEKNORA_BASE_URL", "WEKNORA_TENANT_ID", "WEKNORA_WIKI_BASE_ID", "WEKNORA_API_KEY", "WEKNORA_WIKI_QUERY")
    from deerflow_extension_weknora import WeKnoraProvider

    from deerflow.knowledge import KnowledgeRequestContext

    provider = WeKnoraProvider({"spaces": [{"base_url": env["WEKNORA_BASE_URL"], "tenant_id": env["WEKNORA_TENANT_ID"], "api_key_env": "WEKNORA_API_KEY", "user_ids": ["live-probe"], "knowledge_base_ids": [env["WEKNORA_WIKI_BASE_ID"]]}]})
    page = await provider.catalog(context=KnowledgeRequestContext("live-probe", "researcher"), page=1, page_size=100, search="")
    assert len(page.items) == 1
    scope = {"version": 1, "mode": "selected", "dataset_ids": [page.items[0].id]}
    result = await provider.entries_search(env["WEKNORA_WIKI_QUERY"], context=KnowledgeRequestContext("live-probe", "researcher", scope))
    assert all(source.provider == "weknora" for source in _evidence(result))
    with pytest.raises(PermissionError):
        await provider.entries_search(env["WEKNORA_WIKI_QUERY"], context=KnowledgeRequestContext("unbound", "researcher", scope))
    with pytest.raises(ValueError, match="document"):
        await provider.entries_search(env["WEKNORA_WIKI_QUERY"], context=KnowledgeRequestContext("live-probe", "researcher", {**scope, "document_filters": [{"dataset_id": page.items[0].id, "document_ids": ["unsupported"]}]}))
