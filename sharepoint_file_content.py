# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

"""Normalize file content returned by the SharePoint connector."""

from __future__ import annotations

import base64
import json


def decode(content: bytes) -> bytes:
    """Return raw file bytes.

    The connector can return the file either as raw bytes or as a JSON string
    containing base64-encoded bytes. JSON-encoded content is decoded; anything
    else is returned unchanged.
    """
    if content is None:
        raise ValueError("content is required.")

    if len(content) >= 2 and content[:1] == b'"' and content[-1:] == b'"':
        encoded = json.loads(content)
        if not isinstance(encoded, str):
            raise ValueError("The SharePoint file content response was not a JSON string.")
        return base64.b64decode(encoded, validate=True)

    return content
