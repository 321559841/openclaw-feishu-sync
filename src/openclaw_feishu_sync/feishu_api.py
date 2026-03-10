"""Feishu (Lark) API wrapper for Wiki and Document operations.

Uses the lark-oapi SDK for authentication (automatic tenant_access_token
refresh) and raw HTTP requests for API calls.
"""

import json
import time
from typing import Any

import lark_oapi as lark
from lark_oapi.core.enum import AccessTokenType
from lark_oapi.core.model.base_request import BaseRequest

MAX_RETRY = 3
RETRY_BASE_WAIT = 2.0
THROTTLE_DELAY = 0.35  # seconds between calls
BLOCKS_PER_BATCH = 50  # Feishu limits batch operations


class FeishuAPIError(Exception):
    """Raised when a Feishu API call fails."""

    def __init__(self, code: int, msg: str):
        self.code = code
        self.msg = msg
        super().__init__(f"Feishu API error {code}: {msg}")


class FeishuAPI:
    """Wrapper around Feishu Open API with retry, throttle, and batching."""

    def __init__(self, app_id: str, app_secret: str):
        self.client = (
            lark.Client.builder()
            .app_id(app_id)
            .app_secret(app_secret)
            .log_level(lark.LogLevel.WARNING)
            .build()
        )
        self._last_call_time = 0.0

    def _throttle(self) -> None:
        """Ensure minimum delay between consecutive API calls."""
        now = time.time()
        elapsed = now - self._last_call_time
        if elapsed < THROTTLE_DELAY:
            time.sleep(THROTTLE_DELAY - elapsed)
        self._last_call_time = time.time()

    def _request(
        self,
        method: str,
        uri: str,
        body: dict | None = None,
        query_params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Make an API request with retry and throttle.

        Returns the parsed JSON response data.
        """
        self._throttle()

        http_method = {
            "GET": lark.HttpMethod.GET,
            "POST": lark.HttpMethod.POST,
            "PUT": lark.HttpMethod.PUT,
            "PATCH": lark.HttpMethod.PATCH,
            "DELETE": lark.HttpMethod.DELETE,
        }[method.upper()]

        for attempt in range(MAX_RETRY):
            try:
                builder = (
                    BaseRequest.builder()
                    .http_method(http_method)
                    .uri(uri)
                    .token_types({AccessTokenType.TENANT})
                )
                if body is not None:
                    builder = builder.body(body)
                if query_params:
                    queries = [(k, v) for k, v in query_params.items()]
                    builder = builder.queries(queries)

                request = builder.build()
                response = self.client.request(request)
                self._last_call_time = time.time()

                resp_data = json.loads(response.raw.content)
                code = resp_data.get("code", -1)

                if code == 0:
                    return resp_data.get("data", {})

                # Rate limited
                if code == 99991400 and attempt < MAX_RETRY - 1:
                    wait = RETRY_BASE_WAIT * (2 ** attempt)
                    print(f"  \u23f3 Rate limited, waiting {wait}s... ({attempt + 1}/{MAX_RETRY})")
                    time.sleep(wait)
                    continue

                # Server error codes (internal error, service unavailable)
                if code in (99991401, 99991402, 99991403) and attempt < MAX_RETRY - 1:
                    wait = RETRY_BASE_WAIT * (2 ** attempt)
                    print(f"  \u23f3 Server error {code}, retrying in {wait}s... ({attempt + 1}/{MAX_RETRY})")
                    time.sleep(wait)
                    continue

                raise FeishuAPIError(code, resp_data.get("msg", "Unknown error"))

            except FeishuAPIError:
                raise
            except Exception as e:
                if attempt < MAX_RETRY - 1:
                    wait = RETRY_BASE_WAIT * (2 ** attempt)
                    print(f"  \u23f3 Request error, retrying in {wait}s... ({attempt + 1}/{MAX_RETRY})")
                    time.sleep(wait)
                else:
                    raise

        raise FeishuAPIError(-1, "Max retries exceeded")

    # ── Wiki Space operations ──

    def list_wiki_nodes(
        self,
        space_id: str,
        parent_node_token: str | None = None,
    ) -> list[dict[str, Any]]:
        """List all child nodes in a wiki space under a parent node."""
        nodes: list[dict[str, Any]] = []
        page_token = ""

        while True:
            params: dict[str, str] = {"page_size": "50"}
            if parent_node_token:
                params["parent_node_token"] = parent_node_token
            if page_token:
                params["page_token"] = page_token

            data = self._request(
                "GET",
                f"/open-apis/wiki/v2/spaces/{space_id}/nodes",
                query_params=params,
            )

            items = data.get("items", [])
            nodes.extend(items)

            if not data.get("has_more"):
                break
            page_token = data.get("page_token", "")

        return nodes

    def create_wiki_node(
        self,
        space_id: str,
        title: str,
        parent_node_token: str | None = None,
        obj_type: str = "docx",
        node_type: str = "origin",
    ) -> dict[str, Any]:
        """Create a new wiki node (document) in a space.

        Returns the node object with node_token and obj_token (document_id).
        """
        body: dict[str, Any] = {
            "obj_type": obj_type,
            "node_type": node_type,
            "title": title,
        }
        if parent_node_token:
            body["parent_node_token"] = parent_node_token

        data = self._request(
            "POST",
            f"/open-apis/wiki/v2/spaces/{space_id}/nodes",
            body=body,
        )
        return data.get("node", {})

    def get_wiki_node(self, token: str) -> dict[str, Any]:
        """Get info about a wiki node by its token."""
        data = self._request(
            "GET",
            "/open-apis/wiki/v2/spaces/get_node",
            query_params={"token": token},
        )
        return data.get("node", {})

    def update_wiki_node_title(
        self,
        space_id: str,
        node_token: str,
        title: str,
    ) -> None:
        """Update a wiki node's title."""
        self._request(
            "PUT",
            f"/open-apis/wiki/v2/spaces/{space_id}/nodes/{node_token}",
            body={"title": title},
        )

    # ── Document operations ──

    def get_document_blocks(
        self,
        document_id: str,
        block_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get all blocks from a document or under a specific block.

        If block_id is None, gets all blocks under the document root.
        """
        target = block_id or document_id
        blocks: list[dict[str, Any]] = []
        page_token = ""

        while True:
            params: dict[str, str] = {"page_size": "50"}
            if page_token:
                params["page_token"] = page_token

            data = self._request(
                "GET",
                f"/open-apis/docx/v1/documents/{document_id}/blocks/{target}/children",
                query_params=params,
            )

            items = data.get("items", [])
            blocks.extend(items)

            if not data.get("has_more"):
                break
            page_token = data.get("page_token", "")

        return blocks

    def create_document_blocks(
        self,
        document_id: str,
        block_id: str,
        children: list[dict[str, Any]],
        index: int = -1,
    ) -> list[dict[str, Any]]:
        """Create child blocks under a specific block in a document.

        Args:
            document_id: The document ID.
            block_id: Parent block ID to insert under (use document_id for root).
            children: List of block objects to insert.
            index: Position to insert at (-1 = append at end).

        Returns: List of created block objects.
        """
        created: list[dict[str, Any]] = []

        # Batch in groups
        for i in range(0, len(children), BLOCKS_PER_BATCH):
            batch = children[i:i + BLOCKS_PER_BATCH]
            body: dict[str, Any] = {"children": batch}
            if index >= 0:
                body["index"] = index + i

            data = self._request(
                "POST",
                f"/open-apis/docx/v1/documents/{document_id}/blocks/{block_id}/children",
                body=body,
            )
            created.extend(data.get("children", []))

        return created

    def delete_document_block_children(
        self,
        document_id: str,
        block_id: str,
        children_ids: list[str],
    ) -> None:
        """Delete multiple child blocks from a document block."""
        if not children_ids:
            return

        # Batch delete
        for i in range(0, len(children_ids), BLOCKS_PER_BATCH):
            batch = children_ids[i:i + BLOCKS_PER_BATCH]
            start_index = 0
            # Find start index of first child in batch
            self._request(
                "DELETE",
                f"/open-apis/docx/v1/documents/{document_id}/blocks/{block_id}/children/batch_delete",
                body={"start_index": 0, "end_index": len(batch)},
            )

    def replace_document_content(
        self,
        document_id: str,
        new_blocks: list[dict[str, Any]],
    ) -> None:
        """Replace all content in a document with new blocks.

        Deletes existing blocks (except the page block), then inserts new ones.
        """
        # Get existing children of the document root
        existing = self.get_document_blocks(document_id)

        # Delete all existing blocks by deleting children of root
        if existing:
            # We need to delete from last to first to avoid index shifting,
            # or delete all at once using batch_delete with index range
            self._request(
                "DELETE",
                f"/open-apis/docx/v1/documents/{document_id}/blocks/{document_id}/children/batch_delete",
                body={"start_index": 0, "end_index": len(existing)},
            )

        # Insert new blocks
        if new_blocks:
            self.create_document_blocks(document_id, document_id, new_blocks)

    def get_document_raw_content(self, document_id: str) -> str:
        """Get the raw text content of a document (for simple reads)."""
        data = self._request(
            "GET",
            f"/open-apis/docx/v1/documents/{document_id}/raw_content",
        )
        return data.get("content", "")

    # ── Helpers ──

    def ensure_wiki_node(
        self,
        space_id: str,
        title: str,
        parent_node_token: str | None,
        existing_node_token: str | None = None,
    ) -> dict[str, Any]:
        """Ensure a wiki node exists. Create if not found, return node info.

        Args:
            space_id: Wiki space ID.
            title: Node title.
            parent_node_token: Parent node token (or None for space root).
            existing_node_token: Known node token from state (to verify it exists).

        Returns: Node dict with node_token and obj_token.
        """
        if existing_node_token:
            try:
                node = self.get_wiki_node(existing_node_token)
                if node and node.get("node_token"):
                    # Update title if changed
                    if node.get("title") != title:
                        try:
                            self.update_wiki_node_title(space_id, existing_node_token, title)
                        except Exception:
                            pass  # Title update is best-effort
                    return node
            except Exception:
                pass  # Node doesn't exist anymore, create new

        # Search existing nodes under parent
        try:
            children = self.list_wiki_nodes(space_id, parent_node_token)
            for child in children:
                if child.get("title") == title:
                    return child
        except Exception:
            pass

        # Create new node
        return self.create_wiki_node(space_id, title, parent_node_token)

    def find_node_by_title(
        self,
        space_id: str,
        parent_node_token: str | None,
        title: str,
    ) -> dict[str, Any] | None:
        """Find a wiki node by title under a parent."""
        try:
            children = self.list_wiki_nodes(space_id, parent_node_token)
            for child in children:
                if child.get("title") == title:
                    return child
        except Exception:
            pass
        return None
