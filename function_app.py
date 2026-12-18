# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

"""End-to-end RFP intake.

SharePoint "When a file is created (properties only)" trigger
  -> SharePoint "Get file content" action (fetch the RFP document)
    -> Azure Content Understanding (extract text and layout)
      -> deterministic RFP routing rules (identify capabilities and SMEs)
      -> Teams "Post card in a chat or channel" action (notify the team).
"""

from __future__ import annotations

import logging
import os
from typing import Any, List, Mapping

import azure.functions as func
import azurefunctions.extensions.connectors.sharepointonline as sharepoint
from azure.ai.contentunderstanding.aio import ContentUnderstandingClient
from azure.connectors.sharepoint_online import SharePointOnlineClient
from azure.connectors.teams import TeamsClient
from azure.identity.aio import DefaultAzureCredential

import sharepoint_file_content
from rfp_analysis import RfpAnalysis, RfpDocumentAnalyzer

app = func.FunctionApp()

_FILE_ID_KEYS = ("{Identifier}", "Identifier", "{FullPath}", "Id")
_FILE_NAME_KEYS = ("{FilenameWithExtension}", "{Name}", "Name")


class _Clients:
    """Connector and Content Understanding clients shared across invocations.

    One credential for everything. In Azure this resolves to the function app's
    user-assigned managed identity (AZURE_CLIENT_ID); locally it falls back to
    the signed-in Azure CLI / VS Code identity via DefaultAzureCredential.
    """

    def __init__(self) -> None:
        credential = DefaultAzureCredential(
            managed_identity_client_id=os.getenv("AZURE_CLIENT_ID") or None,
        )

        # SharePoint Online connector client: calls "Get file content" against the
        # connection's runtime URL (authorized by the managed identity access policy).
        self.sharepoint = SharePointOnlineClient(
            _require_env("SHAREPOINTONLINE_CONNECTION_RUNTIME_URL"), credential
        )

        # Teams connector client: calls "Post card in a chat or channel".
        self.teams = TeamsClient(_require_env("TEAMS_CONNECTION_RUNTIME_URL"), credential)

        # Content Understanding prebuilt-layout extracts text and layout without a generative model.
        self.analyzer = RfpDocumentAnalyzer(
            ContentUnderstandingClient(_require_env("CONTENT_UNDERSTANDING_ENDPOINT"), credential)
        )


_clients: _Clients | None = None


def _get_clients() -> _Clients:
    global _clients
    if _clients is None:
        _clients = _Clients()
    return _clients


@app.function_name(name="OnNewFile")
@app.connector_trigger(arg_name="files")
async def on_new_file(files: List[sharepoint.Item]) -> None:
    """Triggered when a new file is created in the configured SharePoint folder."""
    if not files:
        logging.info("OnNewFile fired with no items.")
        return

    clients = _get_clients()
    site_address = _require_env("SHAREPOINT_SITE_URL")

    for item in files:
        properties = item.dynamic_properties or {}
        file_identifier = _get_property(properties, *_FILE_ID_KEYS)
        file_name = _get_property(properties, *_FILE_NAME_KEYS) or "(unknown)"

        if not file_identifier or not file_identifier.strip():
            logging.warning("Skipping '%s': no file identifier in the trigger payload.", file_name)
            continue

        logging.info("New RFP detected: %s", file_name)

        try:
            # 1. Fetch the original RFP bytes from SharePoint.
            document = await _get_rfp_document(clients.sharepoint, site_address, file_identifier)
            if not document:
                logging.warning("'%s' was empty; skipping.", file_name)
                continue

            # 2. Extract document structure with Content Understanding and apply routing rules.
            analysis = await clients.analyzer.analyze(document)

            # 3. Post an Adaptive Card to the Teams channel.
            await _post_to_teams(clients.teams, analysis, file_name)

            logging.info(
                "Posted RFP summary for customer '%s' (%d capabilities, %d SMEs).",
                analysis.customer,
                len(analysis.required_capabilities),
                len(analysis.recommended_smes),
            )
        except Exception:
            logging.exception("Failed to process RFP '%s'.", file_name)


async def _get_rfp_document(
    client: SharePointOnlineClient, site_address: str, file_identifier: str
) -> bytes:
    # The connector's "dataset" (site address) parameter is declared x-ms-url-encoding: double.
    # The Python SDK applies the double encoding itself, so pass the raw site URL. The trigger's
    # {Identifier} is already single-encoded and is passed through as-is.
    content = await client.get_file_content(site_address, file_identifier)
    return sharepoint_file_content.decode(content)


async def _post_to_teams(client: TeamsClient, analysis: RfpAnalysis, file_name: str) -> None:
    # Dynamic body shape for "Post card in a chat or channel":
    #   { "recipient": { "groupId": <teamId>, "channelId": <channelId> }, "messageBody": <adaptive card> }
    request = {
        "recipient": {
            "groupId": _require_env("TEAMS_TEAM_ID"),
            "channelId": _require_env("TEAMS_CHANNEL_ID"),
        },
        "messageBody": build_adaptive_card(analysis, file_name),
    }

    await client.post_card_to_conversation(
        request,
        poster=os.getenv("TEAMS_POST_AS") or "Flow bot",
        location=os.getenv("TEAMS_POST_IN") or "Channel",
    )


def build_adaptive_card(analysis: RfpAnalysis, file_name: str) -> dict[str, Any]:
    """Build the Adaptive Card that summarizes an analyzed RFP."""
    return {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": [
            {"type": "TextBlock", "size": "Large", "weight": "Bolder", "text": "📄 New RFP received"},
            {
                "type": "FactSet",
                "facts": [
                    {"title": "Customer:", "value": analysis.customer},
                    {"title": "Source file:", "value": file_name},
                ],
            },
            {"type": "TextBlock", "weight": "Bolder", "spacing": "Medium", "text": "Required capabilities"},
            {"type": "TextBlock", "wrap": True, "text": _bullet_list(analysis.required_capabilities)},
            {"type": "TextBlock", "weight": "Bolder", "spacing": "Medium", "text": "Recommended SMEs"},
            {"type": "TextBlock", "wrap": True, "text": _bullet_list(analysis.recommended_smes)},
        ],
    }


def _bullet_list(values: List[str]) -> str:
    return "\n".join(f"- {value}" for value in values) if values else "_None identified_"


def _get_property(properties: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = properties.get(key)
        if value is not None:
            return value if isinstance(value, str) else str(value)
    return None


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value or not value.strip():
        raise RuntimeError(
            f"Required app setting '{name}' is not configured. "
            "Set it in local.settings.json (local) or app settings (Azure)."
        )
    return value
