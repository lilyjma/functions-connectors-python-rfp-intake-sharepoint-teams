# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

import base64
import json

import sharepoint_file_content


def test_decodes_json_base64_response():
    expected = b"%PDF-1.7"
    response = json.dumps(base64.b64encode(expected).decode("ascii")).encode("utf-8")

    assert sharepoint_file_content.decode(response) == expected


def test_preserves_raw_binary_response():
    response = b"%PDF-1.7"

    assert sharepoint_file_content.decode(response) == response
